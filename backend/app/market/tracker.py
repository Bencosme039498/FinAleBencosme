"""Decides which tickers the market data source tracks.

The tracked set is the union of the watchlist and all held positions. This is
the only component that calls ``MarketDataSource.add_ticker`` / ``remove_ticker``
after startup, so a ticker is only dropped (and removed from the price cache)
when it is neither watched nor held.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable

from .interface import MarketDataSource
from .tickers import validate_ticker


class MarketTracker:
    """Keeps the data source's ticker set equal to watchlist ∪ held positions.

    Changes made before ``start()`` are recorded and applied when the source
    starts, so callers never hit the source's pre-start no-op behavior.
    """

    def __init__(self, source: MarketDataSource) -> None:
        self._source = source
        self._watched: set[str] = set()
        self._held: set[str] = set()
        self._started = False
        self._lock = asyncio.Lock()

    @property
    def tracked(self) -> set[str]:
        """Tickers that should be tracked (watched ∪ held)."""
        return self._watched | self._held

    async def start(self, watched: Iterable[str] = (), held: Iterable[str] = ()) -> None:
        """Start the data source with the initial watchlist and held tickers."""
        async with self._lock:
            self._watched |= {validate_ticker(t) for t in watched}
            self._held |= {validate_ticker(t) for t in held}
            await self._source.start(sorted(self.tracked))
            self._started = True

    async def stop(self) -> None:
        async with self._lock:
            await self._source.stop()
            self._started = False

    async def watch(self, ticker: str) -> str:
        """Mark a ticker as on the watchlist. Returns the normalized ticker."""
        return await self._change(self._watched.add, ticker)

    async def unwatch(self, ticker: str) -> str:
        """Mark a ticker as no longer on the watchlist."""
        return await self._change(self._watched.discard, ticker)

    async def hold(self, ticker: str) -> str:
        """Mark a ticker as held (or about to be traded). Returns the normalized ticker."""
        return await self._change(self._held.add, ticker)

    async def release(self, ticker: str) -> str:
        """Mark a ticker as no longer held (position closed, or a buy failed)."""
        return await self._change(self._held.discard, ticker)

    async def _change(self, op, ticker: str) -> str:
        normalized = validate_ticker(ticker)
        async with self._lock:
            op(normalized)
            if self._started:
                await self._sync()
        return normalized

    async def _sync(self) -> None:
        desired = self.tracked
        current = set(self._source.get_tickers())
        for ticker in sorted(desired - current):
            await self._source.add_ticker(ticker)
        for ticker in sorted(current - desired):
            await self._source.remove_ticker(ticker)
