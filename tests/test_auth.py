import uuid

import pytest

from tests.helpers import at_once


def account():
    return {"email": f"{uuid.uuid4().hex}@example.com", "password": "correct horse"}


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def sign_up(client, **body):
    r = client.post("/api/signup", json=body)
    client.cookies.clear()  # each test says which user it is acting as
    return r


def test_sign_up_log_in_log_out(client):
    creds = account()
    assert sign_up(client, **creds, city="Bangalore").status_code == 201
    r = client.post("/api/login", json={**creds, "email": creds["email"].upper()})
    token = r.json()["token"]
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie

    assert client.get("/api/profile").json()["city"] == "Bengaluru"  # by cookie
    client.cookies.clear()
    me = client.get("/api/profile", headers=bearer(token)).json()
    assert me["email"] == creds["email"] and "password_hash" not in me

    client.post("/api/logout", headers=bearer(token))
    assert client.get("/api/profile", headers=bearer(token)).status_code == 401


def test_rejects_bad_logins(client):
    creds = account()
    sign_up(client, **creds, city="Pune")
    assert client.post("/api/login", json={**creds, "password": "wrong password"}).status_code == 401
    assert client.post("/api/login", json=account()).status_code == 401
    assert client.get("/api/profile").status_code == 401
    assert client.get("/api/profile", headers=bearer("made-up")).status_code == 401


@pytest.mark.parametrize("change", [{"password": "short"}, {"email": "nope"}, {"city": "Paris"}])
def test_rejects_bad_sign_ups(client, change):
    assert sign_up(client, **{**account(), "city": "Pune", **change}).status_code == 422


def test_email_is_unique(client):
    creds = account()
    sign_up(client, **creds, city="Pune")
    assert sign_up(client, **creds, city="Pune").status_code == 409


def test_secrets_are_hashed_and_tokens_expire(client, db):
    creds = account()
    token = sign_up(client, **creds, city="Delhi").json()["token"]
    stored = db.execute(
        "select u.password_hash, t.hash from users u join tokens t on t.user_id = u.id where email = %s",
        (creds["email"],),
    ).fetchone()
    assert creds["password"] not in stored[0] and token not in stored[1]
    db.execute("update tokens set expires_at = now() where hash = %s", (stored[1],))
    assert client.get("/api/profile", headers=bearer(token)).status_code == 401


def test_two_users_are_separate(client):
    a, b = account(), account()
    ta = sign_up(client, **a, city="Pune").json()["token"]
    tb = sign_up(client, **b, city="Delhi").json()["token"]
    assert client.get("/api/profile", headers=bearer(ta)).json()["email"] == a["email"]
    assert client.get("/api/profile", headers=bearer(tb)).json()["email"] == b["email"]


def test_logins_are_rate_limited(client):
    codes = at_once(lambda _: client.post("/api/login", json={"email": "x", "password": "x"}).status_code, range(21))
    assert sorted(codes) == [422] * 20 + [429]


def test_guest_gets_a_session_with_their_rules(client):
    r = client.post("/api/guest", json={"city": "Pune", "diet": "veg", "allergens": ["groundnuts"]})
    assert r.status_code == 201 and "httponly" in r.headers["set-cookie"].lower()
    user = client.get("/api/profile", headers={"Authorization": "Bearer " + r.json()["token"]}).json()
    assert (user["email"], user["diet"], user["allergens"]) == (None, "veg", ["peanut"])


def test_pages_and_files_are_served(client):
    for path in ("/", "/signin", "/profile", "/orders", "/orders/x", "/restaurant/R001", "/group/x"):
        r = client.get(path)
        assert r.status_code == 200 and "/static/js/main.js" in r.text
    assert client.get("/static/js/main.js").status_code == 200
    assert client.get("/static/../app/main.py").status_code == 404
