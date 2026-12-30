"""Unit tests for FINTRIX Evidence Capsule validation and conflict resolution."""

from __future__ import annotations

from ai_engine.evidence_validator import (
    EvidenceStatus,
    format_inr,
    validate_and_resolve_evidence,
    verify_response_against_evidence,
)


def test_single_client_sip_evidence_capsule() -> None:
    """Validates C001 SIP001 fields and builds exact Evidence Capsule refs."""
    matches = [
        {
            "id": "C001",
            "agent_id": "AG1",
            "name": "Ravi Kumar",
            "town": "Medchal",
            "risk_preference": "low",
            "sips": [
                {
                    "id": "SIP001",
                    "amount_inr": 5000,
                    "next_due": "2027-01-10",
                    "status": "active",
                }
            ],
        }
    ]
    res = validate_and_resolve_evidence("get_sip_details", matches)
    assert res.status == EvidenceStatus.OK
    assert res.client is not None
    assert res.client.client_id == "C001"
    assert res.evidence_refs == ("SIP001.amount_inr", "SIP001.next_due", "SIP001.status")
    assert "5000" in res.verified_numbers
    assert "2027-01-10" in res.verified_dates


def test_zero_amount_is_not_treated_as_missing() -> None:
    """Zero-value SIP and policy amounts are valid and preserved as ₹0."""
    sip_matches = [
        {
            "id": "C010",
            "name": "Zero SIP Client",
            "town": "Medchal",
            "sips": [{"id": "SIP010", "amount_inr": 0, "next_due": "2027-01-20"}],
        }
    ]
    res = validate_and_resolve_evidence("get_sip_details", sip_matches)
    assert res.status == EvidenceStatus.OK
    assert res.sips[0].amount_inr == 0
    assert format_inr(0) == "₹0"
    assert "0" in res.verified_numbers


def test_duplicate_clients_vs_multiple_records_for_one_client() -> None:
    """Distinguishes 2 distinct clients from 2 SIP rows belonging to 1 client."""
    two_clients = [
        {"id": "C001", "name": "Ravi Kumar", "town": "Medchal", "sips": [{"id": "SIP001", "amount_inr": 5000}]},
        {"id": "C002", "name": "Ravi Kumar", "town": "Warangal", "sips": [{"id": "SIP002", "amount_inr": 3000}]},
    ]
    ambig = validate_and_resolve_evidence("get_sip_details", two_clients)
    assert ambig.status == EvidenceStatus.AMBIGUOUS_CLIENTS
    assert len(ambig.disambiguation_choices) == 2
    assert ambig.verified_numbers == frozenset()

    # Same client with town specified resolves cleanly.
    resolved = validate_and_resolve_evidence(
        "get_sip_details", two_clients, requested_town="Warangal"
    )
    assert resolved.status == EvidenceStatus.OK
    assert resolved.client is not None
    assert resolved.client.client_id == "C002"
    assert resolved.sips[0].amount_inr == 3000

    # Multiple rows sharing client_id C001 with distinct SIPs stay 1 client.
    one_client_two_sips = [
        {"id": "C001", "name": "Ravi Kumar", "town": "Medchal", "sips": [{"id": "SIP001", "amount_inr": 5000, "next_due": "2027-01-10"}]},
        {"id": "C001", "name": "Ravi Kumar", "town": "Medchal", "sips": [{"id": "SIP009", "amount_inr": 2500, "next_due": "2027-01-15"}]},
    ]
    multi = validate_and_resolve_evidence("get_sip_details", one_client_two_sips)
    assert multi.status == EvidenceStatus.OK
    assert len(multi.sips) == 2


def test_missing_sip_on_policy_client_does_not_leak_premium() -> None:
    """Fatima (POL003 only) reports missing SIP evidence, not her ₹12,000 premium."""
    fatima = [
        {
            "id": "C003",
            "agent_id": "AG1",
            "name": "Fatima",
            "town": "Medchal",
            "sips": [],
            "policies": [
                {"id": "POL003", "premium_inr": 12000, "renewal_date": "2027-01-15"}
            ],
        }
    ]
    res = validate_and_resolve_evidence("get_sip_details", fatima)
    assert res.status == EvidenceStatus.MISSING_EVIDENCE
    assert res.evidence_refs == ()
    assert "12000" not in res.verified_numbers


def test_conflicting_or_corrupted_records_rejected() -> None:
    """Invalid dates, negative amounts, and conflicting SIP rows are rejected."""
    bad_date = [
        {"id": "C001", "name": "Ravi Kumar", "sips": [{"id": "SIP001", "amount_inr": 5000, "next_due": "not-a-date"}]}
    ]
    assert (
        validate_and_resolve_evidence("get_sip_details", bad_date).status
        == EvidenceStatus.CONFLICTING_EVIDENCE
    )

    conflicting_rows = [
        {"id": "C001", "name": "Ravi Kumar", "sips": [{"id": "SIP001", "amount_inr": 5000}]},
        {"id": "C001", "name": "Ravi Kumar", "sips": [{"id": "SIP001", "amount_inr": 9000}]},
    ]
    assert (
        validate_and_resolve_evidence("get_sip_details", conflicting_rows).status
        == EvidenceStatus.CONFLICTING_EVIDENCE
    )


def test_verify_response_against_evidence_catches_hallucinations() -> None:
    """Rejects generated text containing altered amounts, percentages, or dates."""
    matches = [
        {
            "id": "C001",
            "name": "Ravi Kumar",
            "town": "Medchal",
            "sips": [{"id": "SIP001", "amount_inr": 5000, "next_due": "2027-01-10"}],
        }
    ]
    ev = validate_and_resolve_evidence("draft_message", matches)
    assert verify_response_against_evidence(
        "Hello Ravi Kumar, your ₹5,000 SIP is due on 10 January 2027.", ev
    ) is True
    assert verify_response_against_evidence(
        "Hello Ravi Kumar, your ₹7,500 SIP is due on 10 January 2027.", ev
    ) is False
    assert verify_response_against_evidence(
        "Hello Ravi Kumar, your ₹5,000 SIP is due on 15 January 2027.", ev
    ) is False
    assert verify_response_against_evidence(
        "Hello Ravi Kumar, earn 30% on your ₹5,000 SIP.", ev
    ) is False
    assert verify_response_against_evidence(
        "Hello Ravi Kumar, your ten thousand rupees SIP is due on 10 January 2027.", ev
    ) is False
    assert verify_response_against_evidence(
        "नमस्ते Ravi Kumar, आपका SIP ₹९,९९९ है।", ev
    ) is False
    assert verify_response_against_evidence(
        "Hello Ravi Kumar, your ₹5,000 SIP is due on 15/01/2027.", ev
    ) is False
    assert verify_response_against_evidence(
        "Hello Ravi Kumar, your SIP is 7500 on Jan 10, 2027.", ev
    ) is False
    assert verify_response_against_evidence(
        "Hello Ravi Kumar, your ₹5,000 SIP is due on Jan 10, 2027.", ev
    ) is True
    # Common non-numeric Indic words ("లక్ష్యాలను" = goals, "सौम्य" = gentle) must not false-positive,
    # while standalone worded amounts ("లక్ష రూపాయలు", "पांच सौ रुपये") must still be rejected.
    assert verify_response_against_evidence(
        "నమస్కారం Ravi Kumar గారు, మీ ₹5,000 SIP తేదీ 10 జనవరి 2027. మీ ఆర్థిక లక్ష్యాలను సాధించండి.",
        ev,
    ) is True
    assert verify_response_against_evidence(
        "नमस्ते Ravi Kumar जी, ₹5,000 SIP के लिए सौम्य स्मरण, तिथि 10 जनवरी 2027।",
        ev,
    ) is True
    assert verify_response_against_evidence(
        "నమస్కారం Ravi Kumar గారు, మీ లక్ష రూపాయలు SIP తేదీ 10 జనవరి 2027.",
        ev,
    ) is False
    assert verify_response_against_evidence(
        "नमस्ते Ravi Kumar जी, पांच सौ रुपये का स्मरण।",
        ev,
    ) is False
    assert verify_response_against_evidence(
        "నమస్కారం Ravi Kumar గారు, మీ SIP 9999 రూపాయలు మరియు రెండు లక్షలు పొందండి.",
        ev,
    ) is False
    assert verify_response_against_evidence(
        "नमस्ते Ravi Kumar जी, लाखों रुपये और ₹9,999 का लाभ।",
        ev,
    ) is False
    assert verify_response_against_evidence(
        "வணக்கம் Ravi Kumar, உங்கள் SIP 9999 ரூபாய் மற்றும் 15 சதவிகிதம்.",
        ev,
    ) is False


def test_fractional_paise_rupee_amounts_validated_without_truncation() -> None:
    """Fractional rupee amounts (5000.75, 0.99) must match exact evidence tokens and reject truncation."""
    frac_sip = {
        "client_id": "C001",
        "agent_id": "AG1",
        "authorized": True,
        "name": "Ravi Kumar",
        "town": "Medchal",
        "sips": [
            {
                "sip_id": "SIP_FRAC",
                "amount_inr": 5000.75,
                "next_due": "2027-02-01",
                "status": "active",
            }
        ],
        "policies": [
            {
                "policy_id": "POL_FRAC",
                "premium_inr": 0.99,
                "renewal_date": "2027-03-01",
                "status": "active",
            }
        ],
    }
    ev = validate_and_resolve_evidence(
        "get_sip_details",
        [frac_sip],
    )
    assert ev.status == EvidenceStatus.OK
    assert verify_response_against_evidence(
        "Ravi Kumar has an active SIP of ₹5,000.75 due on 1 February 2027.", ev
    ) is True
    assert verify_response_against_evidence(
        "Ravi Kumar has an active SIP of ₹5,000 due on 1 February 2027.", ev
    ) is False

    pol_ev = validate_and_resolve_evidence(
        "get_policy_details",
        [frac_sip],
    )
    assert pol_ev.status == EvidenceStatus.OK
    assert verify_response_against_evidence(
        "Policy premium is ₹0.99 renewing on 1 March 2027.", pol_ev
    ) is True
    assert verify_response_against_evidence(
        "Policy premium is ₹0.50 renewing on 1 March 2027.", pol_ev
    ) is False
