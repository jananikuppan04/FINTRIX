"""Tests for FINTRIX Pulse alerts."""

from datetime import date, timedelta
from unittest.mock import Mock

from app.schemas.client import (
    ClientSummary, ClientListResponse,
    SIPRecord, SIPListResponse,
    InsurancePolicyRecord, InsuranceListResponse,
)
from app.schemas.task import TaskItem, TaskListResponse
from app.services.pulse_service import build_pulse
from tests.conftest import auth_headers


def test_pulse_alert_detection_and_isolation():
    today = date(2030, 1, 10)

    def due(days):
        return (today + timedelta(days=days)).isoformat()

    def sip(record_id, days, status="active", client_id="C001"):
        return SIPRecord(
            sip_id=record_id,
            client_id=client_id,
            fund_name="Test Fund",
            amount_inr=3000,
            next_due=due(days) if days is not None else None,
            status=status,
        )

    def task(record_id, days, status="pending"):
        return TaskItem(
            task_id=record_id,
            client_id="C001",
            client_name="Test Client",
            due=due(days),
            note="Test follow-up",
            status=status,
            request_id=record_id,
            created_at=today.isoformat(),
        )

    clients = Mock()
    tasks = Mock()

    clients.list_assigned_clients.return_value = ClientListResponse(
        agent_id="AG1",
        count=1,
        clients=[
            ClientSummary(
                client_id="C001",
                name="Test Client",
                town="Medchal",
                messaging_consent=False,
            )
        ],
    )

    records = [
        sip("SIP-TODAY", 0),
        sip("SIP-SOON", 3),
        sip("SIP-BOUNDARY", 14),
        sip("SIP-OUTSIDE", 15),
        sip("SIP-PAST", -1),
        sip("SIP-PAUSED", 1, status="paused"),
        sip("SIP-MISSING", None),
        sip("SIP-FOREIGN", 1, client_id="C004"),
    ]

    clients.list_sips.return_value = SIPListResponse(
        agent_id="AG1",
        count=len(records),
        sip_records=records,
    )

    clients.list_policies.return_value = InsuranceListResponse(
        agent_id="AG1",
        count=1,
        insurance_policies=[
            InsurancePolicyRecord(
                policy_id="POL-TEST",
                client_id="C001",
                policy_name="Test Insurance",
                premium_inr=12000,
                renewal_date=due(10),
                status="active",
            )
        ],
    )

    task_records = [
        task("TASK-OVERDUE", -2),
        task("TASK-TODAY", 0),
        task("TASK-UPCOMING", 5),
        task("TASK-COMPLETED", 0, status="completed"),
        task("TASK-CANCELLED", 0, status="cancelled"),
    ]

    tasks.list_tasks.return_value = TaskListResponse(
        agent_id="AG1",
        count=len(task_records),
        tasks=task_records,
    )

    result = build_pulse(
        agent_id="AG1",
        client_service=clients,
        task_service=tasks,
        today=today,
        window_days=14,
    )

    alerts = {a.record_id: a for a in result.alerts}

    assert set(alerts) == {
        "SIP-TODAY",
        "SIP-SOON",
        "SIP-BOUNDARY",
        "POL-TEST",
        "TASK-OVERDUE",
        "TASK-TODAY",
        "TASK-UPCOMING",
    }

    assert result.summary.total_alerts == 7
    assert result.summary.upcoming_sips == 3
    assert result.summary.upcoming_renewals == 1
    assert result.summary.overdue_followups == 1
    assert result.summary.today_followups == 1
    assert result.summary.upcoming_followups == 1
    assert result.summary.needs_attention == 3
    assert result.summary.records_without_valid_date == 1

    assert result.alerts[0].record_id == "TASK-OVERDUE"
    assert alerts["SIP-TODAY"].priority == "high"
    assert alerts["SIP-SOON"].priority == "medium"
    assert alerts["SIP-BOUNDARY"].priority == "low"

    assert alerts["POL-TEST"].amount_inr == 12000
    assert "POL-TEST.premium_inr" in alerts["POL-TEST"].evidence

    assert all(a.client_id == "C001" for a in result.alerts)
    assert all(not a.messaging_consent for a in result.alerts)

    clients.list_assigned_clients.assert_called_once_with(agent_id="AG1")
    clients.list_sips.assert_called_once_with(agent_id="AG1")
    clients.list_policies.assert_called_once_with(agent_id="AG1")
    tasks.list_tasks.assert_called_once_with(
        agent_id="AG1", status="pending"
    )


def test_pulse_requires_authentication(client):
    response = client.get("/api/pulse")
    assert response.status_code == 401


def test_pulse_authenticated_response(client):
    headers = auth_headers(client, "ag1", "ag1-test-password")

    response = client.get("/api/pulse", headers=headers)
    assert response.status_code == 200

    data = response.json()

    assert data["agent_id"] == "AG1"
    assert data["window_days"] == 14
    assert data["summary"]["total_alerts"] == len(data["alerts"])

    assigned = client.get("/api/clients", headers=headers)
    assert assigned.status_code == 200

    owned_ids = {
        item["client_id"] for item in assigned.json()["clients"]
    }

    assert all(
        item["client_id"] in owned_ids
        for item in data["alerts"]
    )


def test_pulse_invalid_window_rejected(client):
    headers = auth_headers(client, "ag1", "ag1-test-password")

    for window in (0, -1, 91, "invalid"):
        response = client.get(
            "/api/pulse",
            params={"window_days": window},
            headers=headers,
        )
        assert response.status_code == 422
