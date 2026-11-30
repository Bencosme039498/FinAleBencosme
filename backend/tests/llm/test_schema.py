"""Structured output schema and parsing of valid / malformed LLM output."""

import json

import pytest

from app.llm.schema import CHAT_RESPONSE_JSON_SCHEMA, RESPONSE_FORMAT, parse_llm_output


def _walk_objects(schema):
    if isinstance(schema, dict):
        if schema.get("type") == "object":
            yield schema
        for value in schema.values():
            yield from _walk_objects(value)
    elif isinstance(schema, list):
        for item in schema:
            yield from _walk_objects(item)


def test_schema_is_strict_everywhere():
    assert RESPONSE_FORMAT["type"] == "json_schema"
    assert RESPONSE_FORMAT["json_schema"]["strict"] is True
    objects = list(_walk_objects(CHAT_RESPONSE_JSON_SCHEMA))
    assert len(objects) == 3
    for obj in objects:
        assert obj["additionalProperties"] is False
        assert set(obj["required"]) == set(obj["properties"])


def test_schema_enums():
    props = CHAT_RESPONSE_JSON_SCHEMA["properties"]
    assert props["trades"]["items"]["properties"]["side"]["enum"] == ["buy", "sell"]
    assert props["watchlist_changes"]["items"]["properties"]["action"]["enum"] == ["add", "remove"]
    assert props["trades"]["items"]["properties"]["quantity"]["type"] == "number"


def test_parse_valid_full():
    raw = json.dumps(
        {
            "message": "Placing an order to buy 10 AAPL.",
            "trades": [{"ticker": "AAPL", "side": "buy", "quantity": 10}],
            "watchlist_changes": [{"ticker": "PYPL", "action": "add"}],
        }
    )
    r = parse_llm_output(raw)
    assert r.message == "Placing an order to buy 10 AAPL."
    assert r.trades[0].ticker == "AAPL" and r.trades[0].side.value == "buy"
    assert r.trades[0].quantity == 10
    assert r.watchlist_changes[0].ticker == "PYPL"
    assert r.watchlist_changes[0].action.value == "add"


def test_parse_valid_empty_actions():
    r = parse_llm_output('{"message": "Hi", "trades": [], "watchlist_changes": []}')
    assert r.message == "Hi" and r.trades == [] and r.watchlist_changes == []


@pytest.mark.parametrize(
    "raw",
    [
        # bad enum
        '{"message": "ok", "trades": [{"ticker": "AAPL", "side": "hold", "quantity": 1}], "watchlist_changes": []}',
        # missing field
        '{"message": "ok", "trades": []}',
        # extra field
        '{"message": "ok", "trades": [], "watchlist_changes": [], "extra": 1}',
    ],
)
def test_schema_violation_keeps_message_drops_actions(raw):
    r = parse_llm_output(raw)
    assert r.message == "ok"
    assert r.trades == [] and r.watchlist_changes == []


def test_plain_text_becomes_message():
    r = parse_llm_output("  Sorry, I can only talk.  ")
    assert r.message == "Sorry, I can only talk."
    assert r.trades == [] and r.watchlist_changes == []


def test_truncated_json_falls_back_to_raw_text():
    raw = '{"message": "Buying'
    assert parse_llm_output(raw).message == raw


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "   ",
        "[]",
        '{"trades": []}',
        '{"message": "", "trades": [], "watchlist_changes": []}',
    ],
)
def test_no_usable_text_returns_none(raw):
    assert parse_llm_output(raw) is None
