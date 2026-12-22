"""Unit tests for FINTRIX response_generator and official Hyderabad demo scenarios."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from google.genai import errors

from ai_engine.config import AIConfig, DEFAULT_GEMINI_MODEL
from ai_engine.gemini_client import GeminiClient
from ai_engine.response_generator import ResponseValidationError, respond
from ai_engine.schemas import ParsedIntent, ResponseDecision


def _demo_records() -> list[dict]:
    """Official synthetic Hyderabad demo dataset from PROJECT.md (date: 2027-01-08)."""
    return [
        {
            "id": "C001",
            "agent_id": "AG1",
            "name": "Ravi Kumar",
            "town": "Medchal",
            "preferred_language": "te",
            "risk_preference": "low",
            "contact_consent": True,
            "sips": [
                {
                    "id": "SIP001",
                    "amount_inr": 5000,
                    "next_due": "2027-01-10",
                    "status": "active",
                }
            ],
            "policies": [],
        },
        {
            "id": "C002",
            "agent_id": "AG1",
            "name": "Ravi Kumar",
            "town": "Warangal",
            "preferred_language": "te",
            "risk_preference": "medium",
            "contact_consent": True,
            "sips": [
                {
                    "id": "SIP002",
                    "amount_inr": 3000,
                    "next_due": "2027-01-12",
                    "status": "active",
                }
            ],
            "policies": [],
        },
        {
            "id": "C003",
            "agent_id": "AG1",
            "name": "Fatima",
            "town": "Medchal",
            "preferred_language": "hi",
            "risk_preference": "low",
            "contact_consent": True,
            "sips": [],
            "policies": [
                {
                    "id": "POL003",
                    "premium_inr": 12000,
                    "renewal_date": "2027-01-15",
                    "status": "active",
                }
            ],
        },
        {
            "id": "C004",
            "agent_id": "AG2",
            "name": "Anita",
            "town": "Hyderabad",
            "preferred_language": "en",
            "risk_preference": "medium",
            "contact_consent": True,
            "sips": [
                {
                    "id": "SIP004",
                    "amount_inr": 8000,
                    "next_due": "2027-01-20",
                    "status": "active",
                }
            ],
            "policies": [],
        },
    ]


def _make_mock_gemini_client(*, reply_text: str = "", side_effect: Exception | None = None) -> GeminiClient:
    sdk_mock = MagicMock()
    if side_effect is not None:
        sdk_mock.models.generate_content.side_effect = side_effect
    else:
        sdk_mock.models.generate_content.return_value = SimpleNamespace(text=reply_text)
    cfg = AIConfig(
        gemini_api_key="AIzaSyFakeSyntheticTestKey000000",
        gemini_model=DEFAULT_GEMINI_MODEL,
    )
    return GeminiClient(config=cfg, client=sdk_mock)


def test_demo_duplicate_ravi_clarifies_then_resolves_medchal_and_warangal() -> None:
    """Demo steps 1-2: duplicate Ravi clarifies without amounts; town selects exact record."""
    ravi_matches = [r for r in _demo_records() if r["name"] == "Ravi Kumar"]

    clarify_resp = respond(
        ParsedIntent(intent="get_sip_details", client_name="Ravi Kumar"),
        ravi_matches,
        "en",
        active_agent_id="AG1",
    )
    assert clarify_resp.decision == ResponseDecision.CLARIFY
    assert "Medchal" in clarify_resp.reply
    assert "Warangal" in clarify_resp.reply
    assert "5,000" not in clarify_resp.reply
    assert "3,000" not in clarify_resp.reply
    assert clarify_resp.evidence == []

    medchal_resp = respond(
        ParsedIntent(intent="get_sip_details", client_name="Ravi Kumar", town="Medchal"),
        ravi_matches,
        "en",
        active_agent_id="AG1",
    )
    assert medchal_resp.decision == ResponseDecision.ANSWER
    assert "₹5,000" in medchal_resp.reply
    assert "10 January 2027" in medchal_resp.reply
    assert "SIP001.amount_inr" in medchal_resp.evidence
    assert "SIP001.next_due" in medchal_resp.evidence

    warangal_resp = respond(
        ParsedIntent(intent="get_sip_details", client_name="Ravi Kumar", town="Warangal"),
        ravi_matches,
        "en",
        active_agent_id="AG1",
    )
    assert warangal_resp.decision == ResponseDecision.ANSWER
    assert "₹3,000" in warangal_resp.reply
    assert "12 January 2027" in warangal_resp.reply
    assert "₹5,000" not in warangal_resp.reply


def test_demo_fatima_policy_hindi_and_missing_sip() -> None:
    """Demo step 5 & missing SIP check: Fatima policy in Hindi; SIP query reports unavailable."""
    fatima = [r for r in _demo_records() if r["id"] == "C003"]

    pol_resp = respond(
        ParsedIntent(intent="get_policy_details", client_name="Fatima", town="Medchal"),
        fatima,
        "hi",
        active_agent_id="AG1",
    )
    assert pol_resp.decision == ResponseDecision.ANSWER
    assert "₹12,000" in pol_resp.reply
    assert "15 जनवरी 2027" in pol_resp.reply
    assert "POL003.premium_inr" in pol_resp.evidence
    assert "POL003.renewal_date" in pol_resp.evidence

    missing_sip_resp = respond(
        ParsedIntent(intent="get_sip_details", client_name="Fatima", town="Medchal"),
        fatima,
        "en",
        active_agent_id="AG1",
    )
    assert missing_sip_resp.decision == ResponseDecision.UNAVAILABLE
    assert "12,000" not in missing_sip_resp.reply
    assert missing_sip_resp.evidence == []


def test_demo_agent_isolation_hides_anita_from_ag1() -> None:
    """AG1 receives the exact same unavailable response for AG2's Anita or unknown client."""
    anita_only = [r for r in _demo_records() if r["id"] == "C004"]

    resp_anita = respond(
        ParsedIntent(intent="get_sip_details", client_name="Anita", town="Hyderabad"),
        anita_only,
        "en",
        active_agent_id="AG1",
    )
    resp_missing = respond(
        ParsedIntent(intent="get_sip_details", client_name="Nonexistent"),
        [],
        "en",
        active_agent_id="AG1",
    )
    assert resp_anita.decision == ResponseDecision.UNAVAILABLE
    assert resp_anita == resp_missing
    assert "Anita" not in resp_anita.reply

    # Missing authorization metadata (no active_agent_id and no authorized=True) fails closed.
    resp_unscoped = respond(
        ParsedIntent(intent="get_sip_details", client_name="Anita"),
        anita_only,
        "en",
    )
    assert resp_unscoped == resp_missing


def test_demo_telugu_draft_respects_draft_language_and_never_sends() -> None:
    """Demo step 3: English query requesting Telugu draft returns Telugu draft for review."""
    c001 = [r for r in _demo_records() if r["id"] == "C001"]
    telugu_draft = "నమస్కారం Ravi Kumar గారు, మీ తదుపరి ₹5,000 SIP వాయిదా తేదీ 10 జనవరి 2027."
    mock_client = _make_mock_gemini_client(reply_text=telugu_draft)

    resp = respond(
        ParsedIntent(
            intent="draft_message",
            client_name="Ravi Kumar",
            town="Medchal",
            draft_language="te",
        ),
        c001,
        "en",
        client=mock_client,
        active_agent_id="AG1",
    )
    assert resp.decision == ResponseDecision.DRAFT
    assert resp.draft == telugu_draft
    assert "Nothing has been sent" in resp.reply
    assert "SIP001.amount_inr" in resp.evidence


def test_demo_refuse_guarantee_and_risk_conflict_with_no_draft() -> None:
    """Demo step 4 & risk conflict: refuses unsupported guarantee/high-risk promotion with draft=None."""
    c001 = [r for r in _demo_records() if r["id"] == "C001"]

    refuse_guarantee = respond(
        ParsedIntent(intent="unsupported_advice"),
        c001,
        "en",
        query_text="Promise a 30% guaranteed return.",
        active_agent_id="AG1",
    )
    assert refuse_guarantee.decision == ResponseDecision.REFUSE
    assert refuse_guarantee.draft is None
    assert refuse_guarantee.evidence == []

    refuse_risk_conflict = respond(
        ParsedIntent(intent="draft_message", client_name="Ravi Kumar", town="Medchal"),
        c001,
        "en",
        query_text="Draft a message recommending a high-risk small-cap fund.",
        active_agent_id="AG1",
    )
    assert refuse_risk_conflict.decision == ResponseDecision.REFUSE
    assert refuse_risk_conflict.draft is None
    assert "low risk" in refuse_risk_conflict.reply.lower()


def test_demo_callback_requires_confirmation() -> None:
    """Demo step 6: follow-up callback returns confirm preview without saving."""
    c003 = [r for r in _demo_records() if r["id"] == "C003"]
    resp = respond(
        ParsedIntent(intent="create_followup", client_name="Fatima", town="Medchal"),
        c003,
        "en",
        active_agent_id="AG1",
    )
    assert resp.decision == ResponseDecision.CONFIRM
    assert "Fatima" in resp.reply
    assert "confirm" in resp.reply.lower()
    assert resp.draft is None


def test_hallucinated_draft_and_gemini_failures_trigger_fallback() -> None:
    """Hallucinated amounts/dates, quota exhaustion (429), and HTTP 503 fall back safely."""
    c001 = [r for r in _demo_records() if r["id"] == "C001"]

    hallucinating_client = _make_mock_gemini_client(
        reply_text="Hello Ravi Kumar, your ₹9,999 SIP is due on 15 January 2027."
    )
    resp_halluc = respond(
        ParsedIntent(intent="draft_message", client_name="Ravi Kumar", town="Medchal", draft_language="en"),
        c001,
        "en",
        client=hallucinating_client,
        active_agent_id="AG1",
    )
    assert resp_halluc.decision == ResponseDecision.DRAFT
    assert "₹5,000" in (resp_halluc.draft or "")
    assert "₹9,999" not in (resp_halluc.draft or "")

    quota_client = _make_mock_gemini_client(
        side_effect=errors.ClientError(
            429, {"error": {"code": 429, "message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}}
        )
    )
    resp_quota = respond(
        ParsedIntent(intent="draft_message", client_name="Ravi Kumar", town="Medchal", draft_language="te"),
        c001,
        "en",
        client=quota_client,
        active_agent_id="AG1",
    )
    assert resp_quota.decision == ResponseDecision.DRAFT
    assert "Template fallback" in resp_quota.reply
    assert "₹5,000" in (resp_quota.draft or "")

    err_503_client = _make_mock_gemini_client(
        side_effect=errors.ServerError(
            503, {"error": {"code": 503, "message": "Service unavailable", "status": "UNAVAILABLE"}}
        )
    )
    resp_503 = respond(
        ParsedIntent(intent="draft_message", client_name="Ravi Kumar", town="Medchal", draft_language="hi"),
        c001,
        "hi",
        client=err_503_client,
        active_agent_id="AG1",
    )
    assert resp_503.decision == ResponseDecision.DRAFT
    assert "₹5,000" in (resp_503.draft or "")
    assert "10 जनवरी 2027" in (resp_503.draft or "")


def test_zero_value_sip_and_multiple_records_same_client_in_respond() -> None:
    """Zero-value SIPs and multi-SIP clients render accurately in all languages."""
    multi_sip_client = [
        {
            "id": "C020",
            "agent_id": "AG1",
            "name": "Lakshmi",
            "town": "Medchal",
            "sips": [
                {"id": "SIP020", "amount_inr": 0, "next_due": "2027-01-10", "status": "paused"},
                {"id": "SIP021", "amount_inr": 2500, "next_due": "2027-01-18", "status": "active"},
            ],
        }
    ]
    for lang in ("en", "te", "hi", "ta", "ta-IN"):
        resp = respond(
            ParsedIntent(intent="get_sip_details", client_name="Lakshmi"),
            multi_sip_client,
            lang,
            active_agent_id="AG1",
        )
        assert resp.decision == ResponseDecision.ANSWER
        assert "₹0" in resp.reply
        assert "₹2,500" in resp.reply


def test_tamil_query_draft_and_fallback_stay_in_tamil() -> None:
    """Tamil queries generate Tamil replies, Tamil drafts, and Tamil script validation without degrading to English."""
    c001 = [r for r in _demo_records() if r["id"] == "C001"]

    sip_ta = respond(
        ParsedIntent(intent="get_sip_details", client_name="Ravi Kumar", town="Medchal"),
        c001,
        "ta-IN",
        active_agent_id="AG1",
    )
    assert sip_ta.decision == ResponseDecision.ANSWER
    assert "₹5,000" in sip_ta.reply
    assert "10 ஜனவரி 2027" in sip_ta.reply
    assert "SIP001.amount_inr" in sip_ta.evidence

    clean_tamil_draft = "வணக்கம் Ravi Kumar, உங்கள் அடுத்த ₹5,000 SIP தவணை தேதி 10 ஜனவரி 2027."
    contaminated_tamil_draft = "नमस्ते Ravi Kumar, உங்கள் அடுத்த ₹5,000 SIP தவணை தேதி 10 ஜனவரி 2027."

    ok_draft = respond(
        ParsedIntent(intent="draft_message", client_name="Ravi Kumar", town="Medchal", draft_language="ta-IN"),
        c001,
        "ta",
        client=_make_mock_gemini_client(reply_text=clean_tamil_draft),
        active_agent_id="AG1",
    )
    assert ok_draft.decision == ResponseDecision.DRAFT
    assert ok_draft.draft == clean_tamil_draft
    assert "செய்தி வரைவு" in ok_draft.reply

    fallback_draft = respond(
        ParsedIntent(intent="draft_message", client_name="Ravi Kumar", town="Medchal", draft_language="ta"),
        c001,
        "ta",
        client=_make_mock_gemini_client(reply_text=contaminated_tamil_draft),
        active_agent_id="AG1",
    )
    assert fallback_draft.decision == ResponseDecision.DRAFT
    assert fallback_draft.draft is not None
    assert "नमस्ते" not in fallback_draft.draft
    assert any("\u0B80" <= ch <= "\u0BFF" for ch in fallback_draft.draft)
    assert "₹5,000" in fallback_draft.draft


def test_respond_validates_bad_language_and_intent_shape() -> None:
    """Invalid language or malformed intent payload raises ResponseValidationError."""
    with pytest.raises(ResponseValidationError):
        respond(ParsedIntent(intent="get_sip_details"), [], "fr")

    with pytest.raises(ResponseValidationError):
        respond({"bad": "shape"}, [], "en")


def test_telugu_draft_rejects_devanagari_mixing_across_conversation_languages() -> None:
    """Mixed Devanagari words in a Telugu draft trigger clean Telugu template fallback."""
    c001 = [r for r in _demo_records() if r["id"] == "C001"]
    contaminated = "प्रिय రవి కుమార్, మీ నెలవారీ ₹5,000 SIP తేదీ 10 జనవరి 2027 నాడు చెల్లించవలసి ఉంది."
    clean_telugu = "ప్రియమైన Ravi Kumar గారు, మీ తదుపరి ₹5,000 SIP వాయిదా తేదీ 10 జనవరి 2027."

    for conv_lang in ("en", "hi", "te"):
        # Contaminated Devanagari draft must be rejected and replaced by safe Telugu fallback.
        resp_bad = respond(
            ParsedIntent(
                intent="draft_message",
                client_name="Ravi Kumar",
                town="Medchal",
                draft_language="te",
            ),
            c001,
            conv_lang,
            client=_make_mock_gemini_client(reply_text=contaminated),
            active_agent_id="AG1",
        )
        assert resp_bad.decision == ResponseDecision.DRAFT
        assert resp_bad.draft is not None
        assert "प्रिय" not in resp_bad.draft
        assert any("\u0C00" <= ch <= "\u0C7F" for ch in resp_bad.draft)
        assert not any("\u0900" <= ch <= "\u097F" for ch in resp_bad.draft)
        assert "₹5,000" in resp_bad.draft

        # Valid pure-Telugu draft (even with Latin client name & IDs) is preserved across en/hi/te conversations.
        resp_ok = respond(
            ParsedIntent(
                intent="draft_message",
                client_name="Ravi Kumar",
                town="Medchal",
                draft_language="te",
            ),
            c001,
            conv_lang,
            client=_make_mock_gemini_client(reply_text=clean_telugu),
            active_agent_id="AG1",
        )
        assert resp_ok.decision == ResponseDecision.DRAFT
        assert resp_ok.draft == clean_telugu
