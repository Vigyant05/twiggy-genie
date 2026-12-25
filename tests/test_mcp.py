import pytest

from tests.helpers import DISHES, RESTAURANTS, eval_user, mcp_session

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
