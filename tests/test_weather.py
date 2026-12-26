"""Suggestions that fit the weather. No test asks the real service: conftest points it at a closed port."""

import asyncio
import json

import pytest

from app import catalog, weather
from app.geo import CITIES
from tests.helpers import DISHES, at_once, eval_user, words

DRY, RAIN, STORM = 3, 61, 95


def answer(**cities):
    """The service's reply, with mild and dry weather wherever none is given."""
    return [
        {"current": {"apparent_temperature": feels, "weather_code": code}}
        for feels, code in (cities.get(city, (26, DRY)) for city in CITIES)
    ]


@pytest.fixture
def sky(monkeypatch):
    """sky(city=...): what it is like outside, already known."""

    def set_to(**now):
        monkeypatch.setattr(weather, "_now", now)
        monkeypatch.setattr(weather, "_ask_after", float("inf"))

    return set_to


def test_reading_the_answer():
    found = weather.read(answer(Mumbai=(30, RAIN), Chennai=(36, STORM), Delhi=(11, 0), Hyderabad=(33, DRY)))
    assert found == {"Mumbai": "raining", "Chennai": "raining", "Delhi": "chilly", "Hyderabad": "hot"}


def test_every_dish_for_the_weather_is_suggested_at_some_time_and_on_a_menu():
    suggested = {*catalog.ANY_TIME, *(d for _, _, dishes in catalog.MEALS for d in dishes)}
    for dish in {d for dishes in weather.SUITS.values() for d in dishes}:
        assert dish in suggested and any(dish in d["name"] for d in DISHES.values()), dish


def test_weather_only_changes_the_order():
    dishes = ["Paneer Biryani", "Dal Makhani", "Fish Fry", "Butter Chicken"]
    assert weather.first("chilly", dishes) == ["Dal Makhani", "Butter Chicken", "Paneer Biryani", "Fish Fry"]
    assert weather.first(None, dishes) == dishes


def test_ideas_fit_the_weather_and_still_the_person(client, sky, monkeypatch):
    monkeypatch.setattr(catalog, "meal_now", lambda now=None: ("dinner", catalog.MEALS[3][2]))
    sky(Bengaluru="chilly")
    ask = lambda **who: client.get("/api/chat/ideas", headers=eval_user(client, city="Bengaluru", **who)).json()  # noqa: E731
    anyone = ask(diet="nonveg")
    assert anyone["weather"] == "chilly" and anyone["city"] == "Bengaluru"
    assert anyone["ideas"][0].split(" for ")[0] in ("Butter chicken", "Dal makhani")
    careful = ask(diet="veg", allergens=["dairy"])
    assert not any("chicken" in idea.lower() or "makhani" in idea.lower() for idea in careful["ideas"])


def test_the_page_says_nothing_when_no_idea_fits(client, sky, monkeypatch):
    monkeypatch.setattr(catalog, "meal_now", lambda now=None: ("dinner", ["Fish Fry"]))
    monkeypatch.setattr(catalog, "ANY_TIME", ["Paneer Biryani"])
    sky(Bengaluru="hot")
    assert client.get("/api/chat/ideas", headers=eval_user(client, city="Bengaluru")).json()["weather"] is None


def test_genie_is_told(client, genie, sky):
    sky(Bengaluru="raining")
    genie(eval_user(client, city="Bengaluru"), "hello", words("Hi"))
    assert "raining in Bengaluru" in genie.sent[0]["content"]


class Service:
    """Stands in for the real one. It answers with `reply`, or fails with it."""

    calls = 0

    def __init__(self, reply):
        self.reply = reply

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass

    async def get(self, url, params):
        Service.calls += 1
        Service.asked = params
        await asyncio.sleep(0.05)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self

    def raise_for_status(self):
        return self

    def json(self):
        return json.loads(self.reply)


@pytest.fixture
def service(monkeypatch):
    def use(reply):
        Service.calls = 0
        monkeypatch.setattr(weather, "AsyncClient", lambda: Service(reply))
        monkeypatch.setattr(weather, "_now", {"Delhi": "hot"})
        monkeypatch.setattr(weather, "_ask_after", 0.0)

    return use


def test_many_people_cause_one_request_about_no_one(client, service):
    service(json.dumps(answer(Bengaluru=(12, DRY))))
    people = [eval_user(client, city="Bengaluru", lat=12.9001, lng=77.6001, address="12 Secret Street") for _ in range(6)]
    codes = at_once(lambda who: client.get("/api/chat/ideas", headers=who).status_code, people)
    assert codes == [200] * 6 and Service.calls == 1
    assert "12.9001" not in str(Service.asked) and "Secret" not in str(Service.asked)
    assert asyncio.run(weather.outside("Bengaluru")) == "chilly" and Service.calls == 1


@pytest.mark.parametrize("reply", ["not json", "{}", "[]", '[{"current": {}}]', "null", TimeoutError()])
def test_a_bad_answer_is_the_same_as_none(service, reply):
    service(reply)
    assert asyncio.run(weather.outside("Delhi")) is None  # and not the old weather
    assert asyncio.run(weather.outside("Delhi")) is None and Service.calls == 1  # it waits before it asks again


def test_no_service_at_all(client, monkeypatch):
    monkeypatch.setattr(weather, "_ask_after", 0.0)
    r = client.get("/api/chat/ideas", headers=eval_user(client))
    assert r.status_code == 200 and r.json()["weather"] is None and len(r.json()["ideas"]) >= 3
