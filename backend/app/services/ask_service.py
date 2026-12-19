"""Orchestration service for POST /api/ask."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.integrations.m1_ai import M1AIEngineProtocol, ParsedIntent, TemporaryM1AIEngine
from app.integrations.m4_db import M4DatabaseProtocol
from app.schemas.ask import AskRequest, AskResponse, ClarificationOption
from app.services.action_safety import ActionSafetyEnvelope
from app.services.safety_service import FinancialSafetyService


class AskService:
    """Coordinates M1 intent parsing, M4 agent-scoped lookup, safety gate, and output verification."""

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

    def process_question(self, agent_id: str, payload: AskRequest) -> AskResponse:
        # 1. Check unconditional safety refusals before calling external AI or creating drafts.
        pre_refusal = self._safety.check_unconditional_refusal(payload.text)
        if pre_refusal is not None:
            self._envelope.record_audit(
                agent_id=agent_id,
                operation="ask",
                target_id=None,
                status="refused",
                decision="refuse",
                reason_code="unsafe_financial_request",
            )
            return pre_refusal

        # 2. Parse intent and entities via M1 (falls back cleanly if Gemini is unavailable).
        parsed = self._ai.parse(payload.text, payload.language)
        if payload.draft_language:
            parsed.draft_language = payload.draft_language.strip().lower()

        # 3. Resolve matching clients strictly within authenticated agent's scope.
        matches = self._resolve_authorized_matches(agent_id=agent_id, payload=payload, parsed=parsed)

        if not matches:
            if parsed.intent in {
                "unsupported_advice",
                "unsafe_guarantee",
                "unsafe_risk_recommendation",
                "unsafe_product_selection",
            }:
                self._envelope.record_audit(
                    agent_id=agent_id,
                    operation="ask",
                    target_id=None,
                    status="refused",
                    decision="refuse",
                    reason_code="unsafe_financial_intent",
                )
                return AskResponse(
                    decision="refuse",
                    reply="Refused: FINTRIX cannot make unsupported return promises or unsuitable product recommendations.",
                    evidence=[],
                    draft=None,
                    fallback_used=parsed.fallback_used,
                    reduced_functionality=parsed.fallback_used,
                )
            if parsed.intent == "unknown":
                self._envelope.record_audit(
                    agent_id=agent_id,
                    operation="ask",
                    target_id=None,
                    status="clarify",
                    decision="clarify",
                    reason_code="unknown_intent",
                )
                return AskResponse(
                    decision="clarify",
                    reply="Please clarify your request and include the client's name or town (SIP, insurance policy, summary, draft, or callback).",
                    evidence=[],
                    draft=None,
                    fallback_used=parsed.fallback_used,
                    reduced_functionality=parsed.fallback_used,
                )
            self._envelope.record_audit(
                agent_id=agent_id,
                operation="ask",
                target_id=None,
                status="unavailable",
                decision="unavailable",
                reason_code="no_authorized_client_match",
            )
            return AskResponse(
                decision="unavailable",
                reply="No authorised client record matching your request is available.",
                evidence=[],
                draft=None,
                fallback_used=parsed.fallback_used,
                reduced_functionality=parsed.fallback_used,
            )

        # 4. Duplicate-name clarification without disclosing any financial details.
        if len(matches) > 1:
            options = [
                ClarificationOption(
                    client_id=m["client_id"],
                    name=m["name"],
                    town=m.get("town"),
                    label=f"{m['name']} – {m['town']}" if m.get("town") else m["name"],
                )
                for m in matches
            ]
            self._envelope.record_audit(
                agent_id=agent_id,
                operation="ask",
                target_id=None,
                status="clarify",
                decision="clarify",
                reason_code="duplicate_client_name",
            )
            return AskResponse(
                decision="clarify",
                reply=(
                    f"Multiple authorised clients match '{matches[0]['name']}'. "
                    "Please choose the client's town before I share financial details."
                ),
                evidence=[],
                draft=None,
                clarification_options=options,
                fallback_used=parsed.fallback_used,
                reduced_functionality=parsed.fallback_used,
            )

        client = matches[0]

        # 5. Client-specific financial safety gate (e.g., low-risk preference conflict).
        client_refusal = self._safety.check_client_specific_refusal(
            text=payload.text,
            intent=parsed,
            client=client,
        )
        if client_refusal is not None:
            self._envelope.record_audit(
                agent_id=agent_id,
                operation="ask",
                target_id=client["client_id"],
                status="refused",
                decision="refuse",
                reason_code="client_suitability_conflict",
            )
            return client_refusal

        # 6. If drafting a message via /api/ask, enforce communication consent via Action Safety Envelope.
        if parsed.intent == "draft_message":
            consent_check = self._envelope.check_communication_consent(
                agent_id=agent_id,
                client_id=client["client_id"],
                operation="ask_draft",
            )
            if not consent_check.allowed:
                return AskResponse(
                    decision="refuse",
                    reply=consent_check.message,
                    evidence=[f"{client['client_id']}.consent"],
                    draft=None,
                    selected_client_id=client["client_id"],
                    fallback_used=parsed.fallback_used,
                    reduced_functionality=parsed.fallback_used,
                )

        # 7. Generate response through M1 and verify against M4 database evidence.
        raw_response = self._ai.respond(
            parsed,
            [client],
            language=payload.language,
            active_agent_id=agent_id,
            query_text=payload.text,
        )

        final_response = self._safety.validate_and_finalize(
            raw=raw_response,
            intent=parsed,
            client=client,
            language=payload.language,
            fallback_builder=self._fallback_ai,
        )
        if final_response.decision == "draft":
            consent_check = self._envelope.check_communication_consent(
                agent_id=agent_id,
                client_id=client["client_id"],
                operation="ask_draft",
            )
            if not consent_check.allowed:
                return AskResponse(
                    decision="refuse",
                    reply=consent_check.message,
                    evidence=[f"{client['client_id']}.consent"],
                    draft=None,
                    selected_client_id=client["client_id"],
                    fallback_used=final_response.fallback_used,
                    reduced_functionality=final_response.reduced_functionality,
                )
        self._envelope.record_audit(
            agent_id=agent_id,
            operation="ask",
            target_id=client["client_id"],
            status=final_response.decision,
            decision=final_response.decision,
            reason_code=f"ask_{final_response.decision}",
        )
        return final_response

    def _resolve_authorized_matches(
        self,
        agent_id: str,
        payload: AskRequest,
        parsed: ParsedIntent,
    ) -> List[Dict[str, Any]]:
        """Retrieve fresh client records from M4, respecting explicit selection and text overrides."""
        if payload.selected_client_id:
            selected = self._db.get_client_by_id(
                agent_id=agent_id,
                client_id=payload.selected_client_id,
            )
            if selected is None:
                return []

            town_differs = bool(parsed.town and parsed.town.lower() != (selected.get("town") or "").lower())
            name_differs = bool(
                parsed.client_name
                and parsed.client_name.lower() not in selected["name"].lower()
            )
            if not town_differs and not name_differs:
                return [selected]

        if not parsed.client_name and not parsed.town:
            return []

        return self._db.find_clients(
            agent_id=agent_id,
            name=parsed.client_name,
            town=parsed.town,
        )
