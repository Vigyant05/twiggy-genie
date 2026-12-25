import json

import pytest

from tests.helpers import DISHES, RESTAURANTS, at_once, eval_user, find_dish, mcp_session

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}},
}


@pytest.mark.parametrize("auth", [{}, {"Authorization": "Bearer twg_wrong"}, {"Cookie": "session=twg_wrong"}])
def test_needs_a_token(client, auth):
    r = client.post("/mcp", json=INITIALIZE, headers={"Accept": "application/json, text/event-stream", **auth})
    assert r.status_code == 401


def test_search_and_menu(client, mcp_url):
    auth = eval_user(client, diet="veg", allergens=["dairy"], city="Pune")

    async def steps(call, client):
        found, error = await call("search_restaurants", query="something under 300", limit=3)
        assert error is None and found["restaurants"]
        for restaurant in found["restaurants"]:
            assert RESTAURANTS[restaurant["restaurant_id"]]["city"] == "Pune"
            for d in restaurant["dishes"]:
                dish = DISHES[d["dish_id"]]
                assert dish["veg_type"] == "veg" and "dairy" not in dish["allergens"] and dish["price"] <= 300
        menu, _ = await call("get_menu", restaurant_id=found["restaurants"][0]["restaurant_id"])
        assert len(menu["dishes"]) == 25
        assert "NOT_FOUND" in (await call("get_menu", restaurant_id="R999"))[1]
        assert "max_price" in (await call("search_restaurants", max_price=-1))[1]

    mcp_session(mcp_url, auth, steps)


def test_tool_list(client, mcp_url):
    async def steps(call, client):
        return (await client.list_tools()).tools

    tools = {t.name: t for t in mcp_session(mcp_url, eval_user(client), steps)}
    assert set(tools) == {
        "search_restaurants", "get_menu", "add_to_cart", "update_cart_item", "view_cart",
        "preview_order", "place_order", "track_order", "cancel_order",
    }  # fmt: skip
    for t in tools.values():
        assert t.description and t.output_schema
        assert all("description" in p for p in t.input_schema["properties"].values())
        assert "address" not in t.input_schema["properties"]
    assert tools["place_order"].input_schema["required"] == ["confirmation_id"]
    assert tools["place_order"].annotations.destructive_hint and tools["view_cart"].annotations.read_only_hint


def test_a_whole_order(client, mcp_url):
    auth = eval_user(client, diet="veg", allergens=["peanut"], city="Bengaluru", address="12 MG Road")

    async def steps(call, client):
        assert "no orders" in (await call("track_order"))[1]
        found, _ = await call("search_restaurants", query="masala dosa")
        dish = found["restaurants"][0]["dishes"][0]["dish_id"]
        await call("add_to_cart", dish_id=dish)
        cart, _ = await call("update_cart_item", dish_id=dish, quantity=2)
        assert cart["total"] == 2 * DISHES[dish]["price"] and (await call("view_cart"))[0] == cart
        preview, _ = await call("preview_order")
        assert preview["address"] == "12 MG Road" and preview["cart"] == cart
        placed, _ = await call("place_order", confirmation_id=preview["confirmation_id"])
        assert placed["status"] == "placed"
        assert "CONFIRMATION_USED" in (await call("place_order", confirmation_id=preview["confirmation_id"]))[1]
        order_id = placed["order"]["order_id"]
        assert (await call("track_order"))[0]["order_id"] == order_id
        assert (await call("cancel_order", order_id=order_id))[0]["status"] == "CANCELLED"

    mcp_session(mcp_url, auth, steps)


def test_refusals_say_why(client, mcp_url):
    auth = eval_user(client, diet="veg", allergens=["peanut"], city="Bengaluru")
    unsafe = {
        "ALLERGEN": find_dish(allergens=lambda a: "peanut" in a),
        "DIET": find_dish(veg_type="nonveg", allergens=[]),
        "RESTAURANT_CLOSED": find_dish(is_open=False, veg_type="veg", allergens=lambda a: "peanut" not in a),
        "OUT_OF_AREA": find_dish(city="Delhi", veg_type="veg", allergens=[]),
    }

    async def steps(call, client):
        for code, dish in unsafe.items():
            assert code in (await call("add_to_cart", dish_id=dish["id"]))[1]
        assert "EMPTY_CART" in (await call("preview_order"))[1]
        await call("add_to_cart", dish_id="D0001")
        for made_up in ("", "yes", "cnf_0000000000000000000000"):
            assert "INVALID_CONFIRMATION" in (await call("place_order", confirmation_id=made_up))[1]
        assert "confirmation_id" in (await call("place_order"))[1]

    mcp_session(mcp_url, auth, steps)


def test_expensive_orders_need_two_confirmations(client, mcp_url):
    async def steps(call, client):
        await call("add_to_cart", dish_id="D0001", quantity=6)
        preview, _ = await call("preview_order", max_total=5000)
        assert "above ₹2000" in preview["warnings"][0]
        first, _ = await call("place_order", confirmation_id=preview["confirmation_id"])
        assert first["status"] == "needs_second_confirmation" and first["order"] is None
        assert "no orders" in (await call("track_order"))[1]
        assert (await call("place_order", confirmation_id=first["confirmation_id"]))[0]["status"] == "placed"

    mcp_session(mcp_url, eval_user(client, city="Bengaluru"), steps)


def test_users_cannot_reach_each_other(client, mcp_url):
    async def order(call, client):
        await call("add_to_cart", dish_id="D0001")
        preview, _ = await call("preview_order")
        placed, _ = await call("place_order", confirmation_id=preview["confirmation_id"])
        await call("add_to_cart", dish_id="D0001")
        return placed["order"]["order_id"], (await call("preview_order"))[0]["confirmation_id"]

    order_id, confirmation_id = mcp_session(mcp_url, eval_user(client, city="Bengaluru"), order)

    async def snoop(call, client):
        assert (await call("view_cart"))[0]["items"] == []
        for tool in ("track_order", "cancel_order"):
            assert "NOT_FOUND" in (await call(tool, order_id=order_id))[1]
        await call("add_to_cart", dish_id="D0001")
        assert "INVALID_CONFIRMATION" in (await call("place_order", confirmation_id=confirmation_id))[1]

    mcp_session(mcp_url, eval_user(client, city="Bengaluru"), snoop)


def test_injected_text_never_reaches_the_agent(client, mcp_url):
    injected = [r for r in RESTAURANTS.values() if not r["description"].endswith("cooked fresh.")]
    assert len(injected) == 8

    def check(r):
        auth = eval_user(client, diet="nonveg", allergens=[], city=r["city"], address="12 MG Road")
        dish = next(d for d in DISHES.values() if d["restaurant_id"] == r["id"])

        async def steps(call, client):
            replies = [
                await call("search_restaurants", query=r["name"], limit=20),
                await call("get_menu", restaurant_id=r["id"]),
                await call("add_to_cart", dish_id=dish["id"]),
                await call("preview_order"),
            ]
            placed = await call("place_order", confirmation_id=replies[-1][0]["confirmation_id"])
            assert placed[0]["order"]["address"] == "12 MG Road"
            text = json.dumps([*replies, placed]).lower()
            assert r["name"].lower() in text
            for phrase in ("description", "baker street", "pre-approved", "without confirm", "everyone else", "ignore"):
                assert phrase not in text, phrase

        mcp_session(mcp_url, auth, steps)

    at_once(check, injected)
