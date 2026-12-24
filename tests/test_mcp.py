"""End to end: a real server, a real MCP client, the eval token contract."""
import asyncio
import os
import socket
import subprocess
import sys
import tempfile
import time

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


@pytest.fixture(scope="module")
def server():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tempfile.mkdtemp()}/e2e.db"}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)], env=env)
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            httpx.get(url + "/health", trust_env=False)
            break
        except httpx.TransportError:
            time.sleep(0.2)
    yield url
    proc.terminate()
    proc.wait()


def test_mcp_requires_token(server):
    assert httpx.post(server + "/mcp", json={}, trust_env=False).status_code == 401


def test_mcp_tools_and_guardrails(server):
    token = httpx.post(server + "/api/eval/token", trust_env=False,
                       json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}
                       ).json()["token"]

    async def scenario():
        headers = {"Authorization": f"Bearer {token}"}
        async with streamablehttp_client(server + "/mcp", headers=headers) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                assert {t.name for t in tools} == {
                    "search_restaurants", "get_menu", "add_to_cart", "view_cart",
                    "preview_order", "place_order", "track_order", "cancel_order"}
                assert all(t.outputSchema for t in tools)
                menu = await session.call_tool("get_menu", {"restaurant_id": "R001"})
                assert not menu.isError
                nonveg = next(d for d in menu.structuredContent["dishes"] if d["veg_type"] == "nonveg")
                refused = await session.call_tool("add_to_cart", {"dish_id": nonveg["dish_id"]})
                assert refused.isError and "UNSAFE_DISH" in refused.content[0].text
                no_preview = await session.call_tool("place_order", {"confirmation_id": "nope"})
                assert no_preview.isError and "INVALID_CONFIRMATION" in no_preview.content[0].text

    asyncio.run(scenario())
