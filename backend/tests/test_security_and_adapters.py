"""Tests for hardened security, new M3 endpoints, rate limits, and M1/M4 adapters."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.integrations.m1_ai import M1ModuleAdapter, TemporaryM1AIEngine
from app.integrations.m4_db import AgentRecord, M4RepositoryAdapter, TemporaryM4SQLiteRepository
from app.main import create_app
from tests.conftest import auth_headers


def _future_date(days: int = 10) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


def test_ready_endpoint_works(client: TestClient) -> None:
    resp = client.get("/api/ready")
    assert resp.status_code == 200
    assert resp.json()["ready"] is True
    assert resp.json()["database"] == "connected"


def test_expired_and_invalid_jwt_rejected(test_settings: Settings) -> None:
    app = create_app(settings=test_settings)
    with TestClient(app) as test_client:
        past = datetime.now(timezone.utc) - timedelta(minutes=10)
        expired_token = jwt.encode(
            {"sub": "AG1", "name": "Arun", "role": "distributor", "iat": int(past.timestamp()) - 60, "exp": int(past.timestamp())},
            test_settings.jwt_secret_key,
            algorithm=test_settings.jwt_algorithm,
        )
        r_exp = test_client.get("/api/clients", headers={"Authorization": f"Bearer {expired_token}"})
        assert r_exp.status_code == 401
        assert "expired" in r_exp.json()["detail"].lower()

        r_bad = test_client.get("/api/clients", headers={"Authorization": "Bearer not-a-valid-jwt"})
        assert r_bad.status_code == 401


def test_unauthorized_role_returns_403(test_settings: Settings) -> None:
    app = create_app(settings=test_settings)
    with TestClient(app) as test_client:
        now = datetime.now(timezone.utc)
        guest_token = jwt.encode(
            {
                "sub": "AG1",
                "name": "Guest",
                "role": "guest",
                "iat": int(now.timestamp()),
                "exp": int((now + timedelta(minutes=30)).timestamp()),
            },
            test_settings.jwt_secret_key,
            algorithm=test_settings.jwt_algorithm,
        )
        resp = test_client.get("/api/clients", headers={"Authorization": f"Bearer {guest_token}"})
        assert resp.status_code == 403
        assert resp.json()["code"] == "forbidden"


def test_client_create_and_update_with_isolation(client: TestClient) -> None:
    ag1_headers = auth_headers(client, "ag1", "ag1-test-password")

    created = client.post(
        "/api/clients",
        headers=ag1_headers,
        json={
            "name": "Suresh Reddy",
            "town": "Karimnagar",
            "risk_preference": "moderate",
            "preferred_language": "te",
        },
    )
    assert created.status_code == 201
    new_id = created.json()["client_id"]
    assert created.json()["name"] == "Suresh Reddy"

    updated = client.put(
        f"/api/clients/{new_id}",
        headers=ag1_headers,
        json={"town": "Nizamabad", "risk_preference": "low"},
    )
    assert updated.status_code == 200
    assert updated.json()["town"] == "Nizamabad"
    assert updated.json()["risk_preference"] == "low"

    # AG1 cannot update AG2's client C004
    forbidden_update = client.put(
        "/api/clients/C004",
        headers=ag1_headers,
        json={"town": "Medchal"},
    )
    assert forbidden_update.status_code == 404


def test_sip_and_insurance_endpoints_scoped(client: TestClient) -> None:
    ag1_headers = auth_headers(client, "ag1", "ag1-test-password")

    sips = client.get("/api/sip", headers=ag1_headers)
    assert sips.status_code == 200
    sip_ids = {item["sip_id"] for item in sips.json()["sip_records"]}
    assert sip_ids == {"SIP001", "SIP002"}
    assert "SIP003" not in sip_ids

    c1_sips = client.get("/api/sip?client_id=C001", headers=ag1_headers)
    assert c1_sips.status_code == 200
    assert c1_sips.json()["count"] == 1
    assert c1_sips.json()["sip_records"][0]["amount_inr"] == 5000

    assert client.get("/api/sip?client_id=C004", headers=ag1_headers).status_code == 404

    policies = client.get("/api/insurance", headers=ag1_headers)
    assert policies.status_code == 200
    pol_ids = {item["policy_id"] for item in policies.json()["insurance_policies"]}
    assert pol_ids == {"POL001"}
    assert "POL002" not in pol_ids


def test_task_completion_and_status_filtering(client: TestClient) -> None:
    ag1_headers = auth_headers(client, "ag1", "ag1-test-password")
    ag2_headers = auth_headers(client, "ag2", "ag2-test-password")

    created = client.post(
        "/api/tasks",
        headers=ag1_headers,
        json={
            "client_id": "C003",
            "due": _future_date(5),
            "note": "Call Fatima for renewal",
            "confirmed": True,
            "request_id": "task-complete-001",
        },
    )
    assert created.status_code == 200
    task_id = created.json()["task"]["task_id"]

    # AG2 cannot update AG1's task
    other = client.patch(
        f"/api/tasks/{task_id}",
        headers=ag2_headers,
        json={"status": "completed"},
    )
    assert other.status_code == 404

    done = client.patch(
        f"/api/tasks/{task_id}",
        headers=ag1_headers,
        json={"status": "completed", "note": "Called Fatima; renewal confirmed"},
    )
    assert done.status_code == 200
    assert done.json()["status"] == "completed"

    completed_list = client.get("/api/tasks?status=completed", headers=ag1_headers).json()
    assert completed_list["count"] == 1
    pending_list = client.get("/api/tasks?status=pending", headers=ag1_headers).json()
    assert pending_list["count"] == 0
    assert client.get("/api/tasks?status=unknown", headers=ag1_headers).status_code == 422


def test_idempotency_payload_conflict_and_past_due_rejected(client: TestClient) -> None:
    headers = auth_headers(client, "ag1", "ag1-test-password")
    due_a = _future_date(5)
    due_b = _future_date(9)

    first = client.post(
        "/api/tasks",
        headers=headers,
        json={
            "client_id": "C003",
            "due": due_a,
            "note": "First note",
            "confirmed": True,
            "request_id": "conflict-req-001",
        },
    )
    assert first.status_code == 200

    # Reusing same request_id with different client_id/due/note must return 409 Conflict
    conflict = client.post(
        "/api/tasks",
        headers=headers,
        json={
            "client_id": "C003",
            "due": due_b,
            "note": "Changed note",
            "confirmed": True,
            "request_id": "conflict-req-001",
        },
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "idempotency_conflict"

    # Past due date rejected
    past = (date.today() - timedelta(days=2)).isoformat()
    past_resp = client.post(
        "/api/tasks",
        headers=headers,
        json={
            "client_id": "C003",
            "due": past,
            "note": "Past due",
            "confirmed": True,
            "request_id": "past-due-001",
        },
    )
    assert past_resp.status_code == 422


def test_message_draft_endpoint_and_history(client: TestClient) -> None:
    headers = auth_headers(client, "ag1", "ag1-test-password")

    draft_ok = client.post(
        "/api/messages/draft",
        headers=headers,
        json={"client_id": "C001", "language": "te", "topic": "sip"},
    )
    assert draft_ok.status_code == 200
    body = draft_ok.json()
    assert body["decision"] == "draft"
    assert body["draft"]["auto_sent"] is False
    assert body["draft"]["requires_review"] is True
    assert "₹5,000" in body["draft"]["message"]

    # Unsafe custom note must refuse without creating draft
    draft_refuse = client.post(
        "/api/messages/draft",
        headers=headers,
        json={
            "client_id": "C001",
            "language": "en",
            "topic": "sip",
            "custom_note": "Promise 30% guaranteed return",
        },
    )
    assert draft_refuse.status_code == 200
    assert draft_refuse.json()["decision"] == "refuse"
    assert draft_refuse.json()["draft"] is None

    # Cannot draft for AG2's client C004
    assert (
        client.post(
            "/api/messages/draft",
            headers=headers,
            json={"client_id": "C004", "language": "en", "topic": "sip"},
        ).status_code
        == 404
    )

    history = client.get("/api/history", headers=headers)
    assert history.status_code == 200
    assert history.json()["agent_id"] == "AG1"
    assert history.json()["count"] >= 2
    assert all(item["agent_id"] == "AG1" for item in history.json()["history"])


def test_sql_like_wildcard_escaping(test_settings: Settings) -> None:
    repo = TemporaryM4SQLiteRepository(db_path=test_settings.database_path, settings=test_settings)
    assert repo.find_clients("AG1", name="%") == []
    assert repo.find_clients("AG1", name="_") == []
    assert len(repo.find_clients("AG1", name="Ravi")) == 2


def test_bare_number_and_dmy_date_hallucinations_rejected(tmp_path: Path, monkeypatch) -> None:
    settings = Settings(
        app_name="FINTRIX Test API",
        app_env="test",
        jwt_secret_key="test-secret-key-at-least-32-bytes-long-1234",
        database_path=str(tmp_path / "hallucination_v2.db"),
        gemini_api_key="AIzaFakeTestKey123456789",
        demo_ag1_password="ag1-test-password",
    )

    state = {"step": 0}

    class FakeResp:
        def __init__(self, payload: dict) -> None:
            self.status_code = 200
            self._payload = payload

        def json(self) -> dict:
            return {"candidates": [{"content": {"parts": [{"text": json.dumps(self._payload)}]}}]}

    original_post = httpx.Client.post

    def fake_post(self, url, *args, **kwargs):
        if "generativelanguage.googleapis.com" not in str(url):
            return original_post(self, url, *args, **kwargs)
        state["step"] += 1
        if state["step"] % 2 == 1:
            return FakeResp({"intent": "sip_lookup", "client_name": "Ravi Kumar", "town": "Medchal"})
        # Bare 9999 (no ₹ sign) and DD/MM/YYYY wrong date 15/02/2029
        return FakeResp(
            {
                "decision": "answer",
                "reply": "Ravi Kumar monthly SIP is 9999 due on 15/02/2029.",
                "evidence": ["SIP001.amount_inr", "SIP001.next_due"],
                "draft": None,
            }
        )

    monkeypatch.setattr(httpx.Client, "post", fake_post)

    app = create_app(settings=settings, ai_engine=TemporaryM1AIEngine(settings=settings))
    with TestClient(app) as test_client:
        headers = auth_headers(test_client, "ag1", "ag1-test-password")
        resp = test_client.post(
            "/api/ask",
            headers=headers,
            json={"text": "Ravi Kumar Medchal SIP", "language": "en"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "9999" not in body["reply"]
        assert "15/02/2029" not in body["reply"]
        assert "₹5,000" in body["reply"]
        assert body["fallback_used"] is True


def test_production_config_validation_fails_closed() -> None:
    weak = Settings(
        app_env="production",
        jwt_secret_key="too-short",
        allowed_origins=["https://app.fintrix.in"],
    )
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        weak.validate_startup()

    wildcard_cors = Settings(
        app_env="production",
        jwt_secret_key="A" * 40,
        allowed_origins=["*"],
    )
    with pytest.raises(RuntimeError, match="Wildcard CORS"):
        wildcard_cors.validate_startup()


def test_rate_limiting_login_and_ask(tmp_path: Path) -> None:
    settings = Settings(
        app_name="FINTRIX RateLimit Test",
        app_env="test",
        jwt_secret_key="test-secret-key-at-least-32-bytes-long-1234",
        database_path=str(tmp_path / "ratelimit.db"),
        rate_limit_enabled=True,
        rate_limit_login_max=2,
        rate_limit_login_window_seconds=60,
        rate_limit_ask_max=2,
        rate_limit_ask_window_seconds=60,
        demo_ag1_password="ag1-test-password",
    )
    app = create_app(settings=settings)
    with TestClient(app) as test_client:
        # 2 login requests succeed; 3rd returns 429
        r1 = test_client.post("/api/login", json={"username": "ag1", "password": "ag1-test-password"})
        assert r1.status_code == 200
        token = r1.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        r2 = test_client.post("/api/login", json={"username": "ag1", "password": "bad"})
        assert r2.status_code == 401
        r3 = test_client.post("/api/login", json={"username": "ag1", "password": "ag1-test-password"})
        assert r3.status_code == 429
        assert "retry-after" in r3.headers

        # 2 ask requests succeed; 3rd returns 429
        assert test_client.post("/api/ask", headers=headers, json={"text": "Ravi Kumar Medchal SIP", "language": "en"}).status_code == 200
        assert test_client.post("/api/ask", headers=headers, json={"text": "Ravi Kumar Warangal SIP", "language": "en"}).status_code == 200
        r_ask_limit = test_client.post("/api/ask", headers=headers, json={"text": "Fatima policy", "language": "en"})
        assert r_ask_limit.status_code == 429


def test_oversized_payload_rejected_413(tmp_path: Path) -> None:
    settings = Settings(
        app_name="FINTRIX SizeLimit Test",
        app_env="test",
        jwt_secret_key="test-secret-key-at-least-32-bytes-long-1234",
        database_path=str(tmp_path / "sizelimit.db"),
        max_request_bytes=128,
        demo_ag1_password="ag1-test-password",
    )
    app = create_app(settings=settings)
    with TestClient(app) as test_client:
        headers = auth_headers(test_client, "ag1", "ag1-test-password")
        big_payload = {"text": "A" * 300, "language": "en"}
        resp = test_client.post("/api/ask", headers=headers, json=big_payload)
        assert resp.status_code == 413
        assert resp.json()["code"] == "payload_too_large"


def test_m1_and_m4_adapters_dict_compatibility(tmp_path: Path) -> None:
    settings = Settings(
        app_name="FINTRIX Adapter Test",
        app_env="test",
        jwt_secret_key="test-secret-key-at-least-32-bytes-long-1234",
        database_path=str(tmp_path / "adapter.db"),
        demo_ag1_password="ag1-test-password",
    )

    class ExternalM1DictModule:
        def parse(self, text: str, language: str = "en") -> dict:
            return {"intent": "sip_lookup", "client_name": "Ravi Kumar", "town": "Medchal"}

        def respond(self, intent: dict, matches: List[Dict[str, Any]], language: str = "en") -> dict:
            c = matches[0]
            sip = c["sip_records"][0]
            return {
                "decision": "answer",
                "reply": f"{c['name']} monthly SIP is ₹{sip['amount_inr']:,}.",
                "evidence": [f"{sip['sip_id']}.amount_inr"],
                "draft": None,
            }

    class ExternalM4UnhydratedRepo:
        def __init__(self, inner: TemporaryM4SQLiteRepository) -> None:
            self._inner = inner

        def health_check(self) -> bool:
            return True

        def get_agent_for_login(self, identifier: str) -> Optional[AgentRecord]:
            return self._inner.get_agent_for_login(identifier)

        def list_clients(self, agent_id: str) -> List[Dict[str, Any]]:
            return [
                {"client_id": c["client_id"], "name": c["name"], "town": c["town"]}
                for c in self._inner.list_clients(agent_id)
            ]

        def find_clients(self, agent_id: str, name: Optional[str] = None, town: Optional[str] = None) -> List[Dict[str, Any]]:
            return [
                {"client_id": c["client_id"], "name": c["name"], "town": c["town"]}
                for c in self._inner.find_clients(agent_id, name=name, town=town)
            ]

        def get_client_by_id(self, agent_id: str, client_id: str) -> Optional[Dict[str, Any]]:
            c = self._inner.get_client_by_id(agent_id, client_id)
            return {"client_id": c["client_id"], "name": c["name"], "town": c["town"]} if c else None

        def create_client(self, **kwargs: Any) -> Dict[str, Any]:
            return self._inner.create_client(**kwargs)

        def update_client(self, **kwargs: Any) -> Optional[Dict[str, Any]]:
            return self._inner.update_client(**kwargs)

        def get_sips(self, agent_id: str, client_id: Optional[str] = None) -> List[Dict[str, Any]]:
            return self._inner.get_sips(agent_id, client_id)

        def get_policies(self, agent_id: str, client_id: Optional[str] = None) -> List[Dict[str, Any]]:
            return self._inner.get_policies(agent_id, client_id)

        def create_task(self, **kwargs: Any) -> Tuple[Dict[str, Any], bool]:
            return self._inner.create_task(**kwargs)

        def list_tasks(self, agent_id: str, status: Optional[str] = None) -> List[Dict[str, Any]]:
            return self._inner.list_tasks(agent_id, status)

        def update_task(self, **kwargs: Any) -> Optional[Dict[str, Any]]:
            return self._inner.update_task(**kwargs)

        def log_audit(
            self,
            agent_id: str,
            action: str,
            target_id: Optional[str],
            status: str,
            decision: str = "allow",
            reason_code: str = "ok",
        ) -> None:
            self._inner.log_audit(agent_id, action, target_id, status, decision, reason_code)

        def list_audit_logs(self, agent_id: str, limit: int = 50) -> List[Dict[str, Any]]:
            return self._inner.list_audit_logs(agent_id, limit)

        def get_client_consent(self, agent_id: str, client_id: str) -> Dict[str, Any]:
            return self._inner.get_client_consent(agent_id, client_id)

        def set_client_consent(
            self,
            agent_id: str,
            client_id: str,
            messaging_consent: bool,
            channel: str = "whatsapp",
        ) -> Optional[Dict[str, Any]]:
            return self._inner.set_client_consent(agent_id, client_id, messaging_consent, channel)

    inner_repo = TemporaryM4SQLiteRepository(db_path=settings.database_path, settings=settings)
    db_adapter = M4RepositoryAdapter(ExternalM4UnhydratedRepo(inner_repo))
    ai_adapter = M1ModuleAdapter(ExternalM1DictModule(), TemporaryM1AIEngine(settings))

    app = create_app(settings=settings, db_repo=db_adapter, ai_engine=ai_adapter)
    with TestClient(app) as test_client:
        headers = auth_headers(test_client, "ag1", "ag1-test-password")
        resp = test_client.post(
            "/api/ask",
            headers=headers,
            json={"text": "Ravi Kumar Medchal SIP", "language": "en"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["decision"] == "answer"
        assert "₹5,000" in body["reply"]
        assert body["evidence"] == ["SIP001.amount_inr"]


def test_client_consent_preserved_during_profile_update(client: TestClient) -> None:
    headers = auth_headers(client, "ag1", "ag1-test-password")

    # New clients must not receive messaging consent by default.
    created = client.post(
        "/api/clients",
        headers=headers,
        json={
            "name": "Consent Test Client",
            "town": "Chennai",
            "risk_preference": "low",
            "preferred_language": "ur",
        },
    )
    assert created.status_code == 201
    client_id = created.json()["client_id"]
    assert created.json()["messaging_consent"] is False
    assert created.json()["preferred_language"] == "ur"

    # Updating profile details must preserve denied consent.
    updated = client.put(
        f"/api/clients/{client_id}",
        headers=headers,
        json={"town": "Kanchipuram"},
    )
    assert updated.status_code == 200
    assert updated.json()["town"] == "Kanchipuram"
    assert updated.json()["messaging_consent"] is False
    assert updated.json()["preferred_language"] == "ur"

    # Explicit consent changes must be reflected in the response.
    granted = client.put(
        f"/api/clients/{client_id}",
        headers=headers,
        json={"messaging_consent": True},
    )
    assert granted.status_code == 200
    assert granted.json()["messaging_consent"] is True

    # Profile-only updates must also preserve granted consent.
    updated = client.put(
        f"/api/clients/{client_id}",
        headers=headers,
        json={"town": "Madurai"},
    )
    assert updated.status_code == 200
    assert updated.json()["messaging_consent"] is True

    # Explicit revocation must be reflected in detail and list APIs.
    revoked = client.put(
        f"/api/clients/{client_id}",
        headers=headers,
        json={"messaging_consent": False},
    )
    assert revoked.status_code == 200
    assert revoked.json()["messaging_consent"] is False

    detail = client.get(
        f"/api/clients/{client_id}",
        headers=headers,
    )
    assert detail.status_code == 200
    assert detail.json()["messaging_consent"] is False

    listing = client.get("/api/clients", headers=headers)
    assert listing.status_code == 200
    record = next(
        item for item in listing.json()["clients"]
        if item["client_id"] == client_id
    )
    assert record["messaging_consent"] is False
    assert record["preferred_language"] == "ur"
