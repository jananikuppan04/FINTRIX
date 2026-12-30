"""Google Gemini API client wrapper using the official google-genai SDK.

All Gemini communication is restricted to the backend FastAPI server.
This module never hardcodes API keys, never silently switches models,
and sanitizes errors to prevent secret exposure.
"""

from __future__ import annotations

import json
from typing import Any, List, Optional, Type, TypeVar

from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from ai_engine.config import AIConfig, ConfigurationError, load_config

try:
    import httpx2 as _httpx  # type: ignore[import-not-found]

    _HTTPX_ERRORS: tuple[type[BaseException], ...] = (_httpx.HTTPError,)
except ImportError:  # pragma: no cover
    _HTTPX_ERRORS = ()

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
    *_HTTPX_ERRORS,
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

    def __init__(
        self,
        config: Optional[AIConfig] = None,
        *,
        client: Optional[Any] = None,
    ) -> None:
        self.config: AIConfig = config if config is not None else load_config()
        try:
            self.model: str = self.config.require_model()
        except ConfigurationError as exc:
            raise GeminiConfigError(str(exc)) from None

        if client is not None:
            self._client = client
            return

        try:
            api_key = self.config.require_api_key()
        except ConfigurationError as exc:
            raise GeminiConfigError(str(exc)) from None

        timeout_ms = max(1, int(self.config.timeout_seconds * 1000))
        http_options = types.HttpOptions(timeout=timeout_ms)
        self._client = genai.Client(api_key=api_key, http_options=http_options)

    def _call_generate_content(
        self,
        prompt: str,
        *,
        gen_config: Optional[types.GenerateContentConfig] = None,
    ) -> str:
        """Execute a Gemini generate_content call and return non-empty text."""
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Prompt must be a non-empty string.")

        try:
            response = self._client.models.generate_content(
                model=self.model,
                contents=prompt,
                config=gen_config,
            )
        except errors.APIError as exc:
            raise _map_api_error(exc, self.model) from None
        except _NETWORK_EXCEPTIONS:
            raise GeminiNetworkError(
                f"Network or timeout failure communicating with Gemini model '{self.model}'."
            ) from None
        except GeminiClientError:
            raise
        except Exception:
            raise GeminiClientError(
                f"Unexpected failure communicating with Gemini model '{self.model}'."
            ) from None

        text = getattr(response, "text", None)
        if not isinstance(text, str) or not text.strip():
            raise GeminiEmptyResponseError(
                f"Gemini model '{self.model}' returned an empty response."
            )
        return text.strip()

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
