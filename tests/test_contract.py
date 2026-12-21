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
