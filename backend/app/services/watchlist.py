"""Watchlist business logic, shared by REST routes and the LLM chat flow.

Add/remove are async because they call the (async) ``MarketTracker``.
"""

from __future__ import annotations

import sqlite3

from app import db
from app.errors import AppError
from app.market import InvalidTickerError, MarketTracker, PriceCache, validate_ticker


class WatchlistError(AppError):
    """A watchlist change was rejected. Carries ``code``, ``message`` and ``status``."""


def _validate(ticker: object) -> str:
    try:
        return validate_ticker(ticker)  # type: ignore[arg-type]
    except InvalidTickerError as exc:
        raise WatchlistError("invalid_ticker", str(exc), 400) from exc


def _entry(cache: PriceCache, ticker: str, added_at: str) -> dict:
    update = cache.get(ticker)
    return {
        "ticker": ticker,
        "price": update.price if update else None,
        "session_open": update.session_baseline if update else None,
        "daily_change_percent": update.daily_change_percent if update else None,
        "added_at": added_at,
    }


def list_watchlist_with_prices(
    conn: sqlite3.Connection, cache: PriceCache, user_id: str = "default"
) -> list[dict]:
    return [_entry(cache, row["ticker"], row["added_at"]) for row in db.list_watchlist(conn, user_id)]


async def add_to_watchlist(
    conn: sqlite3.Connection,
    cache: PriceCache,
    tracker: MarketTracker,
    ticker: str,
    user_id: str = "default",
) -> dict:
    """Add a ticker and start tracking it. Raises WatchlistError (400 / 409)."""
    ticker = _validate(ticker)
    try:
        with conn:
            row = db.add_watchlist(conn, ticker, user_id)
    except db.AlreadyExistsError as exc:
        raise WatchlistError("already_exists", f"{ticker} is already on the watchlist", 409) from exc
    await tracker.watch(ticker)
    return _entry(cache, ticker, row["added_at"])


async def remove_from_watchlist(
    conn: sqlite3.Connection,
    tracker: MarketTracker,
    ticker: str,
    user_id: str = "default",
) -> None:
    """Remove a ticker; it stays tracked if still held. Raises WatchlistError (400 / 404)."""
    ticker = _validate(ticker)
    try:
        with conn:
            db.remove_watchlist(conn, ticker, user_id)
    except db.NotFoundError as exc:
        raise WatchlistError("not_found", f"{ticker} is not on the watchlist", 404) from exc
    await tracker.unwatch(ticker)
