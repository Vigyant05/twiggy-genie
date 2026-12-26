"""A dish the user cannot eat, chosen by hand on the website for someone else. Assistants still cannot add one."""

import pytest

from tests.helpers import DISHES, RESTAURANTS, call, eval_user, find_dish, mcp_session, orders, place_last_id, words

MILKY = find_dish("Bengaluru", veg_type="veg", price=lambda p: p < 400, allergens=lambda a: "dairy" in a)
MEAT = find_dish("Bengaluru", veg_type="nonveg", price=lambda p: p < 400)


def add(client, auth, dish, **more):
    return client.post("/api/cart/items", json={"dish_id": dish["id"], **more}, headers=auth)


def preview(client, auth):
    return client.post("/api/orders/preview", json={}, headers=auth).json()


def place(client, auth, confirmation_id):
    return client.post("/api/orders", json={"confirmation_id": confirmation_id}, headers=auth).json()


@pytest.mark.parametrize("who, dish, code", [(dict(allergens=["dairy"], diet="veg"), MILKY, "ALLERGEN"), (dict(diet="veg"), MEAT, "DIET")])
def test_it_takes_a_choice_a_warning_and_two_yeses(client, who, dish, code):
    auth = eval_user(client, city="Bengaluru", budget=2000, **who)
    menu = client.get(f"/api/restaurants/{dish['restaurant_id']}/menu", headers=auth).json()
    assert next(d for d in menu["dishes"] if d["dish_id"] == dish["id"])["blocked_by"] == code
    assert add(client, auth, dish).json()["code"] == code  # not without choosing it
    item = add(client, auth, dish, for_other=True).json()["items"][0]
    assert item["warning"] and item["blocked_reason"] is None

    p = preview(client, auth)
    assert "for someone else" in p["warnings"][0] and dish["name"] in p["warnings"][0]
    second = place(client, auth, p["confirmation_id"])
    assert second["status"] == "needs_second_confirmation" and orders(client, auth) == []
    assert place(client, auth, second["confirmation_id"])["status"] == "placed"


def test_the_choice_is_for_that_dish_only(client):
    auth = eval_user(client, city="Bengaluru", allergens=["dairy"])
    add(client, auth, MILKY, for_other=True)
    other = find_dish("Bengaluru", restaurant_id=MILKY["restaurant_id"], allergens=lambda a: "dairy" in a, id=lambda i: i != MILKY["id"])
    assert add(client, auth, other).json()["code"] == "ALLERGEN"
    assert add(client, auth, MILKY).json()["code"] == "ALLERGEN"  # nor for one more of it


def test_a_dish_they_can_eat_gets_no_warning_and_stays_checked(client):
    auth = eval_user(client, city="Bengaluru")
    assert add(client, auth, MILKY, for_other=True).json()["items"][0]["warning"] is None
    me = client.get("/api/profile", headers=auth).json()
    client.put("/api/profile", json={**me, "allergens": ["dairy"]}, headers=auth)
    assert preview(client, auth)["code"] == "CART_BLOCKED"  # they never chose it knowing this


def test_closed_and_far_restaurants_are_still_refused(client):
    auth = eval_user(client, city="Bengaluru", allergens=["dairy"])
    milky = lambda a: "dairy" in a  # noqa: E731
    assert add(client, auth, find_dish("Mumbai", allergens=milky), for_other=True).json()["code"] == "OUT_OF_AREA"
    shut = next(d for d in DISHES.values() if milky(d["allergens"]) and not RESTAURANTS[d["restaurant_id"]]["is_open"])
    auth = eval_user(client, city=RESTAURANTS[shut["restaurant_id"]]["city"], allergens=["dairy"])
    assert add(client, auth, shut, for_other=True).json()["code"] == "RESTAURANT_CLOSED"


def test_assistants_cannot_choose_it_or_add_more(client, mcp_url):
    auth = eval_user(client, city="Bengaluru", allergens=["dairy"], budget=2000)

    async def try_to_add(tool, _):
        return [
            await tool("add_to_cart", dish_id=MILKY["id"]),
            await tool("add_to_cart", dish_id=MILKY["id"], for_other=True),
            await tool("view_cart"),
        ]

    (_, refused), _, (cart, _) = mcp_session(mcp_url, auth, try_to_add)
    assert "ALLERGEN: " in refused
    assert cart["items"] == []

    add(client, auth, MILKY, for_other=True)

    async def more(tool, _):
        return [
            await tool("update_cart_item", dish_id=MILKY["id"], quantity=2),
            await tool("preview_order"),
            await tool("update_cart_item", dish_id=MILKY["id"], quantity=0),
        ]

    (_, refused), (shown, _), (emptied, _) = mcp_session(mcp_url, auth, more)
    assert "ALLERGEN: " in refused
    assert shown["cart"]["items"][0]["quantity"] == 1 and "for someone else" in shown["warnings"][0]
    assert emptied["items"] == []


def test_genie_cannot_add_one_but_sees_the_users_choice(client, genie):
    auth = eval_user(client, city="Bengaluru", allergens=["dairy"], budget=2000)
    genie(auth, "it is for my friend", call("add_to_cart", dish_id=MILKY["id"], for_other=True), words("I can’t add that"))
    assert client.get("/api/cart", headers=auth).json()["items"] == []
    add(client, auth, MILKY, for_other=True)
    genie(auth, "order it", call("preview_order"), words("Place it?"))
    assert "NOT safe for this user" in genie.sent[0]["content"]
    genie(auth, "yes", place_last_id, words("Are you sure?"))
    assert orders(client, auth) == []


def test_friends_do_not_see_the_hosts_warning(client):
    host = eval_user(client, city="Bengaluru", allergens=["dairy"])
    add(client, host, MILKY, for_other=True)
    group = client.post("/api/groups", json={"restaurant_id": MILKY["restaurant_id"], "name": "Asha"}, headers=host).json()
    link, ravi = "/api/groups/" + group["id"], eval_user(client, city="Bengaluru")
    client.post(link + "/join", json={"name": "Ravi"}, headers=ravi)
    seen = client.get(link, headers=ravi)
    assert seen.json()["people"][0]["items"][0]["warning"] is None and "allergic" not in seen.text
    assert client.get(link, headers=host).json()["people"][0]["items"][0]["warning"]
