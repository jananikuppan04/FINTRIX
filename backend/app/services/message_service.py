"""Service for generating reviewable multilingual client message drafts."""

from __future__ import annotations

from app.core.exceptions import ResourceNotFoundError
from app.integrations.m1_ai import M1AIEngineProtocol, ParsedIntent, TemporaryM1AIEngine
from app.integrations.m4_db import M4DatabaseProtocol
from app.schemas.message import MessageDraftRequest, MessageDraftResponse
from app.services.safety_service import FinancialSafetyService


class MessageDraftService:
    """Generates verified, review-only message drafts without auto-sending."""

    def __init__(
        self,
        db: M4DatabaseProtocol,
        ai: M1AIEngineProtocol,
        safety: FinancialSafetyService,
        fallback_ai: TemporaryM1AIEngine,
    ) -> None:
        self._db = db
        self._ai = ai
        self._safety = safety
        self._fallback_ai = fallback_ai

    def create_draft(self, agent_id: str, payload: MessageDraftRequest) -> MessageDraftResponse:
        client = self._db.get_client_by_id(agent_id=agent_id, client_id=payload.client_id)
        if not client:
            raise ResourceNotFoundError("Client record was not found.")

        if payload.custom_note:
            pre_refusal = self._safety.check_unconditional_refusal(payload.custom_note)
            if pre_refusal is not None:
                self._db.log_audit(agent_id, "message_draft_refuse", client["client_id"], "refused")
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

        # Restrict records to the requested topic so SIP and policy values are never confused.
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
            )
            if client_refusal is not None:
                self._db.log_audit(agent_id, "message_draft_refuse", client["client_id"], "refused")
                return MessageDraftResponse(
                    decision="refuse",
                    reply=client_refusal.reply,
                    evidence=[],
                    draft=None,
                )

        raw = self._ai.respond(parsed, [scoped_client], language=payload.language)
        finalized = self._safety.validate_and_finalize(
            raw=raw,
            intent=parsed,
            client=scoped_client,
            language=payload.language,
            fallback_builder=self._fallback_ai,
        )
        self._db.log_audit(agent_id, "message_draft", client["client_id"], finalized.decision)
        return MessageDraftResponse(
            decision=finalized.decision,
            reply=finalized.reply,
            evidence=finalized.evidence,
            draft=finalized.draft,
            fallback_used=finalized.fallback_used,
            reduced_functionality=finalized.reduced_functionality,
        )
