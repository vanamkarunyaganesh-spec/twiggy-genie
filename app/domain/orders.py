"""Shared commerce operations. All prices are whole rupees from the catalogue."""

from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator
from sqlalchemy import select, update

from app.config import settings
from app.domain.accounts import RuleError, clear, lock_cart
from app.domain.geo import eta_minutes, haversine_km
from app.domain.safety import Diet, blocked_reason, normalize_allergens
from app.domain.search import Preferences, SearchFilters, get_menu, search_restaurants
from app.models import Cart, CartItem, Confirmation, Dish, Order, Profile, Restaurant


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    exclude_allergens: list[str] = Field(default_factory=list, max_length=32)
    max_total: int | None = Field(None, gt=0, le=1000000)

    @field_validator("exclude_allergens")
    @classmethod
    def verify(cls, values):
        """Normalize supported allergen aliases before checking menu data."""
        return sorted(normalize_allergens(values))


class ExtraLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    quantity: int = Field(ge=1, le=100, strict=True)


class Add(Limits):
    extras: list[ExtraLine] = Field(default_factory=list, max_length=4)
    expected_version: int | None = None
    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    quantity: int = Field(default=1, ge=0, le=100, strict=True)
    mode: Literal["add", "set"] = "add"
    replace_cart: StrictBool = False


class Place(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation_id: str = Field(min_length=1, max_length=128)
    confirm_high_value: StrictBool = False


def now():
    """Use UTC for token expiry and the simulated order clock."""
    return datetime.now(UTC)


def utc(timestamp):
    """Restore the UTC zone dropped by SQLite timestamps."""
    return (
        timestamp.replace(tzinfo=UTC) if timestamp.tzinfo is None else timestamp.astimezone(UTC)
    )


def search(db, user_id, **values):
    """Apply the profile and distinguish a default price cap from an explicit one."""
    profile = db.get(Profile, user_id)
    use_default = values.get("max_price") is None
    if use_default:
        values["max_price"] = profile.default_budget
    filters = SearchFilters(
        city=profile.city, diet=profile.diet, allergens=profile.allergens, **values
    )
    result = search_restaurants(db, filters)
    if use_default and not result["restaurants"]:
        unrestricted = filters.model_copy(update={"max_price": None})
        if search_restaurants(db, unrestricted)["restaurants"]:
            result["notes"] = [
                f"Matches hidden by your default budget of ₹{profile.default_budget}."
            ]
    return result


def menu(db, user_id, restaurant_id, exclude_allergens=None):
    """Read one local restaurant with eligibility flags on all dishes."""
    profile = db.get(Profile, user_id)
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant or restaurant.city != profile.city:
        raise RuleError("NOT_FOUND", "Restaurant unavailable in your city.")
    prefs = Preferences(
        diet=profile.diet,
        allergens=profile.allergens,
        exclude_allergens=exclude_allergens or [],
    )
    return get_menu(db, restaurant_id, prefs)


def check(db, profile, dish, excluded):
    """Recheck the dish against the delivery city, diet, exclusions and open flag."""
    if not dish:
        raise RuleError("NOT_FOUND", "Dish not found.")
    restaurant = db.get(Restaurant, dish.restaurant_id)
    if restaurant.city != profile.city:
        raise RuleError("WRONG_CITY", "This restaurant does not deliver to your city.")
    reason = blocked_reason(
        dish, Diet(profile.diet), frozenset(profile.allergens).union(excluded)
    )
    if reason:
        raise RuleError(
            reason,
            "Dish conflicts with your diet or ingredient exclusions.",
            "Choose an allowed dish.",
        )
    if not restaurant.is_open:
        raise RuleError("RESTAURANT_CLOSED", "This restaurant is closed.")
    return restaurant


def contents(db, user_id, limits=None):
    """Calculate the current total from catalogue prices and validate any request limits."""
    cart = db.get(Cart, user_id)
    profile = db.get(Profile, user_id)
    rows = db.execute(
        select(Dish, CartItem.quantity)
        .join(CartItem)
        .where(CartItem.user_id == user_id)
        .order_by(Dish.id)
    ).all()
    if limits and not rows:
        raise RuleError("CART_EMPTY", "Add a dish first.")
    items = []
    restaurant = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    distance = (
        haversine_km((profile.lat, profile.lng), (restaurant.lat, restaurant.lng))
        if restaurant
        else 0
    )
    for dish, quantity in rows:
        if limits:
            check(db, profile, dish, limits.exclude_allergens)
        items.append(
            dict(
                dish_id=dish.id,
                name=dish.name,
                quantity=quantity,
                price=dish.price,
                eta_minutes=eta_minutes(dish.prep_minutes, distance),
                allergens=dish.allergens,
                spice_level=dish.spice_level,
            )
        )
    total = sum(i["price"] * i["quantity"] for i in items)
    if limits and limits.max_total is not None and total > limits.max_total:
        raise RuleError(
            "BUDGET_EXCEEDED",
            "Cart exceeds the requested total.",
            "Remove items or reduce quantity.",
        )
    return dict(
        restaurant_id=cart.restaurant_id,
        restaurant_name=restaurant.name if restaurant else None,
        version=cart.version,
        items=items,
        total=total,
        over_budget=total > profile.default_budget,
        eta_minutes=max((i["eta_minutes"] for i in items), default=0),
    )


def add(db, user_id, data):
    """Serialize changes and commit only after validating the resulting basket."""
    cart = lock_cart(db, user_id)
    if data.expected_version is not None and data.expected_version != cart.version:
        raise RuleError("CART_CHANGED", "Review the changed cart.")
    change_line(db, user_id, cart, data)
    for extra in data.extras:
        change_line(
            db,
            user_id,
            cart,
            Add(**extra.model_dump(), exclude_allergens=data.exclude_allergens),
        )
    cart.version += 1
    db.flush()
    result = contents(db, user_id, data if data.quantity or data.extras else None)
    db.commit()
    return result


def change_line(db, user_id, cart, data):
    if data.quantity == 0 and data.mode != "set":
        raise RuleError("INVALID_INPUT", "Use set with quantity zero to remove a dish.")
    item = db.get(CartItem, (user_id, data.dish_id))
    if not data.quantity:
        if not item:
            raise RuleError("NOT_FOUND", "Dish is not in this cart.")
        db.delete(item)
        db.flush()
        if not db.scalar(select(CartItem).filter_by(user_id=user_id)):
            cart.restaurant_id = None
    else:
        dish = db.get(Dish, data.dish_id)
        restaurant = check(db, db.get(Profile, user_id), dish, data.exclude_allergens)
        if cart.restaurant_id and cart.restaurant_id != restaurant.id and not data.replace_cart:
            raise RuleError(
                "CART_OTHER_RESTAURANT",
                "The cart belongs to another restaurant.",
                "Ask before replacing the cart.",
            )
        if data.replace_cart:
            clear(db, cart)
            item = None
        cart.restaurant_id = restaurant.id
        if item:
            item.quantity = (
                data.quantity if data.mode == "set" else item.quantity + data.quantity
            )
            if item.quantity > 100:
                raise RuleError("INVALID_INPUT", "Maximum 100 of one dish.")
        else:
            db.add(CartItem(user_id=user_id, dish_id=data.dish_id, quantity=data.quantity))
    db.flush()


def preview(db, user_id, data):
    """Bind a five-minute confirmation to this user, basket and request limits."""
    cart = lock_cart(db, user_id)
    result = contents(db, user_id, data)
    high = result["total"] > 2000
    token = token_urlsafe(24)
    expires = now() + timedelta(minutes=5)
    db.add(
        Confirmation(
            id=token,
            user_id=user_id,
            cart_version=cart.version,
            items=result["items"],
            total=result["total"],
            needs_high_value=high,
            expires_at=expires,
            **data.model_dump(),
        )
    )
    db.commit()
    return dict(
        **result,
        confirmation_id=token,
        expires_at=expires.isoformat(),
        needs_high_value=high,
        message=(
            "Ask for explicit approval twice."
            if high
            else "Ask for explicit approval before ordering."
        )
        + (" Above your default budget." if result["over_budget"] else ""),
    )


def describe(order):
    """Derive simulated progress from elapsed time without a background worker."""
    elapsed = (now() - utc(order.placed_at)).total_seconds() * settings.sim_time_scale
    status = "PLACED"
    for seconds, stage in [
        (30, "ACCEPTED"),
        (90, "PREPARING"),
        (240, "OUT_FOR_DELIVERY"),
        (420, "DELIVERED"),
    ]:
        if elapsed >= seconds:
            status = stage
    return dict(
        order_id=order.id,
        restaurant_id=order.restaurant_id,
        items=order.items,
        total=order.total,
        eta_minutes=order.eta_minutes,
        placed_at=utc(order.placed_at).isoformat(),
        status="CANCELLED" if order.cancelled_at else status,
    )


def place(db, user_id, data):
    """Consume a matching confirmation and create one order in the same transaction."""
    cart = lock_cart(db, user_id)
    confirmation = db.get(Confirmation, data.confirmation_id)
    if not confirmation or confirmation.user_id != user_id:
        raise RuleError("CONFIRMATION_INVALID", "Preview this cart first.")
    if confirmation.used_at:
        raise RuleError("CONFIRMATION_USED", "Already ordered.")
    if utc(confirmation.expires_at) <= now():
        raise RuleError("CONFIRMATION_EXPIRED", "Preview expired.")
    if confirmation.cart_version != cart.version:
        raise RuleError("CART_CHANGED", "Review the changed cart again.")
    current = contents(
        db,
        user_id,
        Limits(
            max_total=confirmation.max_total, exclude_allergens=confirmation.exclude_allergens
        ),
    )
    if confirmation.total != current["total"] or confirmation.items != current["items"]:
        raise RuleError("CART_CHANGED", "Menu details changed. Preview again.")
    if confirmation.needs_high_value and (
        not confirmation.challenged_at or not data.confirm_high_value
    ):
        # Persist the first challenge under the same cart lock, even if true was sent.
        if not confirmation.challenged_at:
            confirmation.challenged_at = now()
            db.commit()
        raise RuleError(
            "HIGH_VALUE_CONFIRMATION_REQUIRED",
            "Total exceeds ₹2,000.",
            "Get a second explicit approval.",
        )
    instant = now()
    changed = db.execute(
        update(Confirmation)
        .where(
            Confirmation.id == confirmation.id,
            Confirmation.user_id == user_id,
            Confirmation.used_at.is_(None),
            Confirmation.expires_at > instant,
            Confirmation.cart_version == cart.version,
        )
        .values(used_at=instant)
        .execution_options(synchronize_session=False)
    )
    if changed.rowcount != 1:
        raise RuleError("CONFIRMATION_INVALID", "Preview unavailable.")
    order = Order(
        id=token_urlsafe(12),
        user_id=user_id,
        restaurant_id=cart.restaurant_id,
        confirmation_id=confirmation.id,
        items=confirmation.items,
        total=confirmation.total,
        eta_minutes=current["eta_minutes"],
        placed_at=instant,
    )
    db.add(order)
    clear(db, cart)
    result = describe(order)
    db.commit()
    return result


def track(db, user_id, order_id, cancel=False):
    """Read a user-owned order and optionally cancel during the first two stages."""
    if cancel:
        lock_cart(db, user_id)
    order = db.scalar(select(Order).filter_by(user_id=user_id, id=order_id))
    if not order:
        raise RuleError("ORDER_NOT_FOUND", "Order not found.", status=404)
    if cancel:
        if describe(order)["status"] not in ("PLACED", "ACCEPTED"):
            raise RuleError("CANNOT_CANCEL", "This order cannot be cancelled.")
        order.cancelled_at = now()
        db.commit()
    return describe(order)
