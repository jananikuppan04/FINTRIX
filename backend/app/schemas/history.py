"""Schemas for GET /api/history agent audit history."""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class AuditLogItem(BaseModel):
    """Single audit activity record belonging to the authenticated agent."""

    audit_id: str
    agent_id: str
    actor: str = ""
    action: str
    operation: str = ""
    target_id: Optional[str] = None
    status: str
    decision: str = "allow"
    reason_code: str = "ok"
    created_at: str
    timestamp: str = ""


class HistoryListResponse(BaseModel):
    """Activity history response scoped to the authenticated agent."""

    agent_id: str
    count: int
    history: List[AuditLogItem] = Field(default_factory=list)
