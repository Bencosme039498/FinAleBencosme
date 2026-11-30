"""Exceptions raised by the chat flow (mapped to HTTP errors by the chat route)."""


class LLMNotConfiguredError(Exception):
    """OPENROUTER_API_KEY is unset and LLM_MOCK is not "true" -> 503 llm_not_configured."""

    code = "llm_not_configured"
    status = 503

    def __init__(
        self,
        message: str = "AI chat is not configured — set OPENROUTER_API_KEY or LLM_MOCK=true",
    ) -> None:
        super().__init__(message)
        self.message = message


class LLMError(Exception):
    """The LLM provider failed or returned no usable output -> 502 llm_error."""

    code = "llm_error"
    status = 502

    def __init__(self, message: str = "The AI assistant failed to respond") -> None:
        super().__init__(message)
        self.message = message
