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
