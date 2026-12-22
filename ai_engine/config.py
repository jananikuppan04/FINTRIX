"""Environment variable and Gemini model configuration for FINTRIX AI Engine.

Resolves the root ``.env`` file relative to the repository root, loads
``GEMINI_API_KEY`` and ``GEMINI_MODEL`` via ``python-dotenv`` without
making network requests on import, and prevents leaking API secrets in
logs or string representations.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

REPO_ROOT: Path = Path(__file__).resolve().parent.parent
DEFAULT_ENV_PATH: Path = REPO_ROOT / ".env"
DEFAULT_GEMINI_MODEL: str = "gemini-2.5-flash"
DEFAULT_TIMEOUT_SECONDS: float = 30.0


class ConfigurationError(ValueError):
    """Raised when required FINTRIX AI configuration is missing or invalid."""


@dataclass(frozen=True)
class AIConfig:
    """Configuration values for FINTRIX AI Engine.

    The ``gemini_api_key`` field is excluded from ``repr`` to prevent
    accidental exposure in logs or tracebacks.
    """

    gemini_api_key: Optional[str] = field(default=None, repr=False)
    gemini_model: str = DEFAULT_GEMINI_MODEL
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    env_file: Optional[Path] = None

    @property
    def has_api_key(self) -> bool:
        """Return True when a non-empty API key is configured."""
        return bool(self.gemini_api_key and self.gemini_api_key.strip())

    def require_api_key(self) -> str:
        """Return the configured API key or raise ``ConfigurationError``."""
        if not self.has_api_key:
            raise ConfigurationError(
                "GEMINI_API_KEY is not configured. Set it in the root .env file."
            )
        return self.gemini_api_key.strip()  # type: ignore[union-attr]

    def require_model(self) -> str:
        """Validate and return the configured Gemini model identifier."""
        cleaned = (self.gemini_model or "").strip()
        if not cleaned or any(ch.isspace() for ch in cleaned):
            raise ConfigurationError(
                "GEMINI_MODEL is missing or invalid. Set a valid Gemini model identifier (e.g. gemini-2.5-flash)."
            )
        return cleaned

    def __str__(self) -> str:
        key_status = "configured" if self.has_api_key else "missing"
        return (
            f"AIConfig(gemini_model={self.gemini_model!r}, "
            f"gemini_api_key=<{key_status}>, "
            f"timeout_seconds={self.timeout_seconds})"
        )


def load_config(
    env_path: Optional[Path] = DEFAULT_ENV_PATH,
    *,
    override: bool = False,
) -> AIConfig:
    """Load AI configuration from ``.env`` and process environment variables.

    Args:
        env_path: Path to the ``.env`` file. Defaults to ``<repo_root>/.env``.
            Pass ``None`` to skip reading any ``.env`` file.
        override: Whether values in ``env_path`` override existing environment
            variables. Defaults to ``False``.

    Returns:
        An ``AIConfig`` instance. Missing ``GEMINI_API_KEY`` is tolerated on
        load so callers can inspect status before making API requests.
    """
    resolved_env: Optional[Path] = None
    if env_path is not None:
        candidate = Path(env_path)
        if candidate.is_file():
            load_dotenv(dotenv_path=candidate, override=override)
            resolved_env = candidate

    raw_key = os.getenv("GEMINI_API_KEY", "").strip()
    api_key: Optional[str] = raw_key if raw_key else None

    raw_model = os.getenv("GEMINI_MODEL", "").strip()
    model = raw_model if raw_model else DEFAULT_GEMINI_MODEL

    raw_timeout = os.getenv("GEMINI_TIMEOUT_SECONDS", "").strip()
    timeout_seconds = DEFAULT_TIMEOUT_SECONDS
    if raw_timeout:
        try:
            parsed_timeout = float(raw_timeout)
            if parsed_timeout > 0:
                timeout_seconds = parsed_timeout
        except ValueError:
            timeout_seconds = DEFAULT_TIMEOUT_SECONDS

    return AIConfig(
        gemini_api_key=api_key,
        gemini_model=model,
        timeout_seconds=timeout_seconds,
        env_file=resolved_env,
    )
