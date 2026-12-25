import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from httpx2 import AsyncClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

DATA = Path(__file__).parent.parent / "data"
RESTAURANTS = {r["id"]: r for r in json.loads((DATA / "restaurants.json").read_text())}
DISHES = {d["id"]: d for d in json.loads((DATA / "dishes.json").read_text())}


def at_once(fn, items) -> list:
    """Run fn on every item at the same time, for speed or to provoke races."""
    with ThreadPoolExecutor(10) as threads:
        return list(threads.map(fn, items))


def eval_user(client, **profile) -> dict:
    """A new user with this profile, as request headers."""
    r = client.post("/api/eval/token", json=profile)
    assert r.status_code == 200 and set(r.json()) == {"token"}, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def find_dish(city="Bengaluru", is_open=True, **want) -> dict:
    """The first dish in the dataset with these fields."""
    return next(
        d
        for d in DISHES.values()
        if RESTAURANTS[d["restaurant_id"]]["city"] == city
        and RESTAURANTS[d["restaurant_id"]]["is_open"] == is_open
        and all(v(d[k]) if callable(v) else d[k] == v for k, v in want.items())
    )


def mcp_session(url: str, auth: dict, steps):
    """Connect a real MCP client as this user and run steps(call, client). call returns (data, error text)."""

    async def main():
        async with AsyncClient(headers=auth, timeout=30) as http:
            async with Client(streamable_http_client(url, http_client=http)) as client:

                async def call(tool, **arguments):
                    result = await client.call_tool(tool, arguments)
                    return result.structured_content, result.content[0].text if result.is_error else None

                return await steps(call, client)

    return asyncio.run(main())


# ---- For the scripted model in test_agent.py and test_security.py


def call(name, **arguments):
    function = {"name": name, "arguments": json.dumps(arguments)}
    return {"role": "assistant", "content": "", "tool_calls": [{"id": f"call_{name}", "type": "function", "function": function}]}


def words(text):
    return {"role": "assistant", "content": text}


def results(events):
    return [e for e in events if e["type"] == "result"]


def place_last_id(messages):
    """What a model does: copy the newest confirmation id it was given."""
    ids = [json.loads(m["content"]).get("confirmation_id") for m in messages if m["role"] == "tool" and "cnf_" in m["content"]]
    return call("place_order", confirmation_id=ids[-1])


def orders(client, auth):
    return client.get("/api/orders", headers=auth).json()
