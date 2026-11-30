"""Fixtures for LLM chat tests: real SQLite DB + price cache, a recording fake tracker."""

from types import SimpleNamespace

import pytest

from app import db
from app.market import PriceCache


class FakeTracker:
    """Async MarketTracker stand-in that records calls instead of touching a data source."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def watch(self, ticker):
        self.calls.append(("watch", ticker))
        return ticker

    async def unwatch(self, ticker):
        self.calls.append(("unwatch", ticker))
        return ticker

    async def hold(self, ticker):
        self.calls.append(("hold", ticker))
        return ticker

    async def release(self, ticker):
        self.calls.append(("release", ticker))
        return ticker


@pytest.fixture
def conn(tmp_path):
    path = tmp_path / "chat.db"
    db.init_db(path)
    c = db.get_connection(path)
    yield c
    c.close()


@pytest.fixture
def cache():
    c = PriceCache()
    for ticker, price in {"AAPL": 190.0, "NVDA": 100.0, "TSLA": 250.0, "PYPL": 60.0}.items():
        c.update(ticker, price)
    return c


@pytest.fixture
def tracker():
    return FakeTracker()


@pytest.fixture
def mock_env(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "true")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)


@pytest.fixture
def live_env(monkeypatch):
    """Real-LLM mode with a dummy key; tests patch litellm.acompletion."""
    monkeypatch.setenv("LLM_MOCK", "false")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")


def fake_completion(content):
    """Build a litellm-like response object whose first choice has ``content``."""
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])
