"""Ticker normalization and validation shared by all market data code."""

from __future__ import annotations

import re

TICKER_PATTERN = re.compile(r"^[A-Z][A-Z.]{0,9}$")


class InvalidTickerError(ValueError):
    """Raised when a ticker symbol is not well-formed."""


def normalize_ticker(ticker: str) -> str:
    """Trim and uppercase a ticker symbol (no validation)."""
    return ticker.strip().upper()


def validate_ticker(ticker: str) -> str:
    """Normalize a ticker and check it is well-formed. Returns the normalized symbol.

    Raises InvalidTickerError for anything that does not match TICKER_PATTERN.
    """
    if not isinstance(ticker, str):
        raise InvalidTickerError("Ticker must be a string")
    normalized = normalize_ticker(ticker)
    if not TICKER_PATTERN.match(normalized):
        raise InvalidTickerError(f"Invalid ticker symbol: {ticker!r}")
    return normalized
