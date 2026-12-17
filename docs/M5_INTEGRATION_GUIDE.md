# M5 Integration Guide (`voice/` ↔ M2 ↔ M3 Backend)

## Architecture Boundary

- Browser speech recognition (Web Speech API) and text-to-speech playback (Browser Speech Synthesis) belong entirely in `voice/` and `frontend/`.
- M3 **does not** process raw audio or synthesize speech.

## Supported Language Codes

M3 normalizes both short ISO codes and BCP-47 voice tags:

| Language | M5 Voice Code | M3 Normalized Code |
|---|---|---|
| Telugu | `te-IN` | `te` |
| Hindi | `hi-IN` | `hi` |
| English | `en-IN` | `en` |
| Tamil | `ta-IN` | `ta` |
| Urdu | `ur-IN` | `ur` |

## Voice-to-Backend Flow

### Option A: Browser Web Speech API (`listen(language)` — Baseline & Fallback)
1. M5 captures speech and displays an **editable transcript** in M2's UI.
2. When the agent submits, M2 calls `POST /api/ask` with:
   ```json
   {
     "text": "<edited transcript>",
     "language": "te-IN"
   }
   ```
3. M3 returns structured JSON (`decision`, `reply`, `evidence`, `draft`, `clarification_options`).
4. M2 passes `response.reply` (or `response.draft.message` when previewing a draft) to M5 for optional spoken playback in the selected regional language.

### Option B: Sarvam Saaras v4 Backend Proxy (`POST /api/voice/transcribe`)
- **Feature Flag & M4 Dependency:** Disabled by default (`SARVAM_ENABLED=false`) and fails closed (`403 voice_consent_required`) until M4 stores/verifies `voice_recording_consent` and `third_party_asr_consent` (and Sarvam ZDR/DPA is confirmed).
- **Audio Constraints:** `multipart/form-data` (`file`, optional `language_code`, `client_id`, `client_request_id`); verified formats `WAV`, `WebM/Opus`, `OGG`, `MP3`, `FLAC`, `M4A/MP4`; max `30s` duration (Sarvam sync REST cap) and `SARVAM_MAX_AUDIO_MB` (`5 MB` default FINTRIX cap).
- **Human Review & Fallback:** Response always has `review_required: true` and never auto-submits to `/api/ask`. On `403`, `429`, `502`, `503`, or `504`, M2 should fall back to M5 `listen(language)` or typed input.
- **Rate Limiting Note:** M3's `SlidingWindowRateLimiter` is process-local (not shared across multiple workers unless backed by Redis).
