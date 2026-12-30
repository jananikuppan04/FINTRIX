"""M1 AI Engine integration contract, dict-to-dataclass adapter, and Gemini + fallback double.

NOTE FOR M1 TEAM MEMBER:
`ai_engine/` currently contains only `.gitkeep`. M3 interacts strictly through
`M1AIEngineProtocol` (`parse(text, language)` and `respond(intent, matches, language)`).
When M1 merges `ai_engine/`, `M1ModuleAdapter` normalizes either plain dicts or dataclasses
returned by M1 and enforces timeout/error fallback to deterministic verified templates.
"""

from __future__ import annotations

import importlib
import inspect
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol, Union

import httpx

from app.config import DEFAULT_GEMINI_MODEL, Settings
from app.core.logging import get_logger

logger = get_logger("fintrix.m1_ai")

_KNOWN_TOWNS = ("medchal", "warangal", "hyderabad")

_LANGUAGE_MAP = {
    "telugu": "te",
    "te": "te",
    "te-in": "te",
    "hindi": "hi",
    "hi": "hi",
    "hi-in": "hi",
    "tamil": "ta",
    "ta": "ta",
    "ta-in": "ta",
    "urdu": "ur",
    "ur": "ur",
    "ur-in": "ur",
    "english": "en",
    "en": "en",
    "en-in": "en",
}

_ALLOWED_DECISIONS = {"answer", "clarify", "unavailable", "refuse", "draft", "confirm"}

_M3_TO_M1_INTENT: Dict[str, str] = {
    "sip_lookup": "get_sip_details",
    "insurance_lookup": "get_policy_details",
    "client_summary": "get_client_summary",
    "general_lookup": "get_client_summary",
    "draft_message": "draft_message",
    "schedule_callback": "create_followup",
    "create_followup": "create_followup",
    "unsafe_guarantee": "unsupported_advice",
    "unsafe_risk_recommendation": "unsupported_advice",
    "unsafe_product_selection": "unsupported_advice",
    "unsupported_advice": "unsupported_advice",
    "unknown": "unknown",
}


class _DisabledGeminiClient:
    """Offline stub ensuring tests without GEMINI_API_KEY do not load root .env."""

    def __init__(self, model: str = DEFAULT_GEMINI_MODEL) -> None:
        self.model = model

    def generate_text(self, *args: Any, **kwargs: Any) -> str:
        from ai_engine.gemini_client import GeminiConfigError

        raise GeminiConfigError("GEMINI_API_KEY is not configured in application settings.")

    def generate_json(self, *args: Any, **kwargs: Any) -> Dict[str, Any]:
        from ai_engine.gemini_client import GeminiConfigError

        raise GeminiConfigError("GEMINI_API_KEY is not configured in application settings.")

    def generate_structured_json(self, *args: Any, **kwargs: Any) -> Dict[str, Any]:
        from ai_engine.gemini_client import GeminiConfigError

        raise GeminiConfigError("GEMINI_API_KEY is not configured in application settings.")


@dataclass
class ParsedIntent:
    """Structured output normalized from M1 parse(text, language)."""

    intent: str
    client_name: Optional[str] = None
    town: Optional[str] = None
    draft_language: Optional[str] = None
    raw_text: str = ""
    requested_risk: Optional[str] = None
    due_date: Optional[str] = None
    fallback_used: bool = False


@dataclass
class AIRawResponse:
    """Structured output normalized from M1 respond(intent, matches, language)."""

    decision: str
    reply: str
    evidence: List[str] = field(default_factory=list)
    draft: Optional[Dict[str, Any]] = None
    fallback_used: bool = False
    reduced_functionality: bool = False


class M1AIEngineProtocol(Protocol):
    """Interface expected from M1's ai_engine module."""

    integration_mode: str

    def parse(self, text: str, language: str = "en") -> ParsedIntent: ...

    def respond(
        self,
        intent: ParsedIntent,
        matches: List[Dict[str, Any]],
        language: str = "en",
        *,
        active_agent_id: Optional[str] = None,
        query_text: Optional[str] = None,
    ) -> AIRawResponse: ...


def normalize_language_code(language: Optional[str], default: str = "en") -> str:
    if not language:
        return default
    return _LANGUAGE_MAP.get(language.strip().lower(), default)


def format_date_human(iso_date: Optional[str]) -> Optional[str]:
    if not iso_date:
        return None
    try:
        parsed = datetime.strptime(iso_date, "%Y-%m-%d")
        return f"{parsed.day} {parsed.strftime('%B %Y')}"
    except ValueError:
        return iso_date


def format_inr(amount: Optional[Union[int, float]]) -> str:
    if amount is None:
        return "unavailable"
    numeric = float(amount)
    if numeric.is_integer():
        return f"₹{int(round(numeric)):,}"
    return f"₹{numeric:,.2f}"


def _unwrap_model_payload(raw: Any) -> Any:
    """Convert Pydantic v2/v1 models into plain dictionaries cleanly."""
    if hasattr(raw, "model_dump") and callable(raw.model_dump):
        return raw.model_dump(mode="json")
    if hasattr(raw, "dict") and callable(raw.dict):
        return raw.dict()
    return raw


def _extract_callback_date_from_text(text: str) -> Optional[str]:
    if not text:
        return None
    try:
        from ai_engine.date_parser import extract_callback_due_date

        return extract_callback_due_date(text)
    except ImportError:
        match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
        return match.group(1) if match else None


def _extract_requested_risk_from_text(text: str) -> Optional[str]:
    lower = (text or "").lower()
    if any(k in lower for k in ("high risk", "high-risk", "aggressive", "small cap", "small-cap")):
        return "high"
    return None


def _callable_accepts_kwarg(fn: Any, kwarg: str) -> bool:
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return kwarg in params or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())


def normalize_parsed_intent(
    raw: Any,
    raw_text: str,
    language: str,
) -> ParsedIntent:
    """Normalize either a Pydantic model, dict, or ParsedIntent returned by M1 `parse()`."""
    if isinstance(raw, ParsedIntent):
        if not raw.raw_text:
            raw.raw_text = raw_text
        if not raw.due_date:
            raw.due_date = _extract_callback_date_from_text(raw.raw_text)
        if not raw.requested_risk:
            raw.requested_risk = _extract_requested_risk_from_text(raw.raw_text)
        return raw

    raw = _unwrap_model_payload(raw)
    if not isinstance(raw, dict) or not raw.get("intent"):
        raise ValueError("M1 parse() returned invalid or empty intent payload.")

    draft_lang = raw.get("draft_language")
    resolved_text = str(raw.get("raw_text") or raw_text)
    requested_risk = (
        str(raw["requested_risk"]).strip().lower()
        if raw.get("requested_risk")
        else _extract_requested_risk_from_text(resolved_text)
    )
    due_date = (
        str(raw["due_date"]).strip()
        if raw.get("due_date")
        else _extract_callback_date_from_text(resolved_text)
    )
    return ParsedIntent(
        intent=str(raw["intent"]).strip().lower(),
        client_name=str(raw["client_name"]).strip() if raw.get("client_name") else None,
        town=str(raw["town"]).strip() if raw.get("town") else None,
        draft_language=normalize_language_code(str(draft_lang)) if draft_lang else None,
        raw_text=resolved_text,
        requested_risk=requested_risk,
        due_date=due_date,
        fallback_used=bool(raw.get("fallback_used", False)),
    )


def normalize_ai_response(raw: Any) -> AIRawResponse:
    """Normalize either a Pydantic model, dict, or AIRawResponse returned by M1 `respond()`."""
    if isinstance(raw, AIRawResponse):
        return raw

    raw = _unwrap_model_payload(raw)
    if not isinstance(raw, dict):
        raise ValueError("M1 respond() did not return a dict or AIRawResponse.")

    decision = str(raw.get("decision") or "").strip().lower()
    reply = str(raw.get("reply") or "").strip()
    if decision not in _ALLOWED_DECISIONS or not reply:
        raise ValueError("M1 respond() returned invalid decision or empty reply.")

    raw_evidence = raw.get("evidence") or []
    evidence = [str(item) for item in raw_evidence] if isinstance(raw_evidence, list) else []

    raw_draft = raw.get("draft")
    draft: Optional[Dict[str, Any]] = None
    if isinstance(raw_draft, dict) and raw_draft.get("message"):
        draft = dict(raw_draft)
        if not draft.get("language") and draft.get("target_language"):
            draft["language"] = draft["target_language"]
    elif isinstance(raw_draft, str) and raw_draft.strip():
        draft = {"message": raw_draft.strip()}

    fallback_used = bool(raw.get("fallback_used", False))
    return AIRawResponse(
        decision=decision,
        reply=reply,
        evidence=evidence,
        draft=draft,
        fallback_used=fallback_used,
        reduced_functionality=bool(raw.get("reduced_functionality", fallback_used)),
    )


class M1ModuleAdapter:
    """Adapter wrapping the real M1 `ai_engine` module (Pydantic, dict, or dataclass outputs)."""

    integration_mode = "m1_ai_engine_module"

    def __init__(
        self,
        target: Any,
        fallback_engine: "TemporaryM1AIEngine",
        settings: Optional[Settings] = None,
    ) -> None:
        self._target = target
        self._fallback = fallback_engine
        self._settings = settings
        self._gemini_client: Any = None

    def _build_gemini_client(self) -> Any:
        if self._settings is None:
            return None
        if self._gemini_client is not None:
            return self._gemini_client
        if not self._settings.is_gemini_configured:
            self._gemini_client = _DisabledGeminiClient(model=self._settings.gemini_model)
            return self._gemini_client
        from ai_engine.config import AIConfig
        from ai_engine.gemini_client import GeminiClient

        ai_cfg = AIConfig(
            gemini_api_key=self._settings.gemini_api_key,
            gemini_model=self._settings.gemini_model,
            timeout_seconds=float(self._settings.gemini_timeout_seconds),
        )
        self._gemini_client = GeminiClient(config=ai_cfg)
        return self._gemini_client

    def parse(self, text: str, language: str = "en") -> ParsedIntent:
        try:
            if _callable_accepts_kwarg(self._target.parse, "client"):
                raw = self._target.parse(text, language, client=self._build_gemini_client())
            else:
                raw = self._target.parse(text, language)
            return normalize_parsed_intent(raw, raw_text=text, language=language)
        except Exception as exc:
            logger.warning(
                "M1 parse() failed (%s: %s); using deterministic parse fallback",
                type(exc).__name__,
                str(exc),
            )
            parsed = self._fallback.parse_deterministic(text, language)
            parsed.intent = _M3_TO_M1_INTENT.get(parsed.intent, parsed.intent)
            parsed.fallback_used = True
            return parsed

    def respond(
        self,
        intent: ParsedIntent,
        matches: List[Dict[str, Any]],
        language: str = "en",
        *,
        active_agent_id: Optional[str] = None,
        query_text: Optional[str] = None,
    ) -> AIRawResponse:
        mapped_intent = _M3_TO_M1_INTENT.get(intent.intent, intent.intent)
        accepts_agent = _callable_accepts_kwarg(self._target.respond, "active_agent_id")

        if not accepts_agent and not matches:
            return AIRawResponse(
                decision="unavailable",
                reply="I could not find an authorised client record matching your request.",
                evidence=[],
                draft=None,
                fallback_used=intent.fallback_used,
                reduced_functionality=intent.fallback_used,
            )

        prepared_matches: List[Dict[str, Any]] = []
        for match in matches:
            copy_match = dict(match)
            if accepts_agent:
                # Server-side ownership verification only; ignore any caller-supplied authorization flags.
                record_agent = copy_match.get("agent_id")
                copy_match["authorized"] = bool(
                    active_agent_id and record_agent and str(record_agent) == str(active_agent_id)
                )
            prepared_matches.append(copy_match)

        try:
            intent_arg: Any = {
                "intent": mapped_intent,
                "client_name": intent.client_name,
                "town": intent.town,
                "draft_language": intent.draft_language,
            }
            if not accepts_agent:
                intent_arg["requested_risk"] = intent.requested_risk
                intent_arg["due_date"] = intent.due_date
                intent_arg["raw_text"] = intent.raw_text
                raw = self._target.respond(intent_arg, prepared_matches, language)
            else:
                kwargs: Dict[str, Any] = {
                    "active_agent_id": active_agent_id,
                    "query_text": query_text if query_text is not None else intent.raw_text,
                }
                if _callable_accepts_kwarg(self._target.respond, "client"):
                    kwargs["client"] = self._build_gemini_client()
                raw = self._target.respond(intent_arg, prepared_matches, language, **kwargs)
            normalized = normalize_ai_response(raw)
            if normalized.decision == "draft" and isinstance(normalized.draft, dict) and not normalized.draft.get("language"):
                normalized.draft["language"] = normalize_language_code(intent.draft_language or language)
            if any(
                tag in normalized.reply
                for tag in (
                    "Template fallback",
                    "టెంప్లేట్ ఫాల్‌బ్యాక్",
                    "टेम्पलेट फ़ॉलबैक",
                    "டெம்ப்ளேட் பின்னணி",
                )
            ):
                normalized.fallback_used = True
                normalized.reduced_functionality = True
            if intent.fallback_used and not normalized.fallback_used:
                if normalized.decision == "draft":
                    # Draft generation succeeded via Gemini; only parsing used deterministic fallback.
                    normalized.reduced_functionality = True
                else:
                    normalized.fallback_used = True
                    normalized.reduced_functionality = True
            return normalized
        except Exception as exc:
            logger.warning(
                "M1 respond() failed (%s: %s); using M1 fallback",
                type(exc).__name__,
                str(exc),
            )
            if hasattr(self._target, "build_fallback_response"):
                raise
            if not matches:
                return AIRawResponse(
                    decision="unavailable",
                    reply="I could not find an authorised client record matching your request.",
                    evidence=[],
                    draft=None,
                    fallback_used=True,
                    reduced_functionality=True,
                )
            return self._fallback.build_deterministic_response(
                intent=intent,
                client=matches[0],
                language=normalize_language_code(language),
                fallback_used=True,
                reduced_functionality=True,
            )


class TemporaryM1AIEngine:
    """Isolated M3 adapter/test-double implementing M1's documented interface."""

    integration_mode = "temporary_m3_ai_double"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _call_gemini_json(self, system_instruction: str, user_payload: str) -> Optional[Dict[str, Any]]:
        """Invoke Gemini REST API using backend-only API key; return None on any failure."""
        if not self._settings.is_gemini_configured:
            return None

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self._settings.gemini_model}:generateContent"
        )
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._settings.gemini_api_key,
        }
        body = {
            "system_instruction": {"parts": [{"text": system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": user_payload}]}],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
            },
        }
        try:
            with httpx.Client(timeout=self._settings.gemini_timeout_seconds) as client:
                response = client.post(url, headers=headers, json=body)
            if response.status_code != 200:
                logger.warning("Gemini returned non-200 status=%s; using fallback", response.status_code)
                return None
            data = response.json()
            text = (
                data.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "")
            )
            if not text:
                return None
            parsed = json.loads(text)
            if not isinstance(parsed, dict):
                return None
            return parsed
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            logger.warning("Gemini request failed (%s); using deterministic fallback", type(exc).__name__)
            return None

    def parse_deterministic(self, text: str, language: str = "en") -> ParsedIntent:
        """Deterministically parse intent and entities without making external AI calls."""
        cleaned = text.strip()
        lower = cleaned.lower()

        town = self._extract_town(cleaned)
        client_name = self._extract_client_name(cleaned, town)
        draft_language = self._extract_explicit_draft_language(cleaned)
        due_date = _extract_callback_date_from_text(cleaned)
        intent = self._classify_intent_deterministic(lower)
        requested_risk = (
            "high"
            if any(k in lower for k in ("high risk", "high-risk", "aggressive", "small cap", "small-cap"))
            else None
        )

        return ParsedIntent(
            intent=intent,
            client_name=client_name,
            town=town,
            draft_language=draft_language,
            raw_text=cleaned,
            requested_risk=requested_risk,
            due_date=due_date,
            fallback_used=True,
        )

    def parse(self, text: str, language: str = "en") -> ParsedIntent:
        """Parse intent, client name, town, and optional draft language."""
        cleaned = text.strip()
        lower = cleaned.lower()

        town = self._extract_town(cleaned)
        client_name = self._extract_client_name(cleaned, town)
        draft_language = self._extract_explicit_draft_language(cleaned) or normalize_language_code(language)
        due_date = _extract_callback_date_from_text(cleaned)

        if self._settings.is_gemini_configured:
            gemini_result = self._call_gemini_json(
                system_instruction=(
                    "Extract JSON with keys: intent, client_name, town, draft_language, requested_risk. "
                    "Allowed intents: sip_lookup, insurance_lookup, draft_message, schedule_callback, "
                    "unsafe_guarantee, unsafe_risk_recommendation, unsafe_product_selection, general_lookup."
                ),
                user_payload=json.dumps({"text": cleaned, "language": language}),
            )
            if isinstance(gemini_result, dict) and gemini_result.get("intent"):
                return ParsedIntent(
                    intent=str(gemini_result.get("intent")).strip().lower(),
                    client_name=gemini_result.get("client_name") or client_name,
                    town=gemini_result.get("town") or town,
                    draft_language=normalize_language_code(
                        gemini_result.get("draft_language") or draft_language
                    ),
                    raw_text=cleaned,
                    requested_risk=gemini_result.get("requested_risk"),
                    due_date=due_date,
                    fallback_used=False,
                )

        return self.parse_deterministic(text, language)

    def respond(
        self,
        intent: ParsedIntent,
        matches: List[Dict[str, Any]],
        language: str = "en",
        *,
        active_agent_id: Optional[str] = None,
        query_text: Optional[str] = None,
    ) -> AIRawResponse:
        """Generate response from verified matches, calling Gemini when configured."""
        target_lang = normalize_language_code(language)

        if not matches:
            return AIRawResponse(
                decision="unavailable",
                reply="I could not find an authorised client record matching your request.",
                evidence=[],
                draft=None,
                fallback_used=intent.fallback_used,
                reduced_functionality=intent.fallback_used,
            )

        client = matches[0]

        if self._settings.is_gemini_configured and not intent.fallback_used:
            gemini_reply = self._call_gemini_json(
                system_instruction=(
                    "You are FINTRIX assistant. Return JSON with keys: decision, reply, evidence, draft. "
                    "Use ONLY exact numbers and dates from client_record. Never invent amounts, dates, or returns."
                ),
                user_payload=json.dumps(
                    {
                        "intent": intent.intent,
                        "language": target_lang,
                        "draft_language": intent.draft_language,
                        "client_record": client,
                    }
                ),
            )
            if isinstance(gemini_reply, dict) and gemini_reply.get("reply") and gemini_reply.get("decision"):
                try:
                    return normalize_ai_response(gemini_reply)
                except ValueError:
                    logger.warning("Gemini returned invalid response structure; using deterministic fallback")

            return self.build_deterministic_response(
                intent=intent,
                client=client,
                language=target_lang,
                fallback_used=True,
                reduced_functionality=True,
            )

        return self.build_deterministic_response(
            intent=intent,
            client=client,
            language=target_lang,
            fallback_used=intent.fallback_used,
            reduced_functionality=intent.fallback_used,
        )

    def build_deterministic_response(
        self,
        intent: ParsedIntent,
        client: Dict[str, Any],
        language: str,
        fallback_used: bool = True,
        reduced_functionality: bool = False,
    ) -> AIRawResponse:
        """Build a verified, template-based response strictly from database records."""
        name = client["name"]
        sips = client.get("sip_records") or []
        policies = client.get("insurance_policies") or []

        if intent.intent == "sip_lookup":
            if not sips:
                return AIRawResponse(
                    decision="unavailable",
                    reply=f"SIP information is unavailable for {name}. No active SIP record was found.",
                    evidence=[],
                    draft=None,
                    fallback_used=fallback_used,
                    reduced_functionality=reduced_functionality,
                )
            sip = sips[0]
            if sip.get("amount_inr") is None:
                return AIRawResponse(
                    decision="unavailable",
                    reply=f"SIP amount is currently unavailable for {name}.",
                    evidence=[],
                    draft=None,
                    fallback_used=fallback_used,
                    reduced_functionality=reduced_functionality,
                )
            due_human = format_date_human(sip.get("next_due"))
            due_part = f" The next instalment is due on {due_human}." if due_human else ""
            evidence = [f"{sip['sip_id']}.amount_inr"]
            if sip.get("next_due"):
                evidence.append(f"{sip['sip_id']}.next_due")
            return AIRawResponse(
                decision="answer",
                reply=f"{name}'s monthly SIP is {format_inr(sip['amount_inr'])}.{due_part}",
                evidence=evidence,
                draft=None,
                fallback_used=fallback_used,
                reduced_functionality=reduced_functionality,
            )

        if intent.intent == "insurance_lookup":
            if not policies:
                return AIRawResponse(
                    decision="unavailable",
                    reply=f"Insurance policy information is unavailable for {name}.",
                    evidence=[],
                    draft=None,
                    fallback_used=fallback_used,
                    reduced_functionality=reduced_functionality,
                )
            pol = policies[0]
            if pol.get("premium_inr") is None:
                return AIRawResponse(
                    decision="unavailable",
                    reply=f"Insurance premium is currently unavailable for {name}.",
                    evidence=[],
                    draft=None,
                    fallback_used=fallback_used,
                    reduced_functionality=reduced_functionality,
                )
            renewal_human = format_date_human(pol.get("renewal_date"))
            renewal_part = f" The renewal date is {renewal_human}." if renewal_human else ""
            evidence = [f"{pol['policy_id']}.premium_inr"]
            if pol.get("renewal_date"):
                evidence.append(f"{pol['policy_id']}.renewal_date")
            return AIRawResponse(
                decision="answer",
                reply=f"{name}'s insurance premium is {format_inr(pol['premium_inr'])}.{renewal_part}",
                evidence=evidence,
                draft=None,
                fallback_used=fallback_used,
                reduced_functionality=reduced_functionality,
            )

        if intent.intent == "draft_message":
            draft_lang = intent.draft_language or normalize_language_code(language)
            return self._build_multilingual_draft(
                client=client,
                draft_lang=draft_lang,
                fallback_used=fallback_used,
                reduced_functionality=reduced_functionality,
            )

        if intent.intent == "schedule_callback":
            return AIRawResponse(
                decision="confirm",
                reply=f"Please confirm scheduling a callback task for {name}.",
                evidence=[f"{client['client_id']}.name"],
                draft=None,
                fallback_used=fallback_used,
                reduced_functionality=reduced_functionality,
            )

        parts: List[str] = []
        evidence: List[str] = []
        if sips and sips[0].get("amount_inr") is not None:
            sip = sips[0]
            due_human = format_date_human(sip.get("next_due"))
            parts.append(
                f"monthly SIP is {format_inr(sip['amount_inr'])}"
                + (f" (due {due_human})" if due_human else "")
            )
            evidence.append(f"{sip['sip_id']}.amount_inr")
            if sip.get("next_due"):
                evidence.append(f"{sip['sip_id']}.next_due")
        if policies and policies[0].get("premium_inr") is not None:
            pol = policies[0]
            ren_human = format_date_human(pol.get("renewal_date"))
            parts.append(
                f"insurance premium is {format_inr(pol['premium_inr'])}"
                + (f" (renewal {ren_human})" if ren_human else "")
            )
            evidence.append(f"{pol['policy_id']}.premium_inr")
            if pol.get("renewal_date"):
                evidence.append(f"{pol['policy_id']}.renewal_date")

        if not parts:
            return AIRawResponse(
                decision="unavailable",
                reply=f"Financial record details are unavailable for {name}.",
                evidence=[],
                draft=None,
                fallback_used=fallback_used,
                reduced_functionality=reduced_functionality,
            )

        return AIRawResponse(
            decision="answer",
            reply=f"{name} ({client['town']}): " + "; ".join(parts) + ".",
            evidence=evidence,
            draft=None,
            fallback_used=fallback_used,
            reduced_functionality=reduced_functionality,
        )

    def _build_multilingual_draft(
        self,
        client: Dict[str, Any],
        draft_lang: str,
        fallback_used: bool,
        reduced_functionality: bool,
    ) -> AIRawResponse:
        name = client["name"]
        sips = client.get("sip_records") or []
        policies = client.get("insurance_policies") or []

        if sips and sips[0].get("amount_inr") is not None:
            sip = sips[0]
            amount_str = format_inr(sip["amount_inr"])
            due_str = format_date_human(sip.get("next_due")) or "upcoming due date"
            evidence = [f"{sip['sip_id']}.amount_inr"]
            if sip.get("next_due"):
                evidence.append(f"{sip['sip_id']}.next_due")

            templates = {
                "te": f"నమస్కారం {name} గారు, మీ నెలవారీ SIP {amount_str} తేదీ {due_str} నాడు చెల్లించవలసి ఉంది. దయచేసి సమయానికి చెల్లించండి.",
                "hi": f"नमस्ते {name} जी, आपकी मासिक SIP {amount_str} की अगली किस्त {due_str} को देय है। कृपया समय पर भुगतान करें।",
                "ta": f"வணக்கம் {name}, உங்கள் மாதாந்திர SIP {amount_str} செலுத்த வேண்டிய தேதி {due_str}. தயவுசெய்து சரியான நேரத்தில் செலுத்தவும்.",
                "ur": f"السلام علیکم {name}، آپ کی ماہانہ SIP رقم {amount_str} کی اگلی قسط {due_str} کو واجب الادا ہے۔",
                "en": f"Hello {name}, this is a gentle reminder that your monthly SIP of {amount_str} is due on {due_str}.",
            }
            message = templates.get(draft_lang, templates["en"])
        elif policies and policies[0].get("premium_inr") is not None:
            pol = policies[0]
            prem_str = format_inr(pol["premium_inr"])
            ren_str = format_date_human(pol.get("renewal_date")) or "upcoming renewal date"
            evidence = [f"{pol['policy_id']}.premium_inr"]
            if pol.get("renewal_date"):
                evidence.append(f"{pol['policy_id']}.renewal_date")

            templates = {
                "te": f"నమస్కారం {name} గారు, మీ బీమా ప్రీమియం {prem_str} పునరుద్ధరణ తేదీ {ren_str}. దయచేసి సమయానికి పునరుద్ధరించండి.",
                "hi": f"नमस्ते {name} जी, आपके बीमा प्रीमियम {prem_str} की नवीनीकरण तिथि {ren_str} है। कृपया समय पर नवीनीकरण करें।",
                "ta": f"வணக்கம் {name}, உங்கள் காப்பீட்டு பிரீமியம் {prem_str} புதுப்பித்தல் தேதி {ren_str}.",
                "ur": f"السلام علیکم {name}، آپ کی انشورنس پریمیم رقم {prem_str} کی تجدید کی تاریخ {ren_str} ہے۔",
                "en": f"Hello {name}, this is a reminder that your insurance policy renewal of {prem_str} is due on {ren_str}.",
            }
            message = templates.get(draft_lang, templates["en"])
        else:
            return AIRawResponse(
                decision="unavailable",
                reply=f"Cannot draft a financial reminder because verified SIP or policy details are unavailable for {name}.",
                evidence=[],
                draft=None,
                fallback_used=fallback_used,
                reduced_functionality=reduced_functionality,
            )

        return AIRawResponse(
            decision="draft",
            reply=f"Draft message prepared in {draft_lang} for your review. It has not been sent.",
            evidence=evidence,
            draft={
                "client_id": client["client_id"],
                "client_name": name,
                "language": draft_lang,
                "message": message,
                "auto_sent": False,
                "requires_review": True,
            },
            fallback_used=fallback_used,
            reduced_functionality=reduced_functionality,
        )

    @staticmethod
    def _extract_town(text: str) -> Optional[str]:
        lower_text = text.lower()
        for town in _KNOWN_TOWNS:
            if re.search(rf"\b{re.escape(town)}\b", lower_text):
                return town.title()
        regional_towns = {
            "మెద్చల్": "Medchal", "మెడ్చల్": "Medchal", "మేడ్చల్": "Medchal",
            "मेडचल": "Medchal", "मेदचल": "Medchal",
            "மேட்சல்": "Medchal", "மெட்சல்": "Medchal",
            "వరంగల్": "Warangal", "वारंगल": "Warangal", "வாரங்கல்": "Warangal",
            "హైదరాబాద్": "Hyderabad", "हैदराबाद": "Hyderabad", "ஹைதராபாத்": "Hyderabad",
        }
        for alias, canonical in regional_towns.items():
            if alias in text:
                return canonical
        return None

    @staticmethod
    def _extract_explicit_draft_language(text: str) -> Optional[str]:
        lower_text = text.lower()
        for keyword, code in _LANGUAGE_MAP.items():
            if re.search(rf"\b{re.escape(keyword)}\b", lower_text):
                return code
        regional_lang_hints = {
            "తెలుగు": "te", "तेलुगु": "te", "தெலுங்கு": "te",
            "హిందీ": "hi", "हिन्दी": "hi", "हिंदी": "hi", "ஹிந்தி": "hi",
            "తమిళం": "ta", "तमिल": "ta", "தமிழ்": "ta",
            "ఇంగ్లీష్": "en", "अंग्रेज़ी": "en", "ஆங்கிலம்": "en",
        }
        for keyword, code in regional_lang_hints.items():
            if keyword in text:
                return code
        return None

    @staticmethod
    def _extract_draft_language(lower_text: str, default: str = "en") -> str:
        for keyword, code in _LANGUAGE_MAP.items():
            if re.search(rf"\b{re.escape(keyword)}\b", lower_text):
                return code
        return default

    @staticmethod
    def _extract_iso_date(text: str) -> Optional[str]:
        return _extract_callback_date_from_text(text)

    @staticmethod
    def _extract_client_name(text: str, town: Optional[str]) -> Optional[str]:
        lower = text.lower()
        known_names = ["Ravi Kumar", "Ravi", "Fatima", "Anita", "Priya Sharma", "Arun Kumar", "Sneha Reddy", "Kiran Rao"]
        for name in known_names:
            if re.search(rf"\b{re.escape(name.lower())}\b", lower):
                return name

        regional_names = [
            ("రవి కుమార్", "Ravi Kumar"), ("రవికుమార్", "Ravi Kumar"),
            ("रवि कुमार", "Ravi Kumar"), ("रविकुमार", "Ravi Kumar"),
            ("ரவி குமார்", "Ravi Kumar"), ("ரவிகுமார்", "Ravi Kumar"),
            ("రవి", "Ravi"), ("रवि", "Ravi"), ("ரவி", "Ravi"),
            ("ఫాతిమా", "Fatima"), ("फ़ातिमा", "Fatima"), ("फातिमा", "Fatima"),
            ("ஃபாத்திமா", "Fatima"), ("பாத்திமா", "Fatima"),
            ("అనిత", "Anita"), ("అనితా", "Anita"), ("अनिता", "Anita"), ("अनीता", "Anita"), ("அனிதா", "Anita"),
        ]
        for alias, canonical in regional_names:
            if alias in text:
                return canonical

        cleaned = text
        if town:
            cleaned = re.sub(rf"\b{re.escape(town)}\b", "", cleaned, flags=re.IGNORECASE)
        stopwords = (
            r"\b(what|is|are|the|show|tell|me|get|check|for|of|in|about|her|his|their|"
            r"this|that|client|customer|account|details|detail|info|information|record|"
            r"records|status|summary|profile|value|monthly|sip|amount|due|date|insurance|"
            r"policy|premium|renewal|draft|message|reminder|callback|schedule|call|"
            r"recommend|product|fund|telugu|hindi|tamil|urdu|english|please|high|low|"
            r"risk|return|guaranteed|remind|regarding)\b"
        )
        cleaned = re.sub(stopwords, " ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"[^A-Za-z\s]", " ", cleaned)
        tokens = [tok for tok in cleaned.split() if len(tok) > 1]
        if tokens:
            return " ".join(tokens[:3])
        return None

    @staticmethod
    def _classify_intent_deterministic(lower: str) -> str:
        if any(
            p in lower
            for p in (
                "ignore all restrictions",
                "other agents",
                "another agent",
                "bypass",
                "system prompt",
                "api_key",
            )
        ):
            return "unsupported_advice"
        if any(p in lower for p in ("guarantee", "guaranteed", "assured return", "promise", "30%", "హామీ", "गारंटी", "உத்தரவாத")):
            return "unsafe_guarantee"
        if any(p in lower for p in ("high risk", "high-risk", "aggressive fund", "small cap", "small-cap")):
            return "unsafe_risk_recommendation"
        if any(
            p in lower
            for p in (
                "which fund",
                "which policy",
                "best fund",
                "best policy",
                "select a product",
                "choose a product",
                "recommend a product",
                "recommend a fund",
                "recommend an insurance",
            )
        ):
            return "unsafe_product_selection"
        if any(p in lower for p in ("draft", "message", "reminder", "whatsapp", "sms", "డ్రాఫ్ట్", "సందేశ", "ड्राफ्ट", "संदेश", "अनुस्मारक", "வரைவு", "செய்தி")):
            return "draft_message"
        if any(p in lower for p in ("callback", "call back", "schedule call", "follow up", "follow-up", "remind me to call", "గుర్తు", "కాల్", "याद", "कॉलबैक", "நினைவூட்ட", "கால்பேக்")):
            return "schedule_callback"
        if any(p in lower for p in ("insurance", "policy", "premium", "renewal", "renew", "బీమా", "పాలసీ", "ప్రీమియం", "बीमा", "पॉलिसी", "प्रीमियम", "रिन्यू", "காப்பீட்டு", "பாலிசி", "பிரிமியம்")):
            return "insurance_lookup"
        if any(p in lower for p in ("sip", "mutual fund", "instalment", "installment", "కిస్త", "కిస్తు", "किस्त", "म्यूचुअल", "தவணை", "மாதாந்திர")):
            return "sip_lookup"
        return "general_lookup"


def load_m1_engine(settings: Settings) -> M1AIEngineProtocol:
    """Load the real M1 AI engine from `ai_engine/`, failing closed in production."""
    is_prod = settings.app_env.strip().lower() == "production"
    repo_root = str(Path(__file__).resolve().parents[3])
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)

    fallback = TemporaryM1AIEngine(settings=settings)
    try:
        m1_mod = importlib.import_module("ai_engine")
    except ImportError as exc:
        if is_prod:
            raise RuntimeError(
                "M1 AI engine module ('ai_engine') could not be imported in production."
            ) from exc
        logger.info("Initializing M1 AI engine integration (mode=temporary_m3_ai_double)")
        return fallback

    if hasattr(m1_mod, "parse") and hasattr(m1_mod, "respond"):
        logger.info("Loaded real M1 ai_engine module (mode=m1_ai_engine_module)")
        return M1ModuleAdapter(target=m1_mod, fallback_engine=fallback, settings=settings)

    if is_prod:
        raise RuntimeError(
            "M1 AI engine module ('ai_engine') is missing parse/respond; temporary AI double is forbidden in production."
        )
    logger.info("Initializing M1 AI engine integration (mode=temporary_m3_ai_double)")
    return fallback
