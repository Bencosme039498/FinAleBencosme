"""Data-access functions. None of these commit; callers wrap writes in ``with conn:``."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from .connection import DEFAULT_USER_ID, format_ts, utc_now_iso


class AlreadyExistsError(Exception):
    """A unique row (e.g. watchlist ticker) already exists."""


class NotFoundError(Exception):
    """The requested row does not exist."""


def _new_id() -> str:
    return str(uuid.uuid4())


# --- users_profile ---------------------------------------------------------


def get_cash(conn: sqlite3.Connection, user_id: str = DEFAULT_USER_ID) -> float:
    row = conn.execute(
        "SELECT cash_balance FROM users_profile WHERE id = ?", (user_id,)
    ).fetchone()
    if row is None:
        raise NotFoundError(f"User {user_id!r} not found")
    return float(row["cash_balance"])


def set_cash(conn: sqlite3.Connection, cash: float, user_id: str = DEFAULT_USER_ID) -> None:
    cur = conn.execute(
        "UPDATE users_profile SET cash_balance = ? WHERE id = ?", (float(cash), user_id)
    )
    if cur.rowcount == 0:
        raise NotFoundError(f"User {user_id!r} not found")


# --- watchlist -------------------------------------------------------------


def list_watchlist(conn: sqlite3.Connection, user_id: str = DEFAULT_USER_ID) -> list[dict]:
    rows = conn.execute(
        "SELECT ticker, added_at FROM watchlist WHERE user_id = ? ORDER BY added_at, rowid",
        (user_id,),
    ).fetchall()
    return [{"ticker": r["ticker"], "added_at": r["added_at"]} for r in rows]


def add_watchlist(conn: sqlite3.Connection, ticker: str, user_id: str = DEFAULT_USER_ID) -> dict:
    added_at = utc_now_iso()
    try:
        conn.execute(
            "INSERT INTO watchlist (id, user_id, ticker, added_at) VALUES (?, ?, ?, ?)",
            (_new_id(), user_id, ticker, added_at),
        )
    except sqlite3.IntegrityError as exc:
        if "UNIQUE" in str(exc):
            raise AlreadyExistsError(f"{ticker} is already on the watchlist") from exc
        raise
    return {"ticker": ticker, "added_at": added_at}


def remove_watchlist(conn: sqlite3.Connection, ticker: str, user_id: str = DEFAULT_USER_ID) -> None:
    cur = conn.execute(
        "DELETE FROM watchlist WHERE user_id = ? AND ticker = ?", (user_id, ticker)
    )
    if cur.rowcount == 0:
        raise NotFoundError(f"{ticker} is not on the watchlist")


# --- positions -------------------------------------------------------------


def _position(row: sqlite3.Row) -> dict:
    return {
        "ticker": row["ticker"],
        "quantity": float(row["quantity"]),
        "avg_cost": float(row["avg_cost"]),
        "updated_at": row["updated_at"],
    }


def list_positions(conn: sqlite3.Connection, user_id: str = DEFAULT_USER_ID) -> list[dict]:
    rows = conn.execute(
        "SELECT ticker, quantity, avg_cost, updated_at FROM positions "
        "WHERE user_id = ? ORDER BY ticker",
        (user_id,),
    ).fetchall()
    return [_position(r) for r in rows]


def get_position(
    conn: sqlite3.Connection, ticker: str, user_id: str = DEFAULT_USER_ID
) -> dict | None:
    row = conn.execute(
        "SELECT ticker, quantity, avg_cost, updated_at FROM positions "
        "WHERE user_id = ? AND ticker = ?",
        (user_id, ticker),
    ).fetchone()
    return _position(row) if row else None


def upsert_position(
    conn: sqlite3.Connection,
    ticker: str,
    quantity: float,
    avg_cost: float,
    user_id: str = DEFAULT_USER_ID,
) -> None:
    conn.execute(
        "INSERT INTO positions (id, user_id, ticker, quantity, avg_cost, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (user_id, ticker) DO UPDATE SET "
        "quantity = excluded.quantity, avg_cost = excluded.avg_cost, "
        "updated_at = excluded.updated_at",
        (_new_id(), user_id, ticker, float(quantity), float(avg_cost), utc_now_iso()),
    )


def delete_position(conn: sqlite3.Connection, ticker: str, user_id: str = DEFAULT_USER_ID) -> None:
    conn.execute("DELETE FROM positions WHERE user_id = ? AND ticker = ?", (user_id, ticker))


# --- trades ----------------------------------------------------------------


def insert_trade(
    conn: sqlite3.Connection,
    ticker: str,
    side: str,
    quantity: float,
    price: float,
    user_id: str = DEFAULT_USER_ID,
) -> dict:
    trade = {
        "id": _new_id(),
        "ticker": ticker,
        "side": side,
        "quantity": float(quantity),
        "price": float(price),
        "executed_at": utc_now_iso(),
    }
    conn.execute(
        "INSERT INTO trades (id, user_id, ticker, side, quantity, price, executed_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            trade["id"],
            user_id,
            ticker,
            side,
            trade["quantity"],
            trade["price"],
            trade["executed_at"],
        ),
    )
    return trade


# --- portfolio_snapshots ---------------------------------------------------


def insert_snapshot(
    conn: sqlite3.Connection, total_value: float, user_id: str = DEFAULT_USER_ID
) -> None:
    conn.execute(
        "INSERT INTO portfolio_snapshots (id, user_id, total_value, recorded_at) "
        "VALUES (?, ?, ?, ?)",
        (_new_id(), user_id, float(total_value), utc_now_iso()),
    )


def list_snapshots(
    conn: sqlite3.Connection, hours: float = 24, user_id: str = DEFAULT_USER_ID
) -> list[dict]:
    """Snapshots recorded within the last ``hours`` hours, oldest first."""
    cutoff = format_ts(datetime.now(UTC) - timedelta(hours=hours))
    rows = conn.execute(
        "SELECT total_value, recorded_at FROM portfolio_snapshots "
        "WHERE user_id = ? AND recorded_at >= ? ORDER BY recorded_at, rowid",
        (user_id, cutoff),
    ).fetchall()
    return [{"total_value": float(r["total_value"]), "recorded_at": r["recorded_at"]} for r in rows]


# --- chat_messages ---------------------------------------------------------


def insert_chat_message(
    conn: sqlite3.Connection,
    role: str,
    content: str,
    actions: dict[str, Any] | None = None,
    user_id: str = DEFAULT_USER_ID,
) -> dict:
    msg = {
        "id": _new_id(),
        "role": role,
        "content": content,
        "actions": actions,
        "created_at": utc_now_iso(),
    }
    conn.execute(
        "INSERT INTO chat_messages (id, user_id, role, content, actions, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            msg["id"],
            user_id,
            role,
            content,
            json.dumps(actions) if actions is not None else None,
            msg["created_at"],
        ),
    )
    return msg


def list_chat_messages(
    conn: sqlite3.Connection, limit: int = 50, user_id: str = DEFAULT_USER_ID
) -> list[dict]:
    """The last ``limit`` messages, oldest first, with ``actions`` decoded from JSON."""
    rows = conn.execute(
        "SELECT id, role, content, actions, created_at FROM chat_messages "
        "WHERE user_id = ? ORDER BY created_at DESC, rowid DESC LIMIT ?",
        (user_id, int(limit)),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "role": r["role"],
            "content": r["content"],
            "actions": json.loads(r["actions"]) if r["actions"] is not None else None,
            "created_at": r["created_at"],
        }
        for r in reversed(rows)
    ]
