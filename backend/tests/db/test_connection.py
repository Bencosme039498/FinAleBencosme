"""Tests for app.db.connection: path resolution, init and seeding."""

from pathlib import Path

import pytest

from app import db
from app.db import connection


def test_get_db_path_uses_env(monkeypatch, tmp_path):
    target = tmp_path / "nested" / "dir" / "x.db"
    monkeypatch.setenv("DB_PATH", str(target))
    path = db.get_db_path()
    assert path == target.resolve()
    assert path.parent.is_dir()


def test_get_db_path_default_is_project_root(monkeypatch):
    monkeypatch.delenv("DB_PATH", raising=False)
    path = db.get_db_path()
    project_root = Path(__file__).resolve().parents[3]
    assert path == project_root / "db" / "finally.db"


def test_get_db_path_empty_env_falls_back(monkeypatch):
    monkeypatch.setenv("DB_PATH", "  ")
    assert db.get_db_path() == connection.PROJECT_ROOT / "db" / "finally.db"


def test_get_db_path_not_cwd_relative(monkeypatch, tmp_path):
    monkeypatch.delenv("DB_PATH", raising=False)
    monkeypatch.chdir(tmp_path)
    assert not str(db.get_db_path()).startswith(str(tmp_path))


def test_init_db_uses_env_path(monkeypatch, tmp_path):
    target = tmp_path / "env.db"
    monkeypatch.setenv("DB_PATH", str(target))
    db.init_db()
    assert target.exists()
    conn = db.get_connection()
    try:
        assert db.get_cash(conn) == 10000.0
    finally:
        conn.close()


def test_init_creates_all_tables(conn):
    names = {
        r["name"]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    assert {
        "users_profile",
        "watchlist",
        "positions",
        "trades",
        "portfolio_snapshots",
        "chat_messages",
    } <= names


def test_seed_default_user_and_watchlist(conn):
    assert db.get_cash(conn) == 10000.0
    tickers = [w["ticker"] for w in db.list_watchlist(conn)]
    assert tickers == db.DEFAULT_WATCHLIST
    assert len(tickers) == 10


def test_init_is_idempotent(db_path):
    db.init_db(db_path)
    db.init_db(db_path)
    conn = db.get_connection(db_path)
    try:
        assert len(db.list_watchlist(conn)) == 10
        count = conn.execute("SELECT COUNT(*) FROM users_profile").fetchone()[0]
        assert count == 1
    finally:
        conn.close()


def test_init_does_not_reseed_removed_tickers_or_reset_cash(db_path):
    conn = db.get_connection(db_path)
    with conn:
        db.remove_watchlist(conn, "AAPL")
        db.set_cash(conn, 1234.5)
    conn.close()

    db.init_db(db_path)
    conn = db.get_connection(db_path)
    try:
        tickers = [w["ticker"] for w in db.list_watchlist(conn)]
        assert "AAPL" not in tickers
        assert len(tickers) == 9
        assert db.get_cash(conn) == 1234.5
    finally:
        conn.close()


def test_init_recreates_missing_tables(db_path):
    conn = db.get_connection(db_path)
    conn.execute("DROP TABLE chat_messages")
    conn.commit()
    conn.close()

    db.init_db(db_path)
    conn = db.get_connection(db_path)
    try:
        assert db.list_chat_messages(conn, 10) == []
    finally:
        conn.close()


def test_connection_row_factory_and_foreign_keys(conn):
    assert conn.row_factory is not None
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_foreign_key_enforced(conn):
    import sqlite3

    with pytest.raises(sqlite3.IntegrityError):
        with conn:
            db.add_watchlist(conn, "AAPL", user_id="ghost")


def test_timestamp_format():
    ts = db.utc_now_iso()
    assert ts.endswith("Z")
    assert len(ts) == len("2026-11-30T12:00:00.000000Z")
