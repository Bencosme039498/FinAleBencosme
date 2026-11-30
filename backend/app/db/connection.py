"""SQLite connection management, schema creation and seeding."""

from __future__ import annotations

import os
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path

# backend/app/db/connection.py -> parents[2] = backend/, parents[3] = project root
_BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = _BACKEND_DIR.parent
SCHEMA_PATH = _BACKEND_DIR / "db" / "schema.sql"

DEFAULT_USER_ID = "default"
DEFAULT_CASH = 10000.0
DEFAULT_WATCHLIST = ["AAPL", "GOOGL", "MSFT", "AMZN", "TSLA", "NVDA", "META", "JPM", "V", "NFLX"]


def utc_now_iso() -> str:
    """Current UTC time as ISO 8601 with microseconds and a trailing 'Z'."""
    return format_ts(datetime.now(UTC))


def format_ts(dt: datetime) -> str:
    """Format an aware datetime as a fixed-width ISO 8601 UTC string ending in 'Z'."""
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def get_db_path() -> Path:
    """DB_PATH env var if set, else <project root>/db/finally.db (never CWD-relative)."""
    env = os.environ.get("DB_PATH", "").strip()
    path = Path(env).expanduser() if env else PROJECT_ROOT / "db" / "finally.db"
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def get_connection(path: Path | None = None) -> sqlite3.Connection:
    """Open a connection with row_factory=sqlite3.Row and foreign keys enabled."""
    if path is None:
        path = get_db_path()
    else:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(path: Path | None = None) -> None:
    """Create the schema and seed default data if absent. Idempotent.

    The default watchlist is seeded only when the default user row is newly
    created, so tickers a user removed are not re-added on restart.
    """
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    conn = get_connection(path)
    try:
        conn.executescript(schema)
        with conn:
            now = utc_now_iso()
            cur = conn.execute(
                "INSERT OR IGNORE INTO users_profile (id, cash_balance, created_at) VALUES (?, ?, ?)",
                (DEFAULT_USER_ID, DEFAULT_CASH, now),
            )
            if cur.rowcount == 1:
                conn.executemany(
                    "INSERT OR IGNORE INTO watchlist (id, user_id, ticker, added_at) "
                    "VALUES (?, ?, ?, ?)",
                    [
                        (str(uuid.uuid4()), DEFAULT_USER_ID, ticker, now)
                        for ticker in DEFAULT_WATCHLIST
                    ],
                )
    finally:
        conn.close()
