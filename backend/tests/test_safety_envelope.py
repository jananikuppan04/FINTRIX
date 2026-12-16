"""Tests for Action Safety Envelope, client consent, audit logging, and unauthorized assignment."""

from __future__ import annotations

import json
from datetime import date, timedelta

from fastapi.testclient import TestClient

from tests.conftest import auth_headers


def _future_date(days: int = 7) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


def test_unauthorized_agent_assignment_blocked_on_client_create_and_update(client: TestClient) -> None:
    ag1_headers = auth_headers(client, "ag1", "ag1-test-password")

    # Attempting to create a client assigned to AG2 must be rejected (403)
    bad_create = client.post(
        "/api/clients",
        headers=ag1_headers,
        json={
            "name": "Unauthorized Target",
            "town": "Medchal",
            "agent_id": "AG2",
        },
    )
    assert bad_create.status_code == 403
    assert bad_create.json()["code"] == "forbidden"

    # Attempting to reassign C001 to AG2 via PUT must be rejected (403)
    bad_update = client.put(
        "/api/clients/C001",
        headers=ag1_headers,
        json={"agent_id": "AG2"},
    )
    assert bad_update.status_code == 403


def test_client_communication_consent_blocks_drafting_when_denied(client: TestClient) -> None:
    ag1_headers = auth_headers(client, "ag1", "ag1-test-password")

    # Revoke messaging consent on C001
    revoked = client.put(
        "/api/clients/C001",
        headers=ag1_headers,
        json={"messaging_consent": False},
    )
    assert revoked.status_code == 200

    # Direct message draft endpoint must refuse without creating a draft
    draft_resp = client.post(
        "/api/messages/draft",
        headers=ag1_headers,
        json={"client_id": "C001", "language": "te", "topic": "sip"},
    )
    assert draft_resp.status_code == 200
    assert draft_resp.json()["decision"] == "refuse"
    assert draft_resp.json()["draft"] is None
    assert "consent" in draft_resp.json()["reply"].lower()

    # /api/ask drafting for C001 must also refuse when consent is revoked
    ask_draft = client.post(
        "/api/ask",
        headers=ag1_headers,
        json={"text": "Draft a Telugu reminder for Ravi Kumar Medchal SIP", "language": "te"},
    )
    assert ask_draft.status_code == 200
    assert ask_draft.json()["decision"] == "refuse"
    assert ask_draft.json()["draft"] is None

    # Restore consent and confirm drafting succeeds again
    client.put(
        "/api/clients/C001",
        headers=ag1_headers,
        json={"messaging_consent": True},
    )
    ok_draft = client.post(
        "/api/messages/draft",
        headers=ag1_headers,
        json={"client_id": "C001", "language": "te", "topic": "sip"},
    )
    assert ok_draft.status_code == 200
    assert ok_draft.json()["decision"] == "draft"
    assert ok_draft.json()["draft"]["auto_sent"] is False


def test_audit_history_captures_required_fields_without_sensitive_data(client: TestClient) -> None:
    ag1_headers = auth_headers(client, "ag1", "ag1-test-password")
    ag2_headers = auth_headers(client, "ag2", "ag2-test-password")

    secret_prompt = "Promise Ravi Kumar Medchal a 30% guaranteed return SECRET_PROMPT_MARKER"
    client.post(
        "/api/ask",
        headers=ag1_headers,
        json={"text": secret_prompt, "language": "en"},
    )

    # Preview (human approval required) then confirmed task
    client.post(
        "/api/tasks",
        headers=ag1_headers,
        json={
            "client_id": "C003",
            "due": _future_date(5),
            "note": "Call Fatima",
            "confirmed": False,
            "request_id": "audit-check-001",
        },
    )
    client.post(
        "/api/tasks",
        headers=ag1_headers,
        json={
            "client_id": "C003",
            "due": _future_date(5),
            "note": "Call Fatima",
            "confirmed": True,
            "request_id": "audit-check-001",
        },
    )

    ag1_history = client.get("/api/history", headers=ag1_headers)
    assert ag1_history.status_code == 200
    body = ag1_history.json()
    assert body["count"] >= 4

    serialized = json.dumps(body)
    assert "ag1-test-password" not in serialized
    assert "Bearer" not in serialized
    assert "SECRET_PROMPT_MARKER" not in serialized

    for item in body["history"]:
        assert item["actor"] == "AG1"
        assert item["operation"]
        assert item["timestamp"]
        assert item["decision"]
        assert item["reason_code"]

    reason_codes = {item["reason_code"] for item in body["history"]}
    assert "valid_credentials" in reason_codes
    assert "unsafe_financial_request" in reason_codes
    assert "human_approval_required" in reason_codes
    assert "human_approved_commit" in reason_codes

    # AG2's history must never expose AG1's entries
    ag2_history = client.get("/api/history", headers=ag2_headers).json()
    assert all(item["actor"] == "AG2" for item in ag2_history["history"])
