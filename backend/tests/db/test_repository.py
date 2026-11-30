"""Tests for app.db.repository."""

import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from app import db
from app.db.connection import format_ts

# --- cash ------------------------------------------------------------------


def test_get_and_set_cash(conn):
    with conn:
        db.set_cash(conn, 4321.25)
    assert db.get_cash(conn) == 4321.25


def test_cash_unknown_user(conn):
    with pytest.raises(db.NotFoundError):
        db.get_cash(conn, user_id="ghost")
    with pytest.raises(db.NotFoundError):
        db.set_cash(conn, 1.0, user_id="ghost")


# --- watchlist -------------------------------------------------------------


def test_add_watchlist_returns_entry_and_appends(conn):
    with conn:
        entry = db.add_watchlist(conn, "PYPL")
    assert entry["ticker"] == "PYPL"
    assert entry["added_at"].endswith("Z")
    items = db.list_watchlist(conn)
    assert items[-1] == entry
    assert set(items[0]) == {"ticker", "added_at"}


def test_add_watchlist_duplicate_raises(conn):
    with pytest.raises(db.AlreadyExistsError):
        db.add_watchlist(conn, "AAPL")


def test_remove_watchlist(conn):
    with conn:
        db.remove_watchlist(conn, "TSLA")
    assert "TSLA" not in [w["ticker"] for w in db.list_watchlist(conn)]


def test_remove_watchlist_missing_raises(conn):
    with pytest.raises(db.NotFoundError):
        db.remove_watchlist(conn, "ZZZZ")


def test_watchlist_ordered_by_added_at(conn):
    with conn:
        for t in ["B", "A", "C"]:
            db.add_watchlist(conn, t)
    tickers = [w["ticker"] for w in db.list_watchlist(conn)]
    assert tickers[-3:] == ["B", "A", "C"]


# --- positions -------------------------------------------------------------


def test_position_crud(conn):
    assert db.get_position(conn, "AAPL") is None
    assert db.list_positions(conn) == []

    with conn:
        db.upsert_position(conn, "AAPL", 10, 190.5)
    pos = db.get_position(conn, "AAPL")
    assert pos["ticker"] == "AAPL"
    assert pos["quantity"] == 10.0
    assert pos["avg_cost"] == 190.5
    assert pos["updated_at"].endswith("Z")

    with conn:
        db.upsert_position(conn, "AAPL", 15.5, 191.0)
    pos = db.get_position(conn, "AAPL")
    assert pos["quantity"] == 15.5
    assert pos["avg_cost"] == 191.0
    assert len(db.list_positions(conn)) == 1

    with conn:
        db.upsert_position(conn, "MSFT", 1, 400)
    assert [p["ticker"] for p in db.list_positions(conn)] == ["AAPL", "MSFT"]

    with conn:
        db.delete_position(conn, "AAPL")
    assert db.get_position(conn, "AAPL") is None
    # deleting a missing position is a no-op
    with conn:
        db.delete_position(conn, "AAPL")


def test_positions_unique_per_user(conn):
    with conn:
        db.upsert_position(conn, "AAPL", 1, 100)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO positions (id, user_id, ticker, quantity, avg_cost, updated_at) "
            "VALUES ('x', 'default', 'AAPL', 1, 1, 'now')"
        )


# --- trades ----------------------------------------------------------------


def test_insert_trade(conn):
    with conn:
        trade = db.insert_trade(conn, "NVDA", "buy", 5, 135.2)
    assert set(trade) == {"id", "ticker", "side", "quantity", "price", "executed_at"}
    assert trade["ticker"] == "NVDA"
    assert trade["side"] == "buy"
    assert trade["quantity"] == 5.0
    assert trade["price"] == 135.2
    assert trade["executed_at"].endswith("Z")
    row = conn.execute("SELECT * FROM trades WHERE id = ?", (trade["id"],)).fetchone()
    assert row["user_id"] == "default"


def test_insert_trade_rejects_bad_side(conn):
    with pytest.raises(sqlite3.IntegrityError):
        db.insert_trade(conn, "NVDA", "hold", 1, 1)


# --- transactions ----------------------------------------------------------


def test_transaction_rolls_back_on_error(conn):
    with pytest.raises(RuntimeError):
        with conn:
            db.set_cash(conn, 0.0)
            db.upsert_position(conn, "AAPL", 10, 190)
            db.insert_trade(conn, "AAPL", "buy", 10, 190)
            raise RuntimeError("boom")
    assert db.get_cash(conn) == 10000.0
    assert db.get_position(conn, "AAPL") is None
    assert conn.execute("SELECT COUNT(*) FROM trades").fetchone()[0] == 0


def test_transaction_commits_visible_to_other_connection(conn, db_path):
    with conn:
        db.set_cash(conn, 5000.0)
        db.upsert_position(conn, "AAPL", 10, 500)
        db.insert_trade(conn, "AAPL", "buy", 10, 500)
    other = db.get_connection(db_path)
    try:
        assert db.get_cash(other) == 5000.0
        assert db.get_position(other, "AAPL")["quantity"] == 10
    finally:
        other.close()


# --- snapshots -------------------------------------------------------------


def test_snapshots_ascending(conn):
    with conn:
        for v in [10000.0, 10010.0, 9990.0]:
            db.insert_snapshot(conn, v)
    snaps = db.list_snapshots(conn, 24)
    assert [s["total_value"] for s in snaps] == [10000.0, 10010.0, 9990.0]
    assert set(snaps[0]) == {"total_value", "recorded_at"}
    assert snaps[0]["recorded_at"] <= snaps[1]["recorded_at"] <= snaps[2]["recorded_at"]


def test_snapshots_hours_filter(conn):
    now = datetime.now(UTC)
    rows = [
        ("old", now - timedelta(hours=30), 1.0),
        ("mid", now - timedelta(hours=5), 2.0),
        ("new", now - timedelta(minutes=10), 3.0),
    ]
    with conn:
        for id_, ts, val in rows:
            conn.execute(
                "INSERT INTO portfolio_snapshots (id, user_id, total_value, recorded_at) "
                "VALUES (?, 'default', ?, ?)",
                (id_, val, format_ts(ts)),
            )
    assert [s["total_value"] for s in db.list_snapshots(conn, 24)] == [2.0, 3.0]
    assert [s["total_value"] for s in db.list_snapshots(conn, 1)] == [3.0]
    assert [s["total_value"] for s in db.list_snapshots(conn, 168)] == [1.0, 2.0, 3.0]
    assert [s["total_value"] for s in db.list_snapshots(conn, 0.5)] == [3.0]


def test_snapshots_scoped_to_user(conn):
    with conn:
        conn.execute(
            "INSERT INTO users_profile (id, cash_balance, created_at) VALUES ('other', 1, 'x')"
        )
        db.insert_snapshot(conn, 1.0, user_id="other")
        db.insert_snapshot(conn, 2.0)
    assert [s["total_value"] for s in db.list_snapshots(conn, 24)] == [2.0]
    assert [s["total_value"] for s in db.list_snapshots(conn, 24, user_id="other")] == [1.0]


# --- chat ------------------------------------------------------------------


def test_chat_insert_and_decode_actions(conn):
    actions = {
        "trades": [{"ticker": "NVDA", "side": "buy", "quantity": 5, "status": "executed",
                    "price": 135.2, "error": None}],
        "watchlist_changes": [],
    }
    with conn:
        user = db.insert_chat_message(conn, "user", "Buy 5 NVDA", None)
        asst = db.insert_chat_message(conn, "assistant", "Buying 5 NVDA.", actions)
    assert set(user) == {"id", "role", "content", "actions", "created_at"}
    assert user["actions"] is None
    assert asst["actions"] == actions

    msgs = db.list_chat_messages(conn, 50)
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[0]["actions"] is None
    assert msgs[1]["actions"] == actions
    assert msgs[1] == asst
    raw = conn.execute("SELECT actions FROM chat_messages WHERE id = ?", (asst["id"],)).fetchone()
    assert isinstance(raw[0], str)


def test_chat_limit_returns_last_n_ascending(conn):
    with conn:
        for i in range(30):
            db.insert_chat_message(conn, "user" if i % 2 == 0 else "assistant", f"m{i}", None)
    msgs = db.list_chat_messages(conn, 20)
    assert [m["content"] for m in msgs] == [f"m{i}" for i in range(10, 30)]
    assert len(db.list_chat_messages(conn, 50)) == 30


def test_chat_rejects_bad_role(conn):
    with pytest.raises(sqlite3.IntegrityError):
        db.insert_chat_message(conn, "system", "nope", None)


def test_chat_empty(conn):
    assert db.list_chat_messages(conn, 50) == []
