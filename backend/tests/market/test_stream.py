"""Tests for the SSE stream generator and router."""

import json
from types import SimpleNamespace

from app.market import PriceCache, create_stream_router
from app.market.stream import _generate_events


class FakeRequest:
    """Request stub that reports disconnect after N checks."""

    def __init__(self, connected_checks: int):
        self._left = connected_checks
        self.client = SimpleNamespace(host="127.0.0.1")

    async def is_disconnected(self) -> bool:
        if self._left <= 0:
            return True
        self._left -= 1
        return False


async def _collect(cache, checks):
    return [e async for e in _generate_events(cache, FakeRequest(checks), interval=0.001)]


async def test_starts_with_retry():
    events = await _collect(PriceCache(), 0)
    assert events == ["retry: 1000\n\n"]


async def test_sends_snapshot_keyed_by_ticker():
    cache = PriceCache()
    cache.update("AAPL", 190.0)
    events = await _collect(cache, 1)
    assert events[0] == "retry: 1000\n\n"
    payload = json.loads(events[1].removeprefix("data: ").strip())
    assert payload["AAPL"]["price"] == 190.0
    assert "daily_change_percent" in payload["AAPL"]


async def test_empty_cache_sends_empty_object():
    events = await _collect(PriceCache(), 1)
    assert events[1] == "data: {}\n\n"


async def test_only_sends_when_version_changes():
    cache = PriceCache()
    cache.update("AAPL", 190.0)
    events = await _collect(cache, 3)
    assert len([e for e in events if e.startswith("data:")]) == 1


async def test_removal_is_pushed():
    cache = PriceCache()
    cache.update("AAPL", 190.0)
    gen = _generate_events(cache, FakeRequest(10), interval=0.001)
    assert await anext(gen) == "retry: 1000\n\n"
    assert "AAPL" in await anext(gen)
    cache.remove("AAPL")
    assert await anext(gen) == "data: {}\n\n"
    await gen.aclose()


def test_router_has_prices_route_and_is_fresh_per_call():
    cache = PriceCache()
    r1, r2 = create_stream_router(cache), create_stream_router(cache)
    assert r1 is not r2
    assert "/api/stream/prices" in [r.path for r in r1.routes]
