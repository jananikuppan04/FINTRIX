"""Evidence-grounded answer and multilingual draft generation.

Preserves the shared ``respond(intent, matches, language)`` interface
for generating verified replies and draft messages (without automatic delivery)
across English (en), Telugu (te), Hindi (hi), and Tamil (ta).
"""

from __future__ import annotations

import logging
import re
from typing import Any, Mapping, Optional, Sequence, Union

from pydantic import ValidationError

from ai_engine.evidence_validator import (
    EvidenceStatus,
    EvidenceValidationResult,
    format_inr,
    validate_and_resolve_evidence,
    verify_response_against_evidence,
)
from ai_engine.fallback import (
    build_answer_response,
    build_clarify_response,
    build_confirm_response,
    build_draft_response,
    build_unavailable_response,
    format_date_localized,
)
from ai_engine.gemini_client import GeminiClient, GeminiClientError
from ai_engine.safety_rules import (
    check_unsupported_client_claim,
    evaluate_safety,
    filter_authorised_matches,
    validate_generated_output,
)
from ai_engine.schemas import (
    AIResponse,
    ParsedIntent,
    ResponseDecision,
    SupportedLanguage,
    normalize_language_code,
)


class ResponseValidationError(ValueError):
    """Raised when ``respond`` receives invalid intent or language inputs."""


logger = logging.getLogger("fintrix.ai_engine.response_generator")


_DEVANAGARI_SCRIPT_RE = re.compile(r"[\u0900-\u097F]")
_TELUGU_SCRIPT_RE = re.compile(r"[\u0C00-\u0C7F]")
_TAMIL_SCRIPT_RE = re.compile(r"[\u0B80-\u0BFF]")

_DRAFT_SYSTEM_INSTRUCTION = """You are drafting a polite, concise client reminder message for a financial agent using FINTRIX.

Strict rules:
- Use ONLY the verified client name, amount, and date provided in the prompt.
- Do NOT alter numbers, currency amounts, or dates.
- Do NOT promise or imply guaranteed returns or recommend financial products.
- Do NOT claim the message has already been sent.
- Write ONLY the message body strictly in the requested target language script.
- When the target language is Telugu (te), write the entire greeting, body, and closing in natural Telugu script (e.g., "నమస్కారం" or "ప్రియమైన"). NEVER use Hindi/Devanagari or Tamil script. Keep standard English financial terms/IDs (e.g., SIP, POL003, FINTRIX), client names, numbers, and dates accurate.
- When the target language is Hindi (hi), write strictly in Devanagari script and NEVER mix Telugu or Tamil script.
- When the target language is Tamil (ta), write strictly in Tamil script (e.g., "வணக்கம்") and NEVER mix Telugu or Devanagari script.
- When the target language is English (en), write strictly in English and NEVER mix Devanagari, Telugu, or Tamil script.
"""


def _is_draft_language_valid(
    draft_text: str,
    draft_language: SupportedLanguage,
    *,
    client_name: str,
) -> bool:
    """Validate that a generated draft adheres to the requested target language script."""
    cleaned = draft_text or ""
    if client_name:
        cleaned = cleaned.replace(client_name, " ")
    has_devanagari = bool(_DEVANAGARI_SCRIPT_RE.search(cleaned))
    has_telugu = bool(_TELUGU_SCRIPT_RE.search(cleaned))
    has_tamil = bool(_TAMIL_SCRIPT_RE.search(cleaned))

    if draft_language == SupportedLanguage.TELUGU:
        return has_telugu and not has_devanagari and not has_tamil
    if draft_language == SupportedLanguage.HINDI:
        return has_devanagari and not has_telugu and not has_tamil
    if draft_language == SupportedLanguage.TAMIL:
        return has_tamil and not has_telugu and not has_devanagari
    return not has_devanagari and not has_telugu and not has_tamil


def _validate_language(language: Union[str, SupportedLanguage]) -> SupportedLanguage:
    try:
        return normalize_language_code(language)
    except ValueError as exc:
        raise ResponseValidationError(str(exc)) from None


def _normalize_intent(intent: Union[ParsedIntent, Mapping[str, Any]]) -> ParsedIntent:
    if isinstance(intent, ParsedIntent):
        return intent
    if isinstance(intent, Mapping):
        try:
            return ParsedIntent.model_validate(dict(intent))
        except ValidationError as exc:
            raise ResponseValidationError("Invalid ParsedIntent payload.") from exc
    raise ResponseValidationError(
        "intent must be a ParsedIntent instance or compatible mapping."
    )


def _build_draft_prompt(
    evidence: EvidenceValidationResult,
    draft_lang: SupportedLanguage,
) -> str:
    """Build a minimal prompt containing only verified non-sensitive facts."""
    client = evidence.client
    assert client is not None

    fact_lines = [f"Client name: {client.name}"]
    if client.sips:
        sip = client.sips[0]
        if sip.amount_inr is not None:
            fact_lines.append(f"SIP amount: {format_inr(sip.amount_inr)}")
        if sip.next_due is not None:
            fact_lines.append(
                f"SIP next due date: {format_date_localized(sip.next_due, draft_lang)} ({sip.next_due})"
            )
    elif client.policies:
        pol = client.policies[0]
        if pol.premium_inr is not None:
            fact_lines.append(f"Policy premium: {format_inr(pol.premium_inr)}")
        if pol.renewal_date is not None:
            fact_lines.append(
                f"Policy renewal date: {format_date_localized(pol.renewal_date, draft_lang)} ({pol.renewal_date})"
            )

    lang_names = {"en": "English", "te": "Telugu", "hi": "Hindi", "ta": "Tamil"}
    script_notes = {
        "en": "Write in natural English only.",
        "te": "Write strictly in Telugu script (e.g., 'నమస్కారం' or 'ప్రియమైన'); do NOT include any Hindi/Devanagari or Tamil script.",
        "hi": "Write strictly in Hindi Devanagari script (e.g., 'नमस्ते' or 'प्रिय'); do NOT include any Telugu or Tamil script.",
        "ta": "Write strictly in Tamil script (e.g., 'வணக்கம்'); do NOT include any Telugu or Devanagari script.",
    }
    return (
        f"Target language: {lang_names[draft_lang.value]} ({draft_lang.value})\n"
        f"Language rule: {script_notes[draft_lang.value]}\n"
        "Verified facts:\n" + "\n".join(fact_lines)
    )


def _generate_verified_draft(
    evidence: EvidenceValidationResult,
    *,
    response_language: SupportedLanguage,
    draft_language: SupportedLanguage,
    client: Optional[GeminiClient],
) -> AIResponse:
    """Generate a draft via Gemini and fall back deterministically if invalid or failed."""
    try:
        active_client = client if client is not None else GeminiClient()
        prompt = _build_draft_prompt(evidence, draft_language)
        generated_draft = active_client.generate_text(
            prompt,
            system_instruction=_DRAFT_SYSTEM_INSTRUCTION,
            temperature=0.2,
        )
    except GeminiClientError as exc:
        logger.warning(
            "Draft generation failed (%s); using template fallback (draft_lang=%s)",
            type(exc).__name__,
            draft_language.value,
        )
        return build_draft_response(
            evidence,
            response_language=response_language,
            draft_language=draft_language,
            is_ai_fallback=True,
        )

    safety_out = validate_generated_output(generated_draft, language=response_language)
    facts_ok = verify_response_against_evidence(generated_draft, evidence)
    lang_ok = _is_draft_language_valid(
        generated_draft,
        draft_language,
        client_name=evidence.client.name if evidence.client else "",
    )
    if not safety_out.allowed or not facts_ok or not lang_ok:
        logger.warning(
            "Draft output rejected by validation (safety_ok=%s, facts_ok=%s, lang_ok=%s, draft_lang=%s); using template fallback",
            safety_out.allowed,
            facts_ok,
            lang_ok,
            draft_language.value,
        )
        return build_draft_response(
            evidence,
            response_language=response_language,
            draft_language=draft_language,
            is_ai_fallback=True,
        )

    reply_templates = {
        "en": f"Prepared a draft message for {evidence.client.name} in {draft_language.value.upper()} for your review. Nothing has been sent.",  # type: ignore[union-attr]
        "te": f"{evidence.client.name} కోసం {draft_language.value.upper()} భాషలో సందేశ డ్రాఫ్ట్ సిద్ధం చేయబడింది. ఇంకా ఏదీ పంపబడలేదు.",  # type: ignore[union-attr]
        "hi": f"{evidence.client.name} के लिए {draft_language.value.upper()} भाषा में संदेश ड्राफ्ट तैयार किया गया है। अभी कुछ भी नहीं भेजा गया है।",  # type: ignore[union-attr]
        "ta": f"{evidence.client.name} க்காக {draft_language.value.upper()} மொழியில் செய்தி வரைவு தயாரிக்கப்பட்டுள்ளது. இன்னும் எதுவும் அனுப்பப்படவில்லை.",  # type: ignore[union-attr]
    }
    return AIResponse(
        decision=ResponseDecision.DRAFT,
        reply=reply_templates[response_language.value],
        evidence=list(evidence.evidence_refs),
        draft=generated_draft.strip(),
    )


def respond(
    intent: Union[ParsedIntent, Mapping[str, Any]],
    matches: Sequence[Mapping[str, Any]],
    language: Union[str, SupportedLanguage] = SupportedLanguage.ENGLISH,
    *,
    client: Optional[GeminiClient] = None,
    query_text: Optional[str] = None,
    active_agent_id: Optional[str] = None,
) -> AIResponse:
    """Generate a validated, evidence-grounded FINTRIX ``AIResponse``.

    Pipeline:
        1. Validate ``intent`` and ``language``.
        2. Apply deterministic financial safety rules (allowlist, advice/guarantees,
           transactions, auto-send, prompt injection, agent ownership).
        3. Resolve client ambiguity and validate Evidence Capsule records.
        4. Select the appropriate ``ResponseDecision`` (``answer``, ``clarify``,
           ``unavailable``, ``refuse``, ``draft``, or ``confirm``).
        5. Generate deterministic factual replies or verified draft text with
           automatic fallback on Gemini failure or fact mismatch.
    """
    parsed_intent = _normalize_intent(intent)
    resp_lang = _validate_language(language)

    if matches is None:
        raw_matches: Sequence[Mapping[str, Any]] = ()
    elif isinstance(matches, Sequence) and not isinstance(matches, (str, bytes)):
        raw_matches = matches
    else:
        raise ResponseValidationError("matches must be a sequence of client records.")

    # Step 2a: Pre-match deterministic safety checks.
    pre_safety = evaluate_safety(
        parsed_intent.intent,
        language=resp_lang,
        query_text=query_text,
    )
    if not pre_safety.allowed:
        return AIResponse(
            decision=ResponseDecision.REFUSE,
            reply=pre_safety.message,
            evidence=[],
            draft=None,
        )

    # Step 2b: Scope matches to authorised records when agent/auth metadata exists.
    authorised_matches = filter_authorised_matches(
        raw_matches,
        active_agent_id=active_agent_id,
    )

    # Step 3: Conflict resolution & Evidence Capsule validation.
    evidence = validate_and_resolve_evidence(
        parsed_intent.intent,
        authorised_matches,
        requested_town=parsed_intent.town,
    )

    if evidence.status == EvidenceStatus.NO_MATCH:
        return build_unavailable_response(evidence, parsed_intent.intent, resp_lang)

    if evidence.status == EvidenceStatus.AMBIGUOUS_CLIENTS:
        return build_clarify_response(evidence, resp_lang)

    if evidence.status in (
        EvidenceStatus.MISSING_EVIDENCE,
        EvidenceStatus.CONFLICTING_EVIDENCE,
    ):
        return build_unavailable_response(evidence, parsed_intent.intent, resp_lang)

    # Step 4: Client-aware safety checks (risk preference, contact consent, & unsupported claims).
    matched_client = evidence.client
    assert matched_client is not None
    post_safety = evaluate_safety(
        parsed_intent.intent,
        language=resp_lang,
        query_text=query_text,
        client_risk_preference=matched_client.risk_preference,
        contact_consent=matched_client.contact_consent,
    )
    if not post_safety.allowed:
        return AIResponse(
            decision=ResponseDecision.REFUSE,
            reply=post_safety.message,
            evidence=[],
            draft=None,
        )

    claim_amounts: list[int | float] = [
        *[s.amount_inr for s in matched_client.sips if s.amount_inr is not None],
        *[p.premium_inr for p in matched_client.policies if p.premium_inr is not None],
    ]
    claim_dates: list[str] = [
        *[s.next_due for s in matched_client.sips if s.next_due],
        *[p.renewal_date for p in matched_client.policies if p.renewal_date],
    ]
    summary_answer = build_answer_response("get_client_summary", evidence, resp_lang)
    claim_check = check_unsupported_client_claim(
        query_text,
        client_name=matched_client.name,
        allowed_amounts=claim_amounts,
        allowed_dates=claim_dates,
        verified_summary=summary_answer.reply,
        intent_name=parsed_intent.intent,
        language=resp_lang,
    )
    if not claim_check.allowed:
        return AIResponse(
            decision=ResponseDecision.REFUSE,
            reply=claim_check.message,
            evidence=list(evidence.evidence_refs),
            draft=None,
        )

    # Step 5 & 6: Select decision and build validated response.
    if parsed_intent.intent == "unknown":
        return build_clarify_response(evidence, resp_lang, unknown_intent=True)

    if parsed_intent.intent in (
        "get_sip_details",
        "get_policy_details",
        "get_client_summary",
    ):
        return build_answer_response(parsed_intent.intent, evidence, resp_lang)

    if parsed_intent.intent == "create_followup":
        return build_confirm_response(evidence, resp_lang)

    if parsed_intent.intent == "draft_message":
        target_draft_lang = parsed_intent.draft_language or resp_lang
        return _generate_verified_draft(
            evidence,
            response_language=resp_lang,
            draft_language=target_draft_lang,
            client=client,
        )

    # Defensive fallback if an unexpected allowlist gap occurs.
    return build_clarify_response(evidence, resp_lang, unknown_intent=True)
