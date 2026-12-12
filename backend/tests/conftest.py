"""Shared backend test fixtures.

Env is set BEFORE the app is imported (SECRET_KEY, test env, scheduler
off). Every test gets a fresh SQLite DB + Chroma KB under tmp_path and a
cleared auth rate limiter.
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tests-only")
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("INCIDENTLENS_ENABLE_SCHEDULER", "false")
os.environ.setdefault(
    "INCIDENTLENS_DATA_DIR",
    str(Path(__file__).resolve().parent / ".test-data"),
)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import auth, config, db  # noqa: E402
from app.main import app  # noqa: E402
from app.retrieval import build_kb  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("INCIDENTLENS_DATA_DIR", str(tmp_path / "data"))
    config.DATA_DIR = tmp_path / "data"
    config.DB_PATH = config.DATA_DIR / "incidents.db"
    config.CHROMA_DIR = config.DATA_DIR / "chroma"
    auth.reset_rate_limits()
    db.reset_db()
    build_kb()
    yield


@pytest.fixture()
def client():
    return TestClient(app)


def register(client, email="alice@example.com", password="secret123",
             name="Alice"):
    r = client.post("/auth/register", json={
        "email": email, "password": password, "name": name})
    assert r.status_code == 201, r.text
    return r.json()


def headers_for(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def auth_headers(client):
    """Bearer headers for the default user (Alice)."""
    return headers_for(register(client)["access_token"])


@pytest.fixture()
def auth_ctx(client):
    """(headers, user, org) for the default user (Alice)."""
    data = register(client)
    return headers_for(data["access_token"]), data["user"], data["org"]
