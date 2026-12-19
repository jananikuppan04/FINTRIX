"""Comprehensive integration tests for M2 frontend workflows and M4 database boundary."""

from __future__ import annotations

import importlib
import types
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.core.exceptions import IdempotencyConflictError, M4IntegrationError
from app.core.security import hash_password
from app.integrations.m4_db import (
    M4RepositoryAdapter,
    TemporaryM4SQLiteRepository,
    load_m4_repository,
    validate_m4_interface,
)
from app.main import create_app
from tests.conftest import auth_headers


def _future_date(days: int = 10) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


class FakeM4Repository:
    """In-memory fake M4 repository implementing the full 16-method contract."""

    def __init__(self, healthy: bool = True) -> None:
        self.healthy = healthy
        self.audit_calls: List[Dict[str, Any]] = []
        self._agents = {
            "ag1": {
                "agent_id": "AG1",
                "username": "ag1",
                "name": "Arun Sharma",
                "role": "distributor",
                "password_hash": hash_password("ag1-test-password"),
            },
            "ag2": {
                "agent_id": "AG2",
                "username": "ag2",
                "name": "Priya Nair",
                "role": "distributor",
                "password_hash": hash_password("ag2-test-password"),
            },
        }
        self._clients: Dict[str, Dict[str, Any]] = {
            "C001": {
                "client_id": "C001",
                "agent_id": "AG1",
                "name": "Ravi Kumar",
                "town": "Medchal",
                "risk_preference": "low",
                "preferred_language": "te",
            },
            "C004": {
                "client_id": "C004",
                "agent_id": "AG2",
                "name": "Anita",
                "town": "Hyderabad",
                "risk_preference": "low",
                "preferred_language": "en",
            },
        }
        self._sips = [
            {
                "sip_id": "SIP001",
                "client_id": "C001",
                "agent_id": "AG1",
                "fund_name": "Balanced Advantage Fund",
                "amount_inr": 5000,
                "next_due": "2027-01-10",
                "status": "active",
            },
            {
                "sip_id": "SIP003",
                "client_id": "C004",
                "agent_id": "AG2",
                "fund_name": "Flexi Cap Fund",
                "amount_inr": 7500,
                "next_due": "2027-01-20",
                "status": "active",
            },
        ]
        self._policies = [
            {
                "policy_id": "POL002",
                "client_id": "C004",
                "agent_id": "AG2",
                "policy_name": "Health Guard Plus",
                "premium_inr": 18000,
                "renewal_date": "2027-02-01",
                "status": "active",
            }
        ]
        self._consents: Dict[str, Dict[str, Any]] = {
            "C001": {"client_id": "C001", "messaging_consent": True, "channel": "whatsapp"},
            "C004": {"client_id": "C004", "messaging_consent": True, "channel": "whatsapp"},
        }
        self._tasks: Dict[str, Dict[str, Any]] = {}
        self._idempotency: Dict[str, str] = {}

    def health_check(self) -> bool:
        return self.healthy

    def get_agent_for_login(self, identifier: str) -> Optional[Dict[str, Any]]:
        key = identifier.strip().lower()
        return self._agents.get(key)

    def _public_client(self, row: Dict[str, Any]) -> Dict[str, Any]:
        # Deliberately omit sip_records/insurance_policies to verify M4RepositoryAdapter hydration.
        return {
            "client_id": row["client_id"],
            "name": row["name"],
            "town": row["town"],
            "risk_preference": row["risk_preference"],
            "preferred_language": row["preferred_language"],
        }

    def list_clients(self, agent_id: str) -> List[Dict[str, Any]]:
        return [self._public_client(c) for c in self._clients.values() if c["agent_id"] == agent_id]

    def find_clients(
        self,
        agent_id: str,
        name: Optional[str] = None,
        town: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        out = []
        for c in self._clients.values():
            if c["agent_id"] != agent_id:
                continue
            if name and name.lower() not in c["name"].lower():
                continue
            if town and town.lower() != c["town"].lower():
                continue
            out.append(self._public_client(c))
        return out

    def get_client_by_id(self, agent_id: str, client_id: str) -> Optional[Dict[str, Any]]:
        c = self._clients.get(client_id)
        if not c or c["agent_id"] != agent_id:
            return None
        return self._public_client(c)

    def create_client(
        self,
        agent_id: str,
        name: str,
        town: str,
        risk_preference: str = "low",
        preferred_language: str = "en",
    ) -> Dict[str, Any]:
        cid = f"C{len(self._clients) + 10:03d}"
        row = {
            "client_id": cid,
            "agent_id": agent_id,
            "name": name,
            "town": town,
            "risk_preference": risk_preference,
            "preferred_language": preferred_language,
        }
        self._clients[cid] = row
        self._consents[cid] = {"client_id": cid, "messaging_consent": True, "channel": "whatsapp"}
        return self._public_client(row)

    def update_client(
        self,
        agent_id: str,
        client_id: str,
        name: Optional[str] = None,
        town: Optional[str] = None,
        risk_preference: Optional[str] = None,
        preferred_language: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        row = self._clients.get(client_id)
        if not row or row["agent_id"] != agent_id:
            return None
        if name is not None:
            row["name"] = name
        if town is not None:
            row["town"] = town
        if risk_preference is not None:
            row["risk_preference"] = risk_preference
        if preferred_language is not None:
            row["preferred_language"] = preferred_language
        return self._public_client(row)

    def get_sips(self, agent_id: str, client_id: Optional[str] = None) -> List[Dict[str, Any]]:
        return [
            {k: v for k, v in s.items() if k != "agent_id"}
            for s in self._sips
            if s["agent_id"] == agent_id and (client_id is None or s["client_id"] == client_id)
        ]

    def get_policies(self, agent_id: str, client_id: Optional[str] = None) -> List[Dict[str, Any]]:
        return [
            {k: v for k, v in p.items() if k != "agent_id"}
            for p in self._policies
            if p["agent_id"] == agent_id and (client_id is None or p["client_id"] == client_id)
        ]

    def create_task(
        self,
        agent_id: str,
        client_id: str,
        due: str,
        note: str,
        request_id: str,
        idempotency_key: str,
    ) -> Tuple[Dict[str, Any], bool]:
        if idempotency_key in self._idempotency:
            existing = self._tasks[self._idempotency[idempotency_key]]
            if existing["client_id"] != client_id or existing["due"] != due or existing["note"] != note:
                raise IdempotencyConflictError()
            return dict(existing), True

        tid = f"TSK-FAKE-{len(self._tasks) + 1}"
        task = {
            "task_id": tid,
            "agent_id": agent_id,
            "client_id": client_id,
            "client_name": self._clients[client_id]["name"],
            "due": due,
            "note": note,
            "status": "pending",
            "request_id": request_id,
            "created_at": "2026-12-17T06:00:00+00:00",
        }
        self._tasks[tid] = task
        self._idempotency[idempotency_key] = tid
        return dict(task), False

    def list_tasks(self, agent_id: str, status: Optional[str] = None) -> List[Dict[str, Any]]:
        return [
            dict(t)
            for t in self._tasks.values()
            if t["agent_id"] == agent_id and (status is None or t["status"] == status)
        ]

    def update_task(
        self,
        agent_id: str,
        task_id: str,
        status: Optional[str] = None,
        note: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        t = self._tasks.get(task_id)
        if not t or t["agent_id"] != agent_id:
            return None
        if status is not None:
            t["status"] = status
        if note is not None:
            t["note"] = note
        return dict(t)

    def log_audit(
        self,
        agent_id: str,
        action: str,
        target_id: Optional[str],
        status: str,
        decision: str,
        reason_code: str,
    ) -> None:
        self.audit_calls.append(
            {
                "audit_id": f"AUD-{len(self.audit_calls) + 1}",
                "agent_id": agent_id,
                "action": action,
                "target_id": target_id,
                "status": status,
                "decision": decision,
                "reason_code": reason_code,
                "created_at": "2026-12-17T06:00:00+00:00",
            }
        )

    def list_audit_logs(self, agent_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        return [dict(a) for a in reversed(self.audit_calls) if a["agent_id"] == agent_id][:limit]

    def get_client_consent(self, agent_id: str, client_id: str) -> Dict[str, Any]:
        c = self._clients.get(client_id)
        if not c or c["agent_id"] != agent_id:
            return {"client_id": client_id, "messaging_consent": False, "channel": "none"}
        return dict(self._consents.get(client_id, {"client_id": client_id, "messaging_consent": False}))

    def set_client_consent(
        self,
        agent_id: str,
        client_id: str,
        messaging_consent: bool,
        channel: str = "whatsapp",
    ) -> Optional[Dict[str, Any]]:
        c = self._clients.get(client_id)
        if not c or c["agent_id"] != agent_id:
            return None
        record = {"client_id": client_id, "messaging_consent": messaging_consent, "channel": channel}
        self._consents[client_id] = record
        return dict(record)


def test_m4_external_get_repository_loaded_and_verified(tmp_path: Path, monkeypatch) -> None:
    fake_repo = FakeM4Repository()
    fake_module = types.SimpleNamespace(get_repository=lambda _db_path: fake_repo)
    original_import = importlib.import_module
    monkeypatch.setattr(
        importlib,
        "import_module",
        lambda name: fake_module if name == "database" else original_import(name),
    )

    settings = Settings(
        app_env="production",
        jwt_secret_key="P" * 40,
        allowed_origins=["https://app.fintrix.in"],
        database_path=str(tmp_path / "prod.db"),
    )
    loaded = load_m4_repository(settings)
    assert isinstance(loaded, M4RepositoryAdapter)
    assert loaded.integration_mode == "m4_database_module"

    app = create_app(settings=settings, db_repo=loaded)
    with TestClient(app) as test_client:
        health = test_client.get("/api/health").json()
        assert health["integrations"]["m4_database"] == "m4_database_module"
        assert test_client.get("/api/ready").status_code == 200

        headers = auth_headers(test_client, "ag1", "ag1-test-password")
        ask = test_client.post(
            "/api/ask",
            headers=headers,
            json={"text": "Ravi Kumar Medchal SIP", "language": "en"},
        )
        assert ask.status_code == 200
        assert "₹5,000" in ask.json()["reply"]

        # Verify audit metadata was persisted with all 6 fields (decision + reason_code)
        assert any(a["decision"] == "answer" and a["reason_code"] == "ask_answer" for a in fake_repo.audit_calls)


def test_m4_missing_module_fails_closed_in_production_and_uses_double_in_dev(tmp_path: Path, monkeypatch) -> None:
    empty_namespace = types.SimpleNamespace()
    monkeypatch.setattr(importlib, "import_module", lambda name: empty_namespace)

    prod_settings = Settings(
        app_env="production",
        jwt_secret_key="P" * 40,
        allowed_origins=["https://app.fintrix.in"],
        database_path=str(tmp_path / "prod_missing.db"),
    )
    with pytest.raises(RuntimeError, match="production"):
        load_m4_repository(prod_settings)

    with pytest.raises(RuntimeError, match="production"):
        create_app(settings=prod_settings)

    dev_settings = Settings(
        app_env="development",
        database_path=str(tmp_path / "dev_fallback.db"),
    )
    dev_repo = load_m4_repository(dev_settings)
    assert isinstance(dev_repo, TemporaryM4SQLiteRepository)
    assert dev_repo.integration_mode == "temporary_m3_sqlite_double"


def test_m4_incomplete_repository_rejected_immediately(tmp_path: Path, monkeypatch) -> None:
    class IncompleteM4:
        def find_clients(self, agent_id: str, name=None, town=None):
            return []

    with pytest.raises(M4IntegrationError, match="get_client_consent"):
        validate_m4_interface(IncompleteM4())

    fake_module = types.SimpleNamespace(get_repository=lambda _db: IncompleteM4())
    monkeypatch.setattr(importlib, "import_module", lambda name: fake_module)
    settings = Settings(app_env="development", database_path=str(tmp_path / "inc.db"))
    with pytest.raises(M4IntegrationError, match="missing required callable"):
        load_m4_repository(settings)


def test_m4_health_check_failure_returns_503_ready_and_degraded_health(test_settings: Settings) -> None:
    fake_repo = FakeM4Repository(healthy=False)
    adapter = M4RepositoryAdapter(fake_repo)
    app = create_app(settings=test_settings, db_repo=adapter)
    with TestClient(app) as test_client:
        health = test_client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "degraded"
        assert health.json()["database"] == "unavailable"

        ready = test_client.get("/api/ready")
        assert ready.status_code == 503
        assert ready.json()["ready"] is False


def test_m4_malformed_consent_and_audit_fail_closed() -> None:
    fake = FakeM4Repository()
    adapter = M4RepositoryAdapter(fake)

    # Missing boolean messaging_consent must fail closed with M4IntegrationError
    fake._consents["C001"] = {"client_id": "C001"}  # type: ignore[assignment]
    with pytest.raises(M4IntegrationError, match="messaging_consent"):
        adapter.get_client_consent("AG1", "C001")

    # Missing decision/reason_code in audit log must raise M4IntegrationError
    fake.audit_calls.append({"audit_id": "A1", "agent_id": "AG1", "action": "ask", "status": "ok", "created_at": "now"})
    with pytest.raises(M4IntegrationError, match="decision"):
        adapter.list_audit_logs("AG1")


def test_m4_fake_repo_isolation_hydration_and_idempotency(test_settings: Settings) -> None:
    fake = FakeM4Repository()
    adapter = M4RepositoryAdapter(fake)
    app = create_app(settings=test_settings, db_repo=adapter)

    with TestClient(app) as test_client:
        ag1 = auth_headers(test_client, "ag1", "ag1-test-password")
        ag2 = auth_headers(test_client, "ag2", "ag2-test-password")

        # AG1 cannot see AG2's client C004
        assert test_client.get("/api/clients/C004", headers=ag1).status_code == 404
        clients = test_client.get("/api/clients", headers=ag1).json()
        assert clients["count"] == 1
        assert clients["clients"][0]["sip_records"][0]["amount_inr"] == 5000

        # Denied consent fails closed
        fake.set_client_consent("AG1", "C001", False)
        refused = test_client.post(
            "/api/messages/draft",
            headers=ag1,
            json={"client_id": "C001", "language": "en", "topic": "sip"},
        ).json()
        assert refused["decision"] == "refuse"
        assert refused["draft"] is None

        # Task idempotency replay & conflict
        due = _future_date(6)
        payload = {
            "client_id": "C001",
            "due": due,
            "note": "Call Ravi",
            "confirmed": True,
            "request_id": "m4-idem-001",
        }
        r1 = test_client.post("/api/tasks", headers=ag1, json=payload).json()
        assert r1["duplicate_prevented"] is False
        r2 = test_client.post("/api/tasks", headers=ag1, json=payload).json()
        assert r2["duplicate_prevented"] is True

        conflict = test_client.post(
            "/api/tasks",
            headers=ag1,
            json={**payload, "note": "Modified note"},
        )
        assert conflict.status_code == 409
        assert conflict.json()["code"] == "idempotency_conflict"

        # AG2 cannot see AG1's tasks
        assert test_client.get("/api/tasks", headers=ag2).json()["count"] == 0


def test_m2_full_end_to_end_workflow_and_invalid_content_length(client: TestClient) -> None:
    # Verify invalid Content-Length returns 400 (regression check for status.HTTP_400_BAD_REQUEST fix)
    bad_len = client.get("/api/health", headers={"Content-Length": "not-an-int"})
    assert bad_len.status_code == 400
    assert bad_len.json()["code"] == "bad_request"

    # 1. Login
    headers = auth_headers(client, "ag1", "ag1-test-password")

    # 2. List clients & create a new client
    assert client.get("/api/clients", headers=headers).json()["count"] == 3
    created = client.post(
        "/api/clients",
        headers=headers,
        json={"name": "Meena Devi", "town": "Nalgonda", "risk_preference": "low", "preferred_language": "te"},
    )
    assert created.status_code == 201

    # 3. Duplicate name clarify -> select C001 -> answer -> confirm callback -> preview -> confirm -> complete
    clarify = client.post("/api/ask", headers=headers, json={"text": "Ravi Kumar SIP", "language": "en"}).json()
    assert clarify["decision"] == "clarify"
    selected_id = clarify["clarification_options"][0]["client_id"]

    ans = client.post(
        "/api/ask",
        headers=headers,
        json={"text": "SIP details", "language": "en", "selected_client_id": selected_id},
    ).json()
    assert ans["decision"] == "answer"

    confirm = client.post(
        "/api/ask",
        headers=headers,
        json={"text": f"Schedule callback for Fatima on {_future_date(4)}", "language": "en"},
    ).json()
    assert confirm["decision"] == "confirm"
    assert confirm["callback_preview"]["confirmed"] is False

    due = _future_date(4)
    preview = client.post(
        "/api/tasks",
        headers=headers,
        json={"client_id": "C003", "due": due, "note": "Follow up renewal", "confirmed": False, "request_id": "m2-e2e-01"},
    ).json()
    assert preview["saved"] is False

    saved = client.post(
        "/api/tasks",
        headers=headers,
        json={"client_id": "C003", "due": due, "note": "Follow up renewal", "confirmed": True, "request_id": "m2-e2e-01"},
    ).json()
    assert saved["saved"] is True
    task_id = saved["task"]["task_id"]

    completed = client.patch(
        f"/api/tasks/{task_id}",
        headers=headers,
        json={"status": "completed"},
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"

    # 4. Draft message & verify history
    draft = client.post(
        "/api/messages/draft",
        headers=headers,
        json={"client_id": "C003", "language": "en", "topic": "insurance"},
    ).json()
    assert draft["decision"] == "draft"
    assert draft["draft"]["auto_sent"] is False

    hist = client.get("/api/history", headers=headers).json()
    assert hist["count"] >= 5


def test_m4_module_level_functions_loaded_and_malformed_task_rejected(tmp_path: Path, monkeypatch) -> None:
    fake = FakeM4Repository()
    module_fns = {
        name: getattr(fake, name)
        for name in (
            "health_check",
            "get_agent_for_login",
            "list_clients",
            "find_clients",
            "get_client_by_id",
            "create_client",
            "update_client",
            "get_sips",
            "get_policies",
            "create_task",
            "list_tasks",
            "update_task",
            "log_audit",
            "list_audit_logs",
            "get_client_consent",
            "set_client_consent",
        )
    }
    fake_mod = types.SimpleNamespace(**module_fns)
    monkeypatch.setattr(importlib, "import_module", lambda name: fake_mod)

    settings = Settings(app_env="development", database_path=str(tmp_path / "mod.db"))
    adapter = load_m4_repository(settings)
    assert isinstance(adapter, M4RepositoryAdapter)
    assert adapter.health_check() is True

    # Malformed create_task return tuple must raise M4IntegrationError
    fake_mod.create_task = lambda **_kwargs: ("bad", True)
    with pytest.raises(M4IntegrationError, match="task record"):
        adapter.create_task("AG1", "C001", _future_date(3), "Note", "req-bad-1", "AG1:req-bad-1")

