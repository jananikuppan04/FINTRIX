"""Callback task management service with explicit confirmation, ownership, completion, and idempotency."""

from __future__ import annotations

from typing import Optional

from app.core.exceptions import ResourceNotFoundError, ValidationDomainError
from app.integrations.m4_db import M4DatabaseProtocol
from app.schemas.task import (
    CreateTaskRequest,
    CreateTaskResponse,
    TaskItem,
    TaskListResponse,
    UpdateTaskRequest,
)
from app.services.action_safety import ActionSafetyEnvelope


class TaskService:
    """Manages agent-scoped callback tasks via M4 and ActionSafetyEnvelope."""

    def __init__(self, db: M4DatabaseProtocol, envelope: Optional[ActionSafetyEnvelope] = None) -> None:
        self._db = db
        self._envelope = envelope or ActionSafetyEnvelope(db)

    def create_task(self, agent_id: str, payload: CreateTaskRequest) -> CreateTaskResponse:
        # 1. Verify client exists AND belongs to the authenticated agent.
        client = self._envelope.verify_client_ownership(
            agent_id=agent_id,
            client_id=payload.client_id,
            operation="create_task",
        )
        due_str = payload.due.isoformat()

        # 2. Enforce explicit human approval before persisting.
        approval = self._envelope.check_human_approval(
            agent_id=agent_id,
            client_id=client["client_id"],
            confirmed=payload.confirmed,
            operation="create_task",
        )
        if not approval.allowed:
            return CreateTaskResponse(
                status="confirmation_required",
                saved=False,
                duplicate_prevented=False,
                message=approval.message,
                task=None,
                preview={
                    "client_id": client["client_id"],
                    "client_name": client["name"],
                    "due": due_str,
                    "note": payload.note,
                    "request_id": payload.request_id,
                    "confirmed": False,
                },
            )

        # 3. Persist idempotently using agent_id + request_id key.
        idempotency_key = f"{agent_id}:{payload.request_id}"
        task_dict, duplicate_prevented = self._db.create_task(
            agent_id=agent_id,
            client_id=client["client_id"],
            due=due_str,
            note=payload.note,
            request_id=payload.request_id,
            idempotency_key=idempotency_key,
        )
        self._envelope.record_audit(
            agent_id=agent_id,
            operation="create_task",
            target_id=task_dict["task_id"],
            status="idempotent_replay" if duplicate_prevented else "committed",
            decision="allow",
            reason_code="idempotent_replay" if duplicate_prevented else "human_approved_commit",
        )

        message = (
            "Callback task already scheduled for this request_id (duplicate prevented)."
            if duplicate_prevented
            else "Callback task scheduled and saved."
        )
        return CreateTaskResponse(
            status="scheduled",
            saved=True,
            duplicate_prevented=duplicate_prevented,
            message=message,
            task=TaskItem(**task_dict),
            preview=None,
        )

    def list_tasks(self, agent_id: str, status: Optional[str] = None) -> TaskListResponse:
        rows = self._db.list_tasks(agent_id=agent_id, status=status)
        tasks = [TaskItem(**row) for row in rows]
        return TaskListResponse(agent_id=agent_id, count=len(tasks), tasks=tasks)

    def update_task(
        self,
        agent_id: str,
        task_id: str,
        payload: UpdateTaskRequest,
    ) -> TaskItem:
        if payload.status is None and payload.note is None:
            raise ValidationDomainError("At least one field (status or note) must be provided.")

        row = self._db.update_task(
            agent_id=agent_id,
            task_id=task_id,
            status=payload.status,
            note=payload.note,
        )
        if not row:
            self._envelope.record_audit(
                agent_id=agent_id,
                operation="update_task",
                target_id=task_id,
                status="denied",
                decision="deny",
                reason_code="task_not_owned_or_missing",
            )
            raise ResourceNotFoundError("Callback task was not found.")

        self._envelope.record_audit(
            agent_id=agent_id,
            operation="update_task",
            target_id=row["task_id"],
            status=f"status:{row['status']}",
            decision="allow",
            reason_code="task_updated",
        )
        return TaskItem(**row)
