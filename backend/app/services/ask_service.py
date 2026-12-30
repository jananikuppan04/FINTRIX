"""Orchestration service for POST /api/ask."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from app.integrations.m1_ai import M1AIEngineProtocol, ParsedIntent, TemporaryM1AIEngine
from app.integrations.m4_db import M4DatabaseProtocol
from app.schemas.ask import AskRequest, AskResponse, ClarificationOption
from app.services.action_safety import ActionSafetyEnvelope
from app.services.safety_service import FinancialSafetyService

_TELUGU_SCRIPT_RE = re.compile(r"[\u0C00-\u0C7F]")
_DEVANAGARI_SCRIPT_RE = re.compile(r"[\u0900-\u097F]")
_TAMIL_SCRIPT_RE = re.compile(r"[\u0B80-\u0BFF]")


def _short_lang(language: Optional[str]) -> str:
    raw = (language or "en").strip().lower().split("-")[0]
    return raw if raw in {"en", "te", "hi", "ta"} else "en"


def _detect_input_language_hint(text: str, default: str = "en") -> str:
    if _TAMIL_SCRIPT_RE.search(text):
        return "ta"
    if _TELUGU_SCRIPT_RE.search(text):
        return "te"
    if _DEVANAGARI_SCRIPT_RE.search(text):
        return "hi"
    return _short_lang(default)


def _normalize_compare_name(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    try:
        from database.multilingual import normalize_search_name

        return normalize_search_name(value)
    except ImportError:
        return value.strip()


def _normalize_compare_town(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    try:
        from database.multilingual import normalize_search_town

        return normalize_search_town(value)
    except ImportError:
        return value.strip()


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
        resp_lang = _short_lang(payload.language)

        # 1. Check unconditional safety & security refusals before calling external AI or creating drafts.
        pre_refusal = self._safety.check_unconditional_refusal(payload.text, language=resp_lang)
        if pre_refusal is not None:
            is_security = "other agents" in pre_refusal.reply.lower() or "security" in pre_refusal.reply.lower() or "restrictions" in pre_refusal.reply.lower()
            self._envelope.record_audit(
                agent_id=agent_id,
                operation="ask",
                target_id=None,
                status="refused",
                decision="refuse",
                reason_code="security_access_restriction_refused" if is_security else "unsafe_financial_request",
            )
            return pre_refusal

        # 2. Parse intent and entities via M1 using input language hint (never overriding response language).
        parse_lang = _short_lang(payload.input_language) if payload.input_language else _detect_input_language_hint(payload.text, default=resp_lang)
        parsed = self._ai.parse(payload.text, parse_lang)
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
                refusal_replies = {
                    "en": "Refused: FINTRIX cannot make unsupported return promises or unsuitable product recommendations.",
                    "te": "తిరస్కరించబడింది: FINTRIX నిరాధార రాబడి వాగ్దానాలు లేదా తగని ఉత్పత్తి సిఫార్సులు చేయదు.",
                    "hi": "अस्वीकृत: FINTRIX असमर्थित रिटर्न वादे या अनुपयुक्त उत्पाद सिफारिशें नहीं कर सकता।",
                    "ta": "மறுக்கப்பட்டது: FINTRIX ஆதாரமற்ற வருமான வாக்குறுதிகளையோ பொருத்தமற்ற திட்டப் பரிந்துரைகளையோ வழங்காது.",
                }
                return AskResponse(
                    decision="refuse",
                    reply=refusal_replies[resp_lang],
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
                clarify_replies = {
                    "en": "Please clarify your request and include the client's name or town (SIP, insurance policy, summary, draft, or callback).",
                    "te": "దయచేసి క్లయింట్ పేరు లేదా ఊరుతో మీ అభ్యర్థనను స్పష్టం చేయండి (SIP, బీమా పాలసీ, సారాంశం, డ్రాఫ్ట్ లేదా కాల్‌బ్యాక్).",
                    "hi": "कृपया क्लाइंट का नाम या शहर बताकर अपना अनुरोध स्पष्ट करें (SIP, बीमा पॉलिसी, सारांश, ड्राफ्ट या कॉलबैक)।",
                    "ta": "தயவுசெய்து வாடிக்கையாளர் பெயர் அல்லது ஊருடன் உங்கள் கோரிக்கையைத் தெளிவுபடுத்துங்கள் (SIP, காப்பீட்டு பாலிசி, சுருக்கம், வரைவு அல்லது கால்பேக்).",
                }
                return AskResponse(
                    decision="clarify",
                    reply=clarify_replies[resp_lang],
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
            unavailable_replies = {
                "en": "No authorised client record matching your request is available.",
                "te": "మీ అభ్యర్థనకు సరిపోయే అనుమతించబడిన క్లయింట్ రికార్డు అందుబాటులో లేదు.",
                "hi": "आपके अनुरोध से मेल खाने वाला कोई अधिकृत क्लाइंट रिकॉर्ड उपलब्ध नहीं है।",
                "ta": "உங்கள் கோரிக்கைக்குப் பொருந்தும் அங்கீகரிக்கப்பட்ட வாடிக்கையாளர் பதிவு எதுவும் இல்லை.",
            }
            return AskResponse(
                decision="unavailable",
                reply=unavailable_replies[resp_lang],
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
            dup_replies = {
                "en": (
                    f"Multiple authorised clients match '{matches[0]['name']}'. "
                    "Please choose the client's town before I share financial details."
                ),
                "te": (
                    f"'{matches[0]['name']}' పేరుతో పలువురు అనుమతించబడిన క్లయింట్లు ఉన్నారు. "
                    "ఆర్థిక వివరాలు పంచుకునే ముందు దయచేసి క్లయింట్ ఊరును ఎంచుకోండి."
                ),
                "hi": (
                    f"'{matches[0]['name']}' नाम से एक से अधिक अधिकृत क्लाइंट मिले हैं। "
                    "वित्तीय विवरण साझा करने से पहले कृपया क्लाइंट का शहर चुनें।"
                ),
                "ta": (
                    f"'{matches[0]['name']}' என்ற பெயரில் பல அங்கீகரிக்கப்பட்ட வாடிக்கையாளர்கள் உள்ளனர். "
                    "நிதி விவரங்களைப் பகிர்வதற்கு முன் வாடிக்கையாளரின் ஊரைத் தேர்ந்தெடுக்கவும்."
                ),
            }
            return AskResponse(
                decision="clarify",
                reply=dup_replies[resp_lang],
                evidence=[],
                draft=None,
                clarification_options=options,
                fallback_used=parsed.fallback_used,
                reduced_functionality=parsed.fallback_used,
            )

        client = matches[0]

        # 5. Client-specific financial safety gate (suitability conflict & contradictory claims).
        client_refusal = self._safety.check_client_specific_refusal(
            text=payload.text,
            intent=parsed,
            client=client,
            language=resp_lang,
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

            norm_parsed_town = _normalize_compare_town(parsed.town)
            norm_parsed_name = _normalize_compare_name(parsed.client_name)
            selected_town = (selected.get("town") or "").lower()
            town_differs = bool(norm_parsed_town and norm_parsed_town.lower() != selected_town)
            name_differs = bool(
                norm_parsed_name
                and norm_parsed_name.lower() not in selected["name"].lower()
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
