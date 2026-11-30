"""End-to-end tests of the REST API with TestClient, a temp DB and the live simulator."""

from __future__ import annotations

import pytest

DEFAULT_TICKERS = ["AAPL", "GOOGL", "MSFT", "AMZN", "TSLA", "NVDA", "META", "JPM", "V", "NFLX"]


def assert_error(resp, status: int, code: str) -> None:
    assert resp.status_code == status, resp.text
    body = resp.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str) and body["error"]["message"]


# --- system ----------------------------------------------------------------


def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_unknown_api_path_is_json_404(client):
    assert_error(client.get("/api/nope"), 404, "not_found")


def test_method_not_allowed_shape(client):
    resp = client.put("/api/health")
    assert resp.status_code == 405
    assert resp.json()["error"]["code"] == "method_not_allowed"


# --- portfolio -------------------------------------------------------------


def test_fresh_portfolio(client):
    resp = client.get("/api/portfolio")
    assert resp.status_code == 200
    assert resp.json() == {
        "cash_balance": 10000.0,
        "positions_value": 0.0,
        "total_value": 10000.0,
        "unrealized_pnl": 0.0,
        "positions": [],
    }


def test_buy_then_sell_round_trip(client):
    resp = client.post("/api/portfolio/trade", json={"ticker": "aapl", "quantity": 3, "side": "buy"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    trade = body["trade"]
    assert set(trade) == {"id", "ticker", "side", "quantity", "price", "executed_at"}
    assert trade["ticker"] == "AAPL" and trade["side"] == "buy" and trade["quantity"] == 3
    buy_price = trade["price"]
    assert body["portfolio"]["cash_balance"] == pytest.approx(10000 - 3 * buy_price, abs=0.01)
    pos = body["portfolio"]["positions"][0]
    assert set(pos) == {
        "ticker", "quantity", "avg_cost", "current_price",
        "market_value", "unrealized_pnl", "unrealized_pnl_percent",
    }
    assert pos["ticker"] == "AAPL" and pos["quantity"] == 3
    assert pos["avg_cost"] == pytest.approx(buy_price)

    resp = client.post("/api/portfolio/trade", json={"ticker": "AAPL", "quantity": 3, "side": "sell"})
    assert resp.status_code == 200, resp.text
    sell_price = resp.json()["trade"]["price"]
    p = resp.json()["portfolio"]
    assert p["positions"] == []
    assert p["cash_balance"] == pytest.approx(10000 + 3 * (sell_price - buy_price), abs=0.01)


def test_trade_on_unwatched_ticker_tracks_it_while_held(client):
    resp = client.post("/api/portfolio/trade", json={"ticker": "PYPL", "quantity": 1, "side": "buy"})
    assert resp.status_code == 200, resp.text
    tracker = client.app.state.tracker
    assert "PYPL" in tracker.tracked
    client.post("/api/portfolio/trade", json={"ticker": "PYPL", "quantity": 1, "side": "sell"})
    assert "PYPL" not in tracker.tracked


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        ({"ticker": "AAPL", "quantity": 1, "side": "short"}, 400, "invalid_side"),
        ({"ticker": "AAPL", "quantity": 0, "side": "buy"}, 400, "invalid_quantity"),
        ({"ticker": "AAPL", "quantity": -2, "side": "buy"}, 400, "invalid_quantity"),
        ({"ticker": "AAPL", "quantity": "lots", "side": "buy"}, 400, "invalid_quantity"),
        ({"ticker": "1BAD", "quantity": 1, "side": "buy"}, 400, "invalid_ticker"),
        ({"ticker": "AAPL", "quantity": 1_000_000, "side": "buy"}, 400, "insufficient_cash"),
        ({"ticker": "AAPL", "quantity": 1, "side": "sell"}, 400, "insufficient_shares"),
        ({"ticker": "AAPL", "side": "buy"}, 400, "invalid_request"),
        ({}, 400, "invalid_request"),
    ],
)
def test_trade_errors(client, body, status, code):
    resp = client.post("/api/portfolio/trade", json=body)
    assert_error(resp, status, code)
    assert client.get("/api/portfolio").json()["cash_balance"] == 10000.0


def test_trade_malformed_json(client):
    resp = client.post(
        "/api/portfolio/trade", content=b"{not json", headers={"Content-Type": "application/json"}
    )
    assert_error(resp, 400, "invalid_request")


def test_trade_price_unavailable(client):
    # Simulate Massive mode: a ticker that never gets a price.
    source = client.app.state.source
    cache = client.app.state.price_cache
    original = source.add_ticker

    async def add_without_price(ticker):
        await original(ticker)
        cache.remove(ticker)

    source.add_ticker = add_without_price
    resp = client.post("/api/portfolio/trade", json={"ticker": "NOPE", "quantity": 1, "side": "buy"})
    assert_error(resp, 409, "price_unavailable")
    assert "NOPE" not in client.app.state.tracker.tracked


def test_history(client):
    resp = client.get("/api/portfolio/history")
    assert resp.status_code == 200
    snaps = resp.json()["snapshots"]
    assert len(snaps) >= 1  # startup snapshot
    assert snaps[0]["total_value"] == 10000.0
    assert snaps[0]["recorded_at"].endswith("Z")

    client.post("/api/portfolio/trade", json={"ticker": "AAPL", "quantity": 1, "side": "buy"})
    snaps2 = client.get("/api/portfolio/history").json()["snapshots"]
    assert len(snaps2) == len(snaps) + 1
    times = [s["recorded_at"] for s in snaps2]
    assert times == sorted(times)


def test_history_hours_param(client):
    assert client.get("/api/portfolio/history?hours=1").status_code == 200
    assert client.get("/api/portfolio/history?hours=1000").status_code == 200  # clamped to 168
    assert_error(client.get("/api/portfolio/history?hours=0"), 400, "invalid_request")
    assert_error(client.get("/api/portfolio/history?hours=abc"), 400, "invalid_request")


# --- watchlist -------------------------------------------------------------


def test_default_watchlist(client):
    resp = client.get("/api/watchlist")
    assert resp.status_code == 200
    tickers = resp.json()["tickers"]
    assert [t["ticker"] for t in tickers] == DEFAULT_TICKERS
    for t in tickers:
        assert set(t) == {"ticker", "price", "session_open", "daily_change_percent", "added_at"}
        assert t["price"] > 0
        assert t["session_open"] > 0


def test_add_and_remove_watchlist(client):
    resp = client.post("/api/watchlist", json={"ticker": " pypl "})
    assert resp.status_code == 201, resp.text
    entry = resp.json()
    assert entry["ticker"] == "PYPL"
    assert entry["price"] is not None  # simulator prices new tickers immediately
    assert "PYPL" in client.app.state.tracker.tracked
    assert "PYPL" in [t["ticker"] for t in client.get("/api/watchlist").json()["tickers"]]

    assert_error(client.post("/api/watchlist", json={"ticker": "PYPL"}), 409, "already_exists")

    resp = client.delete("/api/watchlist/pypl")
    assert resp.status_code == 204
    assert resp.content == b""
    assert "PYPL" not in client.app.state.tracker.tracked
    assert "PYPL" not in [t["ticker"] for t in client.get("/api/watchlist").json()["tickers"]]

    assert_error(client.delete("/api/watchlist/PYPL"), 404, "not_found")


def test_remove_held_ticker_keeps_tracking(client):
    client.post("/api/portfolio/trade", json={"ticker": "AAPL", "quantity": 1, "side": "buy"})
    assert client.delete("/api/watchlist/AAPL").status_code == 204
    assert "AAPL" in client.app.state.tracker.tracked
    pos = client.get("/api/portfolio").json()["positions"][0]
    assert pos["current_price"] > 0


def test_watchlist_errors(client):
    assert_error(client.post("/api/watchlist", json={"ticker": "12$"}), 400, "invalid_ticker")
    assert_error(client.post("/api/watchlist", json={}), 400, "invalid_request")
    assert_error(client.delete("/api/watchlist/bad!"), 400, "invalid_ticker")


# --- SSE -------------------------------------------------------------------


def test_sse_router_is_mounted(client):
    paths = {getattr(r, "path", None) for r in client.app.routes}
    assert "/api/stream/prices" in paths
