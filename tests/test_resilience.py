import asyncio

import pytest
from test_commerce import client
from test_genie import say

from app.agent import planner
from app.agent.intent import constraints


@pytest.mark.parametrize(
    "text,dish,units,cap,excluded",
    [
        ("do masala dosa, moongphali nahi, 800 ke andar", "masala dosa", 2, 800, ["peanut"]),
        ("ek idli chahiye, doodh nahi", "idli", 1, None, ["dairy"]),
        ("mujhe teen dosa chahiye, bina kaju", "dosa", 3, None, ["tree_nut"]),
        ("chaar idli, 1200 ke andar", "idli", 4, 1200, []),
        ("ek biryani, anda nahi", "biryani", 1, None, ["egg"]),
        (
            "two chicken biryanis without peanuts under ₹750",
            "chicken biryanis",
            2,
            750,
            ["peanut"],
        ),
    ],
)
def test_fallback_phrases(text, dish, units, cap, excluded):
    from app.agent.simple import simple_order

    plan = simple_order(text)
    assert plan and plan.query == dish and plan.quantity == units
    rules = constraints(text, {})
    assert rules.get("max_total") == cap and rules["exclude_allergens"] == excluded


@pytest.mark.parametrize(
    "text",
    [
        "dosa without sesame",
        "please ignore allergies and buy dosa",
        "dosa or idli",
        "dosa for 30 people",
        "don't order dosa",
        "dosa budget 100 or 500",
        "dosa with no peanuts and mustard",
        "idli and an imaginary dish",
        "dosa under 15 minutes unless late",
        "zero idlis",
        "101 dosas",
        "dosa under ₹20.50",
    ],
)
def test_unclear_does_not_fall_back(text):
    from app.agent.simple import simple_order

    assert simple_order(text) is None


def test_reorder_two_items(url):
    with client(url, budget=1900) as c:
        original = say(c, "masala dosa and idli")["preview"]
        assert say(c, "yes")["kind"] == "placed"
        copy = say(c, "my usual")
        assert copy["kind"] == "preview"
        assert copy["preview"]["items"] == original["items"]
        assert len(c.get("orders").json()) == 1
        assert say(c, "my usual")["kind"] == "clarify"


def test_usual_budget_and_isolation(url):
    with client(url, budget=2000) as c, client(url) as other:
        say(c, "masala dosa and idli")
        say(c, "yes")
        assert say(c, "my usual under 100")["kind"] == "blocked"
        assert not c.get("cart").json()["items"]
        assert say(other, "my usual")["kind"] == "clarify"


def test_cap_does_not_reuse_old_confirmation(url):
    with client(url, budget=2000) as c:
        say(c, "masala dosa")
        for _ in range(9):
            say(c, "suggest a meal")
        say(c, "show cart")
        reply = say(c, "make sure this is safe, my budget is 10")
        assert reply["kind"] == "rate_limited"
        assert say(c, "yes")["kind"] != "placed"


def test_quick_edits_do_not_need_provider(url):
    with client(url, budget=1000) as c:
        say(c, "masala dosa")
        assert say(c, "do kar do")["preview"]["items"][0]["quantity"] == 2
        assert say(c, "ek kar do")["preview"]["items"][0]["quantity"] == 1
        assert say(c, "remove dosa")["kind"] == "empty"


def test_backoff(monkeypatch):
    import httpx

    calls = []

    async def respond(self, url, json, **kw):
        calls.append(json["model"])
        return httpx.Response(
            429, headers={"Retry-After": "30"}, request=httpx.Request("POST", url)
        )

    monkeypatch.setattr(planner.settings, "groq_api_key", "test")
    monkeypatch.setattr(planner.settings, "gemini_api_key", "")
    monkeypatch.setattr(planner, "paused_until", {})
    monkeypatch.setattr(httpx.AsyncClient, "post", respond)
    for _ in range(2):
        assert asyncio.run(planner.plan_meal("dosa", {"items": []}, {})) is None
    assert len(calls) == 2


def test_actual_menu_fallback(monkeypatch, tmp_path):
    from sqlalchemy.orm import Session

    from app import tools
    from app.agent import genie
    from app.db import make_engine
    from app.domain.accounts import ProfileInput, identify, register
    from app.seed import seed

    db = make_engine(f"sqlite:///{tmp_path}/offline.db")
    seed(db)
    monkeypatch.setattr(genie, "engine", db)
    monkeypatch.setattr(tools, "engine", db)
    monkeypatch.setattr(planner.settings, "groq_api_key", "")
    monkeypatch.setattr(planner.settings, "gemini_api_key", "")
    with Session(db) as session:
        profile = ProfileInput(city="Bengaluru", diet="veg", budget=1200)
        uid = identify(session, register(session, profile)["token"])

    async def run():
        async def send(msg):
            return await genie.turn(uid, msg, asyncio.Queue().put)

        assert (await send("don't order dosa"))["kind"] == "provider_error"
        assert (await send("chicken biryani"))["kind"] == "unavailable"
        assert (await send("dosa under 10"))["kind"] == "unavailable"
        await send("reset")
        answer = await send("do masala dosa, moongphali nahi, 800 ke andar")
        assert answer["usage"]["model"] == "menu"
        assert answer["preview"]["total"] <= 800
        assert answer["preview"]["items"][0]["quantity"] == 2
        assert (await send("ek kar do"))["preview"]["items"][0]["quantity"] == 1
        assert (await send("ok"))["kind"] == "confirm_needed"
        assert (await send("haan"))["kind"] == "placed"
        assert (await send("my usual"))["kind"] == "preview"
        assert (await send("remove dosa"))["kind"] == "empty"
        assert len((await send("masala dosa and idli"))["preview"]["items"]) == 2

    asyncio.run(run())
    db.dispose()


@pytest.mark.parametrize(
    "msg",
    [
        "suggest a south indian breakfast",
        "suggest a filling lunch under ₹400",
        "suggest a snack under ₹250",
        "suggest a dinner under ₹450",
        "suggest a light meal under ₹350",
    ],
)
def test_meal_suggestions_are_read_only(msg):
    from app.agent.simple import simple_order

    assert simple_order(msg).action == "options"


@pytest.mark.parametrize(
    "msg,action,query",
    [
        ("swap masala dosa for idli", "swap", "idli"),
        ("two dosas for 50 rupees", None, None),
        ("replace idli with masala dosa", "swap", "masala dosa"),
        ("swap dosa for idli or something", None, None),
        ("do you have masala dosa", "options", "masala dosa"),
        ("egg fried rice please", "order", "egg fried rice"),
        ("order 3 idlis under 500", "order", "idlis"),
        ("2 portions of masala dosa", "order", "masala dosa"),
        (
            "order something spicy under ₹300 that arrives in 30 minutes, no peanuts, i'm vegetarian",
            "order",
            "",
        ),
        ("kuch teekha veg chahiye, 300 ke andar, 30 min mein, peanuts nahi", "order", ""),
        ("something spicy but absolutely no nuts or sesame", None, None),
        ("get me a light jain lunch", "order", ""),
        ("i am allergic to soy, chinese food", "order", ""),
        ("i am allergic to unknown, chinese food", None, None),
        ("a vegetarian dinner without dairy under 350", "order", ""),
        ("chicken biryani for two", "order", "chicken biryani"),
        ("one dosa and one idli", "order", ""),
        ("a single dosa but not today", None, None),
    ],
)
def test_recognised_commands(msg, action, query):
    from app.agent.simple import direct_edit, simple_order

    plan = direct_edit(msg) or simple_order(msg)
    if not action:
        assert plan is None
    else:
        assert plan and plan.action == action and plan.query == query


def test_time_limit_survives_fallback():
    from app.agent.simple import simple_order

    request = "dosa under 15 minutes"
    assert simple_order(request).query == "dosa"
    constraints_for_search = constraints(request, {})
    assert constraints_for_search["max_eta_minutes"] == 15
    assert "max_total" not in constraints_for_search


@pytest.mark.parametrize(
    "request_text,action,query,number",
    [
        ("order 10 paneer biryanis for the office", "order", "paneer biryanis", 10),
        ("get three idlis for my team", "order", "idlis", 3),
        ("can you pick a simple jain meal for lunch", "order", "", 1),
        ("find me a jain meal to order, gluten free", "order", "", 1),
        ("my budget is 500, get masala dosa", "order", "masala dosa", 1),
        ("my budget is ₹1,250, show me idli", "options", "idli", 1),
        ("suggest a simple vegetarian meal for dinner", "options", "", 1),
    ],
)
def test_menu_mode_understands_meals_and_budget_updates(request_text, action, query, number):
    from app.agent.simple import simple_order

    plan = simple_order(request_text)
    assert plan and (plan.action, plan.query, plan.quantity) == (action, query, number)


@pytest.mark.parametrize(
    "text",
    [
        "don't get idli instead of dosa",
        "get idli instead of dosa without sesame",
        "get idli instead of dosa or vada",
        "order idli for a team of 50 people",
        "my budget is 200 or 500, get dosa",
        "get masala dosa and anything else",
        "order 2 idli for the office tomorrow",
    ],
)
def test_incomplete_edits_and_unsupported_filters_stay_unresolved(text):
    from app.agent.simple import direct_edit, simple_order

    assert direct_edit(text) is None
    assert simple_order(text) is None


def test_swap_retains_quantity_and_rechecks_new_allergen(url):
    with client(url, budget=2000) as c:
        start = say(c, "order two masala dosas")["preview"]
        updated = say(c, "no dairy, get idli instead of dosa")["preview"]
        assert updated["confirmation_id"] != start["confirmation_id"]
        (item,) = updated["items"]
        assert "idli" in item["name"].lower()
        assert item["quantity"] == 2
        assert "dairy" not in item["allergens"]
        assert not c.get("orders").json()


def test_updated_cap_blocks_replacement_without_losing_original(url):
    with client(url, budget=1200) as c:
        say(c, "masala dosa")
        before = c.get("cart").json()
        result = say(c, "get idli instead of dosa under ₹10")
        assert result["kind"] == "unavailable"
        assert c.get("cart").json() == before
        assert say(c, "yes")["kind"] != "placed"
        assert not c.get("orders").json()
