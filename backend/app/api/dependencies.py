"""FastAPI dependencies for configuration, integrations, services, rate limits, and auth."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings
from app.core.exceptions import AuthenticationError, AuthorizationError, RateLimitError
from app.core.security import decode_access_token
from app.integrations.m1_ai import M1AIEngineProtocol, TemporaryM1AIEngine
from app.integrations.m4_db import M4DatabaseProtocol
from app.integrations.sarvam_stt import SarvamSTTClient
from app.services.action_safety import ActionSafetyEnvelope
from app.services.ask_service import AskService
from app.services.auth_service import AuthService
from app.services.client_service import ClientService
from app.services.history_service import HistoryService
from app.services.message_service import MessageDraftService
from app.services.safety_service import FinancialSafetyService
from app.services.task_service import TaskService
from app.services.voice_service import VoiceService

_bearer_scheme = HTTPBearer(auto_error=False)
_DEFAULT_AGENT_ROLES = ("distributor", "supervisor", "admin")


@dataclass(frozen=True)
class AuthenticatedAgent:
    """Verified agent identity extracted strictly from JWT claims."""

    agent_id: str
    name: str
    role: str


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db_repo(request: Request) -> M4DatabaseProtocol:
    return request.app.state.db_repo


def get_ai_engine(request: Request) -> M1AIEngineProtocol:
    return request.app.state.ai_engine


def get_safety_service(request: Request) -> FinancialSafetyService:
    return request.app.state.safety_service


def get_current_agent(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
    settings: Settings = Depends(get_app_settings),
) -> AuthenticatedAgent:
    """Authenticate Bearer JWT and return the verified agent identity."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("Authentication required.")
    payload = decode_access_token(credentials.credentials, settings)
    return AuthenticatedAgent(
        agent_id=str(payload["sub"]),
        name=str(payload.get("name", payload["sub"])),
        role=str(payload.get("role", "distributor")),
    )


def require_agent_roles(*allowed_roles: str) -> Callable[[AuthenticatedAgent], AuthenticatedAgent]:
    """Enforce role-based authorization (403 Forbidden) on authenticated agents."""
    accepted = {r.lower() for r in (allowed_roles or _DEFAULT_AGENT_ROLES)}

    def _checker(
        current_agent: AuthenticatedAgent = Depends(get_current_agent),
    ) -> AuthenticatedAgent:
        if current_agent.role.lower() not in accepted:
            raise AuthorizationError("Agent role is not authorized for this resource.")
        return current_agent

    return _checker


def enforce_login_rate_limit(
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> None:
    """Enforce sliding-window rate limiting on login attempts."""
    if not settings.rate_limit_enabled:
        return
    client_ip = request.client.host if request.client else "unknown"
    allowed, retry_after = request.app.state.login_rate_limiter.check(f"login:{client_ip}")
    if not allowed:
        raise RateLimitError(retry_after=retry_after)


def enforce_ask_rate_limit(
    request: Request,
    current_agent: AuthenticatedAgent = Depends(get_current_agent),
    settings: Settings = Depends(get_app_settings),
) -> None:
    """Enforce sliding-window rate limiting on AI ask requests per agent."""
    if not settings.rate_limit_enabled:
        return
    allowed, retry_after = request.app.state.ask_rate_limiter.check(f"ask:{current_agent.agent_id}")
    if not allowed:
        raise RateLimitError(retry_after=retry_after)


def enforce_voice_rate_limit(
    request: Request,
    current_agent: AuthenticatedAgent = Depends(get_current_agent),
    settings: Settings = Depends(get_app_settings),
) -> None:
    """Enforce per-agent and process-local provider safeguard rate limits on voice transcription."""
    if not settings.rate_limit_enabled:
        return
    allowed_agent, retry_agent = request.app.state.voice_agent_rate_limiter.check(
        f"voice:{current_agent.agent_id}"
    )
    if not allowed_agent:
        raise RateLimitError(retry_after=retry_agent)
    allowed_global, retry_global = request.app.state.voice_global_rate_limiter.check(
        "voice:sarvam_process_guard"
    )
    if not allowed_global:
        raise RateLimitError(retry_after=retry_global)


def get_action_safety_envelope(
    db: M4DatabaseProtocol = Depends(get_db_repo),
) -> ActionSafetyEnvelope:
    return ActionSafetyEnvelope(db=db)


def get_auth_service(
    db: M4DatabaseProtocol = Depends(get_db_repo),
    settings: Settings = Depends(get_app_settings),
) -> AuthService:
    return AuthService(db=db, settings=settings)


def get_client_service(
    db: M4DatabaseProtocol = Depends(get_db_repo),
    envelope: ActionSafetyEnvelope = Depends(get_action_safety_envelope),
) -> ClientService:
    return ClientService(db=db, envelope=envelope)


def get_ask_service(
    db: M4DatabaseProtocol = Depends(get_db_repo),
    ai: M1AIEngineProtocol = Depends(get_ai_engine),
    safety: FinancialSafetyService = Depends(get_safety_service),
    settings: Settings = Depends(get_app_settings),
    envelope: ActionSafetyEnvelope = Depends(get_action_safety_envelope),
) -> AskService:
    fallback_ai = ai if isinstance(ai, TemporaryM1AIEngine) else TemporaryM1AIEngine(settings)
    return AskService(db=db, ai=ai, safety=safety, fallback_ai=fallback_ai, envelope=envelope)


def get_task_service(
    db: M4DatabaseProtocol = Depends(get_db_repo),
    envelope: ActionSafetyEnvelope = Depends(get_action_safety_envelope),
) -> TaskService:
    return TaskService(db=db, envelope=envelope)


def get_message_draft_service(
    db: M4DatabaseProtocol = Depends(get_db_repo),
    ai: M1AIEngineProtocol = Depends(get_ai_engine),
    safety: FinancialSafetyService = Depends(get_safety_service),
    settings: Settings = Depends(get_app_settings),
    envelope: ActionSafetyEnvelope = Depends(get_action_safety_envelope),
) -> MessageDraftService:
    fallback_ai = ai if isinstance(ai, TemporaryM1AIEngine) else TemporaryM1AIEngine(settings)
    return MessageDraftService(db=db, ai=ai, safety=safety, fallback_ai=fallback_ai, envelope=envelope)


def get_history_service(
    db: M4DatabaseProtocol = Depends(get_db_repo),
) -> HistoryService:
    return HistoryService(db=db)


def get_sarvam_client(request: Request) -> SarvamSTTClient:
    return request.app.state.sarvam_client


def get_voice_service(
    settings: Settings = Depends(get_app_settings),
    sarvam_client: SarvamSTTClient = Depends(get_sarvam_client),
    envelope: ActionSafetyEnvelope = Depends(get_action_safety_envelope),
) -> VoiceService:
    return VoiceService(
        settings=settings,
        sarvam_client=sarvam_client,
        envelope=envelope,
    )
