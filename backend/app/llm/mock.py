"""Deterministic mock LLM (LLM_MOCK=true), exactly the rule table in PLAN §9."""

from __future__ import annotations

import re

from .schema import ChatResponse, TradeRequest, WatchlistChangeRequest

_QTY = r"(\d+(?:\.\d+)?|\.\d+)"
_TICKER = r"([A-Za-z][A-Za-z.]*)"

_BUY = re.compile(rf"\bbuy\s+{_QTY}\s+{_TICKER}", re.IGNORECASE)
_SELL = re.compile(rf"\bsell\s+{_QTY}\s+{_TICKER}", re.IGNORECASE)
_ADD = re.compile(rf"\b(?:watch|add)\s+{_TICKER}", re.IGNORECASE)
_REMOVE = re.compile(rf"\b(?:unwatch|remove)\s+{_TICKER}", re.IGNORECASE)

DEFAULT_MESSAGE = "Mock response: I received your message."


def _ticker(raw: str) -> str:
    # A sentence-ending period ("buy 5 AAPL.") is punctuation, not part of the symbol.
    return raw.rstrip(".").upper()


def _qty_text(raw: str) -> str:
    value = float(raw)
    return str(int(value)) if value.is_integer() else f"{value:g}"


def mock_response(user_message: str) -> ChatResponse:
    """Apply the mock rules (case-insensitive, first match wins)."""
    if m := _BUY.search(user_message):
        qty, ticker = m.group(1), _ticker(m.group(2))
        return ChatResponse(
            message=f"Buying {_qty_text(qty)} {ticker}.",
            trades=[TradeRequest(ticker=ticker, side="buy", quantity=float(qty))],
            watchlist_changes=[],
        )
    if m := _SELL.search(user_message):
        qty, ticker = m.group(1), _ticker(m.group(2))
        return ChatResponse(
            message=f"Selling {_qty_text(qty)} {ticker}.",
            trades=[TradeRequest(ticker=ticker, side="sell", quantity=float(qty))],
            watchlist_changes=[],
        )
    if m := _ADD.search(user_message):
        ticker = _ticker(m.group(1))
        return ChatResponse(
            message=f"Adding {ticker} to your watchlist.",
            trades=[],
            watchlist_changes=[WatchlistChangeRequest(ticker=ticker, action="add")],
        )
    if m := _REMOVE.search(user_message):
        ticker = _ticker(m.group(1))
        return ChatResponse(
            message=f"Removing {ticker} from your watchlist.",
            trades=[],
            watchlist_changes=[WatchlistChangeRequest(ticker=ticker, action="remove")],
        )
    return ChatResponse(message=DEFAULT_MESSAGE, trades=[], watchlist_changes=[])
