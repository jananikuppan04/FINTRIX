"""Pydantic schemas for POST /api/voice/transcribe."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class VoiceTranscribeResponse(BaseModel):
    """Validated speech-to-text response; always requires human review before /api/ask."""

    transcript_id: str
    client_request_id: Optional[str] = None
    transcript: str
    detected_language: Optional[str] = None
    language_probability: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    provider: Literal["sarvam"] = "sarvam"
    model: str
    mode: str
    status: Literal["transcribed"] = "transcribed"
    review_required: bool = True
    provider_request_id: Optional[str] = None
