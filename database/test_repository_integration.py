"""Unit & contract tests for the real M4 SQLiteM4Repository."""

from __future__ import annotations

from pathlib import Path
import sqlite3

import pytest

from database import DatabaseIdempotencyConflictError, get_repository
from database.repository import _paise_to_rupees


def test_m4_repository_demo_records_paise_conversion_and_nulls(tmp_path: Path) -> None:
    """Real M4 repository exposes official demo records, converts paise->INR, and preserves NULLs."""
    repo = get_repository(tmp_path / "m4_repo.db")
    assert repo.health_check() is True

    # AG1 sees C001, C002, C003 (and AG1's remaining seeded clients), never C004 (AG2).
    ag1_clients = repo.list_clients("AG1")
    ag1_ids = {c["client_id"] for c in ag1_clients}
    assert {"C001", "C002", "C003"}.issubset(ag1_ids)
    assert "C004" not in ag1_ids
    assert repo.get_client_by_id("AG1", "C004") is None

    c001 = repo.get_client_by_id("AG1", "C001")
    assert c001 is not None
    assert c001["name"] == "Ravi Kumar"
    assert c001["town"] == "Medchal"
    assert c001["risk_preference"] == "low"
    assert c001["sip_records"][0]["sip_id"] == "SIP001"
    assert c001["sip_records"][0]["amount_inr"] == 5000
    assert c001["sip_records"][0]["next_due"] == "2027-01-10"

    c002 = repo.get_client_by_id("AG1", "C002")
    assert c002 is not None
    assert c002["town"] == "Warangal"
    assert c002["sip_records"][0]["sip_id"] == "SIP002"
    assert c002["sip_records"][0]["amount_inr"] == 3000
    assert c002["sip_records"][0]["next_due"] == "2027-01-12"

    c003 = repo.get_client_by_id("AG1", "C003")
    assert c003 is not None
    assert c003["name"] == "Fatima"
    assert c003["sip_records"] == []
    assert c003["insurance_policies"][0]["policy_id"] == "POL003"
    assert c003["insurance_policies"][0]["premium_inr"] == 12000
    assert c003["insurance_policies"][0]["renewal_date"] == "2027-01-15"

    # Intentional NULLs preserved on SIP050, POL001, and C093.
    c050 = repo.get_client_by_id("AG2", "C050")
    assert c050 is not None
    assert c050["sip_records"][0]["next_due"] is None

    c051 = repo.get_client_by_id("AG2", "C051")
    assert c051 is not None
    pol1 = [p for p in c051["insurance_policies"] if p["policy_id"] == "POL001"][0]
    assert pol1["renewal_date"] is None

    c093 = repo.get_client_by_id("AG3", "C093")
    assert c093 is not None
    assert c093["town"] is None


def test_m4_repository_multilingual_lookup_and_ownership(tmp_path: Path) -> None:
    """Telugu and Hindi queries resolve deterministically while preserving ambiguity & ownership."""
    repo = get_repository(tmp_path / "m4_lang.db")

    # Telugu duplicate Ravi Kumar without town -> returns C001 & C002
    ravi_te = repo.find_clients("AG1", name="రవి కుమార్")
    assert [c["client_id"] for c in ravi_te] == ["C001", "C002"]

    # Hindi Ravi Kumar + Medchal -> returns C001 only
    ravi_hi_medchal = repo.find_clients("AG1", name="रवि कुमार", town="मेडचल")
    assert [c["client_id"] for c in ravi_hi_medchal] == ["C001"]

    # Telugu Ravi Kumar + Warangal -> returns C002 only
    ravi_te_warangal = repo.find_clients("AG1", name="రవి కుమార్", town="వరంగల్")
    assert [c["client_id"] for c in ravi_te_warangal] == ["C002"]

    # Hindi Fatima -> returns C003
    fatima_hi = repo.find_clients("AG1", name="फ़ातिमा")
    assert [c["client_id"] for c in fatima_hi] == ["C003"]

    # Telugu/Hindi Anita belongs to AG2 -> hidden from AG1, visible to AG2
    assert repo.find_clients("AG1", name="అనిత") == []
    assert repo.find_clients("AG1", name="अनिता") == []
    assert [c["client_id"] for c in repo.find_clients("AG2", name="అనిత")] == ["C004"]


def test_m4_repository_tasks_idempotency_consent_and_audit(tmp_path: Path) -> None:
    """Task idempotency, consent fail-closed defaults, and audit logging work cleanly."""
    repo = get_repository(tmp_path / "m4_ops.db")

    # Unrecorded consent (C060) defaults to denied; voice/ASR always denied by default.
    c060_consent = repo.get_client_consent("AG2", "C060")
    assert c060_consent["messaging_consent"] is False
    assert c060_consent["voice_recording_consent"] is False
    assert c060_consent["third_party_asr_consent"] is False

    c001_consent = repo.get_client_consent("AG1", "C001")
    assert c001_consent["messaging_consent"] is True
    assert c001_consent["voice_recording_consent"] is False
    assert c001_consent["third_party_asr_consent"] is False

    # Task creation, replay, conflict, and update
    task, dup1 = repo.create_task("AG1", "C003", "2027-01-09", "Call Fatima", "req-01", "AG1:req-01")
    assert dup1 is False
    assert task["status"] == "pending"

    replay, dup2 = repo.create_task("AG1", "C003", "2027-01-09", "Call Fatima", "req-01", "AG1:req-01")
    assert dup2 is True
    assert replay["task_id"] == task["task_id"]

    with pytest.raises(DatabaseIdempotencyConflictError):
        repo.create_task("AG1", "C003", "2027-01-09", "Changed note", "req-01", "AG1:req-01")

    with pytest.raises(PermissionError):
        repo.create_task("AG1", "C004", "2027-01-09", "Cross-agent", "req-02", "AG1:req-02")

    updated = repo.update_task("AG1", task["task_id"], status="completed")
    assert updated is not None
    assert updated["status"] == "completed"

    repo.log_audit("AG1", "create_task", task["task_id"], "committed", "allow", "human_approved")
    logs = repo.list_audit_logs("AG1", limit=5)
    assert logs[0]["action"] == "create_task"
    assert logs[0]["decision"] == "allow"


def test_m4_repository_paise_precision_fractional_zero_and_null(tmp_path: Path) -> None:
    """Fractional paise (500075, 99), zero, and NULL convert without silent truncation."""
    assert _paise_to_rupees(500075) == pytest.approx(5000.75)
    assert _paise_to_rupees(99) == pytest.approx(0.99)
    assert _paise_to_rupees(0) == 0
    assert isinstance(_paise_to_rupees(0), int)
    assert _paise_to_rupees(500000) == 5000
    assert isinstance(_paise_to_rupees(500000), int)
    assert _paise_to_rupees(None) is None

    db_file = tmp_path / "m4_precision.db"
    repo = get_repository(db_file)
    with sqlite3.connect(db_file) as conn:
        conn.execute(
            """
            INSERT INTO sip_records (sip_id, client_id, fund_name, sip_amount_paise, due_date, status)
            VALUES
                ('SIP_FRAC', 'C001', 'Precision Equity Fund', 500075, '2027-02-01', 'ACTIVE'),
                ('SIP_ZERO', 'C001', 'Zero SIP Fund', 0, '2027-02-05', 'PAUSED')
            """
        )
        conn.execute(
            """
            INSERT INTO insurance_policies (policy_id, client_id, policy_number, provider_name, policy_type, premium_amount_paise, renewal_date, status)
            VALUES
                ('POL_FRAC', 'C003', 'POL_FRAC_NO', 'LIC', 'Term', 99, '2027-03-01', 'ACTIVE'),
                ('POL_NULL', 'C003', 'POL_NULL_NO', 'LIC', 'Term', NULL, NULL, 'PENDING')
            """
        )
        conn.commit()

    ravi = repo.get_client_by_id("AG1", "C001")
    assert ravi is not None
    sip_amounts = {s["sip_id"]: s["amount_inr"] for s in ravi["sip_records"]}
    assert sip_amounts["SIP_FRAC"] == pytest.approx(5000.75)
    assert sip_amounts["SIP_ZERO"] == 0

    fatima = repo.get_client_by_id("AG1", "C003")
    assert fatima is not None
    policy_premiums = {p["policy_id"]: p["premium_inr"] for p in fatima["insurance_policies"]}
    assert policy_premiums["POL_FRAC"] == pytest.approx(0.99)
    assert policy_premiums["POL_NULL"] is None


def test_m4_repository_semantic_duplicate_callbacks_concurrency_and_timestamps(tmp_path: Path) -> None:
    """Semantic duplicate PENDING callbacks deduplicate safely even concurrently, while preserving completed/distinct callbacks."""
    from concurrent.futures import ThreadPoolExecutor

    repo = get_repository(tmp_path / "m4_semantic.db")

    # Genuine created_at exists on seeded records; updated_at stays None until modified.
    c001 = repo.get_client_by_id("AG1", "C001")
    assert c001 is not None
    assert isinstance(c001["created_at"], str) and c001["created_at"]
    assert c001["updated_at"] is None
    updated_c = repo.update_client("AG1", "C001", town="Medchal")
    assert updated_c is not None and isinstance(updated_c["updated_at"], str)

    first, dup1 = repo.create_task(
        "AG1", "C003", "2027-01-09", "Call Fatima for renewal", "req-a", "AG1:req-a"
    )
    assert dup1 is False

    # Same pending semantic callback under a brand-new request_id returns existing task.
    second, dup2 = repo.create_task(
        "AG1", "C003", "2027-01-09", "  CALL   Fatima for renewal  ", "req-b", "AG1:req-b"
    )
    assert dup2 is True
    assert second["task_id"] == first["task_id"]

    # Completing the existing callback allows a fresh future callback with the same description.
    repo.update_task("AG1", first["task_id"], status="completed")
    third, dup3 = repo.create_task(
        "AG1", "C003", "2027-01-09", "Call Fatima for renewal", "req-c", "AG1:req-c"
    )
    assert dup3 is False
    assert third["task_id"] != first["task_id"]

    # Concurrent confirmations for identical pending callback serialize safely to 1 row.
    def _create_concurrent(i: int):
        return repo.create_task(
            "AG1", "C001", "2027-02-15", "Quarterly review", f"conc-{i}", f"AG1:conc-{i}"
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_create_concurrent, range(4)))
    created_ids = {task["task_id"] for task, _ in results}
    assert len(created_ids) == 1
    assert sum(1 for _, is_dup in results if not is_dup) == 1
