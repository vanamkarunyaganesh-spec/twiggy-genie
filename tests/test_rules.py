from datetime import UTC

import pytest
from sqlalchemy import func, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.domain.geo import canonical_city, city_center, eta_minutes, haversine_km
from app.domain.hours import within_listed_hours
from app.domain.safety import Diet, blocked_reason, normalize_allergens
from app.domain.search import SearchFilters, candidates
from app.models import Base, Dish, Restaurant
from app.seed import seed


def test_seed_is_repeatable(database, db):
    assert seed(database) == (0, 0)
    assert db.scalar(select(func.count()).select_from(Restaurant)) == 120
    assert db.scalar(select(func.count()).select_from(Dish)) == 3000
    assert db.get(Dish, "D0001").restaurant_id == "R001"


def test_postgresql_schema_compiles():
    assert len(Base.metadata.tables) == 10
    for table in Base.metadata.sorted_tables:
        assert "CREATE TABLE" in str(CreateTable(table).compile(dialect=postgresql.dialect()))


def test_diets_and_shellfish(db):
    assert blocked_reason(db.get(Dish, "D0002"), Diet.VEG, frozenset()) == "DIET_VIOLATION"
    upma = db.get(Dish, "D0003")
    assert blocked_reason(upma, Diet.JAIN, frozenset()) is None
    assert (
        blocked_reason(upma, Diet.JAIN, normalize_allergens(["wheat"])) == "ALLERGEN_VIOLATION"
    )
    brownies = db.scalars(select(Dish).where(Dish.name.startswith("Chocolate Brownie"))).all()
    assert len(brownies) == 63
    for dish in brownies:
        assert blocked_reason(dish, Diet.VEG, frozenset()) == "DIET_VIOLATION"
        assert blocked_reason(dish, Diet.EGGETARIAN, frozenset()) is None
    prawns = db.scalars(select(Dish).where(Dish.name.startswith("Prawn Curry"))).all()
    assert len(prawns) == 92
    for dish in prawns:
        assert (
            blocked_reason(dish, Diet.NONVEG, normalize_allergens(["shellfish"]))
            == "ALLERGEN_VIOLATION"
        )


def test_normalization():
    assert normalize_allergens([" Nuts "]) == {"peanut", "tree_nut"}
    assert normalize_allergens(["tree-nuts", "tree_nut", "tree_nuts"]) == {"tree_nut"}
    assert normalize_allergens(
        ["milk", "lactose", "soya", "PRAWNS", "crab", "seafood", "eggs"]
    ) == {"dairy", "soy", "shellfish", "egg"}
    with pytest.raises(ValueError):
        normalize_allergens(["soy", "not-recognised"])


def test_hours(db, evening):
    late = db.get(Restaurant, "R010")
    closed = db.get(Restaurant, "R013")
    assert not closed.is_open
    assert closed.opens is not None
    assert within_listed_hours(late, evening.replace(hour=0, minute=30).astimezone(UTC))
    assert not within_listed_hours(late, evening.replace(hour=12))
    assert within_listed_hours(late, evening.replace(hour=18))
    assert not within_listed_hours(late, evening.replace(hour=2))
    assert late.is_open
    regular = db.get(Restaurant, "R001")
    assert within_listed_hours(regular, evening.replace(hour=10))
    assert not within_listed_hours(regular, evening.replace(hour=23))


def test_location(db):
    assert canonical_city("  Bangalore ") == "Bengaluru"
    assert canonical_city("new DELHI") == "Delhi"
    assert canonical_city("madras") == "Chennai"
    assert canonical_city("Bombay") == "Mumbai"
    assert haversine_km((0, 0), (0, 1)) == pytest.approx(111.195, abs=0.001)
    assert eta_minutes(10, 2.1) == 17
    assert eta_minutes(7, 0) == 7
    a, b = db.get(Restaurant, "R001"), db.get(Restaurant, "R007")
    assert city_center([a, b]) == pytest.approx(((a.lat + b.lat) / 2, (a.lng + b.lng) / 2))


@pytest.mark.parametrize("diet", list(Diet))
@pytest.mark.parametrize(
    "allergen", ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"]
)
def test_every_dish_before_search_ranking(db, diet, allergen):
    # Check equality, so accidentally excluding every dish cannot pass the test.
    restaurants = {row.id: row for row in db.scalars(select(Restaurant))}
    groups = {rid: [] for rid in restaurants}
    for dish in db.scalars(select(Dish)):
        groups[dish.restaurant_id].append(dish)
    for rid, dishes in groups.items():
        assert len(dishes) == 25
        restaurant = restaurants[rid]
        filters = SearchFilters(city=restaurant.city, diet=diet, allergens=[allergen])
        actual = {d["id"] for d in candidates(restaurant, dishes, filters, 0)}
        expected = set()
        for dish in dishes:
            if diet in ("veg", "jain") and dish.veg_type != "veg":
                continue
            if diet == "jain" and not dish.jain_friendly:
                continue
            if diet == "eggetarian" and dish.veg_type == "nonveg":
                continue
            if allergen not in dish.allergens:
                expected.add(dish.id)
        assert actual == expected
