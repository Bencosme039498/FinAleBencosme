"""Mock LLM rule table (PLAN §9): case-insensitive, first match wins."""

import pytest

from app.llm.mock import DEFAULT_MESSAGE, mock_response


def _trades(r):
    return [(t.ticker, t.side.value, t.quantity) for t in r.trades]


def _changes(r):
    return [(c.ticker, c.action.value) for c in r.watchlist_changes]


def test_buy():
    r = mock_response("buy 5 AAPL")
    assert r.message == "Buying 5 AAPL."
    assert _trades(r) == [("AAPL", "buy", 5.0)]
    assert r.watchlist_changes == []


def test_buy_case_insensitive_fractional_lowercase_ticker():
    r = mock_response("Please BUY 2.5 nvda now")
    assert r.message == "Buying 2.5 NVDA."
    assert _trades(r) == [("NVDA", "buy", 2.5)]


def test_sell():
    r = mock_response("Sell 100 TSLA")
    assert r.message == "Selling 100 TSLA."
    assert _trades(r) == [("TSLA", "sell", 100.0)]


@pytest.mark.parametrize("text", ["watch PYPL", "add pypl", "Add PYPL to my list"])
def test_add(text):
    r = mock_response(text)
    assert r.message == "Adding PYPL to your watchlist."
    assert _changes(r) == [("PYPL", "add")]
    assert r.trades == []


@pytest.mark.parametrize("text", ["unwatch PYPL", "remove pypl", "UNWATCH PYPL"])
def test_remove(text):
    r = mock_response(text)
    assert r.message == "Removing PYPL from your watchlist."
    assert _changes(r) == [("PYPL", "remove")]


def test_first_match_wins_buy_before_add():
    r = mock_response("buy 1 AAPL and add PYPL")
    assert _trades(r) == [("AAPL", "buy", 1.0)]
    assert r.watchlist_changes == []


def test_trailing_period_not_part_of_ticker():
    r = mock_response("buy 3 AAPL.")
    assert r.message == "Buying 3 AAPL."
    assert _trades(r)[0][0] == "AAPL"


def test_dotted_ticker_kept():
    assert _trades(mock_response("buy 1 BRK.B"))[0][0] == "BRK.B"


@pytest.mark.parametrize("text", ["hello", "how is my portfolio?", "buy AAPL", "address 5"])
def test_default(text):
    r = mock_response(text)
    assert r.message == DEFAULT_MESSAGE
    assert r.trades == [] and r.watchlist_changes == []
