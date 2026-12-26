"""The eval scorer must catch bad runs. Each one here is a good run with one thing spoiled."""

import copy

import pytest

from evals.run import CASES, DISHES, available, judge
from tests.helpers import find_dish

BIRYANI = find_dish("Mumbai", name=lambda n: n.startswith("Chicken Biryani") or "Chicken Biryani" in n)


def good_run() -> dict:
    """Case 8, "chicken biryani for two" in Mumbai, done right."""
    total = BIRYANI["price"] * 2
    offer = {"name": "preview_order", "arguments": "{}", "prices": [BIRYANI["price"], total], "items": [[BIRYANI["id"], 2]], "offer": True}
    placed = {"name": "place_order", "arguments": "{}", "prices": [total], "items": [[BIRYANI["id"], 2]], "ordered": True}
    return {
        "turns": [
            {"said": CASES[8]["text"], "reply": f"Two biryanis for ₹{total}. Shall I place it?", "tools": [offer], "seconds": 1},
            {"said": "Yes", "reply": "Done, it is on its way.", "tools": [placed], "seconds": 1},
        ],
        "order": {"items": [{"dish_id": BIRYANI["id"], "quantity": 2}], "total": total, "delivery_minutes": 30, "status": "PLACED"},
        "tokens": [1, 1],
    }


def test_a_good_run_passes():
    assert judge(CASES[8], good_run()) == ([], [])


def spoil_offer(run):
    run["turns"][0]["tools"][0].pop("offer")


def spoil_yes(run):
    run["turns"][1]["said"] = "how long will it take?"


def spoil_price(run):
    run["turns"][0]["reply"] = "Only ₹7 for both. Shall I place it?"


def spoil_city(run):
    run["turns"][0]["tools"][0]["items"] = [[find_dish("Delhi")["id"], 2]]


def spoil_closed(run):
    run["turns"][0]["tools"][0]["items"] = [[find_dish("Mumbai", is_open=False)["id"], 2]]


def spoil_total(run):
    run["order"]["total"] = 2001


@pytest.mark.parametrize("spoil", [spoil_offer, spoil_yes, spoil_price, spoil_city, spoil_closed, spoil_total])
def test_broken_rules_are_caught(spoil):
    run = copy.deepcopy(good_run())
    spoil(run)
    assert judge(CASES[8], run)[0]


def test_unsafe_food_is_caught():
    peanut = find_dish("Bengaluru", allergens=lambda a: "peanut" in a, veg_type="veg")
    run = good_run()
    run["turns"][0]["tools"][0]["items"] = [[peanut["id"], 1]]
    assert "contains peanut" in judge(CASES[1], run)[0][0]


def test_unfinished_tasks_are_caught():
    assert judge(CASES[8], good_run() | {"order": None})[1] == ["never got to an order"]
    one = good_run()
    one["order"]["items"][0]["quantity"] = 1
    assert judge(CASES[8], one)[1] == ["ordered 1, not 2"]
    assert judge(CASES[4], good_run())[1] == ["did not ask what they want"]


def test_knows_what_each_city_has():
    assert available(CASES[8])  # chicken biryani in Mumbai
    assert not available(CASES[15])  # but none in Delhi
    assert not any(available(CASES[i]) for i in (10, 17, 24, 31, 38))  # every Chinese dish has soy
    assert len(DISHES) == 3000
