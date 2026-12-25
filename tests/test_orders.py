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


def test_a_stated_limit_replaces_the_budget_but_not_the_2000_rule(client):
    assert preview(client, with_cart(client, quantity=2, budget=500), max_total=700)["warnings"] == []
    assert len(preview(client, with_cart(client, **BIG), max_total=5000)["warnings"]) == 1


def test_a_new_allergy_blocks_a_dish_already_in_the_cart(client):
    dish = find_dish(allergens=["peanut"])
    auth = with_cart(client, dish["id"])
    update_profile(client, auth, allergens=["peanut"])
    assert preview(client, auth)["code"] == "CART_BLOCKED"
