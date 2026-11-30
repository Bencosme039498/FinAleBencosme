"""LLM chat assistant (PLAN §9).

Public API:
    handle_chat           - async; full chat flow, returns the POST /api/chat response dict
    LLMError              - provider failure / unusable output -> 502 llm_error
    LLMNotConfiguredError - no OPENROUTER_API_KEY and LLM_MOCK != true -> 503 llm_not_configured
"""

from .chat import handle_chat
from .errors import LLMError, LLMNotConfiguredError

__all__ = ["handle_chat", "LLMError", "LLMNotConfiguredError"]
