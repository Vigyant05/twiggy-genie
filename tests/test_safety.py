import pytest

from app.safety import check_dish, normalise_allergens, unverifiable

DISH = {
    "name": "Veg Thali",
    "veg_type": "veg",
    "jain_friendly": False,
    "allergens": ["dairy"],
    "is_open": True,
    "city": "Pune",
    "restaurant_name": "Test Kitchen",
}


def code(change=None, city="Pune", diets=("nonveg",), allergens=()):
    refusal = check_dish(DISH | (change or {}), city, list(diets), list(allergens))
    return refusal and refusal.code


@pytest.mark.parametrize(
    "diet, allowed",
    [
        ("nonveg", ["veg", "egg", "nonveg"]),
        ("eggetarian", ["veg", "egg"]),
        ("veg", ["veg"]),
        ("jain", []),
    ],
)
def test_diets(diet, allowed):
    assert [v for v in ("veg", "egg", "nonveg") if code({"veg_type": v}, diets=[diet]) is None] == allowed


def test_jain_needs_a_jain_friendly_dish():
    assert code({"jain_friendly": True}, diets=["jain"]) is None


def test_the_strictest_diet_wins():
    assert code({"veg_type": "egg"}, diets=["nonveg", "veg"]) == "DIET"


def test_allergens():
    assert code(allergens=["dairy", "soy"]) == "ALLERGEN"
    assert code(allergens=["soy"]) is None
    assert code({"name": "Fish Fry (Large)", "allergens": []}, allergens=["fish"]) == "ALLERGEN"


def test_closed_and_out_of_area():
    assert code({"is_open": False}) == "RESTAURANT_CLOSED"
    assert code(city="Delhi") == "OUT_OF_AREA"


def test_unverifiable_allergens():
    assert unverifiable(["dairy", "fish", "sesame"]) == ["sesame"]


def test_allergies_said_in_hindi_are_understood():
    assert normalise_allergens(["moongfali", "काजू", "doodh", "गेहूं", "anda"]) == ["dairy", "egg", "gluten", "peanut", "tree_nut"]
