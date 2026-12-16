"""Agent-scoped client CRUD endpoints (/api/clients)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.api.dependencies import (
    AuthenticatedAgent,
    get_client_service,
    require_agent_roles,
)
from app.schemas.client import (
    ClientListResponse,
    ClientSummary,
    CreateClientRequest,
    UpdateClientRequest,
)
from app.services.client_service import ClientService

router = APIRouter(tags=["Clients"])
_agent_role_dep = require_agent_roles("distributor", "supervisor", "admin")


@router.get("/clients", response_model=ClientListResponse, summary="List assigned clients")
def list_clients(
    current_agent: AuthenticatedAgent = Depends(_agent_role_dep),
    client_service: ClientService = Depends(get_client_service),
) -> ClientListResponse:
    """Return clients assigned exclusively to the authenticated agent."""
    return client_service.list_assigned_clients(agent_id=current_agent.agent_id)


@router.get(
    "/clients/{client_id}",
    response_model=ClientSummary,
    summary="Get a single assigned client",
)
def get_client(
    client_id: str,
    current_agent: AuthenticatedAgent = Depends(_agent_role_dep),
    client_service: ClientService = Depends(get_client_service),
) -> ClientSummary:
    """Return a single client if assigned to the authenticated agent."""
    return client_service.get_assigned_client(
        agent_id=current_agent.agent_id,
        client_id=client_id,
    )


@router.post(
    "/clients",
    response_model=ClientSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new client assigned to the authenticated agent",
)
def create_client(
    payload: CreateClientRequest,
    current_agent: AuthenticatedAgent = Depends(_agent_role_dep),
    client_service: ClientService = Depends(get_client_service),
) -> ClientSummary:
    """Create a client owned by the authenticated agent."""
    return client_service.create_assigned_client(
        agent_id=current_agent.agent_id,
        payload=payload,
    )


@router.put(
    "/clients/{client_id}",
    response_model=ClientSummary,
    summary="Update an existing assigned client",
)
def update_client(
    client_id: str,
    payload: UpdateClientRequest,
    current_agent: AuthenticatedAgent = Depends(_agent_role_dep),
    client_service: ClientService = Depends(get_client_service),
) -> ClientSummary:
    """Update profile fields on a client owned by the authenticated agent."""
    return client_service.update_assigned_client(
        agent_id=current_agent.agent_id,
        client_id=client_id,
        payload=payload,
    )
