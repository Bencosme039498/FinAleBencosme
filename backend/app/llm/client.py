"""LiteLLM -> OpenRouter -> Cerebras call with structured outputs (cerebras skill)."""

from __future__ import annotations

import logging

import litellm

from .errors import LLMError
from .schema import RESPONSE_FORMAT

logger = logging.getLogger(__name__)

MODEL = "openrouter/openai/gpt-oss-120b"
EXTRA_BODY = {"provider": {"order": ["cerebras"]}}
TIMEOUT_SECONDS = 60


async def call_llm(messages: list[dict]) -> str | None:
    """One async completion request; returns the raw message content.

    Uses ``litellm.acompletion`` so the event loop (and the caller's sqlite
    connection, which lives on that thread) is never blocked or moved.
    Any provider error is raised as LLMError.
    """
    try:
        response = await litellm.acompletion(
            model=MODEL,
            messages=messages,
            response_format=RESPONSE_FORMAT,
            reasoning_effort="low",
            extra_body=EXTRA_BODY,
            timeout=TIMEOUT_SECONDS,
        )
        return response.choices[0].message.content
    except Exception as exc:  # provider/network/auth errors all map to 502
        logger.warning("LLM call failed: %s", type(exc).__name__)
        raise LLMError(f"The AI assistant failed to respond ({type(exc).__name__})") from exc
