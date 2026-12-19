"""Pydantic request, intent, evidence, and response models for FINTRIX AI Engine.

Matches the documented FINTRIX integration contracts for M1 (AI Engine),
M3 (Backend), and M2/M5 (Frontend/Voice) without adding breaking required fields.
"""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class SupportedLanguage(str, Enum):
    """Core languages supported by FINTRIX AI Engine."""

    ENGLISH = "en"
    TELUGU = "te"
    HINDI = "hi"


class ResponseDecision(str, Enum):
    """Allowed AI decision states in the FINTRIX response contract."""

    ANSWER = "answer"
    CLARIFY = "clarify"
    UNAVAILABLE = "unavailable"
    REFUSE = "refuse"
    DRAFT = "draft"
    CONFIRM = "confirm"


class AIQueryRequest(BaseModel):
    """Incoming query contract submitted from the backend/frontend."""

    model_config = ConfigDict(str_strip_whitespace=True)

    text: str = Field(..., min_length=1, description="User question or command text.")
    language: SupportedLanguage = Field(
        default=SupportedLanguage.ENGLISH,
        description="Core request language code (en, te, or hi).",
    )


class ParsedIntent(BaseModel):
    """Structured intent extracted from a multilingual user question."""

    model_config = ConfigDict(str_strip_whitespace=True)

    intent: str = Field(..., min_length=1, description="Detected intent identifier.")
    client_name: Optional[str] = Field(
        default=None,
        description="Target customer name if mentioned in the query.",
    )
    town: Optional[str] = Field(
        default=None,
        description="Customer town/location used to disambiguate names.",
    )
    draft_language: Optional[SupportedLanguage] = Field(
        default=None,
        description="Optional requested language for a drafted follow-up message.",
    )


class AIResponse(BaseModel):
    """Standard FINTRIX AI response contract returned to the backend."""

    model_config = ConfigDict(str_strip_whitespace=True)

    decision: ResponseDecision = Field(
        ...,
        description="AI decision outcome (answer, clarify, unavailable, refuse, draft, confirm).",
    )
    reply: str = Field(
        ...,
        min_length=1,
        description="Verified answer, clarification prompt, or explainable refusal.",
    )
    evidence: List[str] = Field(
        default_factory=list,
        description="List of database record references supporting the reply.",
    )
    draft: Optional[str] = Field(
        default=None,
        description="Optional personalised follow-up message draft requiring human approval.",
    )
