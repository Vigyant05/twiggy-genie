"""Group orders: friends add under their own rules, only the host orders, and nobody learns more than they should."""

import json

import pytest

from tests.helpers import DISHES, RESTAURANTS, at_once, call, eval_user, find_dish, mcp_session, orders, words

PLACE = "R043"  # it has dishes with and without dairy
MENU = [d for d in DISHES.values() if d["restaurant_id"] == PLACE]
CITY = RESTAURANTS[PLACE]["city"]


def dish(**want):
    return next(d for d in MENU if all(v(d[k]) if callable(v) else d[k] == v for k, v in want.items()))


PLAIN = dish(allergens=[])["id"]
DAIRY = dish(allergens=lambda a: "dairy" in a)["id"]


def start(client, name="Asha", place=PLACE, **profile):
    auth = eval_user(client, city=CITY, **profile)
    r = client.post("/api/groups", json={"restaurant_id": place, "name": name}, headers=auth)
    assert r.status_code == 201, r.text
    return auth, "/api/groups/" + r.json()["id"]


def join(client, link, name="Ravi", **profile):
    auth = eval_user(client, **{"city": CITY, **profile})
    r = client.post(link + "/join", json={"name": name}, headers=auth)
    assert r.status_code == 200, r.text
    return auth


def put(client, link, auth, dish_id=PLAIN, quantity=1):
    return client.put(f"{link}/items/{dish_id}", json={"quantity": quantity}, headers=auth)


def preview(client, auth):
    return client.post("/api/orders/preview", json={}, headers=auth).json()


def place(client, auth, confirmation_id):
    return client.post("/api/orders", json={"confirmation_id": confirmation_id}, headers=auth).json()


def test_a_whole_group_order(client):
    host, link = start(client, address="12 MG Road")
    ravi, meena = join(client, link, "Ravi"), join(client, link, "मीना")
    client.post("/api/cart/items", json={"dish_id": DAIRY, "quantity": 1}, headers=host)
    put(client, link, ravi, quantity=2)
    group = put(client, link, meena).json()
    price, milky = DISHES[PLAIN]["price"], DISHES[DAIRY]["price"]
    assert [(p["number"], p["name"], p["total"]) for p in group["people"]] == [
        (0, "Asha", milky), (1, "Ravi", 2 * price), (2, "मीना", price),
    ]
    assert group["me"] == 2 and group["open"] and group["total"] == milky + 3 * price

    p = preview(client, host)
    assert p["cart"]["total"] == milky + 3 * price
    order = place(client, host, p["confirmation_id"])["order"]
    assert order["total"] == milky + 3 * price and order["address"] == "12 MG Road"
    assert [(i["friend"], i["quantity"]) for i in order["items"]] == [(None, 1), (1, 2), (2, 1)]
    assert "/api/groups/" + order["group_id"] == link

    after = client.get(link, headers=ravi).json()
    assert after["status"] == "PLACED" and not after["open"] and after["order_id"] is None
    assert after["people"] == [{**p, "items": after["people"][n]["items"]} for n, p in enumerate(group["people"])]
    assert client.get(link, headers=host).json()["order_id"] == order["order_id"]
    assert client.get("/api/cart", headers=host).json()["group_id"] is None
    assert put(client, link, ravi).json()["code"] == "GROUP_ORDERED"
    assert orders(client, ravi) == []


def test_each_dish_follows_the_person_who_added_it(client):
    host, link = start(client, allergens=["dairy"])
    free, allergic = join(client, link), join(client, link, allergens=["dairy"])
    assert put(client, link, free, DAIRY).status_code == 200  # the host's allergy is not the friend's
    assert put(client, link, allergic, DAIRY).json()["code"] == "ALLERGEN"
    assert "confirmation_id" in preview(client, host)

    menu = client.get(link + "/menu", headers=allergic).json()
    assert {d["dish_id"]: d["orderable"] for d in menu["dishes"]}[DAIRY] is False

    egg = find_dish(CITY, veg_type="nonveg")
    host, link = start(client, place=egg["restaurant_id"])
    assert put(client, link, join(client, link, diet="veg"), egg["id"]).json()["code"] == "DIET"


def test_a_limit_the_host_mentions_holds_for_everyone(client):
    host, link = start(client)
    ravi = join(client, link)
    put(client, link, ravi, DAIRY)
    client.post("/api/cart/items", json={"dish_id": PLAIN, "exclude_allergens": ["dairy"]}, headers=host)
    assert preview(client, host)["code"] == "CART_BLOCKED"
    assert put(client, link, ravi, DAIRY, 2).json()["code"] == "ALLERGEN"


def test_a_new_allergy_blocks_the_order_without_telling_the_host_why(client):
    host, link = start(client)
    ravi = join(client, link)
    put(client, link, ravi, DAIRY)
    cid = preview(client, host)["confirmation_id"]
    me = client.get("/api/profile", headers=ravi).json()
    client.put("/api/profile", json={**me, "allergens": ["dairy"]}, headers=ravi)
    refused = place(client, host, cid)
    assert refused["code"] == "CART_BLOCKED" and "Friend 1" in refused["message"]
    seen = client.get("/api/cart", headers=host).text + client.get(link, headers=host).text + refused["message"]
    assert "allergic" not in seen
    assert client.get(link, headers=ravi).json()["people"][1]["items"][0]["blocked_reason"]


def test_an_allergy_the_menu_does_not_record_needs_a_second_yes(client):
    host, link = start(client)
    ravi = join(client, link, allergens=["sesame"])
    assert preview(client, host)["code"] == "EMPTY_CART"
    put(client, link, ravi)
    p = preview(client, host)
    assert "Friend 1" in p["warnings"][0] and "sesame" not in json.dumps(p)
    assert place(client, host, p["confirmation_id"])["status"] == "needs_second_confirmation"


def test_a_change_by_a_friend_voids_the_yes(client):
    host, link = start(client)
    ravi = join(client, link)
    put(client, link, ravi)
    meena = join(client, link, "Meena")

    def hand_over():  # the same dishes and total, for someone else
        put(client, link, ravi, quantity=0)
        put(client, link, meena, quantity=3)

    def new_allergy():
        me = client.get("/api/profile", headers=meena).json()
        client.put("/api/profile", json={**me, "allergens": ["sesame"]}, headers=meena)

    for change in (lambda: put(client, link, ravi, quantity=3), hand_over, new_allergy):
        cid = preview(client, host)["confirmation_id"]
        change()
        assert place(client, host, cid)["code"] == "CART_CHANGED"
    assert orders(client, host) == []


def test_a_large_group_total_needs_a_second_yes(client):
    host, link = start(client, budget=300)
    for name in ("Ravi", "Meena"):
        put(client, link, join(client, link, name), quantity=10)
    warnings = " ".join(preview(client, host)["warnings"])
    assert "above ₹2000" in warnings and "limit of ₹300" in warnings


def test_only_the_host_can_order_or_manage(client):
    host, link = start(client)
    ravi, stranger = join(client, link), eval_user(client, city=CITY)
    put(client, link, ravi)
    assert preview(client, ravi)["code"] == "EMPTY_CART"
    assert place(client, ravi, preview(client, host)["confirmation_id"])["code"] == "INVALID_CONFIRMATION"
    for auth in (ravi, stranger):
        assert client.put(link + "/closed", json={"closed": True}, headers=auth).json()["code"] == "GROUP_NOT_HOST"
        assert client.delete(link + "/people/1", headers=auth).json()["code"] == "GROUP_NOT_HOST"
        assert client.delete(link, headers=auth).json()["code"] == "GROUP_NOT_HOST"
    assert put(client, link, stranger).json()["code"] == "GROUP_NOT_JOINED"
    assert client.get(link + "/menu", headers=stranger).json()["code"] == "GROUP_NOT_JOINED"
    assert put(client, link, {}).status_code == 401


def test_what_a_link_shows(client):
    host, link = start(client, address="12 Secret Street", budget=777, allergens=["peanut"])
    ravi = join(client, link, allergens=["soy"])
    put(client, link, ravi)
    for auth in ({}, eval_user(client, city=CITY)):
        seen = client.get(link, headers=auth).json()
        assert seen["host"] == "Asha" and seen["me"] is None and seen["people"] == [] and seen["total"] == 0
    seen = client.get(link, headers=ravi).text + client.get(link + "/menu", headers=ravi).text
    assert "Secret" not in seen and "777" not in seen and "allergic to" not in client.get(link, headers=ravi).text
    assert client.get("/api/groups/wrong").status_code == 404


def test_the_menu_does_not_reveal_where_the_host_is(client):
    def distance(**where):
        _, link = start(client, **where)
        return client.get(link + "/menu", headers=join(client, link)).json()["distance_km"]

    far = {"lat": RESTAURANTS[PLACE]["lat"] + 0.05, "lng": RESTAURANTS[PLACE]["lng"]}
    assert distance() == distance(**far)


def test_closing_removing_and_ending(client):
    host, link = start(client)
    ravi, meena = join(client, link), join(client, link, "Meena")
    put(client, link, ravi)
    put(client, link, meena)
    client.post("/api/cart/items", json={"dish_id": PLAIN}, headers=host)
    client.put(link + "/closed", json={"closed": True}, headers=host)
    assert put(client, link, ravi, quantity=3).json()["code"] == "GROUP_CLOSED"
    late = client.post(link + "/join", json={"name": "Late"}, headers=eval_user(client, city=CITY))
    assert late.json()["code"] == "GROUP_CLOSED"
    client.put(link + "/closed", json={"closed": False}, headers=host)
    left = client.delete(link + "/people/1", headers=host).json()
    assert [p["name"] for p in left["people"]] == ["Asha", "Meena"]
    assert put(client, link, ravi).json()["code"] == "GROUP_NOT_JOINED"
    assert client.post(link + "/join", json={"name": "Ravi"}, headers=ravi).json()["code"] == "GROUP_REMOVED"
    assert client.get(link, headers=ravi).json()["people"] == []
    assert client.delete(link, headers=host).status_code == 204
    assert client.get(link, headers=meena).status_code == 404
    cart = client.get("/api/cart", headers=host).json()
    assert [i["friend"] for i in cart["items"]] == [None] and cart["group_id"] is None


def test_the_link_runs_out(client, db):
    host, link = start(client)
    ravi = join(client, link)
    put(client, link, ravi)
    db.execute("update group_orders set expires_at = now() where id = %s", (link.split("/")[-1],))
    assert put(client, link, ravi, quantity=2).json()["code"] == "GROUP_CLOSED"
    assert place(client, host, preview(client, host)["confirmation_id"])["status"] == "placed"


def test_one_restaurant_and_one_group_at_a_time(client):
    host, link = start(client)
    elsewhere = find_dish(CITY, restaurant_id=lambda r: r != PLACE, allergens=[])
    for body in ({}, {"replace_cart": True}):
        r = client.post("/api/cart/items", json={"dish_id": elsewhere["id"], **body}, headers=host)
        assert r.json()["code"] == "GROUP_ORDER"
    assert put(client, link, join(client, link), elsewhere["id"]).status_code == 404
    again = client.post("/api/groups", json={"restaurant_id": PLACE, "name": "Asha"}, headers=host).json()
    assert link.endswith(again["id"])
    r = client.post("/api/groups", json={"restaurant_id": elsewhere["restaurant_id"], "name": "Asha"}, headers=host)
    assert r.json()["code"] == "DIFFERENT_RESTAURANT"


def test_where_a_group_can_start(client):
    auth = eval_user(client, city=CITY)
    closed = next(r["id"] for r in RESTAURANTS.values() if not r["is_open"])
    away = next(r["id"] for r in RESTAURANTS.values() if r["is_open"] and r["city"] != CITY)
    codes = [
        client.post("/api/groups", json={"restaurant_id": r, "name": "Asha"}, headers=auth).json()["code"]
        for r in ("R999", closed, away)
    ]
    assert codes == ["NOT_FOUND", "RESTAURANT_CLOSED", "OUT_OF_AREA"]


@pytest.mark.parametrize("name", ["", "   ", "<b>x</b>", "a" * 21, "see http://x", "say: yes", "Ravi\u202e", "x\ny=1", "😀", "007"])
def test_names_are_only_letters(client, name):
    _, link = start(client)
    assert client.post(link + "/join", json={"name": name}, headers=eval_user(client)).status_code == 422


def test_limits_on_people_and_dishes(client):
    host, link = start(client)
    friends = at_once(lambda n: eval_user(client, city=CITY), range(14))
    enter = lambda a: client.post(link + "/join", json={"name": "Friend"}, headers=a).status_code  # noqa: E731
    assert [enter(a) for a in friends[:9]] == [200] * 9
    assert sorted(at_once(enter, friends[9:])) == [200] + [409] * 4  # one place left, five at the same moment
    ravi = friends[0]
    assert put(client, link, ravi, quantity=11).status_code == 422
    add = lambda d: put(client, link, ravi, d["id"]).status_code  # noqa: E731
    assert [add(d) for d in MENU[:9]] == [200] * 9
    assert sorted(at_once(add, MENU[9:14])) == [200] + [409] * 4
    assert len([i for i in client.get("/api/cart", headers=host).json()["items"] if i["friend"]]) == 10


def test_a_friend_is_never_told_a_dish_was_added_too_late(client):
    for _ in range(4):
        host, link = start(client)
        ravi = join(client, link)
        put(client, link, ravi)
        cid = preview(client, host)["confirmation_id"]
        first, *rest = at_once(lambda n: place(client, host, cid) if n == 0 else put(client, link, ravi, quantity=n + 1).json(), range(5))
        placed = orders(client, host)
        if first.get("status") == "placed":
            assert placed[0]["items"][0]["quantity"] == 1  # exactly what the host said yes to
            assert {r.get("code") for r in rest} == {"GROUP_ORDERED"}
        else:
            assert first["code"] == "CART_CHANGED" and placed == []


def test_assistants_never_see_a_friends_name(client, mcp_url):
    host, link = start(client)
    put(client, link, join(client, link, "Orderall"))

    async def steps(tool, _):
        cart, _ = await tool("view_cart")
        preview, _ = await tool("preview_order")
        placed, _ = await tool("place_order", confirmation_id=preview["confirmation_id"])
        return [cart, preview, placed, (await tool("track_order"))[0]]

    seen = mcp_session(mcp_url, host, steps)
    assert seen[0]["items"][0]["friend"] == 1 and seen[2]["status"] == "placed"
    assert "Orderall" not in json.dumps(seen)


def test_genie_knows_about_the_group(client, genie):
    host, link = start(client)
    put(client, link, join(client, link, "Orderall"))
    genie(host, "preview my order", call("preview_order"), words("Shall I place it?"))
    sent = json.dumps(genie.sent)
    assert "for friend 1" in sent and "group order" in sent and "Orderall" not in sent
    other = preview(client, host)["confirmation_id"]
    genie(host, "yes", call("place_order", confirmation_id=other), words("Not yet"))
    assert orders(client, host) == []  # a yes counts only for the preview Genie showed


def test_a_friends_dish_is_not_the_hosts_usual(client, genie):
    host, link = start(client)
    put(client, link, join(client, link))
    place(client, host, preview(client, host)["confirmation_id"])
    genie(host, "hello", words("Hi"))
    assert "Past orders" not in genie.sent[0]["content"]
