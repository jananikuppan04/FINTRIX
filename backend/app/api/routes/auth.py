"""Agent authentication endpoint: POST /api/login."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.dependencies import enforce_login_rate_limit, get_auth_service
from app.schemas.auth import LoginRequest, LoginResponse
from app.services.auth_service import AuthService

router = APIRouter(tags=["Authentication"])


@router.post(
    "/login",
    response_model=LoginResponse,
    dependencies=[Depends(enforce_login_rate_limit)],
    summary="Authenticate an agent",
)
def login(
    payload: LoginRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> LoginResponse:
    """Validate credentials and establish a JWT-authenticated session."""
    return auth_service.login(payload)
