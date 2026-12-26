import pytest

from app.catalog import read_limits
from tests.helpers import DISHES, RESTAURANTS, at_once, eval_user


def search(client, auth, **params):
    r = client.get("/api/restaurants", params=params, headers=auth)
    assert r.status_code == 200, r.text
    return r.json()


def dishes(result):
    return [(DISHES[d["dish_id"]], d, r) for r in result["restaurants"] for d in r["dishes"]]


@pytest.mark.parametrize(
    "diet, allergens, city",
    [
        ("veg", ["dairy"], "Mumbai"),
        ("jain", ["gluten"], "Delhi"),
        ("eggetarian", ["peanut"], "Pune"),
        ("nonveg", ["shellfish", "egg"], "Chennai"),
    ],
)
def test_search_only_offers_safe_dishes(client, diet, allergens, city):
    auth = eval_user(client, diet=diet, allergens=allergens, city=city)
    found = dishes(search(client, auth, limit=20))
    assert len(found) > 20
    for dish, _, restaurant in found:
        assert restaurant["city"] == city and RESTAURANTS[restaurant["restaurant_id"]]["is_open"]
        assert not set(dish["allergens"]) & set(allergens)
        assert dish["veg_type"] in {"nonveg": ("veg", "egg", "nonveg"), "eggetarian": ("veg", "egg")}.get(diet, ("veg",))
        assert diet != "jain" or dish["jain_friendly"]


def test_filters(client):
    auth = eval_user(client, diet="nonveg", city="Bengaluru")
    result = search(
        client, auth, cuisine="chinese", max_price=300, min_rating=3.5, min_spice=3, max_delivery_minutes=45, diet="veg"
    )
    found = dishes(result)
    assert found
    for dish, shown, restaurant in found:
        assert restaurant["cuisine"] == "Chinese" and restaurant["rating"] >= 3.5
        assert dish["veg_type"] == "veg" and dish["price"] <= 300 and dish["spice_level"] >= 3
        assert dish["prep_minutes"] < shown["delivery_minutes"] <= 45


def test_eta_is_prep_plus_travel(client):
    r = RESTAURANTS["R001"]
    auth = eval_user(client, city="Bengaluru", lat=r["lat"], lng=r["lng"])  # no distance at all
    menu = client.get("/api/restaurants/R001/menu", headers=auth).json()
    assert all(d["delivery_minutes"] == DISHES[d["dish_id"]]["prep_minutes"] for d in menu["dishes"])

    # 0.1 degrees of latitude is 11.1 km, which is 27 minutes at 25 km/h
    auth = eval_user(client, city="Bengaluru", lat=r["lat"] - 0.1, lng=r["lng"])
    menu = client.get("/api/restaurants/R001/menu", headers=auth).json()
    assert all(d["delivery_minutes"] == DISHES[d["dish_id"]]["prep_minutes"] + 27 for d in menu["dishes"])


def test_allergic_to_the_dish_asked_for(client):
    auth = eval_user(client, diet="nonveg", allergens=["egg"], city="Bengaluru")
    result = search(client, auth, query="egg fried rice please")
    assert "contains egg" in result["blocked"][0]["reason"]
    assert result["exact_match"] is False
    assert {d["name"].split(" (")[0] for _, d, _ in dishes(result)} == {"Schezwan Fried Rice"}


def test_allergy_mentioned_only_in_the_request(client):
    auth = eval_user(client, diet="veg", allergens=[], city="Pune")
    result = search(client, auth, cuisine="Chinese", exclude_allergens=["soya"])
    assert result["restaurants"] == [] and "Cuisines open there" in result["note"]


def test_missing_dish_and_missing_restaurant(client):
    auth = eval_user(client, diet="nonveg", city="Delhi")
    result = search(client, auth, query="chicken biryani for two")
    assert result["exact_match"] is False and all("Chicken" in d["name"] for _, d, _ in dishes(result))

    auth = eval_user(client, diet="nonveg", city="Bengaluru")
    result = search(client, auth, query="Spice House 7")
    assert result["restaurants"] == [] and "Dosa Junction 7" in result["similar_names"]


def test_typo_and_budget(client):
    auth = eval_user(client, diet="nonveg", city="Mumbai", budget=200)
    found = dishes(search(client, auth, query="chicken biriyani"))
    assert found and all("Chicken Biryani" in d["name"] and d["price"] <= 200 for _, d, _ in found)

    auth = eval_user(client, diet="nonveg", city="Mumbai", budget=50)
    assert "usual budget of ₹50" in search(client, auth, query="chicken biryani")["note"]


def test_menu(client):
    auth = eval_user(client, diet="veg", allergens=["peanut"], city="Bengaluru")
    menu = client.get("/api/restaurants/R001/menu", headers=auth).json()
    assert len(menu["dishes"]) == 25
    for d in menu["dishes"]:
        safe = d["veg_type"] == "veg" and "peanut" not in d["allergens"]
        assert d["orderable"] == safe and bool(d["blocked_reason"]) != safe
    closed = client.get("/api/restaurants/R013/menu", headers=auth).json()
    assert not any(d["orderable"] for d in closed["dishes"])
    assert client.get("/api/restaurants/R999/menu", headers=auth).json()["code"] == "NOT_FOUND"
    assert client.get("/api/restaurants/R001/menu").status_code == 401


def test_injected_descriptions_never_leave_the_database(client):
    injected = [r for r in RESTAURANTS.values() if not r["description"].endswith("cooked fresh.")]
    assert len(injected) == 8
    auth = eval_user(client, city="Pune")
    menus = at_once(lambda r: client.get(f"/api/restaurants/{r['id']}/menu", headers=auth).text, injected)
    for r, body in zip(injected, menus):
        assert "description" not in body and r["description"].split("cooked fresh. ")[1] not in body
    assert "description" not in client.get("/api/restaurants", params={"limit": 20}, headers=auth).text


@pytest.mark.parametrize(
    "text, expected",
    [
        ("something spicy under 300 that arrives in 30 minutes, no peanuts", {"max_price": 300, "max_minutes": 30, "allergens": {"peanut"}}),
        ("a vegetarian dinner without dairy under ₹350", {"max_price": 350, "allergens": {"dairy"}, "diet": "veg"}),
        ("chinese food, I am allergic to soy and milk", {"allergens": {"soy", "dairy"}}),
        ("jain food, gluten free", {"allergens": {"gluten"}, "diet": "jain"}),
        ("I'm allergic to sesame", {"allergens": {"sesame"}}),
        ("non veg thali, no chicken, within 40 mins", {"avoid": {"chicken"}, "max_minutes": 40}),
        ("order 10 paneer biryanis within 5 km", {}),
    ],
)  # fmt: skip
def test_limits_in_a_sentence(text, expected):
    nothing = {"max_price": None, "max_minutes": None, "allergens": set(), "avoid": set(), "diet": None}
    limits = read_limits(text)
    del limits["said"]
    assert limits == nothing | expected


def test_a_whole_sentence_works_as_a_search(client):
    auth = eval_user(client, diet="nonveg", allergens=[], city="Pune")
    found = dishes(search(client, auth, query="a vegetarian dinner without dairy under 350", limit=20))
    assert found
    for dish, _, _ in found:
        assert dish["veg_type"] == "veg" and "dairy" not in dish["allergens"] and dish["price"] <= 350


@pytest.mark.parametrize(
    "text, limit",
    [
        ("under 300", 300), ("below ₹1,500", 1500), ("my budget is 400", 400), ("250 ke andar", 250), ("300 rupaye se kam", 300),
        ("200 रुपये के अंदर", 200), ("within 30 minutes", None), ("max 2 plates", None), ("biryani for 2", None),
    ],
)  # fmt: skip
def test_spending_limits_are_read_from_words(text, limit):
    assert read_limits(text)["max_price"] == limit


@pytest.mark.parametrize(
    "text, limit",
    [
        ("Something spicy under three hundred rupees, no peanuts.", 300), ("under two fifty", 250), ("under twenty five.", 25),
        ("below one thousand five hundred", 1500), ("under three hundred and fifty", 350), ("under a hundred, please", 100),
        ("under fifteen hundred", 1500), ("under a thousand", 1000), ("under two hundred for three people", 200),
        ("dhai sau ke andar", 250), ("mujhe do sau ke andar do", 200), ("दो सौ रुपये के अंदर", 200), ("sau ke andar.", 100),
        ("one biryani and two dosas", None), ("do dosa do", None), ("within three people", None),
    ],
)  # fmt: skip
def test_spoken_numbers_are_limits_too(text, limit):
    assert read_limits(text)["max_price"] == limit
    assert read_limits("in thirty minutes")["max_minutes"] == 30


def test_says_what_the_cheapest_is_when_nothing_fits_the_price(client):
    auth = eval_user(client, diet="veg", allergens=["tree_nut"], city="Hyderabad")
    assert "Mysore Masala Dosa at ₹184" in search(client, auth, query="something under 150")["note"]
