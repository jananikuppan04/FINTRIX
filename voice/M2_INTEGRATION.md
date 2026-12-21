# FINTRIX M5 → M2 Frontend Integration Guide

This guide documents how M2 (`frontend/`, React + Vite) integrates with M5 (`voice/`).

## 1. Exact Imports

When M2's Vite project lives at `FINTRIX/frontend/`, import directly from the sibling `voice/` directory:

```js
import {
  listen,
  speak,
  stopListening,
  cancelListening,
  stopSpeaking,
  listenDetailed,
  speakDetailed,
  getVoiceCapabilities,
  getAudioCaptureCapabilities,
  createTranscriptState,
  isMixedIndicAndEnglish,
  selectMixedScriptAlternative,
  suggestMixedScriptNormalization,
  SUPPORTED_LANGUAGES,
  normalizeLanguageTag,
  toShortLanguageCode,
  VoiceError,
  VOICE_ERROR_CODES,
} from '../../voice/index.js';
```

*(Adjust relative path depending on file depth inside `frontend/src/`, e.g. `../../../voice/index.js` from `frontend/src/components/Assistant.jsx`, or configure a Vite `@voice` alias in `frontend/vite.config.js` pointing to `../voice`.)*

> **Important Vite Sibling-Folder Configuration (`frontend/vite.config.js`):**  
> Because `voice/` lives outside the `frontend/` Vite project root, Vite's dev server blocks serving files outside the root by default (`403 Restricted`). M2 must allow the parent/sibling `voice/` directory in `frontend/vite.config.js` (without modifying any files inside `voice/`):
>
> ```js
> import { defineConfig } from 'vite';
> import react from '@vitejs/plugin-react';
> import path from 'node:path';
>
> export default defineConfig({
>   plugins: [react()],
>   resolve: {
>     alias: {
>       '@voice': path.resolve(__dirname, '../voice'),
>     },
>   },
>   server: {
>     fs: {
>       allow: ['..'],
>     },
>   },
> });
> ```

---

## 2. Public Function Signatures & Return Types

### `listen(language, options?)`
- **Parameters:**
  - `language: 'en' | 'te' | 'hi' | 'ta' | 'en-IN' | 'te-IN' | 'hi-IN' | 'ta-IN'`
  - `options?: {`
    - `onInterimResult?: (interim: string, combined: string) => void`
    - `onFinalResult?: (finalText: string) => void`
    - `onStateChange?: (state: 'requesting-permission' | 'listening' | 'stopped' | 'error') => void`
    - `onError?: (error: VoiceError) => void`
    - `interimResults?: boolean` *(default `true`)*
    - `continuous?: boolean` *(default `false`)*
    - `maxAlternatives?: number` *(default `5`, falls back to `1` if unsupported)*
    - `preferMixedScriptAlternative?: boolean` *(default `true`, inspects recognizer alternatives for valid mixed Indic + Latin script)*
    - `normalizeCodeSwitch?: boolean` *(default `false` — never silently rewrites transcripts unless explicitly opted in)*
    - `signal?: AbortSignal`
  - `}`
- **Returns:** `Promise<string>` — resolves with the trimmed recognized transcript.
- **Rejects with:** `VoiceError` (`code`, `message`, `languageTag`, `nativeError`, `fallbackToText: true`).
- **Rule:** Never automatically call `POST /api/ask` when `listen()` resolves. Place the returned string into an editable input/textarea so the agent can review and correct client names, towns, or amounts before clicking **Send**.

### `speak(text, language, options?)`
- **Parameters:**
  - `text: string` — AI reply text (or draft message text)
  - `language: 'en' | 'te' | 'hi' | 'ta' | 'en-IN' | 'te-IN' | 'hi-IN' | 'ta-IN'`
  - `options?: { rate?: number, pitch?: number, volume?: number, voiceLookupTimeoutMs?: number, playbackTimeoutMs?: number | null | false, onStateChange?: fn, onUnavailable?: fn, onError?: fn }`
- **Returns:** `Promise<boolean>` — resolves to `true` if spoken playback completed, `false` if speech synthesis is unsupported, the regional voice is missing on the device, playback failed/timed out, or the user stopped playback.
- **Rule:** Never reject on missing regional voices; always keep the original text response rendered on screen. `playbackTimeoutMs` defaults to `30000` ms to recover if the browser never fires `onend`/`onerror`.

### `stopListening()` vs. `cancelListening()`

| Function | Behavior on Active Session | Unfinished Transcript | Settlement Outcome | When to Use |
|---|---|---|---|---|
| `stopListening()` | Calls `recognition.stop()` and ends capture | **Flushed/retained** (resolves interim/final speech captured so far) | `listen()` resolves with captured transcript (or `EMPTY_TRANSCRIPT` if none) | User clicks **"Stop Listening"** to review what they said |
| `cancelListening()` | Calls `recognition.abort()` and tears down listeners | **Discarded** immediately (never populates textarea) | `listen()` rejects with `VoiceError` (`CANCELLED`); `listenDetailed()` returns `{ ok: false, transcript: '' }` | Client switches, language switches, component unmounts, or user clicks **Cancel** |

- Both return `boolean` (`true` if an active session transitioned, `false` if idle or already cancelling) and are safe to call repeatedly.

### `stopSpeaking()`
- **Parameters:** None
- **Returns:** `boolean` — `true` if active/queued speech playback was cancelled, `false` if idle.

### Supporting Detailed Wrappers
- `listenDetailed(language, options?)` → `Promise<{ ok: boolean, transcript: string, rawTranscript: string, suggestedTranscript: string, suggestions: Array<{ from: string, to: string, index: number }>, hasSuggestions: boolean, alternativeSelected: boolean, normalizedApplied: boolean, languageTag: string | null, needsReview: boolean, autoSubmitted: false, fallbackToText: boolean, error: VoiceError | null }>`
  - `rawTranscript` always preserves the exact `result[0]` browser recognizer output.
  - `suggestedTranscript` offers conservative, opt-in financial term suggestions (e.g. `"கஸ்டமர்"` → `"customer"`) without modifying names, places, amounts, dates, or account IDs, so M2 can display an explicit **"Apply Suggestion"** button instead of silently rewriting user speech.
- `speakDetailed(text, language, options?)` → `Promise<{ possible: boolean, completed: boolean, stopped: boolean, timedOut: boolean, languageTag: string | null, voiceName: string | null, voiceLang: string | null, keepTextVisible: true, error: VoiceError | null }>`
- `getVoiceCapabilities()` → `Promise<{ sttSupported, sttApiSupported, ttsSupported, isSecureContext, isLocalhost, secureContextDiagnostic, microphonePermission, voiceCount, languages }>`
- `getAudioCaptureCapabilities()` → `Promise<{ supported, apiSupported, mediaDevicesSupported, mediaRecorderSupported, isSecureContext, isLocalhost, secureContextDiagnostic, microphonePermission, supportedMimeTypes, preferredMimeType }>`

---

## 3. Language Mapping

| UI Choice | M5 `language` Input | Web Speech API Tag | M3 `/api/ask` `language` |
|---|---|---|---|
| English | `'en'` or `'en-IN'` | `'en-IN'` | `'en'` (via `toShortLanguageCode(lang)`) |
| Telugu | `'te'` or `'te-IN'` | `'te-IN'` | `'te'` |
| Hindi | `'hi'` or `'hi-IN'` | `'hi-IN'` | `'hi'` |
| Tamil | `'ta'` or `'ta-IN'` | `'ta-IN'` | `'ta'` |

---

## 4. React Usage Example for M2

```jsx
import { useEffect, useState } from 'react';
import {
  listen,
  speakDetailed,
  stopListening,
  cancelListening,
  stopSpeaking,
  getVoiceCapabilities,
  toShortLanguageCode,
} from '../../voice/index.js';

export function VoiceAssistantPanel({ onSubmitQuestion, latestReply }) {
  const [language, setLanguage] = useState('te-IN');
  const [questionText, setQuestionText] = useState('');
  const [interimText, setInterimText] = useState('');
  const [isListening, setIsListening] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [voiceNotice, setVoiceNotice] = useState('');
  const [caps, setCaps] = useState(null);

  useEffect(() => {
    getVoiceCapabilities().then(setCaps);
    return () => {
      cancelListening();
      stopSpeaking();
    };
  }, []);

  async function handleStartMic() {
    setVoiceNotice('');
    setInterimText('');
    setIsListening(true);
    try {
      const transcript = await listen(language, {
        onInterimResult: (_interim, combined) => setInterimText(combined),
      });
      // Populate editable box for manual review; NEVER auto-submit.
      setQuestionText(transcript);
      setInterimText('');
      setVoiceNotice('Review or edit the transcript, then press Send.');
    } catch (err) {
      // Preserve existing typed questionText as fallback.
      setInterimText('');
      setVoiceNotice(err.message || 'Voice unavailable. Type your question below.');
    } finally {
      setIsListening(false);
    }
  }

  async function handleSpeakReply() {
    if (!latestReply) return;
    setIsSpeaking(true);
    const res = await speakDetailed(latestReply, language);
    setIsSpeaking(false);
    if (!res.completed && !res.stopped) {
      setVoiceNotice(res.error?.message || 'Voice playback unavailable; read reply above.');
    }
  }

  function handleLanguageChange(nextLanguage) {
    // Discard unfinished speech recognition in the previous language and stop playback.
    cancelListening();
    stopSpeaking();
    setIsListening(false);
    setIsSpeaking(false);
    setInterimText('');
    setLanguage(nextLanguage);
  }

  function handleSubmit(e) {
    e.preventDefault();
    const trimmed = questionText.trim();
    if (!trimmed) return;
    onSubmitQuestion({
      text: trimmed,
      language: toShortLanguageCode(language) || 'en',
    });
  }

  return (
    <div>
      <select value={language} onChange={(e) => handleLanguageChange(e.target.value)}>
        <option value="en-IN">English (en-IN)</option>
        <option value="te-IN">తెలుగు (te-IN)</option>
        <option value="hi-IN">हिन्दी (hi-IN)</option>
        <option value="ta-IN">தமிழ் (ta-IN)</option>
      </select>

      <button type="button" onClick={handleStartMic} disabled={isListening || !caps?.sttSupported}>
        Start Mic
      </button>
      <button type="button" onClick={() => stopListening()} disabled={!isListening}>
        Stop Mic
      </button>

      {interimText && <p>Hearing: {interimText}</p>}

      <form onSubmit={handleSubmit}>
        <textarea
          value={questionText}
          onChange={(e) => setQuestionText(e.target.value)}
          placeholder="Speak or type your question..."
        />
        <button type="submit">Send</button>
      </form>

      {/* Always keep latestReply visible regardless of TTS result */}
      {latestReply && (
        <div>
          <p>{latestReply}</p>
          <button type="button" onClick={handleSpeakReply} disabled={isSpeaking}>
            Speak Reply
          </button>
          <button type="button" onClick={() => stopSpeaking()} disabled={!isSpeaking}>
            Stop Audio
          </button>
        </div>
      )}

      {voiceNotice && <p role="status">{voiceNotice}</p>}
    </div>
  );
}
```

## 5. Error & Fallback Contract Checklist for M2

1. **Permission denied (`PERMISSION_DENIED`) / Unsupported browser (`UNSUPPORTED_BROWSER`):** Keep the `<textarea>` and **Send** button enabled at all times.
2. **Empty speech (`EMPTY_TRANSCRIPT`):** Do not overwrite whatever the user already typed in `<textarea>`.
3. **Clarification flows (`decision === "clarify"`):** When the user selects a town (e.g., Medchal vs. Warangal), follow `ARCHITECTURE.md` by expanding the submitted query without losing the original question.
4. **Missing regional TTS voice (`VOICE_UNAVAILABLE`):** `speak()` returns `false`; keep the answer card, evidence badges, and draft preview fully visible.
5. **Cleanup on unmount / language switch / client switch:** Call `cancelListening()` (plus `stopSpeaking()` and `cancelRecording()`) when switching languages, switching clients, or unmounting so unfinished speech from the prior context is discarded cleanly rather than resolving late into the new textarea. Keep `stopListening()` for explicit **"Stop Mic"** user clicks where captured speech should be kept.
6. **Secure-Context Requirement (`window.isSecureContext`):** Browsers require **HTTPS** or a **localhost origin** (`http://localhost`, `http://127.0.0.1`) for `getUserMedia` and reliable Web Speech API access. Accessing a dev server over a LAN IP (such as `http://192.168.x.x:5173` on mobile Android Chrome) makes `isSecureContext === false`, causing `getVoiceCapabilities().sttSupported` and `getAudioCaptureCapabilities().supported` to become `false` and `listen()` / `recordAudio()` to reject with `PERMISSION_DENIED` (`nativeError: 'insecure-context'`). For mobile testing, use HTTPS or forward localhost over USB (`adb reverse tcp:5173 tcp:5173`), and surface `caps.secureContextDiagnostic` in UI notices when present.

---

## 6. Code-Switching Limitations & Future M3 Backend Requirements

- **Browser Web Speech API Limitation:** `SpeechRecognition.lang` accepts only one locale (`ta-IN`, `te-IN`, or `hi-IN`) per session. Chrome/Edge frequently transcribe embedded English words (`customer`, `account`, `balance`, `transaction`) in Tamil/Telugu/Devanagari script, and Android Chrome may ignore `maxAlternatives > 1`.
- **Current M5 Scope:** `voice/` prefers valid mixed-script recognizer alternatives when returned by `maxAlternatives` (`5`), preserves `rawTranscript`, and surfaces conservative opt-in financial term suggestions (`suggestMixedScriptNormalization`) for explicit user confirmation. It does **not** guarantee open-vocabulary mixed-script transcription in browser-only mode.
- **Future M3 Backend Integration Requirement (Not Yet Implemented):** True open-vocabulary Tamil-English, Telugu-English, and Hindi-English code-switching requires capturing raw microphone audio (`MediaRecorder`) in `voice/` and streaming/posting it to an M3 FastAPI proxy endpoint (e.g. `POST /api/voice/transcribe`) backed by a code-mix-capable ASR service (such as **Sarvam AI `Saaras`**, **AI4Bharat `IndicWhisper`**, or **Google Cloud STT v2**) so API keys remain server-only per `ARCHITECTURE.md`.
