"""Voice transcription endpoint: POST /api/voice/transcribe."""

from __future__ import annotations

import anyio
from fastapi import APIRouter, Depends, Request

from app.api.dependencies import (
    AuthenticatedAgent,
    enforce_voice_rate_limit,
    get_app_settings,
    get_voice_service,
    require_agent_roles,
)
from app.config import Settings
from app.core.audio_validation import parse_bounded_multipart_audio
from app.schemas.voice import VoiceTranscribeResponse
from app.services.voice_service import VoiceService

router = APIRouter(tags=["Voice Transcription"])
_agent_role_dep = require_agent_roles("distributor", "supervisor", "admin")


@router.post(
    "/voice/transcribe",
    response_model=VoiceTranscribeResponse,
    dependencies=[Depends(enforce_voice_rate_limit)],
    summary="Transcribe code-mixed agent/client audio via Sarvam Saaras v4",
)
async def transcribe_voice(
    request: Request,
    current_agent: AuthenticatedAgent = Depends(_agent_role_dep),
    settings: Settings = Depends(get_app_settings),
    voice_service: VoiceService = Depends(get_voice_service),
) -> VoiceTranscribeResponse:
    """Stream bounded multipart audio into memory, validate consent & audio, and return editable transcript."""
    upload = await parse_bounded_multipart_audio(
        request=request,
        max_audio_bytes=settings.sarvam_max_audio_bytes,
        multipart_overhead_bytes=settings.voice_multipart_overhead_bytes,
    )
    try:
        return await anyio.to_thread.run_sync(
            voice_service.transcribe_upload,
            current_agent.agent_id,
            upload,
        )
    finally:
        upload.close()
