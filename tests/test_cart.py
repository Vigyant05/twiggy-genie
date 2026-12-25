import pytest

from tests.helpers import DISHES, at_once, eval_user, find_dish


def add(client, auth, dish, **extra):
    return client.post("/api/cart/items", json={"dish_id": dish["id"], **extra}, headers=auth)


def test_add_change_and_remove(client):
    auth = eval_user(client, city="Bengaluru")
    assert client.get("/api/cart", headers=auth).json()["items"] == []
    add(client, auth, DISHES["D0001"])
    cart = add(client, auth, DISHES["D0001"]).json()
    assert (cart["items"][0]["quantity"], cart["total"], cart["restaurant_id"]) == (2, 686, "R001")
    assert cart["delivery_minutes"] > DISHES["D0001"]["prep_minutes"]

    set_to = lambda n: client.put("/api/cart/items/D0001", json={"quantity": n}, headers=auth)  # noqa: E731
    assert set_to(3).json()["total"] == 1029
    assert set_to(0).json()["items"] == []
    assert set_to(1).json()["code"] == "NOT_IN_CART"
    assert add(client, auth, DISHES["D0001"], quantity=51).json()["code"] == "BAD_QUANTITY"


@pytest.mark.parametrize(
    "profile, dish, code",
    [
        ({"allergens": ["peanut"]}, find_dish(allergens=lambda a: "peanut" in a), "ALLERGEN"),
        ({"diet": "veg"}, find_dish(veg_type="egg"), "DIET"),
        ({"diet": "eggetarian"}, find_dish(veg_type="nonveg"), "DIET"),
        ({"diet": "jain"}, find_dish(veg_type="veg", jain_friendly=False), "DIET"),
        ({}, find_dish(is_open=False), "RESTAURANT_CLOSED"),
        ({}, find_dish(city="Delhi"), "OUT_OF_AREA"),
        ({}, {"id": "D9999"}, "NOT_FOUND"),
    ],
)
def test_refuses(client, profile, dish, code):
    auth = eval_user(client, city="Bengaluru", **profile)
    r = add(client, auth, dish)
    assert r.status_code >= 400 and r.json()["code"] == code
    assert client.get("/api/cart", headers=auth).json()["items"] == []


def test_limits_mentioned_in_chat_stick_and_only_tighten(client):
    auth = eval_user(client, diet="nonveg", allergens=[], city="Bengaluru")
    peanut = find_dish(allergens=["peanut"])
    assert add(client, auth, peanut, exclude_allergens=["groundnuts"], diet="veg").json()["code"] == "ALLERGEN"
    assert add(client, auth, peanut).json()["code"] == "ALLERGEN"  # remembered, though the dish was refused
    assert add(client, auth, find_dish(veg_type="egg", allergens=lambda a: "peanut" not in a), diet="nonveg").json()[
        "code"
    ] == "DIET"
    cart = client.get("/api/cart", headers=auth).json()
    assert cart["allergens"] == ["peanut"] and "veg" in cart["diets"]


def test_one_restaurant_per_cart(client):
    auth = eval_user(client, city="Bengaluru")
    other = find_dish(restaurant_id=lambda r: r != "R001")
    add(client, auth, DISHES["D0001"])
    assert add(client, auth, other).json()["code"] == "DIFFERENT_RESTAURANT"
    cart = add(client, auth, other, replace_cart=True).json()
    assert [i["dish_id"] for i in cart["items"]] == [other["id"]]


def test_carts_are_private(client):
    a, b = (eval_user(client, city="Bengaluru") for _ in range(2))
    add(client, a, DISHES["D0001"])
    assert client.get("/api/cart", headers=b).json()["items"] == []
    assert client.put("/api/cart/items/D0001", json={"quantity": 5}, headers=b).status_code == 404
    assert client.get("/api/cart", headers=a).json()["items"][0]["quantity"] == 1


def test_simultaneous_adds_are_all_counted(client):
    auth = eval_user(client, city="Bengaluru")
    at_once(lambda _: add(client, auth, DISHES["D0001"]), range(5))
    assert client.get("/api/cart", headers=auth).json()["items"][0]["quantity"] == 5
