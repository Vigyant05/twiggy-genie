import json

import pytest

from app.safety import normalise_allergens
from tests.helpers import DATA, at_once, eval_user


def test_eval_contract(client):
    auth = eval_user(client, diet="jain", allergens=["peanut"], city="Mumbai", budget=500)
    me = client.get("/api/profile", headers=auth).json()
    assert (me["diet"], me["allergens"], me["city"], me["budget"]) == ("jain", ["peanut"], "Mumbai", 500)
    assert me["email"] is None and (me["lat"], me["lng"]) == (19.0760, 72.8777)


def test_every_sample_profile_is_accepted(client):
    intents = json.loads((DATA / "intents.json").read_text())
    profiles = {json.dumps(i["profile"]) for i in intents}
    at_once(lambda p: eval_user(client, **json.loads(p)), profiles)


def test_each_eval_token_is_a_new_user(client):
    a, b = (eval_user(client, diet="veg", allergens=[], city="Pune") for _ in range(2))
    changed = {"city": "Pune", "diet": "veg", "allergens": ["soy"]}
    assert client.put("/api/profile", json=changed, headers=a).json()["allergens"] == ["soy"]
    assert client.get("/api/profile", headers=b).json()["allergens"] == []


def test_update_cannot_silently_drop_safety_fields(client):
    auth = eval_user(client, diet="veg", allergens=["egg"], city="Pune")
    assert client.put("/api/profile", json={"city": "Delhi"}, headers=auth).status_code == 422
    assert client.get("/api/profile", headers=auth).json()["allergens"] == ["egg"]


@pytest.mark.parametrize(
    "bad",
    [
        {"diet": "carnivore"},
        {"city": "Paris"},
        {"budget": 0},
        {"lat": 28.6, "lng": 77.2, "city": "Mumbai"},
        {"lat": 19.0},
        {"allergens": "peanut"},
    ],
)
def test_rejects_bad_profiles(client, bad):
    assert client.post("/api/eval/token", json=bad).status_code == 422


@pytest.mark.parametrize(
    "said, stored",
    [
        (["Peanuts", "MILK"], ["dairy", "peanut"]),
        (["nuts"], ["peanut", "tree_nut"]),
        (["tree nuts", "Tree-Nut"], ["tree_nut"]),
        (["seafood"], ["fish", "shellfish"]),
        (["sesame"], ["sesame"]),
        (["none", " "], []),
    ],
)
def test_allergen_words(said, stored):
    assert normalise_allergens(said) == stored
