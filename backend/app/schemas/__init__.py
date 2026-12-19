"""Pydantic request and response schemas for the FINTRIX M3 Backend."""

from app.schemas.ask import (
    AskRequest,
    AskResponse,
    CallbackPreview,
    ClarificationOption,
    DecisionType,
    DraftPayload,
)
from app.schemas.auth import AgentProfile, LoginRequest, LoginResponse
from app.schemas.client import (
    ClientListResponse,
    ClientSummary,
    CreateClientRequest,
    InsuranceListResponse,
    InsurancePolicyRecord,
    SIPListResponse,
    SIPRecord,
    UpdateClientRequest,
)
from app.schemas.health import HealthResponse, ReadinessResponse
from app.schemas.history import AuditLogItem, HistoryListResponse
from app.schemas.message import MessageDraftRequest, MessageDraftResponse
from app.schemas.task import (
    CreateTaskRequest,
    CreateTaskResponse,
    TaskItem,
    TaskListResponse,
    UpdateTaskRequest,
)
from app.schemas.voice import VoiceTranscribeResponse

__all__ = [
    "AgentProfile",
    "AskRequest",
    "AskResponse",
    "AuditLogItem",
    "CallbackPreview",
    "ClarificationOption",
    "ClientListResponse",
    "ClientSummary",
    "CreateClientRequest",
    "CreateTaskRequest",
    "CreateTaskResponse",
    "DecisionType",
    "DraftPayload",
    "HealthResponse",
    "HistoryListResponse",
    "InsuranceListResponse",
    "InsurancePolicyRecord",
    "LoginRequest",
    "LoginResponse",
    "MessageDraftRequest",
    "MessageDraftResponse",
    "ReadinessResponse",
    "SIPListResponse",
    "SIPRecord",
    "TaskItem",
    "TaskListResponse",
    "UpdateClientRequest",
    "UpdateTaskRequest",
    "VoiceTranscribeResponse",
]
