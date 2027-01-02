"""FastAPI application factory and configuration for FINTRIX M3 Backend."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import ask, auth, clients, health, history, insurance, messages, sip, tasks, voice
from app.api.routes import pulse
from app.api.routes import commitments
from app.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import get_logger
from app.core.rate_limit import SlidingWindowRateLimiter
from app.integrations.m1_ai import M1AIEngineProtocol, load_m1_engine
from app.integrations.m4_db import M4DatabaseProtocol, load_m4_repository
from app.integrations.sarvam_stt import SarvamSTTClient
from app.services.safety_service import FinancialSafetyService

logger = get_logger("fintrix.main")


def create_app(
    settings: Optional[Settings] = None,
    db_repo: Optional[M4DatabaseProtocol] = None,
    ai_engine: Optional[M1AIEngineProtocol] = None,
) -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    resolved_settings = settings or get_settings()
    resolved_settings.validate_startup()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        logger.info("FINTRIX M3 Backend started (env=%s)", resolved_settings.app_env)
        yield
        logger.info("FINTRIX M3 Backend shutting down")

    app = FastAPI(
        title=resolved_settings.app_name,
        version="1.1.0",
        description="FINTRIX M3 FastAPI Backend integrating M1 AI Engine, M4 SQLite DB, and M2/M5 Frontend.",
        lifespan=lifespan,
    )

    app.state.settings = resolved_settings
    resolved_db = db_repo or load_m4_repository(resolved_settings)
    if (
        resolved_settings.app_env.strip().lower() == "production"
        and getattr(resolved_db, "integration_mode", "") == "temporary_m3_sqlite_double"
    ):
        raise RuntimeError(
            "TemporaryM4SQLiteRepository cannot be used when APP_ENV=production."
        )
    app.state.db_repo = resolved_db
    app.state.ai_engine = ai_engine or load_m1_engine(resolved_settings)
    app.state.safety_service = FinancialSafetyService()
    app.state.login_rate_limiter = SlidingWindowRateLimiter(
        max_requests=resolved_settings.rate_limit_login_max,
        window_seconds=resolved_settings.rate_limit_login_window_seconds,
    )
    app.state.ask_rate_limiter = SlidingWindowRateLimiter(
        max_requests=resolved_settings.rate_limit_ask_max,
        window_seconds=resolved_settings.rate_limit_ask_window_seconds,
    )
    app.state.voice_agent_rate_limiter = SlidingWindowRateLimiter(
        max_requests=resolved_settings.rate_limit_voice_max,
        window_seconds=resolved_settings.rate_limit_voice_window_seconds,
    )
    app.state.voice_global_rate_limiter = SlidingWindowRateLimiter(
        max_requests=resolved_settings.rate_limit_voice_global_max,
        window_seconds=resolved_settings.rate_limit_voice_window_seconds,
    )
    app.state.sarvam_client = SarvamSTTClient(resolved_settings)

    @app.middleware("http")
    async def enforce_request_size_limit(request: Request, call_next):
        is_voice_multipart = (
            request.method.upper() == "POST"
            and request.url.path == "/api/voice/transcribe"
            and request.headers.get("content-type", "").lower().startswith("multipart/form-data")
        )
        if is_voice_multipart:
            voice_limit = (
                resolved_settings.sarvam_max_audio_bytes
                + max(0, resolved_settings.voice_multipart_overhead_bytes)
            )
            content_length = request.headers.get("content-length")
            if content_length:
                try:
                    if int(content_length) > voice_limit:
                        return JSONResponse(
                            status_code=413,
                            content={
                                "detail": f"Audio upload exceeds {resolved_settings.sarvam_max_audio_mb} MB limit.",
                                "code": "payload_too_large",
                            },
                        )
                except ValueError:
                    return JSONResponse(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        content={"detail": "Invalid Content-Length header.", "code": "bad_request"},
                    )
            # Do not call await request.body() here; parse_bounded_multipart_audio streams incrementally.
            return await call_next(request)

        max_bytes = resolved_settings.max_request_bytes
        if max_bytes > 0:
            content_length = request.headers.get("content-length")
            if content_length:
                try:
                    if int(content_length) > max_bytes:
                        return JSONResponse(
                            status_code=413,
                            content={
                                "detail": f"Request payload exceeds {max_bytes} bytes limit.",
                                "code": "payload_too_large",
                            },
                        )
                except ValueError:
                    return JSONResponse(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        content={"detail": "Invalid Content-Length header.", "code": "bad_request"},
                    )
            body = await request.body()
            if len(body) > max_bytes:
                return JSONResponse(
                    status_code=413,
                    content={
                        "detail": f"Request payload exceeds {max_bytes} bytes limit.",
                        "code": "payload_too_large",
                    },
                )
        return await call_next(request)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Accept"],
    )

    register_exception_handlers(app)

    app.include_router(health.router, prefix="/api")
    app.include_router(auth.router, prefix="/api")
    app.include_router(clients.router, prefix="/api")
    app.include_router(ask.router, prefix="/api")
    app.include_router(sip.router, prefix="/api")
    app.include_router(insurance.router, prefix="/api")
    app.include_router(tasks.router, prefix="/api")
    app.include_router(messages.router, prefix="/api")
    app.include_router(history.router, prefix="/api")
    app.include_router(voice.router, prefix="/api")
    app.include_router(pulse.router, prefix="/api")
    app.include_router(commitments.router, prefix="/api")

    return app


app = create_app()
