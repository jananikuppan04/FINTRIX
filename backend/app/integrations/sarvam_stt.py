"""Sarvam Saaras v4 Speech-to-Text integration adapter (backend-only)."""

from __future__ import annotations

import io
import threading
from dataclasses import dataclass
from typing import Optional

import httpx

from app.config import Settings
from app.core.audio_validation import ValidatedAudio
from app.core.exceptions import (
    BadGatewayError,
    GatewayTimeoutError,
    ServiceUnavailableError,
    ValidationDomainError,
)
from app.core.logging import get_logger

logger = get_logger("fintrix.sarvam_stt")

_BCP47_MAP = {
    "en": "en-IN",
    "en-in": "en-IN",
    "english": "en-IN",
    "hi": "hi-IN",
    "hi-in": "hi-IN",
    "hindi": "hi-IN",
    "te": "te-IN",
    "te-in": "te-IN",
    "telugu": "te-IN",
    "ta": "ta-IN",
    "ta-in": "ta-IN",
    "tamil": "ta-IN",
    "ur": "ur-IN",
    "ur-in": "ur-IN",
    "urdu": "ur-IN",
    "unknown": "unknown",
    "auto": "unknown",
}


def normalize_sarvam_language(language_code: Optional[str]) -> str:
    """Normalize FINTRIX or BCP-47 language inputs to Sarvam REST language_code values."""
    if not language_code or not language_code.strip():
        return "unknown"
    cleaned = language_code.strip()
    mapped = _BCP47_MAP.get(cleaned.lower())
    if mapped:
        return mapped
    return cleaned


@dataclass(frozen=True)
class SarvamTranscriptionResult:
    """Normalized transcription result directly reflecting official Sarvam fields."""

    transcript: str
    detected_language: Optional[str]
    language_probability: Optional[float]
    provider_request_id: Optional[str]


class SarvamSTTClient:
    """HTTP adapter for POST https://api.sarvam.ai/speech-to-text with bounded concurrency and zero retries."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        concurrency = max(1, settings.sarvam_max_concurrency)
        self._semaphore = threading.BoundedSemaphore(value=concurrency)

    def transcribe(
        self,
        audio_bytes: bytes,
        validated_audio: ValidatedAudio,
        language_code: Optional[str] = None,
    ) -> SarvamTranscriptionResult:
        """Send verified audio ephemerally to Sarvam Saaras v4 (no automatic retries)."""
        if not self._settings.is_sarvam_configured:
            raise ServiceUnavailableError(
                "Sarvam voice transcription is disabled or unconfigured.",
                code="voice_provider_disabled",
            )

        acquired = self._semaphore.acquire(timeout=1.0)
        if not acquired:
            raise ServiceUnavailableError(
                "Voice transcription concurrency limit reached. Please retry shortly or use browser fallback.",
                code="provider_concurrency_limit",
                retry_after=2,
            )

        url = f"{self._settings.sarvam_base_url}/speech-to-text"
        headers = {
            "api-subscription-key": self._settings.sarvam_api_key,
        }
        normalized_lang = normalize_sarvam_language(language_code)
        data = {
            "model": self._settings.sarvam_model,
            "mode": self._settings.sarvam_mode,
            "language_code": normalized_lang,
        }

        audio_stream = io.BytesIO(audio_bytes)
        try:
            files = {
                "file": (validated_audio.filename, audio_stream, validated_audio.mime_type),
            }
            with httpx.Client(timeout=self._settings.sarvam_timeout_seconds) as client:
                response = client.post(url, headers=headers, data=data, files=files)
        except httpx.TimeoutException as exc:
            logger.warning("Sarvam STT request timed out")
            raise GatewayTimeoutError(
                "Voice transcription provider timed out.",
                code="provider_timeout",
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning("Sarvam STT transport error (%s)", type(exc).__name__)
            raise ServiceUnavailableError(
                "Voice transcription provider is temporarily unreachable.",
                code="provider_unavailable",
            ) from exc
        finally:
            audio_stream.close()
            self._semaphore.release()

        return self._parse_response(response)

    def _parse_response(self, response: httpx.Response) -> SarvamTranscriptionResult:
        status_code = response.status_code

        if status_code in (401, 403):
            logger.error("Sarvam STT authentication failed (status=%s)", status_code)
            raise BadGatewayError(
                "Voice transcription provider authentication failed.",
                code="provider_auth_error",
            )

        if status_code == 429:
            retry_after_raw = response.headers.get("Retry-After")
            retry_after: Optional[int] = None
            if retry_after_raw and retry_after_raw.isdigit():
                retry_after = int(retry_after_raw)
            logger.warning("Sarvam STT rate limited (status=429)")
            raise ServiceUnavailableError(
                "Voice transcription provider rate limit exceeded.",
                code="provider_rate_limited",
                retry_after=retry_after,
            )

        if status_code in (400, 422):
            logger.warning("Sarvam STT rejected audio payload (status=%s)", status_code)
            raise ValidationDomainError(
                "Audio could not be transcribed by the speech recognition provider.",
                code="provider_rejected_audio",
            )

        if status_code >= 500:
            logger.warning("Sarvam STT upstream server error (status=%s)", status_code)
            raise ServiceUnavailableError(
                "Voice transcription provider encountered a server error.",
                code="provider_unavailable",
            )

        if status_code != 200:
            logger.warning("Sarvam STT unexpected status=%s", status_code)
            raise BadGatewayError(
                "Unexpected response from voice transcription provider.",
                code="invalid_provider_response",
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise BadGatewayError(
                "Voice transcription provider returned invalid JSON.",
                code="invalid_provider_response",
            ) from exc

        if not isinstance(payload, dict) or not isinstance(payload.get("transcript"), str):
            raise BadGatewayError(
                "Voice transcription provider response missing 'transcript'.",
                code="invalid_provider_response",
            )

        transcript = payload["transcript"].strip()
        if not transcript:
            raise ValidationDomainError(
                "No speech could be recognized from the audio.",
                code="empty_transcript",
            )

        raw_prob = payload.get("language_probability")
        prob: Optional[float] = None
        if isinstance(raw_prob, (int, float)) and 0.0 <= float(raw_prob) <= 1.0:
            prob = float(raw_prob)

        detected_lang = payload.get("language_code")
        provider_req_id = payload.get("request_id")

        return SarvamTranscriptionResult(
            transcript=transcript,
            detected_language=str(detected_lang) if isinstance(detected_lang, str) and detected_lang else None,
            language_probability=prob,
            provider_request_id=str(provider_req_id) if isinstance(provider_req_id, str) and provider_req_id else None,
        )
