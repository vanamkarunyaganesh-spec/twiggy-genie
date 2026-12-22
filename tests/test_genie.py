from test_commerce import client


def say(c, message):
    r = c.post("chat", json={"message": message})
    assert r.status_code == 200, r.text
    return r.json()


def test_confirm_flow(url):
    with client(url) as c:
        assert say(c, "make it two")["kind"] == "clarify"
        assert say(c, "yes")["kind"] == "guide"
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


def test_alternative_needs_separate_preview(url):
    # Hyderabad offers vegetarian biryani. Bengaluru has no biryani substitute.
    with client(url, city="Hyderabad") as c:
        assert say(c, "chicken biryani under 450")["alternative"]
        assert not c.get("cart").json()["items"]
        answer = say(c, "yes")
        assert answer["kind"] == "preview" and answer["preview"]["total"] <= 450
        assert not c.get("orders").json()
        assert len(answer["tools"]) <= 6


def test_providers_down(monkeypatch):
    import asyncio

    from app.agent.planner import plan_meal, settings

    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "groq_api_key", "")
    assert asyncio.run(plan_meal("dosa", {"items": []}, {})) is None


def test_pick_by_id(url):
    with client(url) as c:
        options = say(c, "suggest a meal under 400")
        item = options["choices"][0]
        result = say(c, "Choose " + item["id"])
        assert result["preview"]["items"][0]["dish_id"] == item["id"]
        assert not c.get("orders").json()


def test_vague_prompt_cannot_create_a_cart(url):
    with client(url) as c:
        answer = say(c, "Get me something tasty please")
        assert answer["kind"] == "clarify" and answer["message"].count("?") == 1
        assert not c.get("cart").json()["items"]
        assert say(c, "anything nice")["kind"] == "guide"


def test_request_limits_cannot_disappear_on_edit(url):
    with client(url) as c:
        response = say(c, "get me a dosa without dairy under 450")
        assert "dairy" not in response["preview"]["items"][0]["allergens"]
        assert say(c, "make it ten")["kind"] == "blocked"
        assert say(c, "yes")["kind"] != "placed"


def test_clarify_before_using_inference(url):
    with client(url) as c:
        result = say(c, "I am hungry")
        assert result["kind"] == "clarify" and result["usage"]["model"] == "server"
        assert "add_to_cart" not in result["tools"]
