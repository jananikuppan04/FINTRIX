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


class TaskService:
    """Manages agent-scoped callback tasks via M4."""

    def __init__(self, db: M4DatabaseProtocol) -> None:
        self._db = db

    def create_task(self, agent_id: str, payload: CreateTaskRequest) -> CreateTaskResponse:
        # 1. Verify client exists AND belongs to the authenticated agent.
        client = self._db.get_client_by_id(agent_id=agent_id, client_id=payload.client_id)
        if not client:
            raise ResourceNotFoundError("Client record was not found.")

        due_str = payload.due.isoformat()

        # 2. Enforce explicit human confirmation before persisting.
        if not payload.confirmed:
            return CreateTaskResponse(
                status="confirmation_required",
                saved=False,
                duplicate_prevented=False,
                message="Callback task preview generated. Explicit confirmation is required before saving.",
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
        self._db.log_audit(
            agent_id,
            "create_task",
            task_dict["task_id"],
            "idempotent_replay" if duplicate_prevented else "committed",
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
            raise ResourceNotFoundError("Callback task was not found.")

        self._db.log_audit(
            agent_id,
            "update_task",
            row["task_id"],
            f"status:{row['status']}",
        )
        return TaskItem(**row)
