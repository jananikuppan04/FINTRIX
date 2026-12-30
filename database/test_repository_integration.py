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

    # Seeded demo voice-consented client C002 has both flags granted cleanly; ownership & toggle work.
    c002_consent = repo.get_client_consent("AG1", "C002")
    assert c002_consent["messaging_consent"] is True
    assert c002_consent["voice_recording_consent"] is True
    assert c002_consent["third_party_asr_consent"] is True

    # Cross-agent consent mutation is refused cleanly; legitimate update toggles without altering messaging consent.
    assert repo.set_voice_asr_consent("AG2", "C002", True, True) is None
    updated_c003 = repo.set_voice_asr_consent("AG1", "C003", True, True, source="UNIT_TEST")
    assert updated_c003 is not None
    assert updated_c003["voice_recording_consent"] is True
    assert updated_c003["third_party_asr_consent"] is True
    assert updated_c003["messaging_consent"] is True
    revoked_c003 = repo.set_voice_asr_consent("AG1", "C003", True, False, source="UNIT_TEST")
    assert revoked_c003["voice_recording_consent"] is True
    assert revoked_c003["third_party_asr_consent"] is False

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


def test_m4_production_env_skips_demo_seeding_and_consent_ordering_matches_reads(
    tmp_path: Path, monkeypatch
) -> None:
    """Production initialization skips demo seeding/C002 grants and consent writes match get_client_consent ordering."""
    from database.repository import SQLiteM4Repository
    from database.seed import seed_database

    # 1. APP_ENV=production initializes empty schema safely without seeding demo agents, clients, or C002 consent.
    monkeypatch.setenv("APP_ENV", "production")
    prod_db = tmp_path / "prod_bootstrap.db"
    prod_repo = get_repository(prod_db)

    conn = sqlite3.connect(prod_db)
    try:
        assert conn.execute("SELECT COUNT(*) FROM agents").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM clients").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM consent").fetchone()[0] == 0
    finally:
        conn.close()

    c002_prod = prod_repo.get_client_consent("AG1", "C002")
    assert c002_prod["messaging_consent"] is False
    assert c002_prod["voice_recording_consent"] is False
    assert c002_prod["third_party_asr_consent"] is False

    with pytest.raises(RuntimeError, match="APP_ENV=production"):
        seed_database(prod_db)

    # Legitimate production bootstrap works without automatically granting consent.
    conn = sqlite3.connect(prod_db)
    try:
        conn.execute(
            "INSERT INTO agents (agent_id, agent_name, username, role, password_hash, status) VALUES ('REAL_AG1', 'Real Agent', 'real_ag1', 'distributor', 'hash', 'ACTIVE')"
        )
        conn.execute(
            "INSERT INTO clients (client_id, agent_id, client_name, location, preferred_language) VALUES ('REAL_C1', 'REAL_AG1', 'Real Client', 'Hyderabad', 'en')"
        )
        conn.commit()
    finally:
        conn.close()

    real_repo = SQLiteM4Repository(prod_db)
    real_consent = real_repo.get_client_consent("REAL_AG1", "REAL_C1")
    assert real_consent["messaging_consent"] is False
    assert real_consent["voice_recording_consent"] is False
    assert real_consent["third_party_asr_consent"] is False

    # 2. Consistent consent ordering when multiple consent rows have non-monotonic recorded_at timestamps:
    # rowid 1 has newer recorded_at ('2026-12-20') than rowid 2 ('2026-10-01').
    conn = sqlite3.connect(prod_db)
    try:
        conn.execute(
            """
            INSERT INTO consent (consent_id, client_id, agent_id, consent_type, channel, is_granted, voice_recording_consent, third_party_asr_consent, recorded_at, source)
            VALUES
                ('CONS_NEW_DATE', 'REAL_C1', 'REAL_AG1', 'WHATSAPP', 'whatsapp', 1, 0, 0, '2026-12-20T00:00:00Z', 'MANUAL'),
                ('CONS_OLD_DATE_HIGH_ROWID', 'REAL_C1', 'REAL_AG1', 'SMS', 'sms', 0, 0, 0, '2026-10-01T00:00:00Z', 'MANUAL')
            """
        )
        conn.commit()
    finally:
        conn.close()

    # set_voice_asr_consent must update CONS_NEW_DATE (latest recorded_at), matching get_client_consent().
    voice_res = real_repo.set_voice_asr_consent("REAL_AG1", "REAL_C1", True, True, source="EXPLICIT_OPT_IN")
    assert voice_res is not None
    assert voice_res["voice_recording_consent"] is True
    assert voice_res["third_party_asr_consent"] is True
    assert voice_res["messaging_consent"] is True

    fetched = real_repo.get_client_consent("REAL_AG1", "REAL_C1")
    assert fetched["voice_recording_consent"] is True
    assert fetched["third_party_asr_consent"] is True
    assert fetched["messaging_consent"] is True

    # set_client_consent must also update the exact same latest recorded_at row.
    msg_res = real_repo.set_client_consent("REAL_AG1", "REAL_C1", False, "email", third_party_asr_consent=False)
    assert msg_res is not None
    assert msg_res["messaging_consent"] is False
    assert msg_res["voice_recording_consent"] is True
    assert msg_res["third_party_asr_consent"] is False

    fetched_after = real_repo.get_client_consent("REAL_AG1", "REAL_C1")
    assert fetched_after["messaging_consent"] is False
    assert fetched_after["voice_recording_consent"] is True
    assert fetched_after["third_party_asr_consent"] is False

    conn = sqlite3.connect(prod_db)
    try:
        old_row = conn.execute(
            "SELECT is_granted, voice_recording_consent, third_party_asr_consent FROM consent WHERE consent_id = 'CONS_OLD_DATE_HIGH_ROWID'"
        ).fetchone()
        assert tuple(old_row) == (0, 0, 0)
    finally:
        conn.close()

    # 3. Development/test seeding continues working normally.
    monkeypatch.setenv("APP_ENV", "development")
    dev_repo = get_repository(tmp_path / "dev_seeded.db")
    assert dev_repo.get_client_consent("AG1", "C001")["voice_recording_consent"] is False
    assert dev_repo.get_client_consent("AG1", "C002")["voice_recording_consent"] is True
    assert dev_repo.get_client_consent("AG1", "C002")["third_party_asr_consent"] is True


def test_m4_hindi_tamil_telugu_name_and_town_matching(tmp_path: Path, monkeypatch) -> None:
    """Hindi (मेदचल), Telugu (మెడ్చల్), and Tamil (மேட்சல் / ஃபாத்திமா) resolve authorised clients cleanly."""
    monkeypatch.setenv("APP_ENV", "development")
    repo = get_repository(tmp_path / "multilingual_lookup.db")

    for name, town in (
        ("रवि कुमार", "मेदचल"),
        ("रवि कुमार", "मेडचल"),
        ("రవి కుమార్", "మెడ్చల్"),
        ("ரவி குமார்", "மேட்சல்"),
    ):
        matches = repo.find_clients("AG1", name=name, town=town)
        assert len(matches) == 1
        assert matches[0]["client_id"] == "C001"
        assert matches[0]["sip_records"][0]["amount_inr"] == 5000

    for fatima_name in ("फ़ातिमा", "ఫాతిమా", "ஃபாத்திமா", "பாத்திமா"):
        matches = repo.find_clients("AG1", name=fatima_name)
        assert len(matches) == 1
        assert matches[0]["client_id"] == "C003"

    # Tamil/Hindi/Telugu search for AG2's Anita must remain hidden from AG1.
    for anita_name in ("अनिता", "అనిత", "அனிதா"):
        assert repo.find_clients("AG1", name=anita_name) == []
        assert len(repo.find_clients("AG2", name=anita_name)) == 1
