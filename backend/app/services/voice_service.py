"""Voice transcription service coordinating safety consent, audio validation, and Sarvam STT."""

from __future__ import annotations

import uuid
from typing import Optional

from app.config import Settings
from app.core.audio_validation import BoundedAudioUpload, validate_audio_upload
from app.core.exceptions import ServiceUnavailableError, ValidationDomainError
from app.integrations.sarvam_stt import SarvamSTTClient
from app.schemas.voice import VoiceTranscribeResponse
from app.services.action_safety import ActionSafetyEnvelope


class VoiceService:
    """Orchestrates voice upload validation, server-side consent, Sarvam STT, and non-sensitive auditing."""

    def __init__(
        self,
        settings: Settings,
        sarvam_client: SarvamSTTClient,
        envelope: ActionSafetyEnvelope,
    ) -> None:
        self._settings = settings
        self._sarvam = sarvam_client
        self._envelope = envelope

    def transcribe_upload(
        self,
        agent_id: str,
        upload: BoundedAudioUpload,
    ) -> VoiceTranscribeResponse:
        """Validate feature flag, consent, and audio bytes, then call Sarvam ephemerally."""
        if not self._settings.is_sarvam_configured:
            self._envelope.record_audit(
                agent_id=agent_id,
                operation="voice_transcribe",
                target_id=None,
                status="unavailable",
                decision="refuse",
                reason_code="voice_provider_disabled",
            )
            raise ServiceUnavailableError(
                "Sarvam voice transcription is disabled or missing credentials.",
                code="voice_provider_disabled",
            )

        raw_client_id = upload.fields.get("client_id", "").strip() or None
        raw_language = upload.fields.get("language_code", "").strip() or None
        client_request_id = upload.fields.get("client_request_id", "").strip() or None
        if client_request_id is not None and len(client_request_id) > 128:
            raise ValidationDomainError("client_request_id must not exceed 128 characters.")

        # Never accept a frontend boolean as proof of consent; verify server-side via M4 + ActionSafetyEnvelope.
        self._envelope.check_voice_and_asr_consent(
            agent_id=agent_id,
            client_id=raw_client_id,
            operation="voice_transcribe",
        )

        validated = validate_audio_upload(
            upload=upload,
            max_duration_seconds=self._settings.sarvam_max_duration_seconds,
        )

        audio_bytes = upload.audio_buffer.getvalue()
        result = self._sarvam.transcribe(
            audio_bytes=audio_bytes,
            validated_audio=validated,
            language_code=raw_language,
        )

        transcript_id = f"VTR-{uuid.uuid4().hex[:8].upper()}"
        # Log only non-sensitive metadata: never audio bytes, API keys, or transcript contents.
        self._envelope.record_audit(
            agent_id=agent_id,
            operation="voice_transcribe",
            target_id=raw_client_id,
            status="transcribed",
            decision="allow",
            reason_code=f"sarvam:{validated.container}:{int(round(validated.duration_seconds))}s",
        )

        return VoiceTranscribeResponse(
            transcript_id=transcript_id,
            client_request_id=client_request_id,
            transcript=result.transcript,
            detected_language=result.detected_language,
            language_probability=result.language_probability,
            provider="sarvam",
            model=self._settings.sarvam_model,
            mode=self._settings.sarvam_mode,
            status="transcribed",
            review_required=True,
            provider_request_id=result.provider_request_id,
        )
