"""Authenticated Promise-to-Proof API tests."""

from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.exceptions import M4IntegrationError
from app.main import create_app
from app.services.commitment_service import CommitmentService
from database import get_connection
from tests.conftest import auth_headers


@pytest.fixture
def promise_client(test_settings, tmp_path):
    db_path = Path(test_settings.database_path).resolve()

    # Never insert test payment evidence into the user's demo database.
    assert db_path.is_relative_to(tmp_path.resolve())

    app = create_app(settings=test_settings)

    with TestClient(app) as client:
        yield client, db_path


def payload(**overrides):
    result = {
        "client_id": "C002",
        "product_type": "sip",
        "product_id": "SIP002",
        "amount_paise": 300000,
        "due_date": (date.today() + timedelta(days=10)).isoformat(),
        "request_id": "api-promise-test-001",
        "confirmed": True,
    }
    result.update(overrides)
    return result


def insert_payment(db_path, payment_id, client_id,
                   amount_paise, sip_id=None, policy_id=None):
    with closing(get_connection(str(db_path))) as conn, conn:
        conn.execute(
            """
            INSERT INTO payments
            (payment_id, client_id, sip_id, policy_id,
             amount_paise, payment_date, payment_status)
            VALUES (?, ?, ?, ?, ?, ?, 'PAID')
            """,
            (
                payment_id, client_id, sip_id, policy_id,
                amount_paise, date.today().isoformat(),
            ),
        )


def test_commitment_authentication_and_validation(promise_client):
    client, _ = promise_client

    assert client.get("/api/commitments").status_code == 401

    assert client.post(
        "/api/commitments", json=payload()
    ).status_code == 401

    headers = auth_headers(client, "ag1", "ag1-test-password")

    for invalid in (
        {"confirmed": False},
        {"amount_paise": -1},
        {"amount_paise": 300000.5},
        {"agent_id": "AG2"},
    ):
        response = client.post(
            "/api/commitments",
            headers=headers,
            json=payload(**invalid),
        )

        assert response.status_code == 422

    response = client.get("/api/commitments", headers=headers)
    assert response.status_code == 200
    assert response.json()["count"] == 0


def test_commitment_complete_workflow_and_isolation(promise_client):
    client, db_path = promise_client
    ag1 = auth_headers(client, "ag1", "ag1-test-password")
    ag2 = auth_headers(client, "ag2", "ag2-test-password")

    foreign = client.post(
        "/api/commitments",
        headers=ag2,
        json=payload(),
    )
    assert foreign.status_code == 404

    created = client.post(
        "/api/commitments", headers=ag1, json=payload()
    )
    assert created.status_code == 200, created.text

    item = created.json()["commitment"]
    cid = item["commitment_id"]

    assert item["verification_state"] == "awaiting_evidence"
    assert item["status"] == "OPEN"

    replay = client.post(
        "/api/commitments", headers=ag1, json=payload()
    )
    assert replay.status_code == 200
    assert replay.json()["duplicate_prevented"] is True
    assert replay.json()["commitment"]["commitment_id"] == cid

    conflict = client.post(
        "/api/commitments",
        headers=ag1,
        json=payload(
            due_date=(date.today() + timedelta(days=11)).isoformat()
        ),
    )
    assert conflict.status_code == 409

    foreign_list = client.get("/api/commitments", headers=ag2)
    assert foreign_list.status_code == 200
    assert foreign_list.json()["count"] == 0

    insert_payment(
        db_path, "API-PROOF-SIP", "C002", 300000,
        sip_id="SIP002",
    )

    listed = client.get("/api/commitments", headers=ag1)
    assert listed.status_code == 200
    assert listed.json()["count"] == 1

    item = listed.json()["commitments"][0]

    assert item["verification_state"] == "candidate_found"
    assert item["proof"] is None
    assert item["status"] == "OPEN"

    endpoint = f"/api/commitments/{cid}/verify"

    assert client.post(
        endpoint,
        headers=ag2,
        json={"payment_id": "API-PROOF-SIP", "confirmed": True},
    ).status_code == 404

    assert client.post(
        endpoint,
        headers=ag1,
        json={"payment_id": "API-PROOF-SIP", "confirmed": False},
    ).status_code == 422

    assert client.post(
        endpoint,
        headers=ag1,
        json={"payment_id": "UNKNOWN", "confirmed": True},
    ).status_code == 409

    verified = client.post(
        endpoint,
        headers=ag1,
        json={"payment_id": "API-PROOF-SIP", "confirmed": True},
    )

    assert verified.status_code == 200, verified.text

    item = verified.json()["commitment"]

    assert item["verification_state"] == "verified"
    assert item["agent_id"] == "AG1"
    assert item["proof"]["payment_id"] == "API-PROOF-SIP"
    assert item["paid_on_time"] is True

    with closing(get_connection(str(db_path))) as conn, conn:
        conn.execute(
            "UPDATE payments SET payment_status = 'REFUNDED' WHERE payment_id = ?",
            ("API-PROOF-SIP",),
        )

    refreshed = client.get("/api/commitments", headers=ag1)
    item = refreshed.json()["commitments"][0]

    assert item["verification_state"] == "proof_invalidated"
    assert item["proof"] is None


def test_insurance_commitment_workflow(promise_client):
    client, db_path = promise_client
    headers = auth_headers(client, "ag1", "ag1-test-password")

    created = client.post(
        "/api/commitments",
        headers=headers,
        json=payload(
            client_id="C003",
            product_type="insurance",
            product_id="POL003",
            amount_paise=1200000,
            request_id="api-insurance-promise-001",
        ),
    )

    assert created.status_code == 200, created.text
    cid = created.json()["commitment"]["commitment_id"]

    insert_payment(
        db_path, "API-PROOF-POL", "C003", 1200000,
        policy_id="POL003",
    )

    response = client.post(
        f"/api/commitments/{cid}/verify",
        headers=headers,
        json={"payment_id": "API-PROOF-POL", "confirmed": True},
    )

    assert response.status_code == 200, response.text

    item = response.json()["commitment"]
    assert item["verification_state"] == "verified"
    assert item["product_type"] == "insurance"
    assert item["product_id"] == "POL003"
    assert item["proof"]["amount_paise"] == 1200000


def test_legacy_repository_fails_closed():
    service = CommitmentService(object())

    with pytest.raises(M4IntegrationError):
        service.list_commitments("AG1")


def test_pulse_commitment_review_lifecycle(promise_client):
    client, db_path = promise_client
    ag1 = auth_headers(client, "ag1", "ag1-test-password")
    ag2 = auth_headers(client, "ag2", "ag2-test-password")

    def reviews(headers):
        response = client.get(
            "/api/pulse?window_days=1", headers=headers
        )
        assert response.status_code == 200, response.text

        result = response.json()
        assert result["commitments_available"] is True

        items = [
            alert for alert in result["alerts"]
            if alert["kind"] == "commitment_review"
        ]

        assert result["summary"]["commitment_reviews"] == len(items)
        return items

    created = client.post(
        "/api/commitments",
        headers=ag1,
        json=payload(request_id="pulse-lifecycle-001"),
    )
    assert created.status_code == 200, created.text

    cid = created.json()["commitment"]["commitment_id"]

    # Future promise without evidence does not need immediate review.
    assert reviews(ag1) == []

    insert_payment(
        db_path, "PULSE-PROOF-001",
        "C002", 300000, sip_id="SIP002",
    )

    # Review must appear even outside the one-day window.
    alerts = reviews(ag1)
    assert len(alerts) == 1
    assert alerts[0]["record_id"] == cid
    assert alerts[0]["client_id"] == "C002"
    assert alerts[0]["amount_inr"] == 3000
    assert alerts[0]["priority"] == "medium"
    assert alerts[0]["title"] == "Payment evidence awaiting confirmation"

    # Cross-agent isolation.
    assert reviews(ag2) == []

    verified = client.post(
        f"/api/commitments/{cid}/verify",
        headers=ag1,
        json={
            "payment_id": "PULSE-PROOF-001",
            "confirmed": True,
        },
    )

    assert verified.status_code == 200, verified.text
    assert reviews(ag1) == []

    # Revoked payment evidence must return to the action feed.
    with closing(get_connection(str(db_path))) as conn, conn:
        conn.execute(
            "UPDATE payments SET payment_status = 'REFUNDED' WHERE payment_id = ?",
            ("PULSE-PROOF-001",),
        )

    alerts = reviews(ag1)
    assert len(alerts) == 1
    assert alerts[0]["record_id"] == cid
    assert alerts[0]["priority"] == "high"
    assert alerts[0]["title"] == "Payment proof invalidated"

    assert reviews(ag2) == []


def test_pulse_due_and_overdue_commitment(promise_client):
    client, db_path = promise_client
    headers = auth_headers(client, "ag1", "ag1-test-password")

    created = client.post(
        "/api/commitments",
        headers=headers,
        json=payload(
            request_id="pulse-due-review-001",
            due_date=date.today().isoformat(),
        ),
    )

    assert created.status_code == 200, created.text
    cid = created.json()["commitment"]["commitment_id"]

    def get_alert():
        response = client.get("/api/pulse", headers=headers)
        assert response.status_code == 200, response.text

        return next(
            item for item in response.json()["alerts"]
            if item["kind"] == "commitment_review"
            and item["record_id"] == cid
        )

    alert = get_alert()
    assert alert["priority"] == "high"
    assert alert["title"] == "Payment promise due today"

    # Simulate an older promise in the temporary test database.
    with closing(get_connection(str(db_path))) as conn, conn:
        conn.execute(
            "UPDATE commitments SET due_date = ? WHERE commitment_id = ?",
            ((date.today() - timedelta(days=1)).isoformat(), cid),
        )
        conn.execute(
            "UPDATE payment_commitment_details SET confirmed_on = ? WHERE commitment_id = ?",
            ((date.today() - timedelta(days=2)).isoformat(), cid),
        )

    alert = get_alert()
    assert alert["priority"] == "high"
    assert alert["days_until_due"] == -1
    assert alert["title"] == "Overdue commitment review"


def test_pulse_survives_unavailable_commitment_repository(promise_client):
    from app.api.routes.commitments import get_commitment_service

    client, _ = promise_client
    headers = auth_headers(client, "ag1", "ag1-test-password")

    baseline = client.get("/api/pulse", headers=headers)
    assert baseline.status_code == 200

    client.app.dependency_overrides[get_commitment_service] = (
        lambda: CommitmentService(object())
    )

    try:
        unavailable = client.get("/api/pulse", headers=headers)

        assert unavailable.status_code == 200
        result = unavailable.json()

        assert result["commitments_available"] is False
        assert result["summary"]["commitment_reviews"] == 0
        assert result["alerts"] == baseline.json()["alerts"]
    finally:
        client.app.dependency_overrides.pop(get_commitment_service, None)


def test_voice_promise_preview_english_and_code_mixed(promise_client):
    client, _ = promise_client
    headers = auth_headers(client, "ag1", "ag1-test-password")

    due = date.today() + timedelta(days=10)
    named_date = due.strftime("%d %B %Y")

    examples = [
        f"Ravi Kumar Warangal will pay ₹3000 SIP on {due.isoformat()}",
        f"C002 SIP002 3,000 rupees {named_date} payment pannuvaaru",
        f"C002 SIP002 promised ₹3000 on {due.strftime('%B %d')}th {due.year}",
    ]

    for text in examples:
        response = client.post(
            "/api/commitments/preview",
            headers=headers,
            json={"text": text},
        )

        assert response.status_code == 200, response.text

        result = response.json()

        assert result["decision"] == "ready", result
        assert result["draft"]["client_id"] == "C002"
        assert result["draft"]["product_id"] == "SIP002"
        assert result["draft"]["amount_paise"] == 300000
        assert result["draft"]["due_date"] == due.isoformat()
        assert result["draft"]["confirmed"] is False


def test_voice_promise_preview_insurance(promise_client):
    client, _ = promise_client
    headers = auth_headers(client, "ag1", "ag1-test-password")

    due = (date.today() + timedelta(days=5)).isoformat()

    response = client.post(
        "/api/commitments/preview",
        headers=headers,
        json={
            "text": (
                "Fatima Medchal promised insurance premium "
                f"of ₹12,000 on {due}"
            )
        },
    )

    assert response.status_code == 200, response.text

    result = response.json()
    assert result["decision"] == "ready", result
    assert result["draft"]["client_id"] == "C003"
    assert result["draft"]["product_id"] == "POL003"
    assert result["draft"]["amount_paise"] == 1200000


def test_voice_promise_duplicate_name_requires_clarification(promise_client):
    client, _ = promise_client
    headers = auth_headers(client, "ag1", "ag1-test-password")

    due = (date.today() + timedelta(days=10)).isoformat()

    response = client.post(
        "/api/commitments/preview",
        headers=headers,
        json={"text": f"Ravi Kumar will pay ₹3000 SIP on {due}"},
    )

    assert response.status_code == 200

    result = response.json()

    assert result["decision"] == "clarify"
    assert result["draft"] is None

    ids = {
        item["client_id"] for item in result["client_options"]
    }

    assert {"C001", "C002"}.issubset(ids)


def test_voice_promise_invalid_statements_fail_closed(promise_client):
    client, _ = promise_client
    headers = auth_headers(client, "ag1", "ag1-test-password")

    due = (date.today() + timedelta(days=10)).isoformat()
    past = (date.today() - timedelta(days=1)).isoformat()

    invalid = [
        f"C002 SIP002 promised ₹5000 on {due}",
        f"C002 SIP001 promised ₹3000 on {due}",
        f"C002 SIP002 promised ₹3000 or ₹5000 on {due}",
        f"C002 SIP002 promised ₹3000 on {past}",
        f"C002 SIP002 promised ₹3000 on 2027-02-30",
        "C002 SIP002 promised ₹3000",
        f"C002 SIP002 promised three thousand rupees on {due}",
        f"C002 SIP002 promised ₹-3000 on {due}",
        f"C002 SIP002 promised −3000 rupees on {due}",
        f"C002 SIP002 maybe will pay ₹3000 on {due}",
        f"C002 SIP002 will not pay ₹3000 on {due}",
        f"C002 SIP002 will pay ₹3000 on {due}?",
        f"C002 SIP002 promised ₹3000 and 500 on {due}",
        f"C002 SIP002 promised ₹3000 on {due} tomorrow",
        f"Ravi Kumar Warangal and Fatima will pay ₹3000 SIP on {due}",
    ]

    for text in invalid:
        response = client.post(
            "/api/commitments/preview",
            headers=headers,
            json={"text": text},
        )

        assert response.status_code == 200, response.text
        result = response.json()

        assert result["decision"] == "clarify", (text, result)
        assert result["draft"] is None


def test_voice_promise_preview_authentication_and_isolation(promise_client):
    client, _ = promise_client

    due = (date.today() + timedelta(days=10)).isoformat()

    body = {
        "text": f"C002 SIP002 will pay ₹3000 on {due}"
    }

    assert client.post(
        "/api/commitments/preview", json=body
    ).status_code == 401

    ag2 = auth_headers(client, "ag2", "ag2-test-password")

    response = client.post(
        "/api/commitments/preview", headers=ag2, json=body
    )

    assert response.status_code == 200

    result = response.json()

    assert result["decision"] == "clarify"
    assert result["draft"] is None
    assert result["client_options"] == []

    ag1 = auth_headers(client, "ag1", "ag1-test-password")

    assert client.post(
        "/api/commitments/preview",
        headers=ag1,
        json={**body, "confirmed": True},
    ).status_code == 422


def test_voice_promise_preview_does_not_create_records(promise_client):
    client, db_path = promise_client
    headers = auth_headers(client, "ag1", "ag1-test-password")

    tables = (
        "clients",
        "commitments",
        "payment_commitment_details",
        "payments",
        "followups",
        "messages",
    )

    def snapshot():
        with closing(get_connection(str(db_path))) as conn:
            return {
                table: [
                    tuple(row)
                    for row in conn.execute(
                        f"SELECT * FROM {table} ORDER BY rowid"
                    ).fetchall()
                ]
                for table in tables
            }

    before = snapshot()

    for _ in range(3):
        response = client.post(
            "/api/commitments/preview",
            headers=headers,
            json={"text": "C002 SIP002 will pay ₹3000 tomorrow"},
        )

        assert response.status_code == 200, response.text

        result = response.json()

        assert result["decision"] == "ready", result
        assert result["draft"]["confirmed"] is False

    assert snapshot() == before


def test_voice_preview_to_confirmed_ledger(promise_client):
    client, _ = promise_client
    headers = auth_headers(client, "ag1", "ag1-test-password")

    preview = client.post(
        "/api/commitments/preview",
        headers=headers,
        json={
            "text": "C002 SIP002 promised 3000 rupees tomorrow"
        },
    )

    assert preview.status_code == 200, preview.text

    result = preview.json()
    assert result["decision"] == "ready"

    draft = result["draft"]

    listed = client.get("/api/commitments", headers=headers)
    assert listed.json()["count"] == 0

    body = {
        "client_id": draft["client_id"],
        "product_type": draft["product_type"],
        "product_id": draft["product_id"],
        "amount_paise": draft["amount_paise"],
        "due_date": draft["due_date"],
        "request_id": "voice-confirmation-001",
        "confirmed": False,
    }

    rejected = client.post(
        "/api/commitments", headers=headers, json=body
    )

    assert rejected.status_code == 422

    body["confirmed"] = True

    saved = client.post(
        "/api/commitments", headers=headers, json=body
    )

    assert saved.status_code == 200, saved.text

    item = saved.json()["commitment"]

    assert item["client_id"] == "C002"
    assert item["product_id"] == "SIP002"
    assert item["amount_paise"] == 300000
    assert item["due_date"] == draft["due_date"]
    assert item["verification_state"] == "awaiting_evidence"

    replay = client.post(
        "/api/commitments", headers=headers, json=body
    )

    assert replay.status_code == 200
    assert replay.json()["duplicate_prevented"] is True

    assert client.get(
        "/api/commitments", headers=headers
    ).json()["count"] == 1


def test_voice_preview_discloses_inferred_year(promise_client):
    client, _ = promise_client
    headers = auth_headers(client, "ag1", "ag1-test-password")

    today = date.today()

    response = client.post(
        "/api/commitments/preview",
        headers=headers,
        json={
            "text": f"C002 SIP002 promised ₹3000 on {today.strftime('%d %B')}"
        },
    )

    assert response.status_code == 200, response.text

    result = response.json()
    assert result["decision"] == "ready", result
    assert result["draft"]["due_date"] == today.isoformat()
    assert any(str(today.year) in note for note in result["notes"])
