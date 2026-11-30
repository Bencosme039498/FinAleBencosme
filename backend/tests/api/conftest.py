"""Fixtures for API and service tests: temp DB, simulator, LLM mock mode."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import db
from app.market import PriceCache


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Isolated environment: temp DB_PATH, simulator, mocked LLM."""
    db_path = tmp_path / "finally.db"
    monkeypatch.setenv("DB_PATH", str(db_path))
    monkeypatch.setenv("MASSIVE_API_KEY", "")
    monkeypatch.setenv("LLM_MOCK", "true")
    return db_path


@pytest.fixture
def client(env):
    from app.main import create_app

    app = create_app()
    with TestClient(app) as c:
        yield c


class FakeTracker:
    """Records tracker calls; no data source."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.watched: set[str] = set()
        self.held: set[str] = set()

    async def watch(self, t):
        self.calls.append(("watch", t))
        self.watched.add(t)
        return t

    async def unwatch(self, t):
        self.calls.append(("unwatch", t))
        self.watched.discard(t)
        return t

    async def hold(self, t):
        self.calls.append(("hold", t))
        self.held.add(t)
        return t

    async def release(self, t):
        self.calls.append(("release", t))
        self.held.discard(t)
        return t


@pytest.fixture
def conn(env):
    db.init_db()
    c = db.get_connection()
    yield c
    c.close()


@pytest.fixture
def cache():
    return PriceCache()


@pytest.fixture
def tracker():
    return FakeTracker()
