"""Portfolio context and conversation history construction."""

import json

from app.llm.prompt import SYSTEM_PROMPT, build_messages, build_portfolio_context

PORTFOLIO = {
    "cash_balance": 8095.0,
    "positions_value": 1912.4,
    "total_value": 10007.4,
    "unrealized_pnl": 7.4,
    "positions": [
        {
            "ticker": "AAPL",
            "quantity": 10,
            "avg_cost": 190.5,
            "current_price": 191.24,
            "market_value": 1912.4,
            "unrealized_pnl": 7.4,
            "unrealized_pnl_percent": 0.388,
        }
    ],
}
WATCHLIST = [
    {
        "ticker": "AAPL",
        "price": 191.24,
        "session_open": 190.0,
        "daily_change_percent": 0.65,
        "added_at": "x",
    },
    {
        "ticker": "ZZZ",
        "price": None,
        "session_open": None,
        "daily_change_percent": None,
        "added_at": "x",
    },
]


def test_context_contains_cash_positions_watchlist_total():
    ctx = build_portfolio_context(PORTFOLIO, WATCHLIST)
    assert "Cash: $8,095.00" in ctx
    assert "Total value: $10,007.40" in ctx
    assert "AAPL: 10 sh @ avg $190.50" in ctx
    assert "P&L $7.40 (+0.39%)" in ctx
    assert "19.1% of portfolio" in ctx
    assert "AAPL: $191.24 (today +0.65%)" in ctx
    assert "ZZZ: n/a (today n/a)" in ctx


def test_context_empty_portfolio():
    ctx = build_portfolio_context(
        {
            "cash_balance": 10000.0,
            "positions_value": 0,
            "total_value": 10000.0,
            "unrealized_pnl": 0,
            "positions": [],
        },
        [],
    )
    assert "Positions: none" in ctx and "Watchlist: empty" in ctx


def test_system_prompt_persona_and_requested_wording():
    assert "FinAle Bencosme" in SYSTEM_PROMPT
    assert "Placing an order" in SYSTEM_PROMPT
    assert "concise" in SYSTEM_PROMPT.lower()


def test_build_messages_order_and_action_results():
    actions = {
        "trades": [
            {
                "ticker": "TSLA",
                "side": "sell",
                "quantity": 100,
                "status": "failed",
                "price": None,
                "error": {"code": "insufficient_shares", "message": "m"},
            }
        ],
        "watchlist_changes": [],
    }
    history = [
        {"role": "user", "content": "sell 100 TSLA", "actions": None},
        {"role": "assistant", "content": "Selling 100 TSLA.", "actions": actions},
        {"role": "assistant", "content": "Hi", "actions": {"trades": [], "watchlist_changes": []}},
    ]
    msgs = build_messages("CTX", history, "what happened?")
    assert [m["role"] for m in msgs] == [
        "system",
        "system",
        "user",
        "assistant",
        "assistant",
        "user",
    ]
    assert msgs[0]["content"] == SYSTEM_PROMPT
    assert msgs[1]["content"] == "CTX"
    assert msgs[2]["content"] == "sell 100 TSLA"
    assert msgs[3]["content"].startswith("Selling 100 TSLA.\n\n[Action results: ")
    embedded = msgs[3]["content"].split("[Action results: ", 1)[1].rstrip("]")
    assert json.loads(embedded) == actions
    assert msgs[4]["content"] == "Hi"  # no actions -> no note
    assert msgs[5] == {"role": "user", "content": "what happened?"}
