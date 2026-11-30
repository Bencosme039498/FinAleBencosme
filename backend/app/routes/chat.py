"""Chat routes: thin wrapper around ``app.llm.handle_chat``.

``app.llm`` is imported eagerly: it pulls in litellm (~10s), which must happen at
startup rather than blocking the event loop on the first chat request.
"""

from __future__ import annotations

import inspect
import sqlite3

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app import db, llm
from app.errors import AppError
from app.market import MarketTracker, PriceCache

from .deps import get_cache, get_conn, get_tracker

HISTORY_LIMIT = 50

router = APIRouter(prefix="/api/chat", tags=["chat"])


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)


def _to_response(msg: dict) -> dict:
    return {
        "id": msg["id"],
        "role": msg["role"],
        "message": msg["content"],
        "actions": msg["actions"],
        "created_at": msg["created_at"],
    }


@router.get("")
async def chat_history(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return {"messages": [_to_response(m) for m in db.list_chat_messages(conn, HISTORY_LIMIT)]}


@router.post("")
async def send_message(
    body: ChatRequest,
    conn: sqlite3.Connection = Depends(get_conn),
    cache: PriceCache = Depends(get_cache),
    tracker: MarketTracker = Depends(get_tracker),
) -> dict:
    if not body.message.strip():
        raise AppError("invalid_request", "message: must not be blank", 400)

    try:
        result = llm.handle_chat(conn, cache, tracker, body.message)
        if inspect.isawaitable(result):
            result = await result
    except llm.LLMNotConfiguredError as exc:
        raise AppError("llm_not_configured", _msg(exc), 503) from exc
    except llm.LLMError as exc:
        raise AppError("llm_error", _msg(exc), 502) from exc
    return result


def _msg(exc: Exception) -> str:
    return getattr(exc, "message", None) or str(exc) or exc.__class__.__name__
