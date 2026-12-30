"""Service for generating reviewable multilingual client message drafts."""

from __future__ import annotations

from typing import Optional

from app.integrations.m1_ai import M1AIEngineProtocol, ParsedIntent, TemporaryM1AIEngine
from app.integrations.m4_db import M4DatabaseProtocol
from app.schemas.message import MessageDraftRequest, MessageDraftResponse
from app.services.action_safety import ActionSafetyEnvelope
from app.services.safety_service import FinancialSafetyService


class MessageDraftService:
    """Generates verified, review-only message drafts with ownership, consent, and safety checks."""

    def __init__(
        self,
        db: M4DatabaseProtocol,
        ai: M1AIEngineProtocol,
        safety: FinancialSafetyService,
        fallback_ai: TemporaryM1AIEngine,
        envelope: Optional[ActionSafetyEnvelope] = None,
    ) -> None:
        self._db = db
        self._ai = ai
        self._safety = safety
        self._fallback_ai = fallback_ai
        self._envelope = envelope or ActionSafetyEnvelope(db)

    def create_draft(self, agent_id: str, payload: MessageDraftRequest) -> MessageDraftResponse:
        # 1. Ownership check via Action Safety Envelope
        client = self._envelope.verify_client_ownership(
            agent_id=agent_id,
            client_id=payload.client_id,
            operation="message_draft",
        )

        # 2. Client communication consent check
        consent_check = self._envelope.check_communication_consent(
            agent_id=agent_id,
            client_id=client["client_id"],
            operation="message_draft",
        )
        if not consent_check.allowed:
            return MessageDraftResponse(
                decision="refuse",
                reply=consent_check.message,
                evidence=[f"{client['client_id']}.consent"],
                draft=None,
            )

        # 3. Unconditional financial safety refusal before creating any draft
        if payload.custom_note:
            pre_refusal = self._safety.check_unconditional_refusal(
                payload.custom_note,
                language=payload.language,
            )
            if pre_refusal is not None:
                self._envelope.record_audit(
                    agent_id=agent_id,
                    operation="message_draft",
                    target_id=client["client_id"],
                    status="refused",
                    decision="refuse",
                    reason_code="unsafe_financial_promise",
                )
                return MessageDraftResponse(
                    decision="refuse",
                    reply=pre_refusal.reply,
                    evidence=[],
                    draft=None,
                )

        parsed = ParsedIntent(
            intent="draft_message",
            client_name=client["name"],
            town=client["town"],
            draft_language=payload.language,
            raw_text=payload.custom_note or f"Draft {payload.topic} reminder",
        )

        scoped_client = dict(client)
        if payload.topic == "sip":
            scoped_client["insurance_policies"] = []
        elif payload.topic == "insurance":
            scoped_client["sip_records"] = []

        if payload.custom_note:
            client_refusal = self._safety.check_client_specific_refusal(
                text=payload.custom_note,
                intent=parsed,
                client=scoped_client,
                language=payload.language,
            )
            if client_refusal is not None:
                self._envelope.record_audit(
                    agent_id=agent_id,
                    operation="message_draft",
                    target_id=client["client_id"],
                    status="refused",
                    decision="refuse",
                    reason_code="client_suitability_conflict",
                )
                return MessageDraftResponse(
                    decision="refuse",
                    reply=client_refusal.reply,
                    evidence=[],
                    draft=None,
                )

        raw = self._ai.respond(
            parsed,
            [scoped_client],
            language=payload.language,
            active_agent_id=agent_id,
            query_text=payload.custom_note,
        )
        finalized = self._safety.validate_and_finalize(
            raw=raw,
            intent=parsed,
            client=scoped_client,
            language=payload.language,
            fallback_builder=self._fallback_ai,
        )
        self._envelope.record_audit(
            agent_id=agent_id,
            operation="message_draft",
            target_id=client["client_id"],
            status=finalized.decision,
            decision=finalized.decision,
            reason_code="review_draft_generated" if finalized.decision == "draft" else finalized.decision,
        )
        return MessageDraftResponse(
            decision=finalized.decision,
            reply=finalized.reply,
            evidence=finalized.evidence,
            draft=finalized.draft,
            fallback_used=finalized.fallback_used,
            reduced_functionality=finalized.reduced_functionality,
        )
