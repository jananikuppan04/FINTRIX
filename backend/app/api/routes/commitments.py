"""Authenticated commitment and payment verification endpoints."""

from datetime import date

from fastapi import APIRouter, Depends, Path

from app.api.dependencies import (
    AuthenticatedAgent,
    get_db_repo,
    get_client_service,
    require_agent_roles,
)
from app.integrations.m4_db import M4DatabaseProtocol
from app.schemas.commitment import (
    CommitmentListResponse,
    CommitmentMutationResponse,
    CreateCommitmentRequest,
    VerifyPaymentRequest,
)
from app.services.commitment_service import CommitmentService
from app.services.client_service import ClientService
from app.schemas.commitment_preview import (
    CommitmentPreviewRequest,
    CommitmentPreviewResponse,
)
from app.services.commitment_preview_service import preview_commitment


router = APIRouter(tags=["Promise-to-Proof"])
_agent_role_dep = require_agent_roles("distributor", "supervisor", "admin")


def get_commitment_service(
    db: M4DatabaseProtocol = Depends(get_db_repo),
) -> CommitmentService:
    return CommitmentService(db)


@router.get("/commitments", response_model=CommitmentListResponse)
def list_commitments(
    current_agent: AuthenticatedAgent = Depends(_agent_role_dep),
    service: CommitmentService = Depends(get_commitment_service),
):
    return service.list_commitments(current_agent.agent_id)


@router.post("/commitments", response_model=CommitmentMutationResponse)
def create_commitment(
    payload: CreateCommitmentRequest,
    current_agent: AuthenticatedAgent = Depends(_agent_role_dep),
    service: CommitmentService = Depends(get_commitment_service),
):
    return service.create_commitment(current_agent.agent_id, payload)


@router.post(
    "/commitments/{commitment_id}/verify",
    response_model=CommitmentMutationResponse,
)
def verify_commitment_payment(
    payload: VerifyPaymentRequest,
    commitment_id: str = Path(min_length=1, max_length=64),
    current_agent: AuthenticatedAgent = Depends(_agent_role_dep),
    service: CommitmentService = Depends(get_commitment_service),
):
    return service.verify_payment(current_agent.agent_id, commitment_id, payload)


@router.post(
    "/commitments/preview",
    response_model=CommitmentPreviewResponse,
)
def preview_payment_commitment(
    payload: CommitmentPreviewRequest,
    current_agent: AuthenticatedAgent = Depends(_agent_role_dep),
    client_service: ClientService = Depends(get_client_service),
):
    return preview_commitment(
        agent_id=current_agent.agent_id,
        payload=payload,
        client_service=client_service,
        today=date.today(),
    )
