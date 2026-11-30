"""Application configuration.

Importing this module loads ``.env`` from the project root (if present) with
``override=False``, so real environment variables always win. Helpers read the
environment at call time, so tests can change variables with ``monkeypatch``.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
STATIC_DIR = BACKEND_DIR / "static"

load_dotenv(PROJECT_ROOT / ".env", override=False)

DEFAULT_USER_ID = "default"
SNAPSHOT_INTERVAL_SECONDS = 30.0


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def llm_mock_enabled() -> bool:
    """True when LLM_MOCK is "true" (case-insensitive)."""
    return _env("LLM_MOCK").lower() == "true"


def openrouter_api_key() -> str | None:
    """The OpenRouter API key, or None if unset/empty."""
    return _env("OPENROUTER_API_KEY") or None


def massive_api_key() -> str | None:
    """The Massive (Polygon.io) API key, or None if unset/empty."""
    return _env("MASSIVE_API_KEY") or None


def llm_configured() -> bool:
    """True when chat can run: mock mode, or an OpenRouter key is present."""
    return llm_mock_enabled() or openrouter_api_key() is not None
