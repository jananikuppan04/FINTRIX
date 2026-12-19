"""Authentication request and response schemas."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field, model_validator


class LoginRequest(BaseModel):
    """Credentials submitted by M2 frontend for agent login."""

    username: Optional[str] = Field(default=None, min_length=1, max_length=64)
    agent_id: Optional[str] = Field(default=None, min_length=1, max_length=32)
    password: str = Field(..., min_length=1, max_length=128)

    @model_validator(mode="after")
    def require_username_or_agent_id(self) -> "LoginRequest":
        identifier = (self.username or self.agent_id or "").strip()
        if not identifier:
            raise ValueError("Either username or agent_id must be provided.")
        return self

    @property
    def login_identifier(self) -> str:
        return (self.username or self.agent_id or "").strip()


class AgentProfile(BaseModel):
    """Authenticated agent identity returned to the frontend."""

    agent_id: str
    username: str
    name: str
    role: str = "distributor"


class LoginResponse(BaseModel):
    """Successful login response with JWT access token and agent profile."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    agent: AgentProfile
