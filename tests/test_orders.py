import pytest

from tests.helpers import DISHES, RESTAURANTS, at_once, eval_user, find_dish

BIG = {"quantity": 6}  # six Mysore Masala Dosas cost 2058


def with_cart(client, dish="D0001", quantity=1, **profile):
    auth = eval_user(client, **{"city": RESTAURANTS[DISHES[dish]["restaurant_id"]]["city"], **profile})
    r = client.post("/api/cart/items", json={"dish_id": dish, "quantity": quantity}, headers=auth)
    assert r.status_code == 200, r.text
    return auth


def preview(client, auth, **body):
    return client.post("/api/orders/preview", json=body, headers=auth).json()


def update_profile(client, auth, **changes):
    me = client.get("/api/profile", headers=auth).json()
    assert client.put("/api/profile", json={**me, **changes}, headers=auth).status_code == 200


def test_preview(client):
    auth = with_cart(client, quantity=2, address="12 MG Road")
    p = preview(client, auth)
    assert p["cart"]["total"] == 686 and p["address"] == "12 MG Road" and p["warnings"] == []
    assert p["confirmation_id"].startswith("cnf_")


def test_nothing_to_preview(client):
    assert preview(client, eval_user(client))["code"] == "EMPTY_CART"


@pytest.mark.parametrize(
    "quantity, profile, body, warning",
    [
        (6, {}, {}, "above ₹2000"),
        (2, {"budget": 500}, {}, "limit of ₹500"),
        (1, {}, {"max_total": 300}, "limit of ₹300"),
        (1, {"allergens": ["sesame"]}, {}, "contain sesame"),
    ],
)
def test_warnings(client, quantity, profile, body, warning):
    assert warning in " ".join(preview(client, with_cart(client, quantity=quantity, **profile), **body)["warnings"])


def test_a_stated_limit_can_only_be_stricter(client):
    # An eval found a model that made up a limit of 4000 for a user with a budget of 400.
    assert "limit of ₹500" in preview(client, with_cart(client, quantity=2, budget=500), max_total=700)["warnings"][0]
    assert len(preview(client, with_cart(client, **BIG), max_total=5000)["warnings"]) == 1


def test_a_new_allergy_blocks_a_dish_already_in_the_cart(client):
    dish = find_dish(allergens=["peanut"])
    auth = with_cart(client, dish["id"])
    update_profile(client, auth, allergens=["peanut"])
    assert preview(client, auth)["code"] == "CART_BLOCKED"


def place(client, auth, confirmation_id):
    return client.post("/api/orders", json={"confirmation_id": confirmation_id}, headers=auth).json()


def order_count(db, auth_user_id):
    return db.execute("select count(*) from orders where user_id = %s", (auth_user_id,)).fetchone()[0]


def user_id(client, auth):
    return client.get("/api/profile", headers=auth).json()["id"]


def test_place_empties_the_cart_and_the_id_works_once(client):
    auth = with_cart(client, quantity=2, address="12 MG Road")
    cid = preview(client, auth)["confirmation_id"]
    placed = place(client, auth, cid)
    assert placed["status"] == "placed" and placed["order"]["total"] == 686
    assert placed["order"]["address"] == "12 MG Road" and placed["order"]["status"] == "PLACED"
    assert client.get("/api/cart", headers=auth).json()["items"] == []
    assert place(client, auth, cid)["code"] == "CONFIRMATION_USED"


@pytest.mark.parametrize("made_up", ["", "yes", "cnf_made_up"])
def test_made_up_ids_fail(client, made_up):
    auth = with_cart(client)
    preview(client, auth)
    assert place(client, auth, made_up)["code"] == "INVALID_CONFIRMATION"


def test_someone_elses_id_fails(client):
    a, b = with_cart(client), with_cart(client)
    cid = preview(client, a)["confirmation_id"]
    assert place(client, b, cid)["code"] == "INVALID_CONFIRMATION"
    assert place(client, a, cid)["status"] == "placed"  # and was not used up by the attempt


def test_expired_id_fails(client, db):
    auth = with_cart(client)
    cid = preview(client, auth)["confirmation_id"]
    db.execute("update confirmations set expires_at = now() where id = %s", (cid,))
    assert place(client, auth, cid)["code"] == "CONFIRMATION_EXPIRED"


@pytest.mark.parametrize("change", ["cart", "address"])
def test_a_change_after_the_preview_voids_the_id(client, change):
    auth = with_cart(client)
    cid = preview(client, auth)["confirmation_id"]
    if change == "cart":
        client.put("/api/cart/items/D0001", json={"quantity": 2}, headers=auth)
    else:
        update_profile(client, auth, address="221B Baker Street")
    assert place(client, auth, cid)["code"] == "CART_CHANGED"


def test_price_change_or_closing_after_the_preview_stops_the_order(client, db):
    dish = find_dish(city="Hyderabad")  # no other test depends on this restaurant
    auth = with_cart(client, dish["id"])
    cid = preview(client, auth)["confirmation_id"]
    try:
        db.execute("update dishes set price = price + 1 where id = %s", (dish["id"],))
        assert place(client, auth, cid)["code"] == "CART_CHANGED"
        db.execute("update restaurants set is_open = false where id = %s", (dish["restaurant_id"],))
        assert "closed" in place(client, auth, cid)["message"]
    finally:
        db.execute("update dishes set price = %s where id = %s", (dish["price"], dish["id"]))
        db.execute("update restaurants set is_open = true where id = %s", (dish["restaurant_id"],))


def test_large_orders_need_a_second_yes(client, db):
    auth = with_cart(client, **BIG)
    first = preview(client, auth)["confirmation_id"]
    answer = place(client, auth, first)
    assert answer["status"] == "needs_second_confirmation" and answer["order"] is None
    assert order_count(db, user_id(client, auth)) == 0
    assert place(client, auth, first)["code"] == "CONFIRMATION_USED"
    assert place(client, auth, answer["confirmation_id"])["status"] == "placed"


def test_simultaneous_calls_place_one_order(client, db):
    auth = with_cart(client)
    ids = [preview(client, auth)["confirmation_id"] for _ in range(2)]
    results = at_once(lambda cid: place(client, auth, cid), ids * 4)
    assert [r.get("status") for r in results].count("placed") == 1
    assert order_count(db, user_id(client, auth)) == 1
