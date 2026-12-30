"""Real M4 database integration tests running through the M3 FastAPI backend.

Note: These tests use the REAL `database/` SQLite repository (`m4_database_module`)
and M3's temporary AI double (`temporary_m3_ai_double`), because real M1 AI Engine
connection is deferred to Phase 2B.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.integrations.m4_db import M4RepositoryAdapter, load_m4_repository
from app.main import create_app
from tests.conftest import auth_headers


def _future_date(days: int = 10) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


def test_backend_loads_real_m4_repository_even_in_production(tmp_path: Path, monkeypatch) -> None:
    """load_m4_repository respects settings.app_env='production' even when process APP_ENV differs."""
    import sqlite3

    monkeypatch.setenv("APP_ENV", "development")
    prod_db = tmp_path / "real_prod.db"
    prod_settings = Settings(
        app_name="FINTRIX Real M4 Prod",
        app_env="production",
        jwt_secret_key="S" * 40,
        allowed_origins=["https://app.fintrix.in"],
        database_path=str(prod_db),
        sarvam_enabled=False,
    )
    loaded = load_m4_repository(prod_settings)
    assert isinstance(loaded, M4RepositoryAdapter)
    assert loaded.integration_mode == "m4_database_module"

    # Despite process APP_ENV='development', settings.app_env='production' must prevent seeding demo agents/clients/C002 consent.
    conn = sqlite3.connect(prod_db)
    try:
        assert conn.execute("SELECT COUNT(*) FROM agents").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM clients").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM consent").fetchone()[0] == 0
    finally:
        conn.close()

    c002_consent = loaded.get_client_consent("AG1", "C002")
    assert c002_consent["messaging_consent"] is False
    assert c002_consent.get("voice_recording_consent", False) is False
    assert c002_consent.get("third_party_asr_consent", False) is False

    app = create_app(settings=prod_settings)
    with TestClient(app) as client:
        health = client.get("/api/health").json()
        assert health["status"] == "ok"
        assert health["database"] == "connected"
        assert health["integrations"]["m4_database"] == "m4_database_module"
        assert client.get("/api/ready").status_code == 200


def test_real_m4_auth_isolation_demo_records_and_null_profiles(tmp_path: Path) -> None:
    """Verifies AG1/AG2/AG3 auth, demo C001-C004 isolation, and C091-C100 null profiles."""
    settings = Settings(
        app_name="FINTRIX Real M4 Test",
        app_env="test",
        jwt_secret_key="T" * 40,
        database_path=str(tmp_path / "real_m4.db"),
        demo_ag1_password="fintrix-ag1-demo",
        demo_ag2_password="fintrix-ag2-demo",
        demo_ag3_password="fintrix-ag3-demo",
    )
    app = create_app(settings=settings)
    with TestClient(app) as client:
        ag1 = auth_headers(client, "ag1", "fintrix-ag1-demo")
        ag2 = auth_headers(client, "ag2", "fintrix-ag2-demo")
        ag3 = auth_headers(client, "ag3", "fintrix-ag3-demo")

        # AG1 cannot access AG2's C004 Anita.
        assert client.get("/api/clients/C004", headers=ag1).status_code == 404
        assert client.get("/api/clients/C004", headers=ag2).status_code == 200

        # AG3's C091-C100 incomplete profiles (including NULL town on C093) serialize cleanly.
        ag3_clients = client.get("/api/clients", headers=ag3)
        assert ag3_clients.status_code == 200
        c093 = [c for c in ag3_clients.json()["clients"] if c["client_id"] == "C093"][0]
        assert c093["town"] is None

        # Duplicate Ravi Kumar triggers clarification without leaking amounts.
        clarify = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Ravi Kumar SIP", "language": "en"},
        ).json()
        assert clarify["decision"] == "clarify"
        assert {o["client_id"] for o in clarify["clarification_options"]} == {"C001", "C002"}

        # C001 Medchal = ₹5,000 due 10 January 2027
        medchal = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Ravi Kumar Medchal SIP", "language": "en"},
        ).json()
        assert medchal["decision"] == "answer"
        assert "₹5,000" in medchal["reply"]
        assert "10 January 2027" in medchal["reply"]

        # C002 Warangal = ₹3,000 due 12 January 2027
        warangal = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Ravi Kumar Warangal SIP", "language": "en"},
        ).json()
        assert warangal["decision"] == "answer"
        assert "₹3,000" in warangal["reply"]
        assert "12 January 2027" in warangal["reply"]

        # C003 Fatima: POL003 ₹12,000 due 15 January 2027; SIP is unavailable.
        fatima_sip = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Fatima SIP", "language": "en"},
        ).json()
        assert fatima_sip["decision"] == "unavailable"
        assert "12,000" not in fatima_sip["reply"]

        fatima_pol = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Fatima insurance policy", "language": "en"},
        ).json()
        assert fatima_pol["decision"] == "answer"
        assert "₹12,000" in fatima_pol["reply"]
        assert "15 January 2027" in fatima_pol["reply"]


def test_real_m4_tasks_idempotency_and_consent_defaults(tmp_path: Path) -> None:
    """Verifies real SQLite follow-up persistence, 409 conflict, and fail-closed consent."""
    settings = Settings(
        app_name="FINTRIX Real M4 Ops",
        app_env="test",
        jwt_secret_key="U" * 40,
        database_path=str(tmp_path / "real_ops.db"),
        demo_ag1_password="fintrix-ag1-demo",
        demo_ag2_password="fintrix-ag2-demo",
    )
    app = create_app(settings=settings)
    with TestClient(app) as client:
        ag1 = auth_headers(client, "ag1", "fintrix-ag1-demo")
        ag2 = auth_headers(client, "ag2", "fintrix-ag2-demo")

        due = _future_date(5)
        payload = {
            "client_id": "C003",
            "due": due,
            "note": "Call Fatima about renewal",
            "confirmed": True,
            "request_id": "real-m4-001",
        }
        r1 = client.post("/api/tasks", headers=ag1, json=payload)
        assert r1.status_code == 200
        assert r1.json()["saved"] is True
        assert r1.json()["duplicate_prevented"] is False

        r2 = client.post("/api/tasks", headers=ag1, json=payload)
        assert r2.status_code == 200
        assert r2.json()["duplicate_prevented"] is True

        conflict = client.post(
            "/api/tasks",
            headers=ag1,
            json={**payload, "note": "Modified note"},
        )
        assert conflict.status_code == 409

        # C004 under AG2 has seeded is_granted=0 -> draft refused
        refused_draft = client.post(
            "/api/messages/draft",
            headers=ag2,
            json={"client_id": "C004", "language": "en", "topic": "sip"},
        )
        assert refused_draft.status_code == 200
        assert refused_draft.json()["decision"] == "refuse"
        assert refused_draft.json()["draft"] is None

        # Multilingual direct repository lookup via app.state.db_repo
        te_matches = app.state.db_repo.find_clients("AG1", name="రవి కుమార్", town="మెడ్చల్")
        assert [c["client_id"] for c in te_matches] == ["C001"]
