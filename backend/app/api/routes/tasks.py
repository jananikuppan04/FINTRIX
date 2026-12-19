"""Callback task endpoints: POST /api/tasks, GET /api/tasks, PATCH /api/tasks/{task_id}."""

from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import (
    AuthenticatedAgent,
    get_task_service,
    require_agent_roles,
)
from app.schemas.task import (
    CreateTaskRequest,
    CreateTaskResponse,
    TaskItem,
    TaskListResponse,
    UpdateTaskRequest,
)
from app.services.task_service import TaskService

router = APIRouter(tags=["Callback Tasks"])
_agent_role_dep = require_agent_roles("distributor", "supervisor", "admin")


@router.post(
    "/tasks",
    response_model=CreateTaskResponse,
    summary="Preview or schedule an explicitly confirmed callback task",
)
def create_task(
    payload: CreateTaskRequest,
    current_agent: AuthenticatedAgent = Depends(_agent_role_dep),
    task_service: TaskService = Depends(get_task_service),
) -> CreateTaskResponse:
    """Create a callback task only after explicit confirmation and ownership verification."""
    return task_service.create_task(agent_id=current_agent.agent_id, payload=payload)


@router.get(
    "/tasks",
    response_model=TaskListResponse,
    summary="Retrieve callback tasks for the authenticated agent",
)
def list_tasks(
    status: Optional[Literal["pending", "completed"]] = Query(default=None),
    current_agent: AuthenticatedAgent = Depends(_agent_role_dep),
    task_service: TaskService = Depends(get_task_service),
) -> TaskListResponse:
    """Return only callback tasks belonging to the authenticated agent."""
    return task_service.list_tasks(agent_id=current_agent.agent_id, status=status)


@router.patch(
    "/tasks/{task_id}",
    response_model=TaskItem,
    summary="Update or complete an assigned callback task",
)
def update_task(
    task_id: str,
    payload: UpdateTaskRequest,
    current_agent: AuthenticatedAgent = Depends(_agent_role_dep),
    task_service: TaskService = Depends(get_task_service),
) -> TaskItem:
    """Update task status (e.g., pending -> completed) or note for the authenticated agent."""
    return task_service.update_task(
        agent_id=current_agent.agent_id,
        task_id=task_id,
        payload=payload,
    )
