"""Service for retrieving agent-scoped audit activity history."""

from __future__ import annotations

from app.integrations.m4_db import M4DatabaseProtocol
from app.schemas.history import AuditLogItem, HistoryListResponse


class HistoryService:
    """Returns audit log entries scoped strictly to the authenticated agent."""

    def __init__(self, db: M4DatabaseProtocol) -> None:
        self._db = db

    def list_history(self, agent_id: str, limit: int = 50) -> HistoryListResponse:
        rows = self._db.list_audit_logs(agent_id=agent_id, limit=limit)
        items = [AuditLogItem(**row) for row in rows]
        return HistoryListResponse(agent_id=agent_id, count=len(items), history=items)
