"""Read-only catalogue. The same filters can be called from HTTP and future MCP tools."""

import re

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.geo import canonical_city, city_center, eta_minutes, haversine_km
from app.domain.safety import Diet, blocked_reason, normalize_allergens
from app.models import Dish, Restaurant


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    diet: Diet = Diet.NONVEG
    allergens: list[str] = Field(default_factory=list)
    exclude_allergens: list[str] = Field(default_factory=list)

    @field_validator("allergens", "exclude_allergens")
    @classmethod
    def validate_allergens(cls, values):
        return sorted(normalize_allergens([v for item in values for v in item.split(",")]))

    @property
    def excluded(self):
        return frozenset(self.allergens + self.exclude_allergens)


class SearchFilters(Preferences):
    city: str
    query: str = Field(default="", max_length=120)
    cuisine: str | None = None
    veg_only: bool = False
    jain_only: bool = False
    meal_only: bool = False
    max_price: int | None = Field(default=None, ge=0)
    min_rating: float = Field(default=0, ge=0, le=5)
    max_eta_minutes: int | None = Field(default=None, ge=0)
    min_spice: int = Field(default=0, ge=0, le=5)
    max_spice: int = Field(default=5, ge=0, le=5)
    limit: int = Field(default=5, ge=1, le=20)

    @field_validator("city")
    @classmethod
    def validate_city(cls, city):
        return canonical_city(city)

    @model_validator(mode="after")
    def verify_range(self):
        if self.min_spice > self.max_spice:
            raise ValueError("min_spice must be at most max_spice")
        return self


# Explicit output fields keep raw catalogue descriptions out of every response.
def restaurant_info(r: Restaurant, open_now: bool):
    return dict(
        id=r.id,
        name=r.name,
        cuisine=r.cuisine,
        city=r.city,
        rating=r.rating,
        price_band=r.price_band,
        is_open=open_now,
        open_hours=f"{r.opens:%H:%M}-{r.closes:%H:%M}",
    )


def dish_info(d: Dish, minutes: int):
    return dict(
        id=d.id,
        name=d.name,
        veg_type=d.veg_type,
        jain_friendly=d.jain_friendly,
        spice_level=d.spice_level,
        price=d.price,
        allergens=d.allergens,
        prep_minutes=d.prep_minutes,
        rating=d.rating,
        eta_minutes=minutes,
    )


def words(value):
    """Compare whole words including simple plurals."""
    return {word.removesuffix("s") for word in re.findall(r"\w+", value.casefold())}


# Main dishes in the supplied menu. Snacks, sweets, beverages and plain sides are excluded.
MAINS = set(
    "dosa thali biryani curry paratha bhature chicken paneer khichdi noodles bowl salad dal manchurian rogan".split()
)


def candidates(restaurant, dishes, filters, distance, cuisine_fallback=False, reasons=None):
    """Yield all eligible dishes before ranking and trimming to three."""
    reasons = set() if reasons is None else reasons
    query = words(filters.query)
    restaurant_match = len(query) >= 2 and query <= words(restaurant.name)
    cuisine_match = cuisine_fallback and query <= words(restaurant.cuisine)
    excluded = filters.excluded
    for dish in dishes:
        if not (restaurant_match or cuisine_match or query <= words(dish.name)):
            continue
        if filters.meal_only and not MAINS.intersection(words(dish.name)):
            continue
        reason = blocked_reason(dish, filters.diet, excluded)
        if (
            reason
            or (filters.veg_only and dish.veg_type != "veg")
            or (filters.jain_only and not dish.jain_friendly)
        ):
            reasons.add("allergen" if reason == "ALLERGEN_VIOLATION" else "diet")
            continue
        if filters.max_price is not None and dish.price > filters.max_price:
            reasons.add("budget")
            continue
        if not filters.min_spice <= dish.spice_level <= filters.max_spice:
            reasons.add("spice")
            continue
        minutes = eta_minutes(dish.prep_minutes, distance)
        if filters.max_eta_minutes is not None and minutes > filters.max_eta_minutes:
            reasons.add("ETA")
            continue
        yield dish_info(dish, minutes)


def city_restaurants(db, city):
    return db.scalars(select(Restaurant).where(Restaurant.city == city)).all()


def search_restaurants(db: Session, filters: SearchFilters):
    restaurants = city_restaurants(db, filters.city)
    response = {
        "applied_filters": filters.model_dump(mode="json", exclude_none=True),
        "restaurants": [],
        "notes": [],
    }
    if not restaurants:
        return response
    origin = city_center(restaurants)
    by_id = {
        r.id: r
        for r in restaurants
        if r.is_open
        and r.rating >= filters.min_rating
        and (not filters.cuisine or filters.cuisine.casefold() == r.cuisine.casefold())
    }
    if not by_id:
        if not any(r.is_open for r in restaurants):
            response["notes"].append("Restaurants in this city are closed now.")
        else:
            response["notes"].append("No open restaurant matches the cuisine and rating.")
        return response
    groups = {key: [] for key in by_id}
    for dish in db.scalars(select(Dish).where(Dish.restaurant_id.in_(by_id.keys()))):
        groups[dish.restaurant_id].append(dish)
    query = words(filters.query)
    fallback = bool(query) and not any(
        query <= words(dish.name) for dishes in groups.values() for dish in dishes
    )
    reasons = set()
    for r in sorted(by_id.values(), key=lambda x: (-x.rating, x.id)):
        distance = haversine_km(origin, (r.lat, r.lng))
        matches = sorted(
            candidates(r, groups[r.id], filters, distance, fallback, reasons),
            key=lambda item: (-item["rating"], item["price"], item["id"]),
        )
        if matches:
            response["restaurants"].append({**restaurant_info(r, True), "dishes": matches[:3]})
        if len(response["restaurants"]) == filters.limit:
            break
    if not response["restaurants"]:
        response["notes"].append(
            "Filtered by " + ", ".join(sorted(reasons)) + "."
            if reasons
            else "No matching dish at an open restaurant."
        )
    return response


def get_menu(db: Session, restaurant_id: str, prefs: Preferences):
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        return None
    origin = city_center(city_restaurants(db, restaurant.city))
    distance = haversine_km(origin, (restaurant.lat, restaurant.lng))
    dishes = []
    excluded = prefs.excluded
    for dish in db.scalars(
        select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.id)
    ):
        reason = blocked_reason(dish, prefs.diet, excluded)
        item = dish_info(dish, eta_minutes(dish.prep_minutes, distance))
        dishes.append({**item, "allowed": reason is None, "blocked_reason": reason})
    return {
        **restaurant_info(restaurant, restaurant.is_open),
        "dishes": dishes,
    }
