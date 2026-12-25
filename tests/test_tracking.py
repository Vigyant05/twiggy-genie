import json

import pytest

from app.orders import status_at
from tests.helpers import eval_user
from tests.test_orders import place, preview, with_cart


@pytest.fixture
def order(client, db):
    """A placed order: its owner's headers, its id, and a way to make it older."""
    auth = with_cart(client)
    placed = place(client, auth, preview(client, auth)["confirmation_id"])["order"]

    def age(seconds):
        db.execute(
            "update orders set placed_at = now() - make_interval(secs => %s) where id = %s",
            (seconds, placed["order_id"]),
        )

    return auth, placed["order_id"], age


def test_status_over_time():
    seconds = (-1, 0, 29, 30, 119, 120, 239, 240, 359, 360, 10**6)
    assert [status_at(s) for s in seconds] == (
        ["PLACED"] * 3 + ["ACCEPTED"] * 2 + ["PREPARING"] * 2 + ["OUT_FOR_DELIVERY"] * 2 + ["DELIVERED"] * 2
    )
    assert status_at(500, cancelled=True) == "CANCELLED"


def test_tracking_follows_the_clock(client, order):
    auth, order_id, age = order
    age(150)
    tracked = client.get(f"/api/orders/{order_id}", headers=auth).json()
    assert tracked["status"] == "PREPARING" and tracked["can_cancel"] is False
    assert [o["order_id"] for o in client.get("/api/orders", headers=auth).json()] == [order_id]


def test_cancel_in_time_and_stay_cancelled(client, order):
    auth, order_id, age = order
    age(60)
    cancel = lambda: client.post(f"/api/orders/{order_id}/cancel", headers=auth).json()  # noqa: E731
    assert cancel()["status"] == "CANCELLED"
    age(1000)
    assert cancel()["status"] == "CANCELLED"  # asking twice is harmless


def test_too_late_to_cancel(client, order):
    auth, order_id, age = order
    age(121)
    r = client.post(f"/api/orders/{order_id}/cancel", headers=auth)
    assert r.status_code == 409 and r.json()["code"] == "TOO_LATE"
    assert client.get(f"/api/orders/{order_id}", headers=auth).json()["status"] == "PREPARING"


def test_other_users_cannot_see_or_cancel(client, order):
    auth, order_id, _ = order
    other = eval_user(client)
    assert client.get(f"/api/orders/{order_id}", headers=other).status_code == 404
    assert client.post(f"/api/orders/{order_id}/cancel", headers=other).status_code == 404
    assert client.get("/api/orders", headers=other).json() == []
    assert client.get(f"/api/orders/{order_id}", headers=auth).json()["status"] == "PLACED"


def test_new_statuses_are_pushed(client, order):
    auth, order_id, age = order
    age(359)
    with client.stream("GET", f"/api/orders/{order_id}/live", headers=auth) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        seen = [json.loads(line[6:])["status"] for line in r.iter_lines() if line.startswith("data: ")]
    assert seen[-1] == "DELIVERED"
    assert client.get(f"/api/orders/{order_id}/live", headers=eval_user(client)).status_code == 404
