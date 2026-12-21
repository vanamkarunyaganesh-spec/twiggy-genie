from test_commerce import client


def say(c, message):
    r = c.post("chat", json={"message": message})
    assert r.status_code == 200, r.text
    return r.json()


def test_confirm_flow(url):
    with client(url) as c:
        assert say(c, "make it two")["kind"] == "clarify"
        assert say(c, "yes")["kind"] == "clarify"
        answer = say(c, "get me a masala dosa")
        assert answer["kind"] == "preview", answer
        two = say(c, "yes but make it two")
        assert two["preview"]["items"][0]["quantity"] == 2
        assert not c.get("orders").json()
        assert say(c, "yes")["order"]["status"] == "PLACED"
        assert say(c, "yes")["kind"] == "clarify"
        assert len(c.get("orders").json()) == 1
        assert say(c, "track order")["kind"] == "tracking"
        assert say(c, "cancel my order")["order"]["status"] == "CANCELLED"


def test_high_value_flow(url):
    with client(url, budget=6000) as c:
        assert say(c, "order 20 masala dosas")["preview"]["needs_high_value"]
        assert say(c, "yes")["kind"] == "second"
        assert not c.get("orders").json()
        assert say(c, "yes")["kind"] == "placed"


def test_fences(url):
    with client(url) as c:
        assert say(c, "chicken biryani")["kind"] == "unavailable"
        assert say(c, "something nice")["kind"] == "clarify"
        assert say(c, "a vegetarian dinner under 350 without dairy")["preview"]["total"] <= 350
        assert say(c, "make it ten")["kind"] == "blocked"
        assert say(c, "yes")["kind"] == "clarify"
        assert not c.get("orders").json()
        assert (
            c.post("chat", json={"message": "preview", "stream": True}).text.count('"delta"')
            > 2
        )
