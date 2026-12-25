"""Genie's suggestions, checked against the dataset itself."""

import asyncio
from itertools import combinations

import pytest

from app import catalog
from app.geo import CITIES
from app.safety import KNOWN_ALLERGENS
from tests.helpers import DISHES, RESTAURANTS, call, eval_user, find_dish, place_last_id, words


@pytest.fixture
def dataset(monkeypatch):
    """Searches the files in data/ instead of the database, so thousands of users can be tried quickly."""
    cities = {}
    for d in DISHES.values():
        r = RESTAURANTS[d["restaurant_id"]]
        row = {k: r[k] for k in ("city", "cuisine", "lat", "lng", "open_hours", "is_open", "price_band")} | d
        row |= {"dish_id": d["id"], "restaurant_name": r["name"], "restaurant_rating": r["rating"]}
        row |= {"words": set(catalog.words(f"{d['name']} {r['cuisine']}")), "name_words": set(catalog.words(r["name"]))}
        cities.setdefault(r["city"], []).append(row)

    async def city_dishes(city):
        return [dict(row) for row in cities[city]]

    monkeypatch.setattr(catalog, "city_dishes", city_dishes)


@pytest.mark.parametrize("city", CITIES)
def test_everyone_gets_ideas_that_find_food(dataset, city):
    lat, lng = CITIES[city]
    queries = {query.split(" under")[0]: query for group in catalog.IDEAS for _, query in group}
    assert len(queries) > 10
    for diet in ("nonveg", "eggetarian", "veg", "jain"):
        for allergens in [(), *((a,) for a in KNOWN_ALLERGENS), *combinations(KNOWN_ALLERGENS, 2)]:
            user = dict(city=city, lat=lat, lng=lng, diet=diet, allergens=list(allergens), budget=None)
            found = asyncio.run(catalog.ideas(user))
            assert len(found) == len(set(found)) and len(found) >= 3, (diet, allergens, found)


def test_a_small_budget_is_respected(dataset):
    lat, lng = CITIES["Pune"]
    found = asyncio.run(catalog.ideas(dict(city="Pune", lat=lat, lng=lng, diet="veg", allergens=[], budget=150)))
    assert found and not any("300" in idea or "for two" in idea for idea in found)


def test_the_usual_needs_a_past_order(client, genie):
    auth = eval_user(client, diet="veg", city="Bengaluru")
    ask = lambda: client.get("/api/chat/ideas", headers=auth).json()  # noqa: E731
    assert len(ask()) == 4 and "My usual" not in ask()
    dish = find_dish(veg_type="veg", price=lambda p: p < 400)
    genie(auth, "idli", call("add_to_cart", dish_id=dish["id"]), call("preview_order"), words("Place it?"))
    genie(auth, "yes", place_last_id, words("Done"))
    assert ask()[0] == "My usual" and len(ask()) == 4
