"""Create the tables and load the dataset. Safe to run again.

uv run --env-file .env python -m db.seed
"""

import json
import os
from pathlib import Path

import psycopg

ROOT = Path(__file__).parent.parent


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


if __name__ == "__main__":
    seed(os.environ["DATABASE_URL"])
