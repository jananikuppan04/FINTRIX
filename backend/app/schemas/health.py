"""Health and readiness response schemas."""

from __future__ import annotations

from typing import Dict, Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Liveness and dependency status returned by GET /api/health."""

    status: Literal["ok", "degraded"]
    service: str
    environment: str
    database: Literal["connected", "unavailable"]
    gemini_configured: bool
    integrations: Dict[str, str]


class ReadinessResponse(BaseModel):
    """Readiness probe returned by GET /api/ready."""

    ready: bool
    database: Literal["connected", "unavailable"]
    environment: str
