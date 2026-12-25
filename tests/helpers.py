import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DATA = Path(__file__).parent.parent / "data"
RESTAURANTS = {r["id"]: r for r in json.loads((DATA / "restaurants.json").read_text())}
DISHES = {d["id"]: d for d in json.loads((DATA / "dishes.json").read_text())}


def at_once(fn, items) -> list:
    """Run fn on every item at the same time, for speed or to provoke races."""
    with ThreadPoolExecutor(10) as threads:
        return list(threads.map(fn, items))


def eval_user(client, **profile) -> dict:
    """A new user with this profile, as request headers."""
    r = client.post("/api/eval/token", json=profile)
    assert r.status_code == 200 and set(r.json()) == {"token"}, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def find_dish(city="Bengaluru", is_open=True, **want) -> dict:
    """The first dish in the dataset with these fields."""
    return next(
        d
        for d in DISHES.values()
        if RESTAURANTS[d["restaurant_id"]]["city"] == city
        and RESTAURANTS[d["restaurant_id"]]["is_open"] == is_open
        and all(v(d[k]) if callable(v) else d[k] == v for k, v in want.items())
    )
