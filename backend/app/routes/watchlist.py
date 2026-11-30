"""Watchlist routes: GET/POST /api/watchlist, DELETE /api/watchlist/{ticker}."""

from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from app.market import MarketTracker, PriceCache
from app.services import watchlist as svc

from .deps import get_cache, get_conn, get_tracker

router = APIRouter(prefix="/api/watchlist", tags=["watchlist"])


class AddTickerRequest(BaseModel):
    ticker: Any  # validated by the service -> 400 invalid_ticker


@router.get("")
async def list_watchlist(
    conn: sqlite3.Connection = Depends(get_conn),
    cache: PriceCache = Depends(get_cache),
) -> dict:
    return {"tickers": svc.list_watchlist_with_prices(conn, cache)}


@router.post("", status_code=201)
async def add_ticker(
    body: AddTickerRequest,
    conn: sqlite3.Connection = Depends(get_conn),
    cache: PriceCache = Depends(get_cache),
    tracker: MarketTracker = Depends(get_tracker),
) -> dict:
    return await svc.add_to_watchlist(conn, cache, tracker, body.ticker)


@router.delete("/{ticker}", status_code=204)
async def remove_ticker(
    ticker: str,
    conn: sqlite3.Connection = Depends(get_conn),
    tracker: MarketTracker = Depends(get_tracker),
) -> Response:
    await svc.remove_from_watchlist(conn, tracker, ticker)
    return Response(status_code=204)
