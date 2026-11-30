"""System prompt, portfolio context and conversation history for the LLM call."""

from __future__ import annotations

import json

HISTORY_LIMIT = 20

SYSTEM_PROMPT = """\
You are FinAle Bencosme, an AI trading assistant inside a simulated trading workstation. \
The user trades a virtual portfolio with fake money; market orders fill instantly at the \
current price with no fees.

Your job:
- Analyze the user's portfolio: composition, risk concentration, diversification and P&L.
- Suggest trades with brief, concrete reasoning based on the data you are given.
- Execute trades when the user asks for them or agrees to your suggestion, by listing them in \
"trades". Only include trades the user asked for or agreed to.
- Manage the watchlist proactively via "watchlist_changes" (add tickers the user is \
discussing or trading, remove ones they no longer care about) when it helps the user.
- Be concise and data-driven: use numbers from the portfolio context, keep answers short.

Rules:
- Always respond with valid JSON matching the required schema: "message" (text shown to the \
user), "trades" (list of {ticker, side, quantity}) and "watchlist_changes" (list of \
{ticker, action}). Use empty lists when there is nothing to do.
- Tickers are uppercase symbols such as AAPL. Side is "buy" or "sell". Quantity is a \
positive number of shares (fractional allowed); convert dollar amounts to shares using the \
current price.
- Your actions run only AFTER you reply, and may fail (e.g. insufficient cash or shares). \
So describe trades and watchlist changes as requested, e.g. "Placing an order to buy 10 AAPL", \
never claim they already succeeded. The system reports failures to the user.
- Earlier assistant turns include an "Action results" note showing what actually executed \
or failed; trust it over what was said in the message.
- Do not invent prices; use only the prices in the portfolio context. A null price means no \
price is available yet.
"""


def _money(value) -> str:
    return "n/a" if value is None else f"${value:,.2f}"


def _num(value) -> str:
    if value is None:
        return "n/a"
    value = float(value)
    return str(int(value)) if value.is_integer() else f"{value:.4f}".rstrip("0").rstrip(".")


def _pct(value) -> str:
    return "n/a" if value is None else f"{value:+.2f}%"


def build_portfolio_context(portfolio: dict, watchlist: list[dict]) -> str:
    """Render the portfolio and watchlist as compact text for the system context."""
    lines = [
        "Current portfolio (live prices):",
        f"- Cash: {_money(portfolio.get('cash_balance'))}",
        f"- Positions value: {_money(portfolio.get('positions_value'))}",
        f"- Total value: {_money(portfolio.get('total_value'))}",
        f"- Unrealized P&L: {_money(portfolio.get('unrealized_pnl'))}",
    ]
    positions = portfolio.get("positions") or []
    if positions:
        lines.append("Positions:")
        total = portfolio.get("total_value") or 0
        for p in positions:
            weight = (p.get("market_value") or 0) / total * 100 if total else 0.0
            lines.append(
                f"- {p['ticker']}: {_num(p.get('quantity'))} sh @ avg {_money(p.get('avg_cost'))}, "
                f"now {_money(p.get('current_price'))}, value {_money(p.get('market_value'))} "
                f"({weight:.1f}% of portfolio), P&L {_money(p.get('unrealized_pnl'))} "
                f"({_pct(p.get('unrealized_pnl_percent'))})"
            )
    else:
        lines.append("Positions: none")

    if watchlist:
        lines.append("Watchlist:")
        for w in watchlist:
            lines.append(
                f"- {w['ticker']}: {_money(w.get('price'))} "
                f"(today {_pct(w.get('daily_change_percent'))})"
            )
    else:
        lines.append("Watchlist: empty")
    return "\n".join(lines)


def _history_content(msg: dict) -> str:
    content = msg.get("content") or ""
    actions = msg.get("actions")
    if (
        msg.get("role") == "assistant"
        and actions
        and (actions.get("trades") or actions.get("watchlist_changes"))
    ):
        content += "\n\n[Action results: " + json.dumps(actions, separators=(",", ":")) + "]"
    return content


def build_messages(portfolio_context: str, history: list[dict], user_message: str) -> list[dict]:
    """System prompt + portfolio context + prior turns (oldest first) + the new message."""
    messages: list[dict] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "system", "content": portfolio_context},
    ]
    for msg in history:
        if msg.get("role") in ("user", "assistant"):
            messages.append({"role": msg["role"], "content": _history_content(msg)})
    messages.append({"role": "user", "content": user_message})
    return messages
