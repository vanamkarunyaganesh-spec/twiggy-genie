"""Listed schedule helper only. Commerce uses the dataset is_open flag directly."""

from datetime import datetime
from zoneinfo import ZoneInfo

from app.models import Restaurant

IST = ZoneInfo("Asia/Kolkata")


def within_listed_hours(restaurant: Restaurant, now: datetime) -> bool:
    """Check schedule metadata independently of whether orders are accepted."""
    if now.tzinfo is None:
        raise ValueError("Supply a timezone-aware time")
    local = now.astimezone(IST).time()
    start, end = restaurant.opens, restaurant.closes
    if start > end:
        return local >= start or local < end
    return start <= local < end
