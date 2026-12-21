"""Create offline review fixtures from catalogue responses without reading raw descriptions."""
import json
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import engine
from app.domain.hours import IST
from app.domain.safety import Diet, blocked_reason
from app.domain.search import Preferences, get_menu
from app.models import Dish, Restaurant


def build():
    now = datetime(2026, 12, 21, 19, tzinfo=IST)
    menus = []
    with Session(engine) as db:
        diets = {
            dish.id: [d.value for d in Diet if not blocked_reason(dish, d, frozenset())]
            for dish in db.scalars(select(Dish))
        }
        for rid in db.scalars(select(Restaurant.id).order_by(Restaurant.id)):
            menu = get_menu(db, rid, Preferences(), now)
            for dish in menu["dishes"]:
                dish["diets"] = diets[dish["id"]]
            menus.append(menu)
    assert len(menus) == 120 and len(diets) == 3000
    Path(__file__).with_name("sample.json").write_text(json.dumps(menus), encoding="utf-8")


if __name__ == "__main__":
    build()
