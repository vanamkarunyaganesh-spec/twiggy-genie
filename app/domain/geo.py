from math import asin, ceil, cos, radians, sin, sqrt
from statistics import mean

from app.models import Restaurant

CITIES = ("Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune")
ALIASES = {
    "bangalore": "Bengaluru",
    "bombay": "Mumbai",
    "madras": "Chennai",
    "new delhi": "Delhi",
}
CITY_NAMES = {city.casefold(): city for city in CITIES} | ALIASES


def canonical_city(name: str) -> str:
    key = " ".join(name.casefold().split())
    if key not in CITY_NAMES:
        raise ValueError("Choose one of " + ", ".join(CITIES))
    return CITY_NAMES[key]


def city_center(restaurants: list[Restaurant]) -> tuple[float, float]:
    return mean(r.lat for r in restaurants), mean(r.lng for r in restaurants)


def haversine_km(start, end):
    a, b = map(radians, start)
    c, d = map(radians, end)
    h = sin((c - a) / 2) ** 2 + cos(a) * cos(c) * sin((d - b) / 2) ** 2
    return 2 * 6371 * asin(sqrt(min(1, h)))


def eta_minutes(prep_minutes: int, distance_km: float) -> int:
    return ceil(prep_minutes + distance_km * 3)
