"""Agent-scoped client, SIP, and insurance retrieval/management service."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.core.exceptions import ResourceNotFoundError, ValidationDomainError
from app.integrations.m4_db import M4DatabaseProtocol
from app.schemas.client import (
    ClientListResponse,
    ClientSummary,
    CreateClientRequest,
    InsuranceListResponse,
    InsurancePolicyRecord,
    SIPListResponse,
    SIPRecord,
    UpdateClientRequest,
)


def to_client_summary(record: Dict[str, Any]) -> ClientSummary:
    """Convert raw M4 client dictionary into a validated ClientSummary schema."""
    return ClientSummary(
        client_id=record["client_id"],
        name=record["name"],
        town=record["town"],
        risk_preference=record.get("risk_preference", "low"),
        preferred_language=record.get("preferred_language", "en"),
        sip_records=[SIPRecord(**sip) for sip in record.get("sip_records", [])],
        insurance_policies=[
            InsurancePolicyRecord(**pol) for pol in record.get("insurance_policies", [])
        ],
    )


class ClientService:
    """Provides strictly agent-scoped client, SIP, and insurance operations via M4."""

    def __init__(self, db: M4DatabaseProtocol) -> None:
        self._db = db

    def list_assigned_clients(self, agent_id: str) -> ClientListResponse:
        rows = self._db.list_clients(agent_id=agent_id)
        clients = [to_client_summary(row) for row in rows]
        return ClientListResponse(agent_id=agent_id, count=len(clients), clients=clients)

    def get_assigned_client(self, agent_id: str, client_id: str) -> ClientSummary:
        row = self._db.get_client_by_id(agent_id=agent_id, client_id=client_id)
        if not row:
            raise ResourceNotFoundError("Client record was not found.")
        return to_client_summary(row)

    def create_assigned_client(self, agent_id: str, payload: CreateClientRequest) -> ClientSummary:
        row = self._db.create_client(
            agent_id=agent_id,
            name=payload.name,
            town=payload.town,
            risk_preference=payload.risk_preference,
            preferred_language=payload.preferred_language,
        )
        self._db.log_audit(agent_id, "create_client", row["client_id"], "committed")
        return to_client_summary(row)

    def update_assigned_client(
        self,
        agent_id: str,
        client_id: str,
        payload: UpdateClientRequest,
    ) -> ClientSummary:
        if (
            payload.name is None
            and payload.town is None
            and payload.risk_preference is None
            and payload.preferred_language is None
        ):
            raise ValidationDomainError("At least one client field must be provided for update.")

        row = self._db.update_client(
            agent_id=agent_id,
            client_id=client_id,
            name=payload.name,
            town=payload.town,
            risk_preference=payload.risk_preference,
            preferred_language=payload.preferred_language,
        )
        if not row:
            raise ResourceNotFoundError("Client record was not found.")
        self._db.log_audit(agent_id, "update_client", row["client_id"], "committed")
        return to_client_summary(row)

    def list_sips(self, agent_id: str, client_id: Optional[str] = None) -> SIPListResponse:
        if client_id is not None:
            client = self._db.get_client_by_id(agent_id=agent_id, client_id=client_id)
            if not client:
                raise ResourceNotFoundError("Client record was not found.")
        rows = self._db.get_sips(agent_id=agent_id, client_id=client_id)
        records = [SIPRecord(**r) for r in rows]
        return SIPListResponse(agent_id=agent_id, count=len(records), sip_records=records)

    def list_policies(
        self,
        agent_id: str,
        client_id: Optional[str] = None,
    ) -> InsuranceListResponse:
        if client_id is not None:
            client = self._db.get_client_by_id(agent_id=agent_id, client_id=client_id)
            if not client:
                raise ResourceNotFoundError("Client record was not found.")
        rows = self._db.get_policies(agent_id=agent_id, client_id=client_id)
        records = [InsurancePolicyRecord(**r) for r in rows]
        return InsuranceListResponse(
            agent_id=agent_id,
            count=len(records),
            insurance_policies=records,
        )

    def find_matching_clients(
        self,
        agent_id: str,
        name: Optional[str] = None,
        town: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        return self._db.find_clients(agent_id=agent_id, name=name, town=town)
