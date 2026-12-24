"""Select only matching dishes before a single transactional cart update."""

import re

from app.agent.intent import quantity
from app.domain.search import words

FAMILIES = (
    "biryani",
    "dosa",
    "curry",
    "rice",
    "salad",
    "chicken",
    "paneer",
    "noodles",
    "vada",
    "idli",
)


def family(query):
    return next((key for key in FAMILIES if key in words(query)), None)


def options(result, query="", restaurant=""):
    return [
        (r, d)
        for r in result["restaurants"]
        if not restaurant or r["name"].lower() == restaurant
        for d in r["dishes"]
        if words(query) <= words(d["name"])
    ]


def target_line(cart, target):
    hits = [x for x in cart["items"] if words(target) <= words(x["name"])]
    return hits[0] if len(hits) == 1 else None


async def bundle(call, items, text, cart, filters, cap, restaurant=""):
    """Find the cheapest common restaurant using at most five searches."""
    parts = re.split(r"\s+(?:and|aur|plus)\s+|,\s*", text)
    baskets = {}
    for index, item in enumerate(items):
        n = item.quantity
        if len(parts) == len(items):
            explicit = quantity(parts[index])
            if explicit is not None:
                n = explicit
        if not 1 <= n <= 100:
            return [], "Use 1 to 100 portions per dish."
        result = await call("search_restaurants", query=item.query, limit=20, **filters)
        by_id = {}
        for r, d in options(result, item.query, restaurant):
            if cart["items"] and r["id"] != cart["restaurant_id"]:
                continue
            if index and r["id"] not in baskets:
                continue
            if r["id"] not in by_id or d["price"] < by_id[r["id"]]["price"]:
                by_id[r["id"]] = d
        if not by_id:
            return [], f"No single eligible restaurant can include {item.query}. " + " ".join(
                result["notes"]
            )
        baskets = {rid: [*baskets.get(rid, []), (dish, n)] for rid, dish in by_id.items()}

    def cost(lines):
        return sum(d["price"] * n for d, n in lines) + cart["total"]

    chosen = min(baskets.values(), key=cost)
    if cap is not None and cost(chosen) > cap:
        return [], "The combined total exceeds your budget."
    return [dict(dish_id=d["id"], quantity=n) for d, n in chosen], ""
