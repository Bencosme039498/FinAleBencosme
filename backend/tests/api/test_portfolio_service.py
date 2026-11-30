"""Deterministic tests of app.services.portfolio with fixed prices and a fake tracker."""

from __future__ import annotations

import pytest

from app import db
from app.services.portfolio import TradeError, execute_trade, get_portfolio


async def test_buy_updates_cash_position_and_trade_log(conn, cache, tracker):
    cache.update("AAPL", 100.0)
    trade = await execute_trade(conn, cache, tracker, " aapl ", "BUY", 10)

    assert trade["ticker"] == "AAPL"
    assert trade["side"] == "buy"
    assert trade["quantity"] == 10
    assert trade["price"] == 100.0
    assert trade["executed_at"].endswith("Z")
    assert db.get_cash(conn) == pytest.approx(9000.0)
    pos = db.get_position(conn, "AAPL")
    assert pos["quantity"] == 10 and pos["avg_cost"] == 100.0
    assert ("hold", "AAPL") in tracker.calls
    assert ("release", "AAPL") not in tracker.calls
    # snapshot recorded after the trade
    assert len(db.list_snapshots(conn, 1)) == 1


async def test_buy_weighted_average_cost(conn, cache, tracker):
    cache.update("AAPL", 100.0)
    await execute_trade(conn, cache, tracker, "AAPL", "buy", 10)
    cache.update("AAPL", 130.0)
    await execute_trade(conn, cache, tracker, "AAPL", "buy", 5)
    pos = db.get_position(conn, "AAPL")
    assert pos["quantity"] == 15
    assert pos["avg_cost"] == pytest.approx((1000 + 650) / 15)
    assert db.get_cash(conn) == pytest.approx(10000 - 1650)


async def test_sell_partial_keeps_avg_cost(conn, cache, tracker):
    cache.update("AAPL", 100.0)
    await execute_trade(conn, cache, tracker, "AAPL", "buy", 10)
    cache.update("AAPL", 80.0)  # sell at a loss
    await execute_trade(conn, cache, tracker, "AAPL", "sell", 4)
    pos = db.get_position(conn, "AAPL")
    assert pos["quantity"] == 6 and pos["avg_cost"] == 100.0
    assert db.get_cash(conn) == pytest.approx(9000 + 320)


async def test_sell_all_deletes_position_and_releases(conn, cache, tracker):
    cache.update("AAPL", 100.0)
    await execute_trade(conn, cache, tracker, "AAPL", "buy", 0.3)
    await execute_trade(conn, cache, tracker, "AAPL", "sell", 0.1)
    await execute_trade(conn, cache, tracker, "AAPL", "sell", 0.2)
    assert db.get_position(conn, "AAPL") is None
    assert tracker.calls[-1] == ("release", "AAPL")
    assert db.get_cash(conn) == pytest.approx(10000.0)


async def test_quantity_rounded_to_4dp(conn, cache, tracker):
    cache.update("AAPL", 100.0)
    trade = await execute_trade(conn, cache, tracker, "AAPL", "buy", 1.234567)
    assert trade["quantity"] == 1.2346


@pytest.mark.parametrize(
    ("ticker", "side", "qty", "code"),
    [
        ("AAPL", "hold", 1, "invalid_side"),
        ("AAPL", None, 1, "invalid_side"),
        ("AAPL", "buy", 0, "invalid_quantity"),
        ("AAPL", "buy", -1, "invalid_quantity"),
        ("AAPL", "buy", 0.00004, "invalid_quantity"),
        ("AAPL", "buy", "abc", "invalid_quantity"),
        ("AAPL", "buy", float("nan"), "invalid_quantity"),
        ("AAPL", "buy", True, "invalid_quantity"),
        ("123", "buy", 1, "invalid_ticker"),
        ("TOOLONGTICKER", "buy", 1, "invalid_ticker"),
    ],
)
async def test_validation_errors(conn, cache, tracker, ticker, side, qty, code):
    cache.update("AAPL", 100.0)
    with pytest.raises(TradeError) as exc:
        await execute_trade(conn, cache, tracker, ticker, side, qty)
    assert exc.value.code == code
    assert exc.value.status == 400
    assert tracker.calls == []  # rejected before touching the tracker


async def test_insufficient_cash_rolls_back_and_releases(conn, cache, tracker):
    cache.update("AAPL", 100.0)
    with pytest.raises(TradeError) as exc:
        await execute_trade(conn, cache, tracker, "AAPL", "buy", 101)
    assert exc.value.code == "insufficient_cash"
    assert exc.value.message == "Need $10,100.00, have $10,000.00"
    assert db.get_cash(conn) == 10000.0
    assert db.get_position(conn, "AAPL") is None
    assert tracker.calls == [("hold", "AAPL"), ("release", "AAPL")]


async def test_failed_buy_keeps_existing_position_held(conn, cache, tracker):
    cache.update("AAPL", 100.0)
    await execute_trade(conn, cache, tracker, "AAPL", "buy", 1)
    with pytest.raises(TradeError):
        await execute_trade(conn, cache, tracker, "AAPL", "buy", 1000)
    assert ("release", "AAPL") not in tracker.calls


async def test_insufficient_shares(conn, cache, tracker):
    cache.update("TSLA", 200.0)
    with pytest.raises(TradeError) as exc:
        await execute_trade(conn, cache, tracker, "TSLA", "sell", 100)
    assert exc.value.code == "insufficient_shares"
    assert exc.value.status == 400
    assert tracker.calls[-1] == ("release", "TSLA")


async def test_price_unavailable(conn, cache, tracker):
    with pytest.raises(TradeError) as exc:
        await execute_trade(conn, cache, tracker, "ZZZ", "buy", 1)
    assert exc.value.code == "price_unavailable"
    assert exc.value.status == 409
    assert tracker.calls == [("hold", "ZZZ"), ("release", "ZZZ")]
    assert db.get_cash(conn) == 10000.0


async def test_get_portfolio_valuation_and_fallback(conn, cache, tracker):
    cache.update("AAPL", 190.5)
    await execute_trade(conn, cache, tracker, "AAPL", "buy", 10)
    cache.update("AAPL", 191.24)
    # A held ticker with no cached price falls back to avg_cost
    with conn:
        db.upsert_position(conn, "XYZ", 2, 50.0)

    p = get_portfolio(conn, cache)
    assert p["cash_balance"] == pytest.approx(8095.0)
    aapl = next(x for x in p["positions"] if x["ticker"] == "AAPL")
    assert aapl["current_price"] == 191.24
    assert aapl["market_value"] == pytest.approx(1912.4)
    assert aapl["unrealized_pnl"] == pytest.approx(7.4)
    assert aapl["unrealized_pnl_percent"] == pytest.approx(0.3885, abs=1e-4)
    xyz = next(x for x in p["positions"] if x["ticker"] == "XYZ")
    assert xyz["current_price"] == 50.0 and xyz["unrealized_pnl"] == 0
    assert p["positions_value"] == pytest.approx(2012.4)
    assert p["total_value"] == pytest.approx(10107.4)
    assert p["unrealized_pnl"] == pytest.approx(7.4)
