"""Load missing catalogue records in a single transaction, preserving source IDs."""

import json
from datetime import time
from pathlib import Path

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.db import engine
from app.models import Base, Dish, Restaurant

DATA = Path(__file__).resolve().parents[1] / "data"


def load_missing(db, model, filename):
    existing = set(db.scalars(select(model.id)))
    rows = json.loads((DATA / filename).read_text(encoding="utf-8"))
    missing = [r for r in rows if r["id"] not in existing]
    if model is Restaurant:
        for row in missing:
            row["description_raw"] = row.pop("description")
            row["opens"], row["closes"] = map(
                time.fromisoformat, row.pop("open_hours").split("-")
            )
    if missing:
        db.execute(insert(model), missing)
    return len(missing)


def seed(target=engine):
    Base.metadata.create_all(target)
    with Session(target) as db, db.begin():
        restaurants = load_missing(db, Restaurant, "restaurants.json")
        dishes = load_missing(db, Dish, "dishes.json")
    return restaurants, dishes


if __name__ == "__main__":
    restaurants, dishes = seed()
    print(f"Added {restaurants} restaurants and {dishes} dishes.")
