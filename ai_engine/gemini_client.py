"""Google Gemini API client wrapper using the official google-genai SDK.

All Gemini communication is restricted to the backend FastAPI server.
This module never hardcodes API keys, never silently switches models,
and sanitizes errors to prevent secret exposure.
"""

from __future__ import annotations

import importlib
import json
import logging
import time
from typing import Any, List, Optional, Type, TypeVar

from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from ai_engine.config import AIConfig, ConfigurationError, load_config

logger = logging.getLogger("fintrix.ai_engine.gemini_client")

_HTTP_CLIENT_ERRORS: list[type[BaseException]] = []
for _http_mod_name in ("httpx", "httpx2"):
    try:
        _http_mod = importlib.import_module(_http_mod_name)
        _http_err = getattr(_http_mod, "HTTPError", None)
        if isinstance(_http_err, type) and issubclass(_http_err, BaseException):
            _HTTP_CLIENT_ERRORS.append(_http_err)
    except ImportError:  # pragma: no cover
        pass

try:
    import requests as _requests

    _REQUESTS_ERRORS: tuple[type[BaseException], ...] = (
        _requests.RequestException,
    )
except ImportError:  # pragma: no cover
    _REQUESTS_ERRORS = ()

_NETWORK_EXCEPTIONS: tuple[type[BaseException], ...] = (
    TimeoutError,
    ConnectionError,
    OSError,
    *tuple(_HTTP_CLIENT_ERRORS),
    *_REQUESTS_ERRORS,
)

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class GeminiClientError(RuntimeError):
    """Base exception for FINTRIX Gemini client failures."""


class GeminiConfigError(GeminiClientError):
    """Raised when Gemini configuration is missing or invalid."""


class GeminiAuthError(GeminiClientError):
    """Raised when Gemini API authentication or permission fails."""


class GeminiModelUnavailableError(GeminiClientError):
    """Raised when the configured Gemini model is not found or unsupported."""


class GeminiQuotaError(GeminiClientError):
    """Raised when Gemini API quota or rate limits are exhausted."""


class GeminiNetworkError(GeminiClientError):
    """Raised when a network, timeout, or transient server failure occurs."""


class GeminiEmptyResponseError(GeminiClientError):
    """Raised when Gemini returns an empty or unparseable response."""


def _map_api_error(exc: errors.APIError, model: str) -> GeminiClientError:
    """Translate a ``google-genai`` APIError into a sanitized FINTRIX error."""
    code = getattr(exc, "code", None)
    status = str(getattr(exc, "status", "") or "").upper()
    message = str(getattr(exc, "message", "") or "").lower()

    if (
        code in (401, 403)
        or status in ("UNAUTHENTICATED", "PERMISSION_DENIED")
        or "api key" in message
        or "permission" in message
    ):
        return GeminiAuthError(
            f"Gemini authentication failed for model '{model}' (status {code}). "
            "Verify GEMINI_API_KEY in the root .env file."
        )

    if (
        code == 404
        or status == "NOT_FOUND"
        or "not found" in message
        or "not supported" in message
    ):
        return GeminiModelUnavailableError(
            f"Configured Gemini model '{model}' is unavailable or unsupported (status {code})."
        )

    if (
        code == 429
        or status == "RESOURCE_EXHAUSTED"
        or "quota" in message
        or "rate limit" in message
    ):
        return GeminiQuotaError(
            f"Gemini API quota or rate limit exhausted for model '{model}' (status {code})."
        )

    if isinstance(exc, errors.ServerError) or (
        isinstance(code, int) and 500 <= code < 600
    ):
        return GeminiNetworkError(
            f"Gemini service temporarily unavailable for model '{model}' (status {code})."
        )

    return GeminiClientError(
        f"Gemini API request failed for model '{model}' (status {code})."
    )


class GeminiClient:
    """Reusable, server-side Gemini client for FINTRIX."""

    DEFAULT_MAX_RETRIES: int = 2
    DEFAULT_RETRY_BACKOFF_SECONDS: float = 0.3

    def __init__(
        self,
        config: Optional[AIConfig] = None,
        *,
        client: Optional[Any] = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_backoff_seconds: float = DEFAULT_RETRY_BACKOFF_SECONDS,
    ) -> None:
        self.config: AIConfig = config if config is not None else load_config()
        self.max_retries: int = max(0, int(max_retries))
        self.retry_backoff_seconds: float = max(0.0, float(retry_backoff_seconds))
        try:
            self.model: str = self.config.require_model()
        except ConfigurationError as exc:
            raise GeminiConfigError(str(exc)) from None

        if client is not None:
            self._client = client
            self._owns_sdk_client = False
            return

        try:
            api_key = self.config.require_api_key()
        except ConfigurationError as exc:
            raise GeminiConfigError(str(exc)) from None

        self._owns_sdk_client = True
        timeout_ms = max(1, int(self.config.timeout_seconds * 1000))
        http_options = types.HttpOptions(timeout=timeout_ms)
        self._client = genai.Client(api_key=api_key, http_options=http_options)

    def _compute_retry_budget(
        self,
        attempt: int,
        deadline: float,
    ) -> Optional[tuple[float, float]]:
        """Return ``(sleep_delay_s, remaining_after_sleep_s)`` if a retry fits within deadline."""
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        raw_delay = self.retry_backoff_seconds * (2 ** (attempt - 1))
        delay = min(raw_delay, remaining)
        remaining_after_sleep = remaining - delay
        if remaining_after_sleep <= 0:
            return None
        # Gemini rejects per-request deadlines below 10s with 400 INVALID_ARGUMENT.
        if (
            self._owns_sdk_client
            and self.config.timeout_seconds >= 10.0
            and remaining_after_sleep < 10.0
        ):
            return None
        return delay, remaining_after_sleep

    @staticmethod
    def _with_timeout_budget(
        gen_config: Optional[types.GenerateContentConfig],
        remaining_seconds: float,
    ) -> types.GenerateContentConfig:
        """Clone or create GenerateContentConfig with timeout bounded to remaining deadline."""
        timeout_ms = max(1, int(remaining_seconds * 1000))
        http_options = types.HttpOptions(timeout=timeout_ms)
        if gen_config is None:
            return types.GenerateContentConfig(http_options=http_options)
        return gen_config.model_copy(update={"http_options": http_options})

    def _call_generate_content(
        self,
        prompt: str,
        *,
        gen_config: Optional[types.GenerateContentConfig] = None,
    ) -> str:
        """Execute a Gemini generate_content call with deadline-bounded retries for transient errors."""
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Prompt must be a non-empty string.")

        total_attempts = 1 + self.max_retries
        overall_start = time.monotonic()
        deadline = overall_start + self.config.timeout_seconds
        active_config = gen_config

        for attempt in range(1, total_attempts + 1):
            attempt_start = time.monotonic()
            try:
                response = self._client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=active_config,
                )
            except errors.APIError as exc:
                mapped = _map_api_error(exc, self.model)
                elapsed_s = time.monotonic() - overall_start
                code = getattr(exc, "code", None)
                status = getattr(exc, "status", None)
                retry_budget = (
                    self._compute_retry_budget(attempt, deadline)
                    if isinstance(mapped, GeminiNetworkError) and attempt < total_attempts
                    else None
                )
                if retry_budget is not None:
                    delay, remaining_after_sleep = retry_budget
                    logger.warning(
                        "Transient Gemini API failure (model=%s, attempt=%d/%d, code=%s, status=%s, elapsed=%.2fs, remaining=%.2fs); retrying in %.2fs",
                        self.model,
                        attempt,
                        total_attempts,
                        code,
                        status,
                        time.monotonic() - attempt_start,
                        remaining_after_sleep,
                        delay,
                    )
                    if delay > 0:
                        time.sleep(delay)
                    active_config = self._with_timeout_budget(gen_config, remaining_after_sleep)
                    continue
                logger.warning(
                    "Gemini API call failed (model=%s, attempt=%d/%d, error=%s, code=%s, status=%s, elapsed=%.2fs)",
                    self.model,
                    attempt,
                    total_attempts,
                    type(mapped).__name__,
                    code,
                    status,
                    elapsed_s,
                )
                raise mapped from None
            except _NETWORK_EXCEPTIONS as exc:
                elapsed_s = time.monotonic() - overall_start
                retry_budget = (
                    self._compute_retry_budget(attempt, deadline)
                    if attempt < total_attempts
                    else None
                )
                if retry_budget is not None:
                    delay, remaining_after_sleep = retry_budget
                    logger.warning(
                        "Transient Gemini network error (model=%s, attempt=%d/%d, exc=%s, elapsed=%.2fs, remaining=%.2fs); retrying in %.2fs",
                        self.model,
                        attempt,
                        total_attempts,
                        type(exc).__name__,
                        time.monotonic() - attempt_start,
                        remaining_after_sleep,
                        delay,
                    )
                    if delay > 0:
                        time.sleep(delay)
                    active_config = self._with_timeout_budget(gen_config, remaining_after_sleep)
                    continue
                logger.warning(
                    "Gemini network failure exhausted retries (model=%s, attempts=%d, exc=%s, elapsed=%.2fs)",
                    self.model,
                    attempt,
                    type(exc).__name__,
                    elapsed_s,
                )
                raise GeminiNetworkError(
                    f"Network or timeout failure communicating with Gemini model '{self.model}'."
                ) from None
            except GeminiClientError:
                raise
            except Exception as exc:
                logger.warning(
                    "Unexpected Gemini client failure (model=%s, attempt=%d/%d, exc=%s, elapsed=%.2fs)",
                    self.model,
                    attempt,
                    total_attempts,
                    type(exc).__name__,
                    time.monotonic() - overall_start,
                )
                raise GeminiClientError(
                    f"Unexpected failure communicating with Gemini model '{self.model}'."
                ) from None

            text = getattr(response, "text", None)
            if not isinstance(text, str) or not text.strip():
                raise GeminiEmptyResponseError(
                    f"Gemini model '{self.model}' returned an empty response."
                )
            return text.strip()

        raise GeminiNetworkError(
            f"Network or timeout failure communicating with Gemini model '{self.model}'."
        )

    def generate_text(
        self,
        prompt: str,
        *,
        system_instruction: Optional[str] = None,
        temperature: Optional[float] = None,
    ) -> str:
        """Generate plain text from Gemini using the configured model."""
        config_kwargs: dict[str, Any] = {}
        if system_instruction is not None:
            config_kwargs["system_instruction"] = system_instruction
        if temperature is not None:
            config_kwargs["temperature"] = temperature

        gen_config = (
            types.GenerateContentConfig(**config_kwargs) if config_kwargs else None
        )
        return self._call_generate_content(prompt, gen_config=gen_config)

    def generate_json(
        self,
        prompt: str,
        *,
        response_schema: Optional[Type[SchemaT] | dict[str, Any]] = None,
        system_instruction: Optional[str] = None,
        temperature: Optional[float] = None,
    ) -> Any:
        """Generate structured JSON output, optionally validated against a Pydantic schema."""
        config_kwargs: dict[str, Any] = {
            "response_mime_type": "application/json",
        }
        if response_schema is not None:
            config_kwargs["response_schema"] = response_schema
        if system_instruction is not None:
            config_kwargs["system_instruction"] = system_instruction
        if temperature is not None:
            config_kwargs["temperature"] = temperature

        gen_config = types.GenerateContentConfig(**config_kwargs)
        raw_text = self._call_generate_content(prompt, gen_config=gen_config)

        if isinstance(response_schema, type) and issubclass(
            response_schema, BaseModel
        ):
            try:
                return response_schema.model_validate_json(raw_text)
            except ValidationError:
                raise GeminiEmptyResponseError(
                    f"Gemini model '{self.model}' returned JSON not matching {response_schema.__name__}."
                ) from None

        try:
            return json.loads(raw_text)
        except json.JSONDecodeError:
            raise GeminiEmptyResponseError(
                f"Gemini model '{self.model}' returned invalid JSON output."
            ) from None

    def list_compatible_models(self) -> List[str]:
        """List available Gemini models supporting ``generateContent``."""
        try:
            models = self._client.models.list()
            names: List[str] = []
            for model_info in models:
                actions = getattr(model_info, "supported_actions", None) or []
                name = getattr(model_info, "name", "")
                if name and (not actions or "generateContent" in actions):
                    names.append(name.removeprefix("models/"))
            return names
        except errors.APIError as exc:
            raise _map_api_error(exc, self.model) from None
        except _NETWORK_EXCEPTIONS:
            raise GeminiNetworkError(
                "Network or timeout failure while listing available Gemini models."
            ) from None


def generate_text(
    prompt: str,
    *,
    system_instruction: Optional[str] = None,
    temperature: Optional[float] = None,
    config: Optional[AIConfig] = None,
) -> str:
    """Convenience helper to generate text with a configured ``GeminiClient``."""
    client = GeminiClient(config=config)
    return client.generate_text(
        prompt,
        system_instruction=system_instruction,
        temperature=temperature,
    )
