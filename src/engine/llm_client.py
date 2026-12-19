"""Provider-agnostic LLM client with structured JSON output, timeouts, and retries."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel

from src.config import Settings, get_settings
from src.integration.prompt_builder import PromptPayload

logger = logging.getLogger(__name__)

_TRANSIENT_MARKERS = (
    "timeout",
    "timed out",
    "rate limit",
    "too many requests",
    "resource exhausted",
    "429",
    "500",
    "502",
    "503",
    "504",
    "temporarily unavailable",
    "service unavailable",
    "bad gateway",
    "gateway timeout",
    "connection",
)


class RawLLMResponse(BaseModel):
    """Normalized raw output and token telemetry returned by an LLM provider."""

    raw_text: str
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class LLMClientError(RuntimeError):
    """Base exception raised when LLM generation fails."""


class LLMTransientError(LLMClientError):
    """Retryable transient error (timeout, rate limit, or 5xx failure)."""


class LLMClient(Protocol):
    """Protocol implemented by live and mocked LLM clients."""

    def generate_recommendations(self, prompt: PromptPayload) -> RawLLMResponse:
        """Generate structured JSON recommendations for a prompt payload."""
        ...


class _StructuredPickSchema(BaseModel):
    rank: int
    restaurant_id: str
    explanation: str


class _StructuredResponseSchema(BaseModel):
    summary: str | None = None
    recommendations: list[_StructuredPickSchema]


def _is_transient_exception(exc: Exception) -> bool:
    """Heuristically classify timeouts, rate limits, and 5xx network errors."""
    if isinstance(exc, (TimeoutError, ConnectionError, LLMTransientError)):
        return True
    msg = str(exc).casefold()
    return any(marker in msg for marker in _TRANSIENT_MARKERS)


class ProviderLLMClient:
    """Provider-agnostic LLM wrapper supporting Gemini and Groq with retries."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        timeout_seconds: float = 20.0,
        max_retries: int = 2,
        base_backoff_seconds: float = 1.0,
        sleep_fn: Callable[[float], None] = time.sleep,
        client_override: Any = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._timeout_seconds = timeout_seconds
        self._max_retries = max(0, max_retries)
        self._base_backoff_seconds = base_backoff_seconds
        self._sleep_fn = sleep_fn
        self._client_override = client_override

    def _invoke_gemini(self, prompt: PromptPayload, api_key: str) -> RawLLMResponse:
        from google import genai
        from google.genai import types

        client = self._client_override or genai.Client(
            api_key=api_key,
            http_options={"timeout": int(self._timeout_seconds * 1000)},
        )
        config = types.GenerateContentConfig(
            system_instruction=prompt.system_prompt,
            temperature=0.2,
            response_mime_type="application/json",
            response_schema=_StructuredResponseSchema,
        )
        response = client.models.generate_content(
            model=self._settings.llm_model,
            contents=prompt.user_prompt,
            config=config,
        )
        raw_text = getattr(response, "text", None) or ""
        usage = getattr(response, "usage_metadata", None)
        prompt_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
        completion_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
        total_tokens = int(
            getattr(usage, "total_token_count", prompt_tokens + completion_tokens) or 0
        )
        return RawLLMResponse(
            raw_text=raw_text,
            provider=self._settings.llm_provider,
            model=self._settings.llm_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
        )

    def _invoke_groq(self, prompt: PromptPayload, api_key: str) -> RawLLMResponse:
        from groq import Groq

        client = self._client_override or Groq(
            api_key=api_key,
            timeout=self._timeout_seconds,
            max_retries=0,
        )
        response = client.chat.completions.create(
            model=self._settings.llm_model,
            temperature=0.2,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": prompt.system_prompt},
                {"role": "user", "content": prompt.user_prompt},
            ],
        )
        raw_text = response.choices[0].message.content or ""
        usage = getattr(response, "usage", None)
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        total_tokens = int(
            getattr(usage, "total_tokens", prompt_tokens + completion_tokens) or 0
        )
        return RawLLMResponse(
            raw_text=raw_text,
            provider=self._settings.llm_provider,
            model=self._settings.llm_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
        )

    def _invoke_once(self, prompt: PromptPayload, api_key: str) -> RawLLMResponse:
        provider = self._settings.llm_provider.strip().lower()
        if provider == "gemini":
            return self._invoke_gemini(prompt, api_key)
        if provider == "groq":
            return self._invoke_groq(prompt, api_key)
        raise LLMClientError(
            f"Unsupported LLM_PROVIDER '{self._settings.llm_provider}'. "
            "Supported providers: 'gemini', 'groq'."
        )

    def generate_recommendations(self, prompt: PromptPayload) -> RawLLMResponse:
        """Call configured LLM provider with bounded exponential backoff retries."""
        try:
            api_key = self._settings.require_llm_api_key()
        except ValueError as exc:
            raise LLMClientError(str(exc)) from exc
        last_exc: Exception | None = None

        for attempt in range(self._max_retries + 1):
            try:
                return self._invoke_once(prompt, api_key)
            except Exception as exc:
                last_exc = exc
                if not _is_transient_exception(exc) or attempt >= self._max_retries:
                    break
                delay = self._base_backoff_seconds * (2**attempt)
                logger.warning(
                    "Transient LLM error on attempt %d/%d (%s); retrying in %.2fs",
                    attempt + 1,
                    self._max_retries + 1,
                    type(exc).__name__,
                    delay,
                )
                self._sleep_fn(delay)

        raise LLMClientError(
            f"LLM request failed after {self._max_retries + 1} attempt(s): {last_exc}"
        ) from last_exc
