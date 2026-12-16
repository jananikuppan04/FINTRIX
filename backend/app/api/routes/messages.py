"""Reviewable message draft endpoint: POST /api/messages/draft."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.dependencies import (
    AuthenticatedAgent,
    enforce_ask_rate_limit,
    get_message_draft_service,
    require_agent_roles,
)
from app.schemas.message import MessageDraftRequest, MessageDraftResponse
from app.services.message_service import MessageDraftService

router = APIRouter(tags=["Message Drafts"])
_agent_role_dep = require_agent_roles("distributor", "supervisor", "admin")


@router.post(
    "/messages/draft",
    response_model=MessageDraftResponse,
    dependencies=[Depends(enforce_ask_rate_limit)],
    summary="Generate a reviewable multilingual message draft",
)
def create_message_draft(
    payload: MessageDraftRequest,
    current_agent: AuthenticatedAgent = Depends(_agent_role_dep),
    message_service: MessageDraftService = Depends(get_message_draft_service),
) -> MessageDraftResponse:
    """Draft a client reminder without ever auto-sending or bypassing safety checks."""
    return message_service.create_draft(agent_id=current_agent.agent_id, payload=payload)
