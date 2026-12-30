"""Schemas for POST /api/ask AI interaction endpoint."""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

DecisionType = Literal[
    "answer",
    "clarify",
    "unavailable",
    "refuse",
    "draft",
    "confirm",
]


class AskRequest(BaseModel):
    """Question or command submitted by M2 frontend (from text or M5 voice transcript)."""

    text: str = Field(..., min_length=1, max_length=1000)
    language: str = Field(default="en", min_length=2, max_length=16)
    input_language: Optional[str] = Field(default=None, max_length=16)
    selected_client_id: Optional[str] = Field(default=None, max_length=32)
    draft_language: Optional[str] = Field(default=None, max_length=16)

    @field_validator("text")
    @classmethod
    def validate_non_blank_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question text must not be blank.")
        return cleaned

    @field_validator("language")
    @classmethod
    def normalize_language(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("input_language")
    @classmethod
    def normalize_input_language(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().lower()
        return cleaned or None


class ClarificationOption(BaseModel):
    """Authorized client choice returned when duplicate client names match."""

    client_id: str
    name: str
    town: Optional[str] = None
    label: str


class DraftPayload(BaseModel):
    """Reviewable message draft; never auto-sent."""

    client_id: str
    client_name: str
    language: str
    message: str
    auto_sent: bool = False
    requires_review: bool = True


class CallbackPreview(BaseModel):
    """Preview payload when AI detects a callback scheduling request requiring confirmation."""

    client_id: str
    client_name: str
    due: Optional[str] = None
    note: str
    confirmed: bool = False


class AskResponse(BaseModel):
    """Validated AI response returned to M2 frontend."""

    decision: DecisionType
    reply: str
    evidence: List[str] = Field(default_factory=list)
    draft: Optional[DraftPayload] = None
    clarification_options: List[ClarificationOption] = Field(default_factory=list)
    selected_client_id: Optional[str] = None
    fallback_used: bool = False
    reduced_functionality: bool = False
    callback_preview: Optional[CallbackPreview] = None
