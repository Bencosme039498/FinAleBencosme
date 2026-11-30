"""Portfolio business logic: trade execution, valuation and snapshots.

Shared by the REST routes and the LLM chat flow, so manual and AI-initiated
trades follow exactly the same rules (PLAN.md §8 "Trade Validation Rules").

``execute_trade`` is async because it calls the (async) ``MarketTracker``.
"""

from __future__ import annotations

import math
import sqlite3

from app import db
from app.errors import AppError
from app.market import InvalidTickerError, MarketTracker, PriceCache, validate_ticker

QUANTITY_DECIMALS = 4
EPSILON = 1e-9


class TradeError(AppError):
    """A trade was rejected. Carries ``code``, ``message`` and HTTP ``status``."""


def _money(value: float) -> str:
    return f"${value:,.2f}"


def _shares(value: float) -> str:
    return f"{value:,.4f}".rstrip("0").rstrip(".")


def normalize_side(side: object) -> str:
    if isinstance(side, str) and side.strip().lower() in ("buy", "sell"):
        return side.strip().lower()
    raise TradeError("invalid_side", f"Side must be 'buy' or 'sell', got {side!r}", 400)


def normalize_quantity(quantity: object) -> float:
    if isinstance(quantity, bool):
        raise TradeError("invalid_quantity", "Quantity must be a number", 400)
    try:
        value = float(quantity)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise TradeError("invalid_quantity", f"Quantity must be a number, got {quantity!r}", 400)
    if not math.isfinite(value):
        raise TradeError("invalid_quantity", "Quantity must be a finite number", 400)
    value = round(value, QUANTITY_DECIMALS)
    if value <= 0:
        raise TradeError(
            "invalid_quantity",
            "Quantity must be greater than 0 (rounded to 4 decimal places)",
            400,
        )
    return value


def normalize_ticker_or_raise(ticker: object) -> str:
    try:
        return validate_ticker(ticker)  # type: ignore[arg-type]
    except InvalidTickerError as exc:
        raise TradeError("invalid_ticker", str(exc), 400) from exc


async def execute_trade(
    conn: sqlite3.Connection,
    cache: PriceCache,
    tracker: MarketTracker,
    ticker: str,
    side: str,
    quantity: float,
    user_id: str = "default",
) -> dict:
    """Execute a market order at the current cached price. Returns the trade dict.

    Raises TradeError (invalid_side / invalid_quantity / invalid_ticker /
    price_unavailable / insufficient_cash / insufficient_shares).
    """
    side = normalize_side(side)
    quantity = normalize_quantity(quantity)
    ticker = normalize_ticker_or_raise(ticker)

    await tracker.hold(ticker)
    try:
        trade, closed = _apply_trade(conn, cache, ticker, side, quantity, user_id)
    except Exception:
        if db.get_position(conn, ticker, user_id) is None:
            await tracker.release(ticker)
        raise

    if closed:
        await tracker.release(ticker)
    record_snapshot(conn, cache, user_id)
    return trade


def _apply_trade(
    conn: sqlite3.Connection,
    cache: PriceCache,
    ticker: str,
    side: str,
    quantity: float,
    user_id: str,
) -> tuple[dict, bool]:
    """Validate against cash/holdings and write everything in one transaction.

    Returns (trade, position_closed).
    """
    price = cache.get_price(ticker)
    if price is None:
        raise TradeError("price_unavailable", f"No price available for {ticker} yet", 409)

    closed = False
    with conn:
        cash = db.get_cash(conn, user_id)
        position = db.get_position(conn, ticker, user_id)
        held = position["quantity"] if position else 0.0

        if side == "buy":
            cost = quantity * price
            if cost > cash + EPSILON:
                raise TradeError(
                    "insufficient_cash", f"Need {_money(cost)}, have {_money(cash)}", 400
                )
            new_qty = round(held + quantity, QUANTITY_DECIMALS)
            old_cost = held * position["avg_cost"] if position else 0.0
            new_avg = (old_cost + cost) / new_qty
            db.set_cash(conn, round(cash - cost, 6), user_id)
            db.upsert_position(conn, ticker, new_qty, new_avg, user_id)
        else:
            if quantity > held + EPSILON:
                raise TradeError(
                    "insufficient_shares",
                    f"Need {_shares(quantity)} shares of {ticker}, hold {_shares(held)}",
                    400,
                )
            proceeds = quantity * price
            remaining = round(held - quantity, QUANTITY_DECIMALS)
            db.set_cash(conn, round(cash + proceeds, 6), user_id)
            if abs(remaining) <= EPSILON:
                db.delete_position(conn, ticker, user_id)
                closed = True
            else:
                db.upsert_position(conn, ticker, remaining, position["avg_cost"], user_id)

        trade = db.insert_trade(conn, ticker, side, quantity, price, user_id)
    return trade, closed


def get_portfolio(conn: sqlite3.Connection, cache: PriceCache, user_id: str = "default") -> dict:
    """Current cash, positions valued at cached prices, totals (GET /api/portfolio shape)."""
    cash = db.get_cash(conn, user_id)
    positions = []
    positions_value = 0.0
    total_cost = 0.0
    for pos in db.list_positions(conn, user_id):
        qty = pos["quantity"]
        avg = pos["avg_cost"]
        price = cache.get_price(pos["ticker"])
        current = price if price is not None else avg
        market_value = qty * current
        pnl = (current - avg) * qty
        positions_value += market_value
        total_cost += qty * avg
        positions.append(
            {
                "ticker": pos["ticker"],
                "quantity": qty,
                "avg_cost": round(avg, 4),
                "current_price": current,
                "market_value": round(market_value, 2),
                "unrealized_pnl": round(pnl, 2),
                "unrealized_pnl_percent": round((current - avg) / avg * 100, 4) if avg else 0.0,
            }
        )
    return {
        "cash_balance": round(cash, 2),
        "positions_value": round(positions_value, 2),
        "total_value": round(cash + positions_value, 2),
        "unrealized_pnl": round(positions_value - total_cost, 2),
        "positions": positions,
    }


def record_snapshot(conn: sqlite3.Connection, cache: PriceCache, user_id: str = "default") -> None:
    """Persist the current total portfolio value."""
    total = get_portfolio(conn, cache, user_id)["total_value"]
    with conn:
        db.insert_snapshot(conn, total, user_id)
