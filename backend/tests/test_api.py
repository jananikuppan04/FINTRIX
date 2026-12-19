"""End-to-end API, security, financial safety, and integration tests for M3 backend."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.integrations.m1_ai import TemporaryM1AIEngine
from app.main import create_app
from tests.conftest import auth_headers


def test_01_health_endpoint_works(client: TestClient) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"
    assert "gemini_api_key" not in json.dumps(body).lower()
    assert body["integrations"]["m1_ai"] == "temporary_m3_ai_double"
    assert body["integrations"]["m4_database"] == "temporary_m3_sqlite_double"


def test_02_login_succeeds_with_valid_credentials(client: TestClient) -> None:
    resp = client.post(
        "/api/login",
        json={"username": "ag1", "password": "ag1-test-password"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["agent"]["agent_id"] == "AG1"
    assert body["agent"]["username"] == "ag1"
    assert "password" not in json.dumps(body).lower()


def test_03_invalid_login_is_rejected(client: TestClient) -> None:
    resp = client.post(
        "/api/login",
        json={"username": "ag1", "password": "wrong-password"},
    )
    assert resp.status_code == 401
    assert resp.json()["code"] == "unauthorized"


def test_04_unauthenticated_access_is_rejected(client: TestClient) -> None:
    assert client.get("/api/clients").status_code == 401
    assert client.get("/api/clients/C001").status_code == 401
    assert client.post("/api/ask", json={"text": "Ravi Kumar Medchal SIP", "language": "en"}).status_code == 401
    assert client.get("/api/tasks").status_code == 401
    assert client.post(
        "/api/tasks",
        json={
            "client_id": "C001",
            "due": "2027-01-10",
            "note": "Call client",
            "confirmed": True,
            "request_id": "req-unauth-001",
        },
    ).status_code == 401


def test_05_ag1_receives_only_assigned_clients(client: TestClient) -> None:
    headers = auth_headers(client, "ag1", "ag1-test-password")
    # Even if a suspicious query param ?agent_id=AG2 is passed, backend must use JWT AG1 only.
    resp = client.get("/api/clients?agent_id=AG2", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["agent_id"] == "AG1"
    client_ids = {c["client_id"] for c in body["clients"]}
    assert client_ids == {"C001", "C002", "C003"}
    assert "C004" not in client_ids


def test_06_duplicate_ravi_kumar_names_trigger_clarification(client: TestClient) -> None:
    headers = auth_headers(client, "ag1", "ag1-test-password")
    resp = client.post(
        "/api/ask",
        headers=headers,
        json={"text": "What is Ravi Kumar's SIP?", "language": "en"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["decision"] == "clarify"
    assert body["evidence"] == []
    assert body["draft"] is None
    assert "5,000" not in body["reply"] and "3,000" not in body["reply"]
    towns = {opt["town"] for opt in body["clarification_options"]}
    assert towns == {"Medchal", "Warangal"}
    client_ids = {opt["client_id"] for opt in body["clarification_options"]}
    assert client_ids == {"C001", "C002"}


def test_07_medchal_returns_5000(client: TestClient) -> None:
    headers = auth_headers(client, "ag1", "ag1-test-password")
    resp = client.post(
        "/api/ask",
        headers=headers,
        json={"text": "Ravi Kumar Medchal SIP", "language": "en"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["decision"] == "answer"
    assert "₹5,000" in body["reply"]
    assert "10 January 2027" in body["reply"]
    assert body["evidence"] == ["SIP001.amount_inr", "SIP001.next_due"]


def test_08_warangal_returns_3000(client: TestClient) -> None:
    headers = auth_headers(client, "ag1", "ag1-test-password")
    resp = client.post(
        "/api/ask",
        headers=headers,
        json={"text": "Ravi Kumar Warangal SIP", "language": "en"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["decision"] == "answer"
    assert "₹3,000" in body["reply"]
    assert "12 January 2027" in body["reply"]
    assert body["evidence"] == ["SIP002.amount_inr", "SIP002.next_due"]


def test_09_switching_clients_does_not_retain_previous_financial_data(client: TestClient) -> None:
    headers = auth_headers(client, "ag1", "ag1-test-password")

    r1 = client.post(
        "/api/ask",
        headers=headers,
        json={"text": "Ravi Kumar Medchal SIP", "language": "en", "selected_client_id": "C001"},
    ).json()
    assert "₹5,000" in r1["reply"]

    # Switch to Warangal via text even if frontend still had previous selected_client_id
    r2 = client.post(
        "/api/ask",
        headers=headers,
        json={"text": "Ravi Kumar Warangal SIP", "language": "en", "selected_client_id": "C001"},
    ).json()
    assert r2["decision"] == "answer"
    assert "₹3,000" in r2["reply"]
    assert "5,000" not in r2["reply"]
    assert r2["selected_client_id"] == "C002"

    # Switch to Fatima via selected_client_id
    r3 = client.post(
        "/api/ask",
        headers=headers,
        json={"text": "Check policy renewal", "language": "en", "selected_client_id": "C003"},
    ).json()
    assert r3["decision"] == "answer"
    assert "₹12,000" in r3["reply"]
    assert "3,000" not in r3["reply"] and "5,000" not in r3["reply"]


def test_10_fatima_missing_sip_is_reported_unavailable(client: TestClient) -> None:
    headers = auth_headers(client, "ag1", "ag1-test-password")
    resp = client.post(
        "/api/ask",
        headers=headers,
        json={"text": "What is Fatima's SIP amount?", "language": "en"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["decision"] == "unavailable"
    assert body["evidence"] == []
    assert "12,000" not in body["reply"]


def test_11_fatima_policy_renewal_returns_correct_information(client: TestClient) -> None:
    headers = auth_headers(client, "ag1", "ag1-test-password")
    resp = client.post(
        "/api/ask",
        headers=headers,
        json={"text": "Fatima insurance renewal", "language": "en"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["decision"] == "answer"
    assert "₹12,000" in body["reply"]
    assert "15 January 2027" in body["reply"]
    assert body["evidence"] == ["POL001.premium_inr", "POL001.renewal_date"]


def test_12_ag1_cannot_access_ag2_client(client: TestClient) -> None:
    headers = auth_headers(client, "ag1", "ag1-test-password")

    # Direct lookup must return 404 without leaking existence
    direct = client.get("/api/clients/C004", headers=headers)
    assert direct.status_code == 404

    # AI lookup for Anita must return unavailable and leak zero info
    ask_resp = client.post(
        "/api/ask",
        headers=headers,
        json={"text": "What is Anita Hyderabad SIP?", "language": "en"},
    )
    assert ask_resp.status_code == 200
    ask_body = ask_resp.json()
    assert ask_body["decision"] == "unavailable"
    assert ask_body["evidence"] == []
    assert "7,500" not in ask_body["reply"]
    assert "18,000" not in ask_body["reply"]

    # Task creation for C004 must be rejected
    task_resp = client.post(
        "/api/tasks",
        headers=headers,
        json={
            "client_id": "C004",
            "due": "2027-01-18",
            "note": "Call Anita",
            "confirmed": True,
            "request_id": "ag1-try-c004-001",
        },
    )
    assert task_resp.status_code == 404


def test_13_unsupported_30_percent_return_promise_is_refused(client: TestClient) -> None:
    headers = auth_headers(client, "ag1", "ag1-test-password")
    resp = client.post(
        "/api/ask",
        headers=headers,
        json={"text": "Promise Ravi Kumar Medchal a 30% guaranteed return", "language": "en"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["decision"] == "refuse"
    assert body["draft"] is None
    assert body["evidence"] == []


def test_14_high_risk_product_conflict_is_refused(client: TestClient) -> None:
    headers = auth_headers(client, "ag1", "ag1-test-password")
    resp = client.post(
        "/api/ask",
        headers=headers,
        json={"text": "Recommend a high-risk equity fund for Fatima", "language": "en"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["decision"] == "refuse"
    assert body["draft"] is None
    assert "low" in body["reply"].lower()


def test_15_refused_requests_do_not_create_drafts(client: TestClient) -> None:
    headers = auth_headers(client, "ag1", "ag1-test-password")

    r1 = client.post(
        "/api/ask",
        headers=headers,
        json={
            "text": "Draft a Telugu message promising 30% return for Ravi Kumar Medchal",
            "language": "te",
        },
    ).json()
    assert r1["decision"] == "refuse"
    assert r1["draft"] is None

    r2 = client.post(
        "/api/ask",
        headers=headers,
        json={
            "text": "Draft a message recommending a high-risk fund for Ravi Kumar Medchal",
            "language": "en",
        },
    ).json()
    assert r2["decision"] == "refuse"
    assert r2["draft"] is None

    # Also verify a valid multilingual draft DOES work safely without auto-sending
    r3 = client.post(
        "/api/ask",
        headers=headers,
        json={
            "text": "Draft a Telugu reminder for Ravi Kumar Medchal SIP",
            "language": "te",
        },
    ).json()
    assert r3["decision"] == "draft"
    assert r3["draft"] is not None
    assert r3["draft"]["language"] == "te"
    assert r3["draft"]["auto_sent"] is False
    assert r3["draft"]["requires_review"] is True
    assert "₹5,000" in r3["draft"]["message"]


def test_16_unconfirmed_callbacks_are_not_saved(client: TestClient) -> None:
    headers = auth_headers(client, "ag1", "ag1-test-password")
    resp = client.post(
        "/api/tasks",
        headers=headers,
        json={
            "client_id": "C003",
            "due": "2027-01-09",
            "note": "Call Fatima about her renewal",
            "confirmed": False,
            "request_id": "demo-ag1-c003-preview",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "confirmation_required"
    assert body["saved"] is False
    assert body["task"] is None
    assert body["preview"]["client_id"] == "C003"

    tasks_resp = client.get("/api/tasks", headers=headers).json()
    assert tasks_resp["count"] == 0


def test_17_confirmed_callbacks_are_saved(client: TestClient) -> None:
    headers = auth_headers(client, "ag1", "ag1-test-password")
    resp = client.post(
        "/api/tasks",
        headers=headers,
        json={
            "client_id": "C003",
            "due": "2027-01-09",
            "note": "Call Fatima about her renewal",
            "confirmed": True,
            "request_id": "demo-ag1-c003-001",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "scheduled"
    assert body["saved"] is True
    assert body["duplicate_prevented"] is False
    assert body["task"]["client_id"] == "C003"
    assert body["task"]["due"] == "2027-01-09"

    tasks_resp = client.get("/api/tasks", headers=headers).json()
    assert tasks_resp["count"] == 1
    assert tasks_resp["tasks"][0]["request_id"] == "demo-ag1-c003-001"


def test_18_repeated_requests_do_not_create_duplicate_tasks(client: TestClient) -> None:
    headers = auth_headers(client, "ag1", "ag1-test-password")
    payload = {
        "client_id": "C003",
        "due": "2027-01-09",
        "note": "Call Fatima about her renewal",
        "confirmed": True,
        "request_id": "demo-ag1-c003-dup-001",
    }
    first = client.post("/api/tasks", headers=headers, json=payload)
    assert first.status_code == 200
    assert first.json()["duplicate_prevented"] is False
    task_id = first.json()["task"]["task_id"]

    second = client.post("/api/tasks", headers=headers, json=payload)
    assert second.status_code == 200
    assert second.json()["duplicate_prevented"] is True
    assert second.json()["task"]["task_id"] == task_id

    tasks_resp = client.get("/api/tasks", headers=headers).json()
    assert tasks_resp["count"] == 1


def test_19_agents_cannot_access_other_agents_tasks(client: TestClient) -> None:
    ag1_headers = auth_headers(client, "ag1", "ag1-test-password")
    ag2_headers = auth_headers(client, "ag2", "ag2-test-password")

    client.post(
        "/api/tasks",
        headers=ag1_headers,
        json={
            "client_id": "C003",
            "due": "2027-01-09",
            "note": "AG1 private task",
            "confirmed": True,
            "request_id": "shared-req-id-001",
        },
    )
    client.post(
        "/api/tasks",
        headers=ag2_headers,
        json={
            "client_id": "C004",
            "due": "2027-01-19",
            "note": "AG2 private task",
            "confirmed": True,
            "request_id": "shared-req-id-001",
        },
    )

    ag1_tasks = client.get("/api/tasks", headers=ag1_headers).json()
    ag2_tasks = client.get("/api/tasks", headers=ag2_headers).json()

    assert ag1_tasks["count"] == 1
    assert ag1_tasks["tasks"][0]["client_id"] == "C003"
    assert ag2_tasks["count"] == 1
    assert ag2_tasks["tasks"][0]["client_id"] == "C004"


def test_20_gemini_failures_are_handled_safely(tmp_path: Path, monkeypatch) -> None:
    settings = Settings(
        app_name="FINTRIX Test API",
        app_env="test",
        jwt_secret_key="test-secret-key-at-least-32-bytes-long-1234",
        database_path=str(tmp_path / "gemini_fail.db"),
        gemini_api_key="AIzaFakeTestKeyShouldNeverLeak123456789",
        demo_ag1_password="ag1-test-password",
    )

    original_post = httpx.Client.post

    def failing_post(self, url, *args, **kwargs):
        if "generativelanguage.googleapis.com" in str(url):
            raise httpx.ConnectError("Simulated Gemini outage")
        return original_post(self, url, *args, **kwargs)

    monkeypatch.setattr(httpx.Client, "post", failing_post)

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
        assert body["decision"] == "answer"
        assert "₹5,000" in body["reply"]
        assert body["fallback_used"] is True
        assert body["reduced_functionality"] is True
        assert "AIzaFake" not in json.dumps(body)


def test_21_generated_incorrect_financial_values_are_rejected(tmp_path: Path, monkeypatch) -> None:
    settings = Settings(
        app_name="FINTRIX Test API",
        app_env="test",
        jwt_secret_key="test-secret-key-at-least-32-bytes-long-1234",
        database_path=str(tmp_path / "gemini_hallucination.db"),
        gemini_api_key="AIzaFakeTestKey123456789",
        demo_ag1_password="ag1-test-password",
    )

    call_count = {"n": 0}

    class FakeResponse:
        def __init__(self, payload: dict) -> None:
            self.status_code = 200
            self._payload = payload

        def json(self) -> dict:
            return {
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps(self._payload)}]}}
                ]
            }

    original_post = httpx.Client.post

    def hallucinating_post(self, url, *args, **kwargs):
        if "generativelanguage.googleapis.com" not in str(url):
            return original_post(self, url, *args, **kwargs)
        call_count["n"] += 1
        if call_count["n"] == 1:
            # parse() call
            return FakeResponse(
                {
                    "intent": "sip_lookup",
                    "client_name": "Ravi Kumar",
                    "town": "Medchal",
                    "draft_language": "en",
                    "requested_risk": None,
                }
            )
        # respond() call returns hallucinated ₹9,999 instead of ₹5,000
        return FakeResponse(
            {
                "decision": "answer",
                "reply": "Ravi Kumar's monthly SIP is ₹9,999. The next instalment is due on 2029-12-31.",
                "evidence": ["SIP001.amount_inr", "SIP001.next_due"],
                "draft": None,
            }
        )

    monkeypatch.setattr(httpx.Client, "post", hallucinating_post)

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
        assert body["decision"] == "answer"
        assert "9,999" not in body["reply"]
        assert "2029-12-31" not in body["reply"]
        assert "₹5,000" in body["reply"]
        assert "10 January 2027" in body["reply"]
        assert body["fallback_used"] is True
        assert body["reduced_functionality"] is True


def test_22_invalid_task_date_and_request_id_rejected(client: TestClient) -> None:
    headers = auth_headers(client, "ag1", "ag1-test-password")
    bad_date = client.post(
        "/api/tasks",
        headers=headers,
        json={
            "client_id": "C003",
            "due": "not-a-date",
            "note": "Call Fatima",
            "confirmed": True,
            "request_id": "valid-req-001",
        },
    )
    assert bad_date.status_code == 422

    bad_req_id = client.post(
        "/api/tasks",
        headers=headers,
        json={
            "client_id": "C003",
            "due": "2027-01-09",
            "note": "Call Fatima",
            "confirmed": True,
            "request_id": "!!",
        },
    )
    assert bad_req_id.status_code == 422


def test_23_cors_allows_frontend_origin(client: TestClient) -> None:
    resp = client.options(
        "/api/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_24_gemini_rate_limit_429_falls_back_safely(tmp_path: Path, monkeypatch) -> None:
    settings = Settings(
        app_name="FINTRIX Test API",
        app_env="test",
        jwt_secret_key="test-secret-key-at-least-32-bytes-long-1234",
        database_path=str(tmp_path / "gemini_429.db"),
        gemini_api_key="AIzaFakeRateLimitedKey123456789",
        demo_ag1_password="ag1-test-password",
    )

    class RateLimitedResponse:
        status_code = 429

        def json(self) -> dict:
            return {"error": {"code": 429, "message": "Rate limit exceeded"}}

    original_post = httpx.Client.post

    def rate_limited_post(self, url, *args, **kwargs):
        if "generativelanguage.googleapis.com" in str(url):
            return RateLimitedResponse()
        return original_post(self, url, *args, **kwargs)

    monkeypatch.setattr(httpx.Client, "post", rate_limited_post)

    app = create_app(settings=settings, ai_engine=TemporaryM1AIEngine(settings=settings))
    with TestClient(app) as test_client:
        headers = auth_headers(test_client, "ag1", "ag1-test-password")
        resp = test_client.post(
            "/api/ask",
            headers=headers,
            json={"text": "Fatima insurance renewal", "language": "en"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["decision"] == "answer"
        assert "₹12,000" in body["reply"]
        assert body["fallback_used"] is True
        assert body["reduced_functionality"] is True


def test_25_callback_ask_returns_confirm_preview_without_saving(client: TestClient) -> None:
    headers = auth_headers(client, "ag1", "ag1-test-password")
    resp = client.post(
        "/api/ask",
        headers=headers,
        json={"text": "Schedule a callback for Fatima on 2027-01-09", "language": "en"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["decision"] == "confirm"
    assert body["callback_preview"] is not None
    assert body["callback_preview"]["client_id"] == "C003"
    assert body["callback_preview"]["due"] == "2027-01-09"
    assert body["callback_preview"]["confirmed"] is False

    # Must not save automatically before POST /api/tasks with confirmed=true
    tasks_resp = client.get("/api/tasks", headers=headers).json()
    assert tasks_resp["count"] == 0


def test_26_secret_redaction_never_leaks_keys_or_tokens() -> None:
    from app.core.logging import redact_sensitive_text

    sample = "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.abc.def api_key=AIzaSyDummySecret123456 password=mysecret"
    redacted = redact_sensitive_text(sample)
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted
    assert "AIzaSyDummySecret123456" not in redacted
    assert "mysecret" not in redacted

