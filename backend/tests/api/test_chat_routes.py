"""Chat route tests: error mapping with a stubbed handle_chat, and a mock-LLM round trip."""

from __future__ import annotations

import pytest

import app.llm
from app.llm import LLMError, LLMNotConfiguredError


@pytest.fixture
def fake_handle_chat(monkeypatch):
    """Replace app.llm.handle_chat with a stub whose behavior each test sets."""
    holder: dict = {}

    def handle_chat(conn, cache, tracker, message, user_id="default"):
        return holder["impl"](message)

    monkeypatch.setattr(app.llm, "handle_chat", handle_chat)
    return holder


def test_chat_history_empty(client):
    resp = client.get("/api/chat")
    assert resp.status_code == 200
    assert resp.json() == {"messages": []}


def test_chat_blank_message(client):
    for body in ({"message": ""}, {"message": "   "}, {}):
        resp = client.post("/api/chat", json=body)
        assert resp.status_code == 400
        assert resp.json()["error"]["code"] == "invalid_request"


def test_chat_not_configured_maps_to_503(client, fake_handle_chat):
    def impl(_):
        raise LLMNotConfiguredError()

    fake_handle_chat["impl"] = impl
    resp = client.post("/api/chat", json={"message": "hi"})
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "llm_not_configured"
    assert "OPENROUTER_API_KEY" in resp.json()["error"]["message"]


def test_chat_llm_error_maps_to_502(client, fake_handle_chat):
    def impl(_):
        raise LLMError("provider down")

    fake_handle_chat["impl"] = impl
    resp = client.post("/api/chat", json={"message": "hi"})
    assert resp.status_code == 502
    assert resp.json()["error"] == {"code": "llm_error", "message": "provider down"}


def test_chat_async_handler_result_passed_through(client, fake_handle_chat):
    async def impl(message):
        return {"id": "x", "role": "assistant", "message": message, "actions": None,
                "created_at": "2026-01-01T00:00:00Z"}

    fake_handle_chat["impl"] = impl
    resp = client.post("/api/chat", json={"message": "echo"})
    assert resp.status_code == 200
    assert resp.json()["message"] == "echo"


# --- real mock-LLM round trip ---------------------------------------------------


def test_chat_mock_buy_round_trip(client):
    resp = client.post("/api/chat", json={"message": "buy 2 NVDA"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["role"] == "assistant"
    assert set(body) >= {"id", "role", "message", "actions", "created_at"}
    trades = body["actions"]["trades"]
    assert trades[0]["ticker"] == "NVDA" and trades[0]["status"] == "executed"
    positions = client.get("/api/portfolio").json()["positions"]
    assert any(p["ticker"] == "NVDA" and p["quantity"] == 2 for p in positions)

    history = client.get("/api/chat").json()["messages"]
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[0]["message"] == "buy 2 NVDA" and history[0]["actions"] is None
    assert history[1]["actions"]["trades"][0]["status"] == "executed"


def test_chat_mock_failed_trade_note(client):
    resp = client.post("/api/chat", json={"message": "sell 100 TSLA"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    trade = body["actions"]["trades"][0]
    assert trade["status"] == "failed"
    assert trade["error"]["code"] == "insufficient_shares"
    assert "insufficient_shares" in body["message"]


def test_chat_mock_watchlist_add(client):
    resp = client.post("/api/chat", json={"message": "watch PYPL"})
    assert resp.status_code == 200, resp.text
    change = resp.json()["actions"]["watchlist_changes"][0]
    assert change["ticker"] == "PYPL" and change["status"] == "applied"
    assert "PYPL" in [t["ticker"] for t in client.get("/api/watchlist").json()["tickers"]]
