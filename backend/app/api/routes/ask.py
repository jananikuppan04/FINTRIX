"""AI assistant endpoint: POST /api/ask."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.dependencies import (
    AuthenticatedAgent,
    enforce_ask_rate_limit,
    get_ask_service,
    require_agent_roles,
)
from app.schemas.ask import AskRequest, AskResponse
from app.services.ask_service import AskService

router = APIRouter(tags=["AI Assistant"])
_agent_role_dep = require_agent_roles("distributor", "supervisor", "admin")


@router.post(
    "/ask",
    response_model=AskResponse,
    dependencies=[Depends(enforce_ask_rate_limit)],
    summary="Process an agent question or draft request",
)
def ask_assistant(
    payload: AskRequest,
    current_agent: AuthenticatedAgent = Depends(_agent_role_dep),
    ask_service: AskService = Depends(get_ask_service),
) -> AskResponse:
    """Parse intent via M1, fetch authorized M4 records, enforce financial safety, and respond."""
    return ask_service.process_question(agent_id=current_agent.agent_id, payload=payload)
