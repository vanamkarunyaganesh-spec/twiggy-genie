import asyncio

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from test_commerce import client


async def contract(url, scenario, origin=None):
    with client(url, diet="nonveg", allergens=[]) as user:
        headers = {"Authorization": user.headers["Authorization"]}
        if origin:
            headers["Origin"] = origin
        async with (
            httpx.AsyncClient(trust_env=False, headers=headers) as http,
            streamable_http_client(url + "/mcp", http_client=http) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            await scenario(session)


def test_unknown_arguments(url):
    async def check(session):
        reply = await session.call_tool(
            "add_to_cart", {"dish_id": "D0010", "allergens": ["peanut"]}
        )
        assert reply.isError
        assert not (await session.call_tool("view_cart")).structuredContent["items"]
        assert all(
            t.inputSchema["additionalProperties"] is False
            for t in (await session.list_tools()).tools
        )

    asyncio.run(contract(url, check))


def test_claude_origin(url):
    async def check(session):
        assert len((await session.list_tools()).tools) == 8

    asyncio.run(contract(url, check, "https://claude.ai"))


def test_tool_documentation(url):
    async def check(session):
        for tool in (await session.list_tools()).tools:
            assert tool.annotations.readOnlyHint == (
                tool.name in {"search_restaurants", "get_menu", "view_cart", "track_order"}
            )
            assert all(
                field.get("description") for field in tool.inputSchema["properties"].values()
            )

    asyncio.run(contract(url, check))


def test_clean_errors(url):
    import json

    async def check(session):
        for name, args, code in [
            ("add_to_cart", {"dish_id": "bad"}, "INVALID_INPUT"),
            ("place_order", {}, "INVALID_INPUT"),
            ("preview_order", {"max_total": -1}, "INVALID_INPUT"),
            ("preview_order", {}, "CART_EMPTY"),
        ]:
            result = await session.call_tool(name, args)
            assert result.isError
            data = json.loads(result.content[0].text)
            assert set(data) == {"code", "message", "hint"} and data["code"] == code

    asyncio.run(contract(url, check))


def test_search_notes(url):
    async def check(session):
        result = await session.call_tool("search_restaurants", {"max_price": 1})
        assert result.structuredContent["notes"]

    asyncio.run(contract(url, check))


def test_search_with_tiny_profile_budget(url):
    with client(url, budget=1) as user:

        async def search():
            async with (
                httpx.AsyncClient(
                    trust_env=False, headers={"Authorization": user.headers["Authorization"]}
                ) as http,
                streamable_http_client(url + "/mcp", http_client=http) as (read, write, _),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                result = await session.call_tool("search_restaurants", {})
                assert "default budget" in result.structuredContent["notes"][0]

        asyncio.run(search())
