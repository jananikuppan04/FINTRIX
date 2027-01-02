"""Authenticated FINTRIX Pulse endpoint."""

from datetime import date
from fastapi import APIRouter, Depends, Query

from app.api.dependencies import (
    AuthenticatedAgent,
    get_client_service,
    get_task_service,
    require_agent_roles,
)
from app.schemas.pulse import PulseResponse
from app.services.client_service import ClientService
from app.services.task_service import TaskService
from app.services.pulse_service import build_pulse


router = APIRouter(tags=["FINTRIX Pulse"])

_agent_role_dep = require_agent_roles(
    "distributor", "supervisor", "admin"
)


@router.get(
    "/pulse",
    response_model=PulseResponse,
    summary="Retrieve prioritized financial alerts",
)
def get_pulse(
    window_days: int = Query(default=14, ge=1, le=90),
    current_agent: AuthenticatedAgent = Depends(_agent_role_dep),
    client_service: ClientService = Depends(get_client_service),
    task_service: TaskService = Depends(get_task_service),
) -> PulseResponse:
    return build_pulse(
        agent_id=current_agent.agent_id,
        client_service=client_service,
        task_service=task_service,
        today=date.today(),
        window_days=window_days,
    )
