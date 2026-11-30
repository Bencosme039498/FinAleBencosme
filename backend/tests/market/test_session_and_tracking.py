"""Tests for session baseline, cache removal versioning, tickers, tracker, Massive fallback."""

from types import SimpleNamespace

import pytest

from app.market import (
    InvalidTickerError,
    MarketTracker,
    PriceCache,
    PriceUpdate,
    create_stream_router,
    normalize_ticker,
    validate_ticker,
)
from app.market.interface import MarketDataSource
from app.market.massive_client import _extract_price, _to_epoch_seconds
from app.market.simulator import SimulatorDataSource


class TestSessionBaseline:
    def test_first_price_becomes_session_open(self):
        cache = PriceCache()
        cache.update("AAPL", 100.0)
        update = cache.update("AAPL", 110.0)
        assert update.session_open == 100.0
        assert update.previous_price == 100.0
        update = cache.update("AAPL", 105.0)
        assert update.session_open == 100.0
        assert update.daily_change_percent == 5.0
        assert update.change_percent == pytest.approx(-4.5455, abs=1e-4)

    def test_explicit_session_open_wins(self):
        cache = PriceCache()
        update = cache.update("AAPL", 110.0, session_open=100.0)
        assert update.session_open == 100.0
        assert update.daily_change == 10.0

    def test_to_dict_includes_daily_fields(self):
        update = PriceUpdate("AAPL", 110.0, 109.0, 1.0, session_open=100.0)
        data = update.to_dict()
        assert data["session_open"] == 100.0
        assert data["daily_change"] == 10.0
        assert data["daily_change_percent"] == 10.0

    def test_missing_session_open_falls_back_to_price(self):
        update = PriceUpdate("AAPL", 110.0, 109.0, 1.0)
        assert update.to_dict()["session_open"] == 110.0
        assert update.daily_change_percent == 0.0


class TestCacheRemoveVersion:
    def test_remove_bumps_version(self):
        cache = PriceCache()
        cache.update("AAPL", 100.0)
        version = cache.version
        cache.remove("AAPL")
        assert cache.version == version + 1

    def test_remove_unknown_does_not_bump(self):
        cache = PriceCache()
        version = cache.version
        cache.remove("NOPE")
        assert cache.version == version


class TestTickers:
    def test_normalize(self):
        assert normalize_ticker("  aapl ") == "AAPL"

    @pytest.mark.parametrize("good", ["AAPL", "brk.b", "V", " msft "])
    def test_valid(self, good):
        assert validate_ticker(good) == good.strip().upper()

    @pytest.mark.parametrize("bad", ["", "1ABC", "TOOLONGTICKER", "AA-PL", ".A", None])
    def test_invalid(self, bad):
        with pytest.raises(InvalidTickerError):
            validate_ticker(bad)


class FakeSource(MarketDataSource):
    def __init__(self):
        self.tickers: list[str] = []
        self.calls: list[tuple[str, str]] = []
        self.started_with: list[str] | None = None

    async def start(self, tickers):
        self.started_with = list(tickers)
        self.tickers = list(tickers)

    async def stop(self):
        pass

    async def add_ticker(self, ticker):
        self.calls.append(("add", ticker))
        if ticker not in self.tickers:
            self.tickers.append(ticker)

    async def remove_ticker(self, ticker):
        self.calls.append(("remove", ticker))
        self.tickers = [t for t in self.tickers if t != ticker]

    def get_tickers(self):
        return list(self.tickers)


@pytest.mark.asyncio
class TestMarketTracker:
    async def test_start_uses_union(self):
        source = FakeSource()
        tracker = MarketTracker(source)
        await tracker.start(watched=["aapl", "MSFT"], held=["TSLA", "AAPL"])
        assert source.started_with == ["AAPL", "MSFT", "TSLA"]

    async def test_unwatch_keeps_held_ticker(self):
        source = FakeSource()
        tracker = MarketTracker(source)
        await tracker.start(watched=["AAPL"], held=["AAPL"])
        await tracker.unwatch("AAPL")
        assert "AAPL" in source.get_tickers()
        await tracker.release("AAPL")
        assert "AAPL" not in source.get_tickers()

    async def test_hold_adds_untracked_ticker(self):
        source = FakeSource()
        tracker = MarketTracker(source)
        await tracker.start(watched=["AAPL"])
        assert await tracker.hold("pypl") == "PYPL"
        assert ("add", "PYPL") in source.calls

    async def test_changes_before_start_are_applied_on_start(self):
        source = FakeSource()
        tracker = MarketTracker(source)
        await tracker.watch("NVDA")
        assert source.calls == []
        await tracker.start(watched=["AAPL"])
        assert source.started_with == ["AAPL", "NVDA"]

    async def test_invalid_ticker_rejected(self):
        tracker = MarketTracker(FakeSource())
        with pytest.raises(InvalidTickerError):
            await tracker.watch("not a ticker")

    async def test_works_with_simulator(self):
        cache = PriceCache()
        tracker = MarketTracker(SimulatorDataSource(cache, update_interval=60))
        await tracker.start(watched=["AAPL"])
        try:
            await tracker.watch("aapl")  # normalized; no duplicate
            assert cache.get("AAPL") is not None
            await tracker.unwatch("AAPL")
            assert cache.get("AAPL") is None
        finally:
            await tracker.stop()


class TestMassiveExtraction:
    def test_last_trade_preferred(self):
        snap = SimpleNamespace(
            last_trade=SimpleNamespace(price=191.0, timestamp=1_700_000_000_000),
            day=SimpleNamespace(close=190.0),
            prev_day=SimpleNamespace(close=185.0),
        )
        assert _extract_price(snap) == (191.0, 1_700_000_000.0, 185.0)

    def test_falls_back_to_day_close(self):
        snap = SimpleNamespace(last_trade=None, day=SimpleNamespace(close=190.0), prev_day=None)
        assert _extract_price(snap) == (190.0, None, None)

    def test_falls_back_to_prev_close(self):
        snap = SimpleNamespace(
            last_trade=None, day=SimpleNamespace(close=0), prev_day=SimpleNamespace(close=185.0)
        )
        assert _extract_price(snap) == (185.0, None, 185.0)

    def test_no_price(self):
        assert _extract_price(SimpleNamespace(last_trade=None, day=None, prev_day=None)) is None

    def test_real_sdk_snapshot_uses_sip_timestamp_nanoseconds(self):
        """The real SDK maps lastTrade.t (nanoseconds) to sip_timestamp."""
        from massive.rest.models.snapshot import TickerSnapshot

        snap = TickerSnapshot.from_dict(
            {
                "ticker": "AAPL",
                "lastTrade": {"p": 191.0, "s": 100, "t": 1_700_000_000_123_456_789},
                "day": {"c": 190.0},
                "prevDay": {"c": 185.0},
            }
        )
        price, ts, session_open = _extract_price(snap)
        assert (price, session_open) == (191.0, 185.0)
        assert ts == pytest.approx(1_700_000_000.123456789)

    def test_participant_timestamp_fallback(self):
        snap = SimpleNamespace(
            last_trade=SimpleNamespace(
                price=191.0, sip_timestamp=None, participant_timestamp=1_700_000_000_000_000_000
            ),
            day=None,
            prev_day=None,
        )
        assert _extract_price(snap) == (191.0, 1_700_000_000.0, None)

    @pytest.mark.parametrize(
        "raw",
        [1_700_000_000, 1_700_000_000_000, 1_700_000_000_000_000, 1_700_000_000_000_000_000],
    )
    def test_timestamp_units_normalized_to_seconds(self, raw):
        assert _to_epoch_seconds(raw) == pytest.approx(1_700_000_000.0)

    @pytest.mark.parametrize("raw", [None, 0, -5, True, "1700000000"])
    def test_invalid_timestamps_ignored(self, raw):
        assert _to_epoch_seconds(raw) is None


def test_stream_router_factory_creates_fresh_router():
    cache = PriceCache()
    first = create_stream_router(cache)
    second = create_stream_router(cache)
    assert first is not second
    assert len(first.routes) == 1
    assert len(second.routes) == 1
