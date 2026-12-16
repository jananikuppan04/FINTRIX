"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import List

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent

# Load backend/.env first if present, then root .env without overriding real env vars.
load_dotenv(BACKEND_DIR / ".env", override=False)
load_dotenv(REPO_ROOT / ".env", override=False)

_EPHEMERAL_DEV_SECRET = secrets.token_urlsafe(32)
_MIN_PROD_SECRET_LENGTH = 32


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_origins(value: str | None) -> List[str]:
    if not value:
        return [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
        ]
    return [origin.strip() for origin in value.split(",") if origin.strip()]


@dataclass(frozen=True)
class Settings:
    """Immutable backend configuration settings."""

    app_name: str = "FINTRIX Backend API"
    app_env: str = "development"
    app_debug: bool = False
    host: str = "127.0.0.1"
    port: int = 8000

    jwt_secret_key: str = _EPHEMERAL_DEV_SECRET
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480

    allowed_origins: List[str] = field(default_factory=list)
    database_path: str = "./backend/fintrix_dev.db"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_timeout_seconds: float = 10.0

    # Security & reliability controls
    max_request_bytes: int = 65536
    rate_limit_enabled: bool = True
    rate_limit_login_max: int = 10
    rate_limit_login_window_seconds: int = 60
    rate_limit_ask_max: int = 30
    rate_limit_ask_window_seconds: int = 60

    demo_ag1_password: str = "fintrix-ag1-demo"
    demo_ag2_password: str = "fintrix-ag2-demo"
    demo_ag3_password: str = "fintrix-ag3-demo"

    @property
    def is_gemini_configured(self) -> bool:
        return bool(self.gemini_api_key and self.gemini_api_key.strip())

    def validate_startup(self) -> None:
        """Fail closed when mandatory production security configuration is missing or weak."""
        if self.app_env.strip().lower() == "production":
            if (
                not self.jwt_secret_key
                or self.jwt_secret_key.startswith("replace-with-")
                or len(self.jwt_secret_key) < _MIN_PROD_SECRET_LENGTH
                or self.jwt_secret_key == _EPHEMERAL_DEV_SECRET
            ):
                raise RuntimeError(
                    "JWT_SECRET_KEY must be explicitly set to at least 32 characters in production."
                )
            if self.app_debug:
                raise RuntimeError("APP_DEBUG must be false in production.")
            if "*" in self.allowed_origins:
                raise RuntimeError("Wildcard CORS origins ('*') are forbidden in production.")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load settings from environment variables."""
    app_env = os.getenv("APP_ENV", "development").strip() or "development"
    raw_secret = os.getenv("JWT_SECRET_KEY", "").strip()
    is_placeholder = not raw_secret or raw_secret.startswith("replace-with-")

    if app_env.lower() == "production":
        if is_placeholder or len(raw_secret) < _MIN_PROD_SECRET_LENGTH:
            raise RuntimeError(
                "JWT_SECRET_KEY must be explicitly set to at least 32 characters in production."
            )
        jwt_secret = raw_secret
    else:
        jwt_secret = _EPHEMERAL_DEV_SECRET if is_placeholder else raw_secret

    raw_db_path = os.getenv("DATABASE_PATH", str(BACKEND_DIR / "fintrix_dev.db")).strip()
    db_path = str(Path(raw_db_path))

    settings = Settings(
        app_name=os.getenv("APP_NAME", "FINTRIX Backend API").strip(),
        app_env=app_env,
        app_debug=_parse_bool(os.getenv("APP_DEBUG"), default=False),
        host=os.getenv("HOST", "127.0.0.1").strip(),
        port=int(os.getenv("PORT", "8000")),
        jwt_secret_key=jwt_secret,
        jwt_algorithm=os.getenv("JWT_ALGORITHM", "HS256").strip() or "HS256",
        jwt_expire_minutes=int(os.getenv("JWT_EXPIRE_MINUTES", "480")),
        allowed_origins=_parse_origins(os.getenv("ALLOWED_ORIGINS")),
        database_path=db_path,
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash",
        gemini_timeout_seconds=float(os.getenv("GEMINI_TIMEOUT_SECONDS", "10.0")),
        max_request_bytes=int(os.getenv("MAX_REQUEST_BYTES", "65536")),
        rate_limit_enabled=_parse_bool(os.getenv("RATE_LIMIT_ENABLED"), default=True),
        rate_limit_login_max=int(os.getenv("RATE_LIMIT_LOGIN_MAX", "10")),
        rate_limit_login_window_seconds=int(os.getenv("RATE_LIMIT_LOGIN_WINDOW_SECONDS", "60")),
        rate_limit_ask_max=int(os.getenv("RATE_LIMIT_ASK_MAX", "30")),
        rate_limit_ask_window_seconds=int(os.getenv("RATE_LIMIT_ASK_WINDOW_SECONDS", "60")),
        demo_ag1_password=os.getenv("DEMO_AG1_PASSWORD", "fintrix-ag1-demo"),
        demo_ag2_password=os.getenv("DEMO_AG2_PASSWORD", "fintrix-ag2-demo"),
        demo_ag3_password=os.getenv("DEMO_AG3_PASSWORD", "fintrix-ag3-demo"),
    )
    settings.validate_startup()
    return settings
