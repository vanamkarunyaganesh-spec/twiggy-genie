"""Shared commerce operations. All prices are whole rupees from the catalogue."""

from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator
from sqlalchemy import select, update

from app.config import settings
from app.domain.accounts import RuleError, clear, lock_cart
from app.domain.geo import eta_minutes, haversine_km
from app.domain.hours import is_open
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
        return sorted(normalize_allergens(values))


class Add(Limits):
    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    quantity: int = Field(default=1, ge=0, le=100, strict=True)
    mode: Literal["add", "set"] = "add"
    replace_cart: StrictBool = False


class Place(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation_id: str = Field(min_length=1, max_length=128)
    confirm_high_value: StrictBool = False


def now():
    return datetime.now(UTC)


def utc(t):
    return t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)


def search(db, uid, **values):
    p = db.get(Profile, uid)
    use_default = values.get("max_price") is None
    if use_default:
        values["max_price"] = p.default_budget
    f = SearchFilters(city=p.city, diet=p.diet, allergens=p.allergens, **values)
    instant = now()
    result = search_restaurants(db, f, instant, settings.enforce_open_hours)
    if use_default and not result["restaurants"]:
        unrestricted = f.model_copy(update={"max_price": None})
        if search_restaurants(db, unrestricted, instant, settings.enforce_open_hours)[
            "restaurants"
        ]:
            result["notes"] = [f"Matches hidden by your default budget of ₹{p.default_budget}."]
    return result


def menu(db, uid, restaurant_id, exclude_allergens=None):
    p = db.get(Profile, uid)
    r = db.get(Restaurant, restaurant_id)
    if not r or r.city != p.city:
        raise RuleError("NOT_FOUND", "Restaurant unavailable in your city.")
    prefs = Preferences(
        diet=p.diet, allergens=p.allergens, exclude_allergens=exclude_allergens or []
    )
    return get_menu(db, restaurant_id, prefs, now(), settings.enforce_open_hours)


def check(db, p, d, excluded):
    if not d:
        raise RuleError("NOT_FOUND", "Dish not found.")
    r = db.get(Restaurant, d.restaurant_id)
    if r.city != p.city:
        raise RuleError("WRONG_CITY", "This restaurant does not deliver to your city.")
    reason = blocked_reason(d, Diet(p.diet), frozenset(p.allergens).union(excluded))
    if reason:
        raise RuleError(
            reason,
            "Dish conflicts with your diet or ingredient exclusions.",
            "Choose an allowed dish.",
        )
    if not is_open(r, now(), settings.enforce_open_hours):
        raise RuleError("RESTAURANT_CLOSED", "This restaurant is closed.")
    return r


def contents(db, uid, limits=None):
    cart = db.get(Cart, uid)
    profile = db.get(Profile, uid)
    rows = db.execute(
        select(Dish, CartItem.quantity)
        .join(CartItem)
        .where(CartItem.user_id == uid)
        .order_by(Dish.id)
    ).all()
    if limits and not rows:
        raise RuleError("CART_EMPTY", "Add a dish first.")
    items = []
    r = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    distance = haversine_km((profile.lat, profile.lng), (r.lat, r.lng)) if r else 0
    for d, quantity in rows:
        if limits:
            check(db, profile, d, limits.exclude_allergens)
        items.append(
            dict(
                dish_id=d.id,
                name=d.name,
                quantity=quantity,
                price=d.price,
                eta_minutes=eta_minutes(d.prep_minutes, distance),
                allergens=d.allergens,
                spice_level=d.spice_level,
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
        restaurant_name=r.name if r else None,
        version=cart.version,
        items=items,
        total=total,
        over_budget=total > profile.default_budget,
        eta_minutes=max((i["eta_minutes"] for i in items), default=0),
    )


def add(db, uid, data):
    cart = lock_cart(db, uid)
    if data.quantity == 0 and data.mode != "set":
        raise RuleError("INVALID_INPUT", "Use set with quantity zero to remove a dish.")
    item = db.get(CartItem, (uid, data.dish_id))
    if not data.quantity:
        if not item:
            raise RuleError("NOT_FOUND", "Dish is not in this cart.")
        db.delete(item)
        db.flush()
        if not db.scalar(select(CartItem).filter_by(user_id=uid)):
            cart.restaurant_id = None
    else:
        dish = db.get(Dish, data.dish_id)
        r = check(db, db.get(Profile, uid), dish, data.exclude_allergens)
        if cart.restaurant_id and cart.restaurant_id != r.id and not data.replace_cart:
            raise RuleError(
                "CART_OTHER_RESTAURANT",
                "The cart belongs to another restaurant.",
                "Ask before replacing the cart.",
            )
        if data.replace_cart:
            clear(db, cart)
            item = None
        cart.restaurant_id = r.id
        if item:
            item.quantity = (
                data.quantity if data.mode == "set" else item.quantity + data.quantity
            )
            if item.quantity > 100:
                raise RuleError("INVALID_INPUT", "Maximum 100 of one dish.")
        else:
            db.add(CartItem(user_id=uid, dish_id=data.dish_id, quantity=data.quantity))
    cart.version += 1
    db.flush()
    result = contents(db, uid, data if data.quantity else None)
    db.commit()
    return result


def preview(db, uid, data):
    cart = lock_cart(db, uid)
    result = contents(db, uid, data)
    high = result["total"] > 2000
    token = token_urlsafe(24)
    expires = now() + timedelta(minutes=5)
    db.add(
        Confirmation(
            id=token,
            user_id=uid,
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
        message="Ask for explicit approval twice."
        if high
        else "Ask for explicit approval before ordering.",
    )


def describe(order):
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


def place(db, uid, data):
    cart = lock_cart(db, uid)
    c = db.get(Confirmation, data.confirmation_id)
    if not c or c.user_id != uid:
        raise RuleError("CONFIRMATION_INVALID", "Preview this cart first.")
    if c.used_at:
        raise RuleError("CONFIRMATION_USED", "Already ordered.")
    if utc(c.expires_at) <= now():
        raise RuleError("CONFIRMATION_EXPIRED", "Preview expired.")
    if c.cart_version != cart.version:
        raise RuleError("CART_CHANGED", "Review the changed cart again.")
    current = contents(
        db, uid, Limits(max_total=c.max_total, exclude_allergens=c.exclude_allergens)
    )
    if c.total != current["total"] or c.items != current["items"]:
        raise RuleError("CART_CHANGED", "Menu details changed. Preview again.")
    if c.needs_high_value and (not c.challenged_at or not data.confirm_high_value):
        # Persist the first challenge under the same cart lock, even if true was sent.
        if not c.challenged_at:
            c.challenged_at = now()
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
            Confirmation.id == c.id,
            Confirmation.user_id == uid,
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
        user_id=uid,
        restaurant_id=cart.restaurant_id,
        confirmation_id=c.id,
        items=c.items,
        total=c.total,
        eta_minutes=current["eta_minutes"],
        placed_at=instant,
    )
    db.add(order)
    clear(db, cart)
    result = describe(order)
    db.commit()
    return result


def track(db, uid, order_id, cancel=False):
    if cancel:
        lock_cart(db, uid)
    order = db.scalar(select(Order).filter_by(user_id=uid, id=order_id))
    if not order:
        raise RuleError("ORDER_NOT_FOUND", "Order not found.", status=404)
    if cancel:
        if describe(order)["status"] not in ("PLACED", "ACCEPTED"):
            raise RuleError("CANNOT_CANCEL", "This order cannot be cancelled.")
        order.cancelled_at = now()
        db.commit()
    return describe(order)
