"""Shared FastAPI dependencies."""

from __future__ import annotations

import sqlite3
from collections.abc import AsyncIterator

from fastapi import Request

from app import db
from app.market import MarketTracker, PriceCache


async def get_conn() -> AsyncIterator[sqlite3.Connection]:
    """One SQLite connection per request.

    Async so it is opened on the event-loop thread, the same thread the async
    route handlers use it on (sqlite3 connections are bound to their thread).
    """
    conn = db.get_connection()
    try:
        yield conn
    finally:
        conn.close()


def get_cache(request: Request) -> PriceCache:
    return request.app.state.price_cache


def get_tracker(request: Request) -> MarketTracker:
    return request.app.state.tracker
