"""Health and readiness endpoints: GET /api/health and GET /api/ready."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status

from app.api.dependencies import get_ai_engine, get_app_settings, get_db_repo
from app.config import Settings
from app.integrations.m1_ai import M1AIEngineProtocol
from app.integrations.m4_db import M4DatabaseProtocol
from app.schemas.health import HealthResponse, ReadinessResponse

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse, summary="Check backend availability")
def health_check(
    settings: Settings = Depends(get_app_settings),
    db: M4DatabaseProtocol = Depends(get_db_repo),
    ai: M1AIEngineProtocol = Depends(get_ai_engine),
) -> HealthResponse:
    """Return backend health status without exposing secrets."""
    db_ok = db.health_check()
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        service=settings.app_name,
        environment=settings.app_env,
        database="connected" if db_ok else "unavailable",
        gemini_configured=settings.is_gemini_configured,
        integrations={
            "m1_ai": ai.integration_mode,
            "m4_database": db.integration_mode,
        },
    )


@router.get("/ready", response_model=ReadinessResponse, summary="Readiness probe")
def readiness_check(
    response: Response,
    settings: Settings = Depends(get_app_settings),
    db: M4DatabaseProtocol = Depends(get_db_repo),
) -> ReadinessResponse:
    """Verify database connectivity before serving traffic."""
    db_ok = db.health_check()
    if not db_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        ready=db_ok,
        database="connected" if db_ok else "unavailable",
        environment=settings.app_env,
    )
