"""Massive (Polygon.io) API client for real market data."""

from __future__ import annotations

import asyncio
import logging

from massive import RESTClient
from massive.rest.models import SnapshotMarketType

from .cache import PriceCache
from .interface import MarketDataSource
from .tickers import normalize_ticker

logger = logging.getLogger(__name__)


class MassiveDataSource(MarketDataSource):
    """MarketDataSource backed by the Massive (Polygon.io) REST API.

    Polls GET /v2/snapshot/locale/us/markets/stocks/tickers for all watched
    tickers in a single API call, then writes results to the PriceCache.

    Rate limits:
      - Free tier: 5 req/min → poll every 15s (default)
      - Paid tiers: higher limits → poll every 2-5s
    """

    def __init__(
        self,
        api_key: str,
        price_cache: PriceCache,
        poll_interval: float = 15.0,
    ) -> None:
        self._api_key = api_key
        self._cache = price_cache
        self._interval = poll_interval
        self._tickers: list[str] = []
        self._task: asyncio.Task | None = None
        self._client: RESTClient | None = None

    async def start(self, tickers: list[str]) -> None:
        self._client = RESTClient(api_key=self._api_key)
        self._tickers = list(tickers)

        # Do an immediate first poll so the cache has data right away
        await self._poll_once()

        self._task = asyncio.create_task(self._poll_loop(), name="massive-poller")
        logger.info(
            "Massive poller started: %d tickers, %.1fs interval",
            len(tickers),
            self._interval,
        )

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        self._client = None
        logger.info("Massive poller stopped")

    async def add_ticker(self, ticker: str) -> None:
        ticker = normalize_ticker(ticker)
        if ticker not in self._tickers:
            self._tickers.append(ticker)
            logger.info("Massive: added ticker %s (will appear on next poll)", ticker)

    async def remove_ticker(self, ticker: str) -> None:
        ticker = normalize_ticker(ticker)
        self._tickers = [t for t in self._tickers if t != ticker]
        self._cache.remove(ticker)
        logger.info("Massive: removed ticker %s", ticker)

    def get_tickers(self) -> list[str]:
        return list(self._tickers)

    # --- Internal ---

    async def _poll_loop(self) -> None:
        """Poll on interval. First poll already happened in start()."""
        while True:
            await asyncio.sleep(self._interval)
            await self._poll_once()

    async def _poll_once(self) -> None:
        """Execute one poll cycle: fetch snapshots, update cache."""
        if not self._tickers or not self._client:
            return

        try:
            # The Massive RESTClient is synchronous — run in a thread to
            # avoid blocking the event loop.
            snapshots = await asyncio.to_thread(self._fetch_snapshots)
            processed = 0
            for snap in snapshots:
                extracted = _extract_price(snap)
                if extracted is None:
                    logger.warning(
                        "Skipping snapshot for %s: no usable price",
                        getattr(snap, "ticker", "???"),
                    )
                    continue
                price, timestamp, session_open = extracted
                self._cache.update(
                    ticker=snap.ticker,
                    price=price,
                    timestamp=timestamp,
                    session_open=session_open,
                )
                processed += 1
            logger.debug("Massive poll: updated %d/%d tickers", processed, len(self._tickers))

        except Exception as e:
            logger.error("Massive poll failed: %s", e)
            # Don't re-raise — the loop will retry on the next interval.
            # Common failures: 401 (bad key), 429 (rate limit), network errors.

    def _fetch_snapshots(self) -> list:
        """Synchronous call to the Massive REST API. Runs in a thread."""
        return self._client.get_snapshot_all(
            market_type=SnapshotMarketType.STOCKS,
            tickers=self._tickers,
        )


def _positive(value) -> float | None:
    """Return value as a float if it is a positive int/float, else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if value > 0 else None


def _to_epoch_seconds(raw) -> float | None:
    """Convert a Unix timestamp in s, ms, us or ns to float seconds.

    The unit is inferred from magnitude: Massive's snapshot ``lastTrade.t``
    (``sip_timestamp``) is nanoseconds, while other endpoints use milliseconds.
    """
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or raw <= 0:
        return None
    for divisor in (1.0, 1e3, 1e6, 1e9):
        seconds = raw / divisor
        if seconds < 1e11:  # anything below year ~5100 is plausible seconds
            return seconds
    return None


def _trade_timestamp(last_trade) -> float | None:
    """Exchange time of the last trade, in seconds, or None.

    The SDK's ``LastTrade`` exposes ``sip_timestamp`` / ``participant_timestamp``;
    ``timestamp`` is kept as a fallback for older or hand-built objects.
    """
    for attr in ("sip_timestamp", "participant_timestamp", "timestamp"):
        seconds = _to_epoch_seconds(getattr(last_trade, attr, None))
        if seconds is not None:
            return seconds
    return None


def _extract_price(snap) -> tuple[float, float | None, float | None] | None:
    """Pick (price, timestamp_seconds, session_open) from a Massive snapshot.

    Price falls back from the last trade to today's close to the previous
    day's close, so a ticker still gets a price when the market is closed.
    The previous day's close is used as the session reference price when
    available. Returns None if no usable price exists.
    """
    last_trade = getattr(snap, "last_trade", None)
    day = getattr(snap, "day", None)
    prev_day = getattr(snap, "prev_day", None)

    session_open = _positive(getattr(prev_day, "close", None))
    price = _positive(getattr(last_trade, "price", None))
    timestamp = None
    if price is not None:
        timestamp = _trade_timestamp(last_trade)
    else:
        price = _positive(getattr(day, "close", None)) or session_open
    if price is None:
        return None
    return price, timestamp, session_open
