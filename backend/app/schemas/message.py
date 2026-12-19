"""Schemas for POST /api/messages/draft reviewable message generation."""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.schemas.ask import DecisionType, DraftPayload


class MessageDraftRequest(BaseModel):
    """Request to draft a reviewable multilingual client reminder."""

    client_id: str = Field(..., min_length=1, max_length=32)
    language: str = Field(default="en", min_length=2, max_length=16)
    topic: Literal["sip", "insurance", "general"] = "general"
    custom_note: Optional[str] = Field(default=None, max_length=300)

    @field_validator("client_id")
    @classmethod
    def strip_client_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("client_id must not be blank.")
        return cleaned

    @field_validator("language")
    @classmethod
    def normalize_language(cls, value: str) -> str:
        return value.strip().lower()


class MessageDraftResponse(BaseModel):
    """Validated message draft response; auto_sent is always false."""

    decision: DecisionType
    reply: str
    evidence: List[str] = Field(default_factory=list)
    draft: Optional[DraftPayload] = None
    fallback_used: bool = False
    reduced_functionality: bool = False
