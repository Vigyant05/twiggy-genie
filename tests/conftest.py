import os

import psycopg
import pytest

URL = os.environ["TEST_DATABASE_URL"]
assert URL != os.environ.get("DATABASE_URL"), "tests wipe their database: point TEST_DATABASE_URL somewhere else"
os.environ["DATABASE_URL"] = URL  # before any app module is imported

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from db.seed import seed  # noqa: E402


@pytest.fixture(scope="session")
def client():
    seed(URL)
    with psycopg.connect(URL) as conn:
        conn.execute("truncate users cascade")
    with TestClient(app) as c:
        yield c
