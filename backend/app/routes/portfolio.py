"""Portfolio routes: /api/portfolio, /api/portfolio/trade, /api/portfolio/history."""

from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app import db
from app.market import MarketTracker, PriceCache
from app.services import portfolio as svc

from .deps import get_cache, get_conn, get_tracker

MAX_HISTORY_HOURS = 168.0

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])


class TradeRequest(BaseModel):
    # Loosely typed on purpose: the service maps bad values to the specific
    # error codes (invalid_ticker / invalid_quantity / invalid_side).
    ticker: Any
    quantity: Any
    side: Any


@router.get("")
async def get_portfolio(
    conn: sqlite3.Connection = Depends(get_conn),
    cache: PriceCache = Depends(get_cache),
) -> dict:
    return svc.get_portfolio(conn, cache)


@router.post("/trade")
async def trade(
    body: TradeRequest,
    conn: sqlite3.Connection = Depends(get_conn),
    cache: PriceCache = Depends(get_cache),
    tracker: MarketTracker = Depends(get_tracker),
) -> dict:
    result = await svc.execute_trade(conn, cache, tracker, body.ticker, body.side, body.quantity)
    return {"trade": result, "portfolio": svc.get_portfolio(conn, cache)}


@router.get("/history")
async def history(
    hours: float = Query(24.0, gt=0),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    return {"snapshots": db.list_snapshots(conn, min(hours, MAX_HISTORY_HOURS))}
