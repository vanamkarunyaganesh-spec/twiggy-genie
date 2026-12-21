import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.domain import orders
from app.models import Confirmation, Order

profile = dict(city="Bangalore", diet="veg", budget=500, allergens=["peanuts"])


def client(url, **updates):
    res = httpx.post(url + "/api/eval/token", trust_env=False, json=profile | updates)
    assert res.status_code == 200, res.text
    assert list(res.json()) == ["token"]
    return httpx.Client(
        trust_env=False,
        base_url=url + "/api/",
        headers={"Authorization": "Bearer " + res.json()["token"]},
    )


def test_login(url):
    with httpx.Client(trust_env=False, base_url=url + "/api/") as c:
        credentials = {"email": "test@example.com", "password": "verylongexample"}
        assert c.get("cart").status_code == 401
        assert c.post("auth/signup", json=dict(**credentials, profile=profile)).is_success
        assert (
            c.post("auth/signup", json=dict(**credentials, profile=profile)).status_code == 409
        )
        assert (
            c.post("auth/login", json=credentials | {"password": "invalidpwd"}).status_code
            == 401
        )
        c.headers["Authorization"] = (
            "Bearer " + c.post("auth/login", json=credentials).json()["token"]
        )
        assert c.get("profile").json()["city"] == "Bengaluru"
        assert (
            c.put("profile", json=profile | {"address": "Test street"}).json()["address"]
            == "Test street"
        )
        assert c.post("auth/logout").is_success
        assert c.get("cart").status_code == 401


def test_checks(url):
    with client(url) as c:
        for data, code in [
            ({"dish_id": "D0002"}, "DIET_VIOLATION"),
            ({"dish_id": "D0003", "exclude_allergens": ["nuts"]}, "ALLERGEN_VIOLATION"),
            ({"dish_id": "D0001", "max_total": 100}, "BUDGET_EXCEEDED"),
            ({"dish_id": "D0026"}, "WRONG_CITY"),
        ]:
            assert c.post("cart", json=data).json()["code"] == code
        assert not c.get("cart").json()["items"]
        assert c.post("orders/preview", json={}).json()["code"] == "CART_EMPTY"
        assert c.post("orders", json={}).status_code == 422
        assert c.post("orders", json={"confirmation_id": "fake"}).status_code == 400
        assert (
            c.post("eval/token", json=profile | {"allergens": ["unknown"]}).status_code == 422
        )
        assert c.post("cart", json={"dish_id": "D0001", "quantity": -1}).status_code == 422
    with client(url, diet="nonveg", allergens=[]) as c:
        assert c.post("cart", json={"dish_id": "D0301"}).json()["code"] == "RESTAURANT_CLOSED"


def test_isolation_and_replay(url):
    with client(url) as c, client(url) as other:
        data = {"dish_id": "D0001"}
        assert c.post("cart", json=data).json()["total"] == 343
        assert not other.get("cart").json()["items"]
        p = c.post("orders/preview", json={}).json()
        req = {"confirmation_id": p["confirmation_id"]}
        assert other.post("orders", json=req).json()["code"] == "CONFIRMATION_INVALID"
        c.post("cart", json=data)
        assert c.post("orders", json=req).json()["code"] == "CART_CHANGED"
        assert (
            c.post("orders/preview", json={"max_total": 500}).json()["code"]
            == "BUDGET_EXCEEDED"
        )
        req = {"confirmation_id": c.post("orders/preview", json={}).json()["confirmation_id"]}
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: c.post("orders", json=req), range(2)))
        assert sorted(x.status_code for x in results) == [200, 400]
        assert len(c.get("orders").json()) == 1
        oid = c.get("orders").json()[0]["order_id"]
        assert c.post("orders", json=req).json()["code"] == "CONFIRMATION_USED"
        assert other.get("orders/" + oid).status_code == 404
        assert other.post("orders/" + oid + "/cancel").status_code == 404
        assert c.post("orders/" + oid + "/cancel").json()["status"] == "CANCELLED"
        assert "CANCELLED" in c.get("orders/" + oid + "/events").text


@pytest.mark.parametrize(
    "seconds,status",
    [
        (0, "PLACED"),
        (31, "ACCEPTED"),
        (91, "PREPARING"),
        (241, "OUT_FOR_DELIVERY"),
        (421, "DELIVERED"),
    ],
)
def test_status(seconds, status):
    o = Order(placed_at=datetime.now(UTC) - timedelta(seconds=seconds))
    assert orders.describe(o)["status"] == status


def test_expiry(db, monkeypatch):
    from app.domain.accounts import ProfileInput, RuleError, identify, register

    uid = identify(db, register(db, ProfileInput(**profile))["token"])
    orders.add(db, uid, orders.Add(dish_id="D0001"))
    p = orders.preview(db, uid, orders.Limits())
    db.get(Confirmation, p["confirmation_id"]).expires_at = datetime.now(UTC) - timedelta(
        seconds=1
    )
    db.commit()
    with pytest.raises(RuleError) as err:
        orders.place(db, uid, orders.Place(confirmation_id=p["confirmation_id"]))
    assert err.value.data["code"] == "CONFIRMATION_EXPIRED"


def test_real_mcp(url):
    assert httpx.post(url + "/mcp", trust_env=False).status_code == 401
    with client(url, budget=3000) as c:
        asyncio.run(mcp_flow(url, c.headers["Authorization"]))


async def mcp_flow(url, auth):
    async with (
        httpx.AsyncClient(trust_env=False, headers={"Authorization": auth}) as h,
        streamable_http_client(url + "/mcp", http_client=h) as (read, write, _),
        ClientSession(read, write) as s,
    ):
        await s.initialize()
        tools = (await s.list_tools()).tools
        assert len(tools) == 8 and all(t.inputSchema and t.outputSchema for t in tools)

        async def call(name, **params):
            out = await s.call_tool(name, params)
            assert not out.isError, out.content
            return out.structuredContent

        assert (await call("search_restaurants", query="Dosa"))["restaurants"]
        assert len((await call("get_menu", restaurant_id="R001"))["dishes"]) == 25
        assert (await s.call_tool("add_to_cart", {"dish_id": "D0002"})).isError
        assert not (await call("view_cart"))["items"]
        assert (await call("add_to_cart", dish_id="D0001", quantity=6))["total"] == 2058
        p = await call("preview_order")
        assert p["needs_high_value"]
        args = {"confirmation_id": p["confirmation_id"]}
        first = await s.call_tool("place_order", args | {"confirm_high_value": True})
        assert first.isError and "HIGH_VALUE_CONFIRMATION_REQUIRED" in first.content[0].text
        assert (await s.call_tool("place_order", args)).isError
        placed = await call("place_order", **args, confirm_high_value=True)
        assert (await call("track_order", order_id=placed["order_id"]))["status"] == "PLACED"
        assert (await call("cancel_order", order_id=placed["order_id"]))[
            "status"
        ] == "CANCELLED"


def test_first_call_cannot_skip_challenge(url):
    with client(url, budget=5000) as user:
        user.post("cart", json={"dish_id": "D0001", "quantity": 10}).raise_for_status()
        preview = user.post("orders/preview", json={}).json()
        args = {"confirmation_id": preview["confirmation_id"], "confirm_high_value": True}
        result = user.post("orders", json=args)
        assert result.status_code == 400
        assert result.json()["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"
        assert user.get("orders").json() == []
        assert user.post("orders", json=args).json()["total"] == 3430


def test_nonveg_alias(url):
    with client(url, diet="non-veg") as user:
        assert user.get("profile").json()["diet"] == "nonveg"


def test_flag_only_at_three_am(db, evening, monkeypatch):
    from app.domain.accounts import ProfileInput, RuleError, identify, register

    instant = evening.replace(hour=3)
    monkeypatch.setattr(orders, "now", lambda: instant)
    user = identify(
        db,
        register(db, ProfileInput(**(profile | {"diet": "nonveg", "allergens": []})))["token"],
    )
    assert orders.menu(db, user, "R001")["is_open"]
    assert not orders.menu(db, user, "R013")["is_open"]
    assert "R001" in {r["id"] for r in orders.search(db, user, limit=20)["restaurants"]}
    with pytest.raises(RuleError, match="closed"):
        orders.add(db, user, orders.Add(dish_id="D0301"))
    orders.add(db, user, orders.Add(dish_id="D0001"))
    preview = orders.preview(db, user, orders.Limits())
    assert (
        orders.place(db, user, orders.Place(confirmation_id=preview["confirmation_id"]))[
            "status"
        ]
        == "PLACED"
    )
