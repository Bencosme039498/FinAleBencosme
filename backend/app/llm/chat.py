"""The chat flow behind POST /api/chat (PLAN §9)."""

from __future__ import annotations

import inspect
import logging

from app import config
from app.market.tickers import InvalidTickerError, normalize_ticker, validate_ticker

from . import client
from .errors import LLMError, LLMNotConfiguredError
from .mock import mock_response
from .prompt import HISTORY_LIMIT, build_messages, build_portfolio_context
from .schema import ChatResponse, parse_llm_output

logger = logging.getLogger(__name__)


async def _await(result):
    return await result if inspect.isawaitable(result) else result


def _error_info(exc: Exception) -> dict:
    code = getattr(exc, "code", None)
    message = getattr(exc, "message", None)
    if isinstance(code, str) and code:
        return {"code": code, "message": str(message or exc)}
    if isinstance(exc, InvalidTickerError):
        return {"code": "invalid_ticker", "message": str(exc)}
    logger.exception("Unexpected error executing chat action", exc_info=exc)
    return {"code": "internal_error", "message": "Unexpected error"}


def _display_ticker(raw: str) -> str:
    try:
        return validate_ticker(raw)
    except InvalidTickerError:
        return normalize_ticker(raw) if isinstance(raw, str) else str(raw)


def _qty(value) -> str:
    value = float(value)
    return str(int(value)) if value.is_integer() else f"{value:.4f}".rstrip("0").rstrip(".")


def _trade_failure_note(conn, user_id: str, trade: dict) -> str:
    code = trade["error"]["code"]
    detail = ""
    try:
        if code == "insufficient_shares":
            from app.db import get_position

            pos = get_position(conn, trade["ticker"], user_id)
            detail = f" (you hold {_qty(pos['quantity'] if pos else 0)})"
        elif code == "insufficient_cash":
            from app.db import get_cash

            detail = f" (you have ${get_cash(conn, user_id):,.2f})"
    except Exception:  # the note is best-effort; never fail the chat over it
        detail = ""
    return (
        f"⚠️ Could not {trade['side']} {_qty(trade['quantity'])} {trade['ticker']}: {code}{detail}."
    )


def _watchlist_failure_note(change: dict) -> str:
    code = change["error"]["code"]
    if change["action"] == "add":
        return f"⚠️ Could not add {change['ticker']} to your watchlist: {code}."
    return f"⚠️ Could not remove {change['ticker']} from your watchlist: {code}."


async def _apply_watchlist_change(conn, cache, tracker, change, user_id: str) -> dict:
    from app.services import watchlist as watchlist_service

    action = change.action.value
    result = {
        "ticker": _display_ticker(change.ticker),
        "action": action,
        "status": "applied",
        "error": None,
    }
    try:
        if action == "add":
            entry = await _await(
                watchlist_service.add_to_watchlist(conn, cache, tracker, change.ticker, user_id)
            )
            if isinstance(entry, dict) and entry.get("ticker"):
                result["ticker"] = entry["ticker"]
        else:
            await _await(
                watchlist_service.remove_from_watchlist(conn, tracker, change.ticker, user_id)
            )
    except Exception as exc:
        result["status"] = "failed"
        result["error"] = _error_info(exc)
    return result


async def _apply_trade(conn, cache, tracker, trade, user_id: str) -> dict:
    from app.services import portfolio as portfolio_service

    result = {
        "ticker": _display_ticker(trade.ticker),
        "side": trade.side.value,
        "quantity": trade.quantity,
        "status": "executed",
        "price": None,
        "error": None,
    }
    try:
        executed = await _await(
            portfolio_service.execute_trade(
                conn, cache, tracker, trade.ticker, trade.side.value, trade.quantity, user_id
            )
        )
        result["ticker"] = executed.get("ticker", result["ticker"])
        result["quantity"] = executed.get("quantity", result["quantity"])
        result["price"] = executed.get("price")
    except Exception as exc:
        result["status"] = "failed"
        result["error"] = _error_info(exc)
    return result


async def execute_actions(
    conn, cache, tracker, response: ChatResponse, user_id: str = "default"
) -> tuple[dict, list[str]]:
    """Run watchlist changes first, then trades, in order. Returns (actions, failure notes)."""
    actions: dict = {"trades": [], "watchlist_changes": []}
    notes: list[str] = []
    for change in response.watchlist_changes:
        result = await _apply_watchlist_change(conn, cache, tracker, change, user_id)
        actions["watchlist_changes"].append(result)
        if result["status"] == "failed":
            notes.append(_watchlist_failure_note(result))
    for trade in response.trades:
        result = await _apply_trade(conn, cache, tracker, trade, user_id)
        actions["trades"].append(result)
        if result["status"] == "failed":
            notes.append(_trade_failure_note(conn, user_id, result))
    return actions, notes


def _build_llm_messages(conn, cache, history: list[dict], message: str, user_id: str):
    from app.services.portfolio import get_portfolio
    from app.services.watchlist import list_watchlist_with_prices

    context = build_portfolio_context(
        get_portfolio(conn, cache, user_id), list_watchlist_with_prices(conn, cache, user_id)
    )
    return build_messages(context, history, message)


def _store(conn, role: str, content: str, actions: dict | None, user_id: str) -> dict:
    from app.db import insert_chat_message

    with conn:
        return insert_chat_message(conn, role, content, actions, user_id)


async def handle_chat(conn, cache, tracker, message: str, user_id: str = "default") -> dict:
    """Full PLAN §9 chat flow; returns the POST /api/chat response dict.

    Raises LLMNotConfiguredError (nothing stored) or LLMError (user message stored).
    """
    from app.db import list_chat_messages

    use_mock = config.llm_mock_enabled()
    if not use_mock and config.openrouter_api_key() is None:
        raise LLMNotConfiguredError()

    # History is read before the new message is stored, so it holds only prior turns.
    history = list_chat_messages(conn, HISTORY_LIMIT, user_id)
    _store(conn, "user", message, None, user_id)

    if use_mock:
        response = mock_response(message)
    else:
        llm_messages = _build_llm_messages(conn, cache, history, message, user_id)
        raw = await client.call_llm(llm_messages)
        response = parse_llm_output(raw)
        if response is None:
            raise LLMError("The AI assistant returned an empty or unusable response")

    actions, notes = await execute_actions(conn, cache, tracker, response, user_id)
    text = response.message
    if notes:
        text = (text + "\n\n" if text else "") + "\n".join(notes)

    stored = _store(conn, "assistant", text, actions, user_id)
    return {
        "id": stored["id"],
        "role": "assistant",
        "message": stored["content"],
        "actions": stored["actions"],
        "created_at": stored["created_at"],
    }
