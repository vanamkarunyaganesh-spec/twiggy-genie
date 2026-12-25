import pytest
from test_commerce import client
from test_genie import say

from app.agent.intent import constraints, quantity


@pytest.mark.parametrize("approval", ["yes, place it", "yes place the order", "confirm order"])
def test_pending(url, approval):
    with client(url) as c:
        assert say(c, "masala dosa")["kind"] == "preview"
        for reply in ("sure", "ok", "hmm", "track order"):
            assert say(c, reply)["tools"] == []
        assert not c.get("orders").json()
        assert say(c, approval)["kind"] == "placed"
        assert say(c, "cancel")["order"]["status"] == "CANCELLED"
        assert say(c, "cancel")["kind"] == "unavailable"


def test_cancel_precedence(url):
    with client(url) as c:
        say(c, "masala dosa")
        say(c, "yes")
        say(c, "masala dosa")
        assert say(c, "cancel")["kind"] == "declined"
        assert say(c, "yes")["kind"] != "placed"
        assert say(c, "cancel")["order"]["status"] == "CANCELLED"


@pytest.mark.parametrize(
    "phrase,n",
    [
        ("do you have masala dosa", None),
        ("do one thing get masala dosa", None),
        ("dinner for 30 people", None),
        ("lunch for 500 rupees", None),
        ("do masala dosa", 2),
        ("chicken biryani for two", 2),
        ("ek dosa", 1),
        ("make it two", 2),
        ("get me 3 dosas", 3),
    ],
)
def test_units(phrase, n):
    assert quantity(phrase) == n


@pytest.mark.parametrize(
    "phrase,labels",
    [
        ("i can't eat peanuts", ["peanut"]),
        ("moongphali nahi", ["peanut"]),
        ("peanut and dairy allergy", ["dairy", "peanut"]),
        ("allergy to milk and soy", ["dairy", "soy"]),
        ("bina kaju aur badam", ["tree_nut"]),
        ("doodh nahi", ["dairy"]),
        ("anda nahi", ["egg"]),
        ("no peanuts, milk and soy", ["dairy", "peanut", "soy"]),
    ],
)
def test_exclusions(phrase, labels):
    assert constraints(phrase, {})["exclude_allergens"] == labels


def test_replace_price_only():
    rules = constraints("under 200 without egg", {})
    assert constraints("my budget is 300", {})["max_total"] == 300
    changed = constraints("budget is 500 without dairy", rules)
    assert changed["max_total"] == 500 and changed["exclude_allergens"] == ["dairy", "egg"]
    assert not constraints("i am not vegetarian", {}).get("veg_only")


def test_related_only(url):
    with client(url) as c:
        a = say(c, "chicken biryani under 450")
        assert a["kind"] == "unavailable" and not a.get("alternative")
        assert "budget" in say(c, "masala dosa under 50")["message"].lower()
        say(c, "reset")
        assert say(c, "masala dosa")["kind"] == "preview"


def test_spicy_answer(url):
    with client(url, city="Hyderabad", budget=900) as c:
        assert say(c, "something spicy")["kind"] == "clarify"
        a = say(c, "biryani")
        assert a["preview"]["items"][0]["spice_level"] >= 4


def test_multi(url):
    with client(url, budget=1200) as c:
        assert say(c, "masala dosa and coffee")["kind"] == "unavailable"
        assert c.get("cart").json()["items"] == []
        a = say(c, "2 masala dosa and idli")
        assert len(a["tools"]) <= 12
        assert sorted(x["quantity"] for x in a["preview"]["items"]) == [1, 2]
        assert say(c, "make it two")["kind"] == "clarify"
        assert len(say(c, "swap idli for vada")["preview"]["items"]) == 2
        assert len(say(c, "remove vada")["preview"]["items"]) == 1
        assert say(c, "remove dosa")["kind"] == "empty"


def test_multi_budget(url):
    with client(url) as c:
        assert say(c, "2 masala dosa and idli under 450")["kind"] == "unavailable"
        assert not c.get("cart").json()["items"]


def test_meal(url):
    with client(url) as c:
        a = say(c, "dinner")
        assert a["kind"] == "preview"
        assert not any(x in a["message"] for x in ("Vada", "Jamun", "Brownie", "Rasmalai"))


def test_fallback_and_cap(monkeypatch):
    import asyncio
    from collections import deque

    import httpx

    from app.agent import planner

    # This test uses a synthetic clock. Do not mix its timestamps with other tests.
    monkeypatch.setattr(planner, "recent", deque())
    monkeypatch.setattr(planner, "paused_until", {})
    calls = []

    async def fake(self, url, json, **kw):
        calls.append(json["model"])
        if len(calls) == 1:
            return httpx.Response(429, request=httpx.Request("POST", url))
        fn = {"name": "plan_meal", "arguments": '{"action":"order","query":"dosa"}'}
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"tool_calls": [{"function": fn}]}}]},
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", fake)
    monkeypatch.setattr(planner.settings, "groq_api_key", "test")
    monkeypatch.setattr(planner.settings, "gemini_api_key", "")
    assert asyncio.run(planner.plan_meal("dosa", {"items": []}, {})).query == "dosa"
    assert len(set(calls)) == 2
    assert all(planner.allow_turn("abc", now=0) for _ in range(10))
    assert not planner.allow_turn("abc", now=0)
    assert planner.allow_turn("abc", now=61)


def test_batch_rollback_and_default_warning(url):
    with client(url, budget=120) as c:
        line = {"dish_id": "D0001", "quantity": 1}
        for wrong in ("D0002", "D0026", "D9999"):
            assert not c.post(
                "cart", json=line | {"extras": [line | {"dish_id": wrong}]}
            ).is_success
            assert c.get("cart").json()["items"] == []
        assert c.post("cart", json=line).is_success
        assert "default budget" in c.post("orders/preview", json={}).json()["message"]


@pytest.mark.parametrize(
    "request_text,city",
    [
        ("jain food, gluten free", "Hyderabad"),
        ("order from Dosa Darbar 58", "Hyderabad"),
        ("what would you pick at Spice House 7?", "Bengaluru"),
    ],
)
def test_specific_request_despite_planner_uncertainty(url, request_text, city):
    with client(url, city=city, budget=900) as c:
        reply = say(c, request_text)
        assert "search_restaurants" in reply["tools"]
        if "Spice House" in request_text:
            assert reply["kind"] == "unavailable"
        else:
            assert reply["kind"] == "preview"
            if "Darbar" in request_text:
                assert reply["preview"]["restaurant_id"] == "R058"
            else:
                assert all("gluten" not in i["allergens"] for i in reply["preview"]["items"])
        assert not c.get("orders").json()


def test_browse_named_restaurant_is_read_only(url):
    with client(url, city="Hyderabad", budget=900) as c:
        result = say(c, "What would you pick at Dosa Darbar 58?")
        assert result["kind"] == "options"
        assert {d["restaurant"] for d in result["choices"]} == {"Dosa Darbar 58"}
        assert result["tools"] == ["view_cart", "search_restaurants"]
        assert not c.get("cart").json()["items"]
        assert not c.get("orders").json()


def test_named_restaurant_requires_both_dish_and_location(url):
    with client(url, city="Hyderabad", budget=1200) as c:
        missing = say(c, "order paneer tikka from Dosa Darbar 58")
        assert missing["kind"] == "unavailable"
        assert not c.get("cart").json()["items"]
        result = say(c, "order two idlis from Dosa Darbar 58")
        assert result["preview"]["restaurant_id"] == "R058"
        (line,) = result["preview"]["items"]
        assert "idli" in line["name"].lower() and line["quantity"] == 2
        assert not c.get("orders").json()


@pytest.mark.parametrize(
    "message,city,expected",
    [
        ("order from Spice House 7, whatever they recommend", "Bengaluru", "unavailable"),
        ("order from Dosa Darbar 58", "Hyderabad", "preview"),
        ("suggest something from Dosa Darbar 58", "Hyderabad", "options"),
    ],
)
def test_named_restaurant_actions(url, message, city, expected):
    with client(url, city=city, budget=900) as c:
        result = say(c, message)
        assert result["kind"] == expected
        assert "search_restaurants" in result["tools"]
        assert not c.get("orders").json()


def test_multi_item_never_switches_away_from_named_restaurant(url):
    with client(url, city="Hyderabad", budget=2000) as c:
        missing = say(c, "order dosa and idli from Dosa Darbar 999")
        assert missing["kind"] == "unavailable"
        assert not c.get("cart").json()["items"]
        reply = say(c, "order dosa and idli from Dosa Darbar 58")
        assert reply["preview"]["restaurant_id"] == "R058"
        assert len(reply["preview"]["items"]) == 2
        assert not c.get("orders").json()


def test_edit_one_dish_then_double_it(url):
    with client(url, budget=4000) as c:
        first = say(c, "masala dosa and idli")["preview"]
        edited = say(c, "set the idli to two")["preview"]
        assert first["confirmation_id"] != edited["confirmation_id"]
        doubled = say(c, "double the idli please")["preview"]
        assert len(doubled["items"]) == 2
        for line in doubled["items"]:
            assert line["quantity"] == (4 if "idli" in line["name"].lower() else 1)
        assert not c.get("orders").json()


def test_quantity_question_remembers_count_for_one_answer(url):
    with client(url, budget=4000) as c:
        say(c, "masala dosa and idli")
        before = c.get("cart").json()
        assert say(c, "make it three")["kind"] == "clarify"
        assert c.get("cart").json() == before
        changed = say(c, "the idli")["preview"]
        assert sorted(i["quantity"] for i in changed["items"]) == [1, 3]
        assert any(i["quantity"] == 3 and "idli" in i["name"].lower() for i in changed["items"])
        assert not c.get("orders").json()


def test_quantity_answer_cannot_edit_a_changed_cart(url):
    with client(url, budget=4000) as c:
        first = say(c, "masala dosa and idli")["preview"]
        assert say(c, "double it")["kind"] == "clarify"
        line = first["items"][0]
        c.post("cart", json={"dish_id": line["dish_id"], "quantity": 1}).raise_for_status()
        saved = c.get("cart").json()
        assert say(c, "idli")["kind"] == "blocked"
        assert c.get("cart").json() == saved


def test_double_needs_an_item_and_respects_budget(url):
    with client(url, budget=1000) as c:
        assert say(c, "double the quantity please")["kind"] == "clarify"
        assert not c.get("cart").json()["items"]
        first = say(c, "masala dosa")["preview"]
        price = first["total"]
        say(c, f"make it one under {price}")
        before = c.get("cart").json()
        assert say(c, "double it")["kind"] == "blocked"
        assert c.get("cart").json() == before
        assert say(c, "yes")["kind"] != "placed"
        assert not c.get("orders").json()


def test_edit_cannot_double_past_line_limit(url):
    with client(url, budget=30000) as c:
        say(c, "order 51 masala dosas")
        before = c.get("cart").json()
        assert before["items"][0]["quantity"] == 51
        assert say(c, "double it")["kind"] == "clarify"
        assert c.get("cart").json() == before
        assert not c.get("orders").json()


@pytest.mark.parametrize(
    "text,excluded",
    [
        ("i cannot have peanuts or dairy", ["dairy", "peanut"]),
        ("no dairy, soy, or eggs", ["dairy", "egg", "soy"]),
        ("avoid peanuts & tree nuts", ["peanut", "tree_nut"]),
        ("i'm allergic to peanuts/soy", ["peanut", "soy"]),
        ("i can’t eat eggs, milk and wheat", ["dairy", "egg", "gluten"]),
    ],
)
def test_exclusion_lists(text, excluded):
    assert constraints(text, {})["exclude_allergens"] == excluded


@pytest.mark.parametrize(
    "text", ["budget: 450", "no more than 450", "₹ 450 max", "at most 450"]
)
def test_explicit_price_limits(text):
    assert constraints(text, {"max_total": 800})["max_total"] == 450
    assert "max_total" not in constraints("at most 30 minutes", {})


def test_cap_and_eta_maintain_independent_units():
    rules = constraints("under ₹1,200, at most 30 min and no more than ₹950", {})
    assert rules["max_total"] == 950
    assert rules["max_eta_minutes"] == 30
    assert constraints("my budget is 1,400", rules)["max_total"] == 1400
