"""Unit tests for FINTRIX deterministic fallback behavior."""

from __future__ import annotations

import pytest

from ai_engine.evidence_validator import validate_and_resolve_evidence
from ai_engine.fallback import (
    build_draft_response,
    build_parse_failure_response,
)
from ai_engine.gemini_client import (
    GeminiAuthError,
    GeminiConfigError,
    GeminiEmptyResponseError,
    GeminiModelUnavailableError,
    GeminiNetworkError,
    GeminiQuotaError,
)
from ai_engine.schemas import ResponseDecision


def test_build_draft_fallback_preserves_verified_facts_across_languages() -> None:
    """Template draft fallback works in en, te, and hi and labels fallback mode."""
    matches = [
        {
            "id": "C001",
            "name": "Ravi Kumar",
            "town": "Medchal",
            "sips": [{"id": "SIP001", "amount_inr": 5000, "next_due": "2027-01-10"}],
        }
    ]
    ev = validate_and_resolve_evidence("draft_message", matches)

    for lang, expected_date in (
        ("en", "10 January 2027"),
        ("te", "10 జనవరి 2027"),
        ("hi", "10 जनवरी 2027"),
        ("ta", "10 ஜனவரி 2027"),
        ("ta-IN", "10 ஜனவரி 2027"),
    ):
        resp = build_draft_response(
            ev,
            response_language=lang,
            draft_language=lang,
            is_ai_fallback=True,
        )
        assert resp.decision == ResponseDecision.DRAFT
        assert resp.draft is not None
        assert "₹5,000" in resp.draft
        assert expected_date in resp.draft
        assert "SIP001.amount_inr" in resp.evidence
        assert "SIP001.next_due" in resp.evidence
        assert "C001.name" in resp.evidence


@pytest.mark.parametrize(
    "exc",
    [
        GeminiQuotaError("quota exhausted"),
        GeminiNetworkError("service unavailable 503"),
        GeminiModelUnavailableError("model unavailable"),
        GeminiAuthError("auth failed"),
        GeminiConfigError("missing key"),
        GeminiEmptyResponseError("empty response"),
    ],
)
def test_build_parse_failure_response_safe_and_multilingual(exc) -> None:
    """Parser AI failures return safe unavailable AIResponse without leaking internals."""
    for lang in ("en", "te", "hi", "ta", "ta-IN"):
        resp = build_parse_failure_response(exc, language=lang)
        assert resp.decision == ResponseDecision.UNAVAILABLE
        assert resp.evidence == []
        assert resp.draft is None
        assert resp.reply
        assert "AIza" not in resp.reply
