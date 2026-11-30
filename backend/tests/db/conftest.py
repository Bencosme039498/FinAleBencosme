"""Fixtures for database tests: a fresh, initialized SQLite file per test."""

import pytest

from app import db


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "test.db"
    db.init_db(path)
    return path


@pytest.fixture
def conn(db_path):
    c = db.get_connection(db_path)
    yield c
    c.close()
