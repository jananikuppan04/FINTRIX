"""Agent activity history endpoint: GET /api/history."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import (
    AuthenticatedAgent,
    get_history_service,
    require_agent_roles,
)
from app.schemas.history import HistoryListResponse
from app.services.history_service import HistoryService

router = APIRouter(tags=["Audit History"])
_agent_role_dep = require_agent_roles("distributor", "supervisor", "admin")


@router.get("/history", response_model=HistoryListResponse, summary="List agent activity history")
def list_history(
    limit: int = Query(default=50, ge=1, le=200),
    current_agent: AuthenticatedAgent = Depends(_agent_role_dep),
    history_service: HistoryService = Depends(get_history_service),
) -> HistoryListResponse:
    """Return audit activity history scoped exclusively to the authenticated agent."""
    return history_service.list_history(agent_id=current_agent.agent_id, limit=limit)
