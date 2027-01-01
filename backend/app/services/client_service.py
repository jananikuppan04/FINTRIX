"""Agent-scoped client, SIP, and insurance retrieval/management service."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.core.exceptions import ValidationDomainError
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
from app.services.action_safety import ActionSafetyEnvelope


def to_client_summary(record: Dict[str, Any]) -> ClientSummary:
    """Convert raw M4 client dictionary into a validated ClientSummary schema."""
    return ClientSummary(
        client_id=record["client_id"],
        name=record["name"],
        town=record["town"],
        risk_preference=record.get("risk_preference", "low"),
        preferred_language=record.get("preferred_language", "en"),
        created_at=record.get("created_at"),
        updated_at=record.get("updated_at"),
        sip_records=[SIPRecord(**sip) for sip in record.get("sip_records", [])],
        insurance_policies=[
            InsurancePolicyRecord(**pol) for pol in record.get("insurance_policies", [])
        ],
    )


class ClientService:
    """Provides strictly agent-scoped client, SIP, and insurance operations via M4."""

    def __init__(self, db: M4DatabaseProtocol, envelope: Optional[ActionSafetyEnvelope] = None) -> None:
        self._db = db
        self._envelope = envelope or ActionSafetyEnvelope(db)

    def _client_summary(self, agent_id, row) -> ClientSummary:
        consent = self._db.get_client_consent(
            agent_id, row["client_id"]
        )
        summary = to_client_summary(row)
        summary.messaging_consent = consent["messaging_consent"]
        return summary

    def list_assigned_clients(self, agent_id: str) -> ClientListResponse:
        rows = self._db.list_clients(agent_id=agent_id)
        clients = [self._client_summary(agent_id, row) for row in rows]
        return ClientListResponse(agent_id=agent_id, count=len(clients), clients=clients)

    def get_assigned_client(self, agent_id: str, client_id: str) -> ClientSummary:
        row = self._envelope.verify_client_ownership(
            agent_id=agent_id,
            client_id=client_id,
            operation="get_client",
        )
        return self._client_summary(agent_id, row)

    def create_assigned_client(self, agent_id: str, payload: CreateClientRequest) -> ClientSummary:
        self._envelope.verify_agent_assignment(
            authenticated_agent_id=agent_id,
            requested_agent_id=payload.agent_id,
            operation="create_client",
        )
        row = self._db.create_client(
            agent_id=agent_id,
            name=payload.name,
            town=payload.town,
            risk_preference=payload.risk_preference,
            preferred_language=payload.preferred_language,
        )
        self._db.set_client_consent(
            agent_id=agent_id,
            client_id=row["client_id"],
            messaging_consent=payload.messaging_consent,
        )
        self._envelope.record_audit(
            agent_id=agent_id,
            operation="create_client",
            target_id=row["client_id"],
            status="committed",
            decision="allow",
            reason_code="client_created",
        )
        return self._client_summary(agent_id, row)

    def update_assigned_client(
        self,
        agent_id: str,
        client_id: str,
        payload: UpdateClientRequest,
    ) -> ClientSummary:
        self._envelope.verify_agent_assignment(
            authenticated_agent_id=agent_id,
            requested_agent_id=payload.agent_id,
            operation="update_client",
            target_id=client_id,
        )
        if (
            payload.name is None
            and payload.town is None
            and payload.risk_preference is None
            and payload.preferred_language is None
            and payload.messaging_consent is None
        ):
            raise ValidationDomainError("At least one client field must be provided for update.")

        existing = self._envelope.verify_client_ownership(
            agent_id=agent_id,
            client_id=client_id,
            operation="update_client",
        )
        row = self._db.update_client(
            agent_id=agent_id,
            client_id=existing["client_id"],
            name=payload.name,
            town=payload.town,
            risk_preference=payload.risk_preference,
            preferred_language=payload.preferred_language,
        )
        if payload.messaging_consent is not None:
            self._db.set_client_consent(
                agent_id=agent_id,
                client_id=existing["client_id"],
                messaging_consent=payload.messaging_consent,
            )
        self._envelope.record_audit(
            agent_id=agent_id,
            operation="update_client",
            target_id=existing["client_id"],
            status="committed",
            decision="allow",
            reason_code="client_updated",
        )
        return self._client_summary(agent_id, row or existing)

    def list_sips(self, agent_id: str, client_id: Optional[str] = None) -> SIPListResponse:
        if client_id is not None:
            self._envelope.verify_client_ownership(
                agent_id=agent_id,
                client_id=client_id,
                operation="list_sips",
            )
        rows = self._db.get_sips(agent_id=agent_id, client_id=client_id)
        records = [SIPRecord(**r) for r in rows]
        self._envelope.record_audit(
            agent_id=agent_id,
            operation="list_sips",
            target_id=client_id,
            status="ok",
            decision="allow",
            reason_code="authorized_sip_read",
        )
        return SIPListResponse(agent_id=agent_id, count=len(records), sip_records=records)

    def list_policies(
        self,
        agent_id: str,
        client_id: Optional[str] = None,
    ) -> InsuranceListResponse:
        if client_id is not None:
            self._envelope.verify_client_ownership(
                agent_id=agent_id,
                client_id=client_id,
                operation="list_policies",
            )
        rows = self._db.get_policies(agent_id=agent_id, client_id=client_id)
        records = [InsurancePolicyRecord(**r) for r in rows]
        self._envelope.record_audit(
            agent_id=agent_id,
            operation="list_policies",
            target_id=client_id,
            status="ok",
            decision="allow",
            reason_code="authorized_policy_read",
        )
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
