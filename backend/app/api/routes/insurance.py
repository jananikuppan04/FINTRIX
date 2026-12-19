"""Insurance policies endpoint: GET /api/insurance."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import (
    AuthenticatedAgent,
    get_client_service,
    require_agent_roles,
)
from app.schemas.client import InsuranceListResponse
from app.services.client_service import ClientService

router = APIRouter(tags=["Insurance Policies"])
_agent_role_dep = require_agent_roles("distributor", "supervisor", "admin")


@router.get(
    "/insurance",
    response_model=InsuranceListResponse,
    summary="List agent-scoped insurance policies",
)
def list_insurance_policies(
    client_id: Optional[str] = Query(default=None, min_length=1, max_length=32),
    current_agent: AuthenticatedAgent = Depends(_agent_role_dep),
    client_service: ClientService = Depends(get_client_service),
) -> InsuranceListResponse:
    """Return insurance policies belonging exclusively to the authenticated agent's clients."""
    return client_service.list_policies(agent_id=current_agent.agent_id, client_id=client_id)
