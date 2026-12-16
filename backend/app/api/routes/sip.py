"""SIP records endpoint: GET /api/sip."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import (
    AuthenticatedAgent,
    get_client_service,
    require_agent_roles,
)
from app.schemas.client import SIPListResponse
from app.services.client_service import ClientService

router = APIRouter(tags=["SIP Records"])
_agent_role_dep = require_agent_roles("distributor", "supervisor", "admin")


@router.get("/sip", response_model=SIPListResponse, summary="List agent-scoped SIP records")
def list_sip_records(
    client_id: Optional[str] = Query(default=None, min_length=1, max_length=32),
    current_agent: AuthenticatedAgent = Depends(_agent_role_dep),
    client_service: ClientService = Depends(get_client_service),
) -> SIPListResponse:
    """Return SIP records belonging exclusively to the authenticated agent's clients."""
    return client_service.list_sips(agent_id=current_agent.agent_id, client_id=client_id)
