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
