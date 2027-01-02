"""Deterministic, agent-scoped financial event detection."""

from datetime import date

from app.schemas.pulse import PulseAlert, PulseResponse, PulseSummary
from app.services.client_service import ClientService
from app.services.task_service import TaskService


def build_pulse(
    agent_id: str,
    client_service: ClientService,
    task_service: TaskService,
    today: date,
    window_days: int = 14,
) -> PulseResponse:
    clients = {
        client.client_id: client
        for client in client_service.list_assigned_clients(
            agent_id=agent_id
        ).clients
    }

    alerts = []
    invalid_dates = 0

    def add_alert(
        kind, client_id, record_id, title,
        description, raw_due, evidence, amount=None,
    ):
        nonlocal invalid_dates

        client = clients.get(client_id)

        # Additional defence against cross-agent data exposure.
        if client is None:
            return

        try:
            due = date.fromisoformat(raw_due)
        except (ValueError, TypeError):
            invalid_dates += 1
            return

        days = (due - today).days

        # Do not assume a past financial due date means
        # that a payment was missed.
        if kind != "callback" and days < 0:
            return

        if days > window_days:
            return

        priority = (
            "high" if days <= 0
            else "medium" if days <= 3
            else "low"
        )

        alerts.append(PulseAlert(
            alert_id=f"{kind}:{record_id}",
            kind=kind,
            priority=priority,
            client_id=client.client_id,
            client_name=client.name,
            town=client.town,
            record_id=record_id,
            title=title,
            description=description,
            due_date=due,
            days_until_due=days,
            amount_inr=amount,
            messaging_consent=client.messaging_consent,
            evidence=evidence,
        ))

    for sip in client_service.list_sips(
        agent_id=agent_id
    ).sip_records:
        if sip.status.strip().lower() != "active":
            continue

        add_alert(
            "sip_due", sip.client_id, sip.sip_id,
            "Upcoming SIP instalment",
            f"{sip.fund_name}: review scheduled instalment.",
            sip.next_due,
            [
                f"{sip.sip_id}.next_due",
                f"{sip.sip_id}.status",
            ] + (
                [f"{sip.sip_id}.amount_inr"]
                if sip.amount_inr is not None else []
            ),
            sip.amount_inr,
        )

    for policy in client_service.list_policies(
        agent_id=agent_id
    ).insurance_policies:
        if policy.status.strip().lower() != "active":
            continue

        add_alert(
            "insurance_renewal",
            policy.client_id, policy.policy_id,
            "Insurance renewal",
            f"{policy.policy_name}: review upcoming renewal.",
            policy.renewal_date,
            [
                f"{policy.policy_id}.renewal_date",
                f"{policy.policy_id}.status",
            ] + (
                [f"{policy.policy_id}.premium_inr"]
                if policy.premium_inr is not None else []
            ),
            policy.premium_inr,
        )

    for task in task_service.list_tasks(
        agent_id=agent_id, status="pending"
    ).tasks:
        if task.status.strip().lower() != "pending":
            continue

        add_alert(
            "callback", task.client_id, task.task_id,
            "Pending client follow-up",
            task.note,
            task.due,
            [
                f"{task.task_id}.due",
                f"{task.task_id}.status",
            ],
        )

    # Oldest overdue items first, then today's and future events.
    alerts.sort(
        key=lambda a: (a.days_until_due, a.kind, a.record_id)
    )

    summary = PulseSummary(
        total_alerts=len(alerts),
        needs_attention=sum(
            a.priority == "high" for a in alerts
        ),
        upcoming_sips=sum(
            a.kind == "sip_due" for a in alerts
        ),
        upcoming_renewals=sum(
            a.kind == "insurance_renewal" for a in alerts
        ),
        today_followups=sum(
            a.kind == "callback" and a.days_until_due == 0
            for a in alerts
        ),
        overdue_followups=sum(
            a.kind == "callback" and a.days_until_due < 0
            for a in alerts
        ),
        upcoming_followups=sum(
            a.kind == "callback" and a.days_until_due > 0
            for a in alerts
        ),
        records_without_valid_date=invalid_dates,
    )

    return PulseResponse(
        agent_id=agent_id,
        as_of=today,
        window_days=window_days,
        summary=summary,
        alerts=alerts,
    )
