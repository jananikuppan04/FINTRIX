"""Pydantic request, intent, evidence, and response models for FINTRIX AI Engine.

Matches the documented FINTRIX integration contracts for M1 (AI Engine),
M3 (Backend), and M2/M5 (Frontend/Voice) without adding breaking required fields.
"""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SupportedLanguage(str, Enum):
    """Core languages supported by FINTRIX AI Engine."""

    ENGLISH = "en"
    TELUGU = "te"
    HINDI = "hi"
    TAMIL = "ta"


_LANGUAGE_ALIASES: dict[str, SupportedLanguage] = {
    "en": SupportedLanguage.ENGLISH,
    "en-in": SupportedLanguage.ENGLISH,
    "english": SupportedLanguage.ENGLISH,
    "te": SupportedLanguage.TELUGU,
    "te-in": SupportedLanguage.TELUGU,
    "telugu": SupportedLanguage.TELUGU,
    "hi": SupportedLanguage.HINDI,
    "hi-in": SupportedLanguage.HINDI,
    "hindi": SupportedLanguage.HINDI,
    "ta": SupportedLanguage.TAMIL,
    "ta-in": SupportedLanguage.TAMIL,
    "tamil": SupportedLanguage.TAMIL,
}


def normalize_language_code(
    language: str | SupportedLanguage,
) -> SupportedLanguage:
    """Normalize supported language codes and BCP-47 tags (en, te, hi, ta)."""
    if isinstance(language, SupportedLanguage):
        return language
    if not isinstance(language, str):
        raise ValueError("Language must be one of: en, te, hi, ta.")
    normalized = language.strip().lower().replace("_", "-")
    resolved = _LANGUAGE_ALIASES.get(normalized)
    if resolved is None:
        supported = ", ".join(lang.value for lang in SupportedLanguage)
        raise ValueError(
            f"Unsupported language {language!r}. Supported languages: {supported}."
        )
    return resolved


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
        description="Core request language code (en, te, hi, or ta).",
    )

    @field_validator("language", mode="before")
    @classmethod
    def _normalize_request_language(cls, value: object) -> SupportedLanguage:
        return normalize_language_code(value)  # type: ignore[arg-type]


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
    due_date: Optional[str] = Field(
        default=None,
        description="Optional explicit callback/follow-up ISO date (YYYY-MM-DD).",
    )

    @field_validator("draft_language", mode="before")
    @classmethod
    def _normalize_draft_language(cls, value: object) -> Optional[SupportedLanguage]:
        if value is None:
            return None
        return normalize_language_code(value)  # type: ignore[arg-type]

    @field_validator("due_date", mode="before")
    @classmethod
    def _normalize_due_date(cls, value: object) -> Optional[str]:
        if value is None:
            return None
        cleaned = str(value).strip()
        if not cleaned or cleaned.lower() in {"null", "none", "na", "n/a", "unscheduled"}:
            return None
        return date.fromisoformat(cleaned).isoformat()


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
