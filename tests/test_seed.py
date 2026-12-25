import os

import psycopg


def test_seed_matches_dataset(client):
    assert client.get("/api/health").json() == {"ok": True, "dishes": 3000}
    with psycopg.connect(os.environ["TEST_DATABASE_URL"]) as conn:
        assert conn.execute("select count(*), count(*) filter (where not is_open) from restaurants").fetchone() == (120, 9)
        assert conn.execute("select name, price, allergens from dishes where id = 'D0001'").fetchone() == (
            "Mysore Masala Dosa",
            343,
            [],
        )
