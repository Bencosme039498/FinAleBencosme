"""handle_chat end to end against the real app.db and app.services modules."""

import json
from unittest.mock import AsyncMock

import litellm
import pytest

from app import db
from app.llm import LLMError, LLMNotConfiguredError, handle_chat
from app.llm.client import EXTRA_BODY, MODEL
from app.services import portfolio as portfolio_service
from app.services import watchlist as watchlist_service

from .conftest import fake_completion


def _llm_json(message="ok", trades=(), watchlist_changes=()):
    return json.dumps(
        {"message": message, "trades": list(trades), "watchlist_changes": list(watchlist_changes)}
    )


def _stored(conn):
    return db.list_chat_messages(conn, 50)


# --- configuration -----------------------------------------------------------


async def test_not_configured_raises_and_stores_nothing(conn, cache, tracker, monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "false")
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    with pytest.raises(LLMNotConfiguredError):
        await handle_chat(conn, cache, tracker, "hello")
    assert _stored(conn) == []


# --- mock mode ---------------------------------------------------------------


async def test_mock_default_response_shape_and_storage(conn, cache, tracker, mock_env):
    resp = await handle_chat(conn, cache, tracker, "hello")
    assert resp["role"] == "assistant"
    assert resp["message"] == "Mock response: I received your message."
    assert resp["actions"] == {"trades": [], "watchlist_changes": []}
    assert resp["id"] and resp["created_at"].endswith("Z")

    stored = _stored(conn)
    assert [(m["role"], m["content"]) for m in stored] == [
        ("user", "hello"),
        ("assistant", "Mock response: I received your message."),
    ]
    assert stored[0]["actions"] is None
    assert stored[1]["actions"] == resp["actions"]
    assert stored[1]["id"] == resp["id"]


async def test_mock_buy_executes_real_trade(conn, cache, tracker, mock_env):
    resp = await handle_chat(conn, cache, tracker, "Buy 5 NVDA")
    assert resp["message"] == "Buying 5 NVDA."
    assert resp["actions"]["trades"] == [
        {
            "ticker": "NVDA",
            "side": "buy",
            "quantity": 5.0,
            "status": "executed",
            "price": 100.0,
            "error": None,
        }
    ]
    assert db.get_cash(conn) == pytest.approx(10000 - 500)
    assert db.get_position(conn, "NVDA")["quantity"] == 5
    assert ("hold", "NVDA") in tracker.calls


async def test_mock_sell_without_shares_appends_failure_note(conn, cache, tracker, mock_env):
    resp = await handle_chat(conn, cache, tracker, "sell 100 TSLA")
    assert resp["message"] == (
        "Selling 100 TSLA.\n\n⚠️ Could not sell 100 TSLA: insufficient_shares (you hold 0)."
    )
    trade = resp["actions"]["trades"][0]
    assert trade["status"] == "failed" and trade["price"] is None
    assert trade["error"]["code"] == "insufficient_shares"
    assert ("release", "TSLA") in tracker.calls
    assert _stored(conn)[-1]["content"] == resp["message"]


async def test_mock_buy_insufficient_cash_note(conn, cache, tracker, mock_env):
    resp = await handle_chat(conn, cache, tracker, "buy 1000 AAPL")
    assert resp["message"].endswith(
        "⚠️ Could not buy 1000 AAPL: insufficient_cash (you have $10,000.00)."
    )


async def test_mock_buy_without_price(conn, cache, tracker, mock_env):
    resp = await handle_chat(conn, cache, tracker, "buy 1 ZZZZ")
    assert resp["actions"]["trades"][0]["error"]["code"] == "price_unavailable"
    assert resp["message"].endswith("⚠️ Could not buy 1 ZZZZ: price_unavailable.")


async def test_mock_watchlist_add_and_duplicate(conn, cache, tracker, mock_env):
    resp = await handle_chat(conn, cache, tracker, "watch PYPL")
    assert resp["message"] == "Adding PYPL to your watchlist."
    assert resp["actions"]["watchlist_changes"] == [
        {"ticker": "PYPL", "action": "add", "status": "applied", "error": None}
    ]
    assert "PYPL" in [w["ticker"] for w in db.list_watchlist(conn)]

    resp = await handle_chat(conn, cache, tracker, "add PYPL")
    change = resp["actions"]["watchlist_changes"][0]
    assert change["status"] == "failed" and change["error"]["code"] == "already_exists"
    assert resp["message"].endswith("⚠️ Could not add PYPL to your watchlist: already_exists.")


async def test_mock_watchlist_remove_missing(conn, cache, tracker, mock_env):
    resp = await handle_chat(conn, cache, tracker, "remove PYPL")
    assert resp["actions"]["watchlist_changes"][0]["error"]["code"] == "not_found"
    assert resp["message"].endswith("⚠️ Could not remove PYPL from your watchlist: not_found.")


# --- real-LLM path (litellm patched) -------------------------------------------


async def test_llm_call_parameters_and_context(conn, cache, tracker, live_env, monkeypatch):
    mock = AsyncMock(return_value=fake_completion(_llm_json("Your portfolio is all cash.")))
    monkeypatch.setattr(litellm, "acompletion", mock)

    resp = await handle_chat(conn, cache, tracker, "How am I doing?")
    assert resp["message"] == "Your portfolio is all cash."
    mock.assert_awaited_once()
    kwargs = mock.await_args.kwargs
    assert kwargs["model"] == MODEL
    assert kwargs["extra_body"] == EXTRA_BODY
    assert kwargs["reasoning_effort"] == "low"
    assert kwargs["response_format"]["json_schema"]["strict"] is True
    messages = kwargs["messages"]
    assert messages[0]["role"] == "system" and "FinAle Bencosme" in messages[0]["content"]
    assert "Cash: $10,000.00" in messages[1]["content"]
    assert "AAPL: $190.00" in messages[1]["content"]  # watchlist with live price
    assert messages[-1] == {"role": "user", "content": "How am I doing?"}


async def test_history_is_last_20_prior_messages_with_actions(
    conn, cache, tracker, live_env, monkeypatch
):
    with conn:
        for i in range(12):
            db.insert_chat_message(conn, "user", f"u{i}", None)
            db.insert_chat_message(
                conn,
                "assistant",
                f"a{i}",
                {
                    "trades": [
                        {
                            "ticker": "AAPL",
                            "side": "buy",
                            "quantity": 1,
                            "status": "executed",
                            "price": 1.0,
                            "error": None,
                        }
                    ],
                    "watchlist_changes": [],
                },
            )
    mock = AsyncMock(return_value=fake_completion(_llm_json("ok")))
    monkeypatch.setattr(litellm, "acompletion", mock)

    await handle_chat(conn, cache, tracker, "new question")
    messages = mock.await_args.kwargs["messages"]
    history = messages[2:-1]
    assert len(history) == 20
    assert history[0] == {"role": "user", "content": "u2"}
    assert history[-1]["content"].startswith("a11\n\n[Action results: ")
    assert '"status":"executed"' in history[-1]["content"]
    assert messages[-1]["content"] == "new question"
    assert sum(m["content"] == "new question" for m in messages) == 1


async def test_llm_actions_execute_watchlist_first_then_trades_in_order(
    conn, cache, tracker, live_env, monkeypatch
):
    order = []
    real_trade = portfolio_service.execute_trade
    real_add = watchlist_service.add_to_watchlist
    real_remove = watchlist_service.remove_from_watchlist

    async def trade(conn_, cache_, tracker_, ticker, side, quantity, user_id="default"):
        order.append(("trade", side, ticker))
        return await real_trade(conn_, cache_, tracker_, ticker, side, quantity, user_id)

    async def add(conn_, cache_, tracker_, ticker, user_id="default"):
        order.append(("add", ticker))
        return await real_add(conn_, cache_, tracker_, ticker, user_id)

    async def remove(conn_, tracker_, ticker, user_id="default"):
        order.append(("remove", ticker))
        return await real_remove(conn_, tracker_, ticker, user_id)

    monkeypatch.setattr(portfolio_service, "execute_trade", trade)
    monkeypatch.setattr(watchlist_service, "add_to_watchlist", add)
    monkeypatch.setattr(watchlist_service, "remove_from_watchlist", remove)

    raw = _llm_json(
        "Placing an order to buy 2 AAPL, sell 1 AAPL and sell 100 TSLA.",
        trades=[
            {"ticker": "aapl", "side": "buy", "quantity": 2},
            {"ticker": "AAPL", "side": "sell", "quantity": 1},
            {"ticker": "TSLA", "side": "sell", "quantity": 100},
        ],
        watchlist_changes=[
            {"ticker": "PYPL", "action": "add"},
            {"ticker": "NFLX", "action": "remove"},
        ],
    )
    monkeypatch.setattr(litellm, "acompletion", AsyncMock(return_value=fake_completion(raw)))

    resp = await handle_chat(conn, cache, tracker, "do it")
    assert order == [
        ("add", "PYPL"),
        ("remove", "NFLX"),
        ("trade", "buy", "aapl"),
        ("trade", "sell", "AAPL"),
        ("trade", "sell", "TSLA"),
    ]
    trades = resp["actions"]["trades"]
    assert [t["status"] for t in trades] == ["executed", "executed", "failed"]
    assert trades[0]["ticker"] == "AAPL" and trades[0]["price"] == 190.0
    assert [c["status"] for c in resp["actions"]["watchlist_changes"]] == ["applied", "applied"]
    assert resp["message"] == (
        "Placing an order to buy 2 AAPL, sell 1 AAPL and sell 100 TSLA.\n\n"
        "⚠️ Could not sell 100 TSLA: insufficient_shares (you hold 0)."
    )
    assert db.get_position(conn, "AAPL")["quantity"] == 1


async def test_multiple_failure_notes_and_partial_holding(
    conn, cache, tracker, live_env, monkeypatch
):
    raw = _llm_json(
        "Placing orders.",
        trades=[
            {"ticker": "AAPL", "side": "buy", "quantity": 1.5},
            {"ticker": "AAPL", "side": "sell", "quantity": 3},
            {"ticker": "123", "side": "buy", "quantity": 1},
            {"ticker": "NVDA", "side": "buy", "quantity": 0},
        ],
    )
    monkeypatch.setattr(litellm, "acompletion", AsyncMock(return_value=fake_completion(raw)))
    resp = await handle_chat(conn, cache, tracker, "go")
    assert resp["message"].split("\n\n")[1].split("\n") == [
        "⚠️ Could not sell 3 AAPL: insufficient_shares (you hold 1.5).",
        "⚠️ Could not buy 1 123: invalid_ticker.",
        "⚠️ Could not buy 0 NVDA: invalid_quantity.",
    ]


async def test_malformed_output_becomes_message_without_actions(
    conn, cache, tracker, live_env, monkeypatch
):
    monkeypatch.setattr(
        litellm,
        "acompletion",
        AsyncMock(return_value=fake_completion("I think you should diversify.")),
    )
    resp = await handle_chat(conn, cache, tracker, "advice?")
    assert resp["message"] == "I think you should diversify."
    assert resp["actions"] == {"trades": [], "watchlist_changes": []}


async def test_schema_violation_does_not_execute_trades(
    conn, cache, tracker, live_env, monkeypatch
):
    raw = json.dumps(
        {
            "message": "Buying",
            "trades": [{"ticker": "AAPL", "side": "buy"}],
            "watchlist_changes": [],
        }
    )
    monkeypatch.setattr(litellm, "acompletion", AsyncMock(return_value=fake_completion(raw)))
    resp = await handle_chat(conn, cache, tracker, "buy")
    assert resp["message"] == "Buying"
    assert resp["actions"]["trades"] == []
    assert db.get_position(conn, "AAPL") is None


@pytest.mark.parametrize("content", [None, "", '{"trades": []}'])
async def test_unusable_output_raises_llm_error_but_stores_user_message(
    conn, cache, tracker, live_env, monkeypatch, content
):
    monkeypatch.setattr(litellm, "acompletion", AsyncMock(return_value=fake_completion(content)))
    with pytest.raises(LLMError):
        await handle_chat(conn, cache, tracker, "hi")
    assert [(m["role"], m["content"]) for m in _stored(conn)] == [("user", "hi")]


async def test_provider_failure_raises_llm_error_but_stores_user_message(
    conn, cache, tracker, live_env, monkeypatch
):
    monkeypatch.setattr(litellm, "acompletion", AsyncMock(side_effect=RuntimeError("boom")))
    with pytest.raises(LLMError):
        await handle_chat(conn, cache, tracker, "hi")
    assert [(m["role"], m["content"]) for m in _stored(conn)] == [("user", "hi")]


async def test_unexpected_service_error_is_reported_not_raised(
    conn, cache, tracker, live_env, monkeypatch
):
    async def explode(*args, **kwargs):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(portfolio_service, "execute_trade", explode)
    raw = _llm_json("Placing order.", trades=[{"ticker": "AAPL", "side": "buy", "quantity": 1}])
    monkeypatch.setattr(litellm, "acompletion", AsyncMock(return_value=fake_completion(raw)))
    resp = await handle_chat(conn, cache, tracker, "buy")
    assert resp["actions"]["trades"][0]["error"]["code"] == "internal_error"
    assert resp["message"].endswith("⚠️ Could not buy 1 AAPL: internal_error.")
