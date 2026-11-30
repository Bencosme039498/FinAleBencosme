"""Structured output schema for the LLM response (PLAN §9)."""

from __future__ import annotations

import json
from enum import Enum

from pydantic import BaseModel, ConfigDict, ValidationError


class TradeSide(str, Enum):
    buy = "buy"
    sell = "sell"


class WatchlistAction(str, Enum):
    add = "add"
    remove = "remove"


class TradeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticker: str
    side: TradeSide
    quantity: float


class WatchlistChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticker: str
    action: WatchlistAction


class ChatResponse(BaseModel):
    """What the LLM must return. Every field is required; unused arrays are []."""

    model_config = ConfigDict(extra="forbid")

    message: str
    trades: list[TradeRequest]
    watchlist_changes: list[WatchlistChangeRequest]


# Hand-written strict JSON schema: every field required, additionalProperties false
# at every level, enums inline (no $refs) for maximum provider compatibility.
CHAT_RESPONSE_JSON_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "message": {"type": "string"},
        "trades": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ticker": {"type": "string"},
                    "side": {"type": "string", "enum": ["buy", "sell"]},
                    "quantity": {"type": "number"},
                },
                "required": ["ticker", "side", "quantity"],
                "additionalProperties": False,
            },
        },
        "watchlist_changes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ticker": {"type": "string"},
                    "action": {"type": "string", "enum": ["add", "remove"]},
                },
                "required": ["ticker", "action"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["message", "trades", "watchlist_changes"],
    "additionalProperties": False,
}

RESPONSE_FORMAT: dict = {
    "type": "json_schema",
    "json_schema": {
        "name": "finally_chat_response",
        "strict": True,
        "schema": CHAT_RESPONSE_JSON_SCHEMA,
    },
}


def parse_llm_output(raw: str | None) -> ChatResponse | None:
    """Parse raw LLM output into a ChatResponse.

    - Valid JSON matching the schema -> that response.
    - Anything else -> the usable text as ``message`` with no actions: the
      ``message`` field if the output is a JSON object carrying one, otherwise
      the raw text itself.
    - No usable text at all -> None (caller raises LLMError).
    """
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None

    try:
        parsed = ChatResponse.model_validate_json(text)
    except ValidationError:
        parsed = None
    if parsed is not None:
        parsed.message = parsed.message.strip()
        if not parsed.message and not parsed.trades and not parsed.watchlist_changes:
            return None
        return parsed

    fallback = text
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if data is not None:
        if isinstance(data, dict) and isinstance(data.get("message"), str):
            fallback = data["message"].strip()
        elif isinstance(data, str):
            fallback = data.strip()
        else:
            return None  # JSON with no usable text
    if not fallback:
        return None
    return ChatResponse(message=fallback, trades=[], watchlist_changes=[])
