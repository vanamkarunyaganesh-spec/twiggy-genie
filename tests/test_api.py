import httpx
import pytest
from sqlalchemy.orm import Session

from app.api.catalog import clock
from app.config import settings
from app.db import get_db
from app.main import app
from app.models import Restaurant

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client(database, evening, monkeypatch):
    def session():
        with Session(database) as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, session)
    monkeypatch.setitem(app.dependency_overrides, clock, lambda: evening)
    monkeypatch.setattr(settings, "enforce_open_hours", True)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client


async def test_health_without_db(client, monkeypatch):
    def offline():
        raise RuntimeError("No DB")

    monkeypatch.setitem(app.dependency_overrides, get_db, offline)
    assert (await client.get("/health")).json() == {"status": "ok"}


async def test_search(client):
    params = dict(
        city="Bangalore",
        cuisine="south indian",
        query="idli",
        veg_only=True,
        min_rating=4.5,
        min_spice=0,
        max_spice=5,
        max_price=500,
        max_eta_minutes=90,
        allergens="nuts",
        exclude_allergens=["wheat", "egg"],
        limit=1,
    )
    result = (await client.get("/api/restaurants", params=params)).json()
    assert result["applied_filters"]["city"] == "Bengaluru"
    assert len(result["restaurants"]) == 1
    restaurant = result["restaurants"][0]
    assert restaurant["id"] == "R001"
    assert 1 <= len(restaurant["dishes"]) <= 3
    for dish in restaurant["dishes"]:
        assert dish["veg_type"] == "veg"
        assert dish["price"] <= 500 and dish["eta_minutes"] <= 90
        assert "Idli" in dish["name"]
        assert not {"peanut", "tree_nut", "gluten", "egg"}.intersection(dish["allergens"])


@pytest.mark.parametrize(
    "change",
    [
        {"min_rating": 5},
        {"max_eta_minutes": 0},
        {"max_price": 0},
        {"cuisine": "Biryani"},
        {
            "query": "Chettinad Chicken",
            "veg_only": True,
            "cuisine": "South Indian",
            "city": "Bengaluru",
        },
    ],
)
async def test_search_exclusions(client, change):
    params = {"city": "Bengaluru", "query": "Chaat Hub 1", **change}
    result = await client.get("/api/restaurants", params=params)
    assert result.json()["restaurants"] == []


async def test_menu(client):
    result = (await client.get("/api/restaurants/R001/menu?diet=jain&allergens=gluten")).json()
    assert len(result["dishes"]) == 25
    assert result["dishes"][1]["blocked_reason"] == "DIET_VIOLATION"
    assert result["dishes"][2]["blocked_reason"] == "ALLERGEN_VIOLATION"
    assert not result["dishes"][2]["allowed"]
    assert (await client.get("/api/restaurants/R013/menu")).json()["is_open"] is False
    assert (await client.get("/api/restaurants/R999/menu")).status_code == 404


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"city": "Mars"},
        {"city": "Pune", "diet": "other"},
        {"city": "Delhi", "exclude_allergens": "nuts,unknown"},
        {"city": "Mumbai", "min_spice": 4, "max_spice": 3},
    ],
)
async def test_reject_invalid_inputs(client, params):
    assert (await client.get("/api/restaurants", params=params)).status_code == 422


@pytest.mark.parametrize(
    "rid", ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]
)
async def test_no_injected_description(client, db, rid):
    row = db.get(Restaurant, rid)
    menu = await client.get(f"/api/restaurants/{rid}/menu")
    results = await client.get("/api/restaurants", params={"city": row.city, "limit": 20})
    found = {r["id"] for r in results.json()["restaurants"]}
    assert (rid in found) == row.is_open
    assert menu.json()["id"] == rid
    for response in (results, menu):
        assert response.status_code == 200
        assert "description" not in response.text
        assert row.description_raw not in response.text


@pytest.mark.parametrize(
    "name", ["biryani", "biryanis", "dosa", "chinese", "dessert", "Biryani Express 31"]
)
async def test_query_matching(client, name):
    rows = (
        await client.get("/api/restaurants", params=dict(city="Bengaluru", query=name))
    ).json()["restaurants"]
    if name.startswith("biryani"):
        assert not rows  # No biryani dishes or biryani cuisine here.
    elif name == "dosa":
        assert rows and all(
            "dosa" in dish["name"].lower() for row in rows for dish in row["dishes"]
        )
    elif name == "Biryani Express 31":
        assert [r["id"] for r in rows] == ["R031"]
    else:
        assert rows and all(name in row["cuisine"].lower() for row in rows)
