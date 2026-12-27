"""Create the tables and load the dataset. Safe to run again.

uv run --env-file .env python -m db.seed
"""

import json
import os
from pathlib import Path

import psycopg

from app.auth import hash_password
from app.profile import COLUMNS, Profile

ROOT = Path(__file__).parent.parent
# Shared, public and only for trying Twiggy. The logins are in the README, and running this again resets their profiles.
DEMO_PASSWORD = "twiggy-demo"
DEMO_USERS = {
    "veg@example.com": Profile(city="Bengaluru", diet="veg", allergens=["peanut"], budget=500),
    "jain@example.com": Profile(city="Pune", diet="jain", allergens=["gluten"]),
    "nonveg@example.com": Profile(city="Mumbai", diet="nonveg", budget=1500),
}


def upsert(cur, table: str, rows: list[dict]):
    cols = list(rows[0])
    updates = ", ".join(f"{c} = excluded.{c}" for c in cols if c != "id")
    cur.executemany(
        f"insert into {table} ({', '.join(cols)}) values ({', '.join(f'%({c})s' for c in cols)}) "
        f"on conflict (id) do update set {updates}",
        rows,
    )


def seed(url: str):
    # Neon's pooled address runs in transaction mode; schema changes need the direct one.
    with psycopg.connect(url.replace("-pooler.", ".")) as conn, conn.cursor() as cur:
        cur.execute((ROOT / "db/schema.sql").read_text())
        for table in ("restaurants", "dishes"):
            rows = json.loads((ROOT / f"data/{table}.json").read_text())
            upsert(cur, table, rows)
            print(f"{table}: {len(rows)}")
        fields = COLUMNS.split(", ")
        for email, profile in DEMO_USERS.items():
            cur.execute(
                f"insert into users (email, password_hash, {COLUMNS}) values (%(email)s, %(password_hash)s, {', '.join(f'%({c})s' for c in fields)}) "
                f"on conflict (email) do update set password_hash = excluded.password_hash, {', '.join(f'{c} = excluded.{c}' for c in fields)}",
                {**profile.model_dump(), "email": email, "password_hash": hash_password(DEMO_PASSWORD)},
            )
        print(f"demo users: {len(DEMO_USERS)}")


if __name__ == "__main__":
    seed(os.environ["DATABASE_URL"])
