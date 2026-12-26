import json
import os
import socket
import subprocess
import sys
import time
import uuid

import psycopg
import pytest

URL = os.environ["TEST_DATABASE_URL"]
# Parallel workers inherit the switched DATABASE_URL below, so only the main process can check this.
if URL == os.environ.get("DATABASE_URL") and "PYTEST_XDIST_WORKER" not in os.environ:
    pytest.exit("Tests wipe their database: point TEST_DATABASE_URL somewhere else", 1)
os.environ["DATABASE_URL"] = URL  # before any app module is imported
for name in ("GEMINI_API_KEY", "GROQ_API_KEY", "SARVAM_API_KEY"):
    os.environ.pop(name, None)  # no test can reach a real model

from fastapi.testclient import TestClient  # noqa: E402

from app import llm, weather  # noqa: E402
from app.main import app  # noqa: E402
from db.seed import seed  # noqa: E402

weather.URL = "http://127.0.0.1:9"  # nor the weather service


def pytest_configure(config):
    if hasattr(config, "workerinput"):
        return  # a parallel worker: the main process has already prepared the database
    seed(URL)
    with psycopg.connect(URL) as conn:
        conn.execute("truncate users, rate_limits cascade")


@pytest.fixture(scope="session")
def running_app():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def client(running_app):
    running_app.cookies.clear()
    running_app.headers["x-real-ip"] = uuid.uuid4().hex  # a fresh rate limit for every test
    return running_app


@pytest.fixture
def db():
    with psycopg.connect(URL, autocommit=True) as conn:
        yield conn


@pytest.fixture(scope="session")
def mcp_url():
    """The app in its own process, so the MCP tests use a real client over real HTTP."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    command = [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"]
    server = subprocess.Popen(command)
    try:
        for _ in range(150):
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.1)
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        server.terminate()
        server.wait(10)


@pytest.fixture
def genie(client, monkeypatch):
    """genie(auth, text, *steps): say something to a model that replies with these steps, in order.

    A step can be a function of the messages the model was sent."""
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setattr(llm, "_resting", {})

    def say(auth, text, *steps):
        script = list(steps)

        async def stream(model, messages, tools, choice, on_text):
            say.sent = messages
            step = script.pop(0)
            message = step(messages) if callable(step) else step
            if message["content"]:
                on_text(message["content"])
            return message, (100, 10)

        monkeypatch.setattr(llm, "stream", stream)
        r = client.post("/api/chat", json={"text": text}, headers=auth)
        assert r.status_code == 200, r.text
        events = [json.loads(line) for line in r.text.splitlines()]
        assert events[-1]["type"] == "done" and not script, events
        return events

    return say
