"""Agent authentication service."""

from __future__ import annotations

from app.config import Settings
from app.core.exceptions import AuthenticationError
from app.core.logging import get_logger
from app.core.security import create_access_token, verify_password
from app.integrations.m4_db import M4DatabaseProtocol
from app.schemas.auth import AgentProfile, LoginRequest, LoginResponse

logger = get_logger("fintrix.auth_service")


class AuthService:
    """Authenticates agents against verified credentials and issues JWTs."""

    def __init__(self, db: M4DatabaseProtocol, settings: Settings) -> None:
        self._db = db
        self._settings = settings

    def login(self, payload: LoginRequest) -> LoginResponse:
        identifier = payload.login_identifier
        agent = self._db.get_agent_for_login(identifier)
        if not agent or not verify_password(payload.password, agent.password_hash):
            logger.warning("Failed login attempt for identifier=%s", identifier)
            raise AuthenticationError("Invalid agent credentials.")

        token, expires_in = create_access_token(
            agent_id=agent.agent_id,
            name=agent.name,
            role=agent.role,
            settings=self._settings,
        )
        self._db.log_audit(
            agent.agent_id,
            "login",
            agent.agent_id,
            "success",
            decision="allow",
            reason_code="valid_credentials",
        )
        return LoginResponse(
            access_token=token,
            token_type="bearer",
            expires_in=expires_in,
            agent=AgentProfile(
                agent_id=agent.agent_id,
                username=agent.username,
                name=agent.name,
                role=agent.role,
            ),
        )
