"""Listed schedule helper only. Commerce uses the dataset is_open flag directly."""

from datetime import datetime
from zoneinfo import ZoneInfo

from app.models import Restaurant

IST = ZoneInfo("Asia/Kolkata")


def is_open(restaurant: Restaurant, now: datetime, enforce_hours: bool = True) -> bool:
    if not restaurant.is_open:
        return False
    if not enforce_hours:
        return True
    if now.tzinfo is None:
        raise ValueError("Supply a timezone-aware time")
    local = now.astimezone(IST).time()
    start, end = restaurant.opens, restaurant.closes
    if start > end:
        return local >= start or local < end
    return start <= local < end
