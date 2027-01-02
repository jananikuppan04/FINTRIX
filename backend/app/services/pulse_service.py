"""Deterministic, agent-scoped financial event detection."""

from datetime import date

from app.schemas.commitment import CommitmentItem
from app.schemas.pulse import PulseAlert, PulseResponse, PulseSummary
from app.services.client_service import ClientService
from app.services.task_service import TaskService


def build_pulse(
    agent_id: str,
    client_service: ClientService,
    task_service: TaskService,
    today: date,
    window_days: int = 14,
    commitments: list[CommitmentItem] | None = None,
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

    # Commitment reviews use verified repository state.
    # Review-required items are independent of the monitoring window.
    for item in commitments or []:
        client = clients.get(item.client_id)

        if client is None or item.agent_id != agent_id:
            continue

        state = item.verification_state
        days = (item.due_date - today).days

        if state == "proof_invalidated":
            title = "Payment proof invalidated"
            description = "Previously linked payment evidence is no longer valid. Review required."
            priority = "high"

        elif state == "candidate_found":
            title = "Payment evidence awaiting confirmation"
            description = "A matching payment record is available. Agent confirmation is required."
            priority = "high" if days <= 0 else "medium"

        elif state == "overdue_review":
            title = "Overdue commitment review"
            description = "The promised date has passed without verified payment evidence."
            priority = "high"

        elif state == "awaiting_evidence" and days == 0:
            title = "Payment promise due today"
            description = "Review the commitment and available payment evidence."
            priority = "high"

        else:
            continue

        alerts.append(PulseAlert(
            alert_id=f"commitment_review:{item.commitment_id}",
            kind="commitment_review",
            priority=priority,
            client_id=client.client_id,
            client_name=client.name,
            town=client.town,
            record_id=item.commitment_id,
            title=title,
            description=description,
            due_date=item.due_date,
            days_until_due=days,
            amount_inr=item.amount_paise / 100,
            messaging_consent=client.messaging_consent,
            evidence=[
                f"{item.commitment_id}.due_date",
                f"{item.commitment_id}.amount_paise",
                f"{item.commitment_id}.product_id",
            ],
        ))

    priority_order = {"high": 0, "medium": 1, "low": 2}

    alerts.sort(
        key=lambda a: (
            priority_order[a.priority],
            a.days_until_due,
            a.kind,
            a.record_id,
        )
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
        commitment_reviews=sum(
            a.kind == "commitment_review" for a in alerts
        ),
    )

    return PulseResponse(
        agent_id=agent_id,
        as_of=today,
        window_days=window_days,
        commitments_available=commitments is not None,
        summary=summary,
        alerts=alerts,
    )
