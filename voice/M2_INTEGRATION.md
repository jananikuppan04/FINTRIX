# FINTRIX M5 → M2 Frontend Integration Guide

This guide documents how M2 (`frontend/`, React + Vite) integrates with M5 (`voice/`).

## 1. Exact Imports

When M2's Vite project lives at `FINTRIX/frontend/`, import directly from the sibling `voice/` directory:

```js
import {
  listen,
  speak,
  stopListening,
  stopSpeaking,
  listenDetailed,
  speakDetailed,
  getVoiceCapabilities,
  createTranscriptState,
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
    - `signal?: AbortSignal`
  - `}`
- **Returns:** `Promise<string>` — resolves with the trimmed recognized transcript.
- **Rejects with:** `VoiceError` (`code`, `message`, `languageTag`, `nativeError`, `fallbackToText: true`).
- **Rule:** Never automatically call `POST /api/ask` when `listen()` resolves. Place the returned string into an editable input/textarea so the agent can review and correct client names, towns, or amounts before clicking **Send**.

### `speak(text, language, options?)`
- **Parameters:**
  - `text: string` — AI reply text (or draft message text)
  - `language: 'en' | 'te' | 'hi' | 'ta' | 'en-IN' | 'te-IN' | 'hi-IN' | 'ta-IN'`
  - `options?: { rate?: number, pitch?: number, volume?: number, voiceLookupTimeoutMs?: number, onStateChange?: fn, onUnavailable?: fn, onError?: fn }`
- **Returns:** `Promise<boolean>` — resolves to `true` if spoken playback completed, `false` if speech synthesis is unsupported, the regional voice is missing on the device, playback failed, or the user stopped playback.
- **Rule:** Never reject on missing regional voices; always keep the original text response rendered on screen.

### `stopListening()`
- **Parameters:** None
- **Returns:** `boolean` — `true` if an active recognition session was stopped (flushing captured speech into `listen()`), `false` if idle.

### `stopSpeaking()`
- **Parameters:** None
- **Returns:** `boolean` — `true` if active/queued speech playback was cancelled, `false` if idle.

### Supporting Detailed Wrappers
- `listenDetailed(language, options?)` → `Promise<{ ok: boolean, transcript: string, languageTag: string | null, needsReview: boolean, autoSubmitted: false, fallbackToText: boolean, error: VoiceError | null }>`
- `speakDetailed(text, language, options?)` → `Promise<{ possible: boolean, completed: boolean, stopped: boolean, languageTag: string | null, voiceName: string | null, voiceLang: string | null, keepTextVisible: true, error: VoiceError | null }>`
- `getVoiceCapabilities()` → `Promise<{ sttSupported, ttsSupported, microphonePermission, voiceCount, languages }>`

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
      stopListening();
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
    // Stop any active recognition or playback when switching languages.
    stopListening();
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
5. **Cleanup on unmount / language switch:** Call `stopListening()` and `stopSpeaking()` both when the assistant component unmounts (or the user navigates away) and inside the language selector `onChange` handler so stale recognition or playback in the previous language is stopped cleanly.
