"""Schemas for callback task creation, retrieval, and completion (/api/tasks)."""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{2,127}$")


class CreateTaskRequest(BaseModel):
    """Request payload for creating an explicitly confirmed callback task."""

    client_id: str = Field(..., min_length=1, max_length=32)
    due: date
    note: str = Field(..., min_length=1, max_length=500)
    confirmed: bool = False
    request_id: str = Field(..., min_length=3, max_length=128)

    @field_validator("client_id", "note", "request_id")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned

    @field_validator("due")
    @classmethod
    def validate_due_not_past(cls, value: date) -> date:
        if value < date.today():
            raise ValueError("Callback due date cannot be in the past.")
        return value

    @field_validator("request_id")
    @classmethod
    def validate_request_id_format(cls, value: str) -> str:
        if not _REQUEST_ID_PATTERN.match(value):
            raise ValueError(
                "request_id must be 3-128 chars of letters, digits, '.', '_', ':', or '-'."
            )
        return value


class UpdateTaskRequest(BaseModel):
    """Request payload to update status (e.g. mark completed) or note on an owned task."""

    status: Optional[Literal["pending", "completed"]] = None
    note: Optional[str] = Field(default=None, min_length=1, max_length=500)

    @field_validator("note")
    @classmethod
    def strip_note(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Note must not be blank.")
        return cleaned


class TaskItem(BaseModel):
    """Persisted callback task record scoped to the authenticated agent."""

    task_id: str
    client_id: str
    client_name: str
    due: str
    note: str
    status: str = "pending"
    request_id: str
    created_at: str


class CreateTaskResponse(BaseModel):
    """Result of POST /api/tasks (preview if unconfirmed, scheduled if committed)."""

    status: Literal["scheduled", "confirmation_required"]
    saved: bool
    duplicate_prevented: bool = False
    message: str
    task: Optional[TaskItem] = None
    preview: Optional[Dict[str, Any]] = None


class TaskListResponse(BaseModel):
    """List of callback tasks assigned to the authenticated agent."""

    agent_id: str
    count: int
    tasks: List[TaskItem] = Field(default_factory=list)
