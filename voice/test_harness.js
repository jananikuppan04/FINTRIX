import {
  DEFAULT_MAX_RECORDING_DURATION_MS,
  DEFAULT_PLAYBACK_TIMEOUT_MS,
  SUPPORTED_LANGUAGES,
  cancelListening,
  cancelRecording,
  createTranscriptState,
  getAudioCaptureCapabilities,
  getVoiceCapabilities,
  listenDetailed,
  recordAudio,
  speakDetailed,
  stopListening,
  stopRecording,
  stopSpeaking,
  toShortLanguageCode,
} from './index.js?v=20261217-1';

const SAMPLE_REPLIES = {
  en: 'Ravi Kumar’s monthly SIP is ₹5,000. The next instalment is due on 10 January 2027.',
  te: 'నమస్కారం రవి కుమార్ గారు, మీ తదుపరి ₹5,000 SIP వాయిదా తేదీ 10 జనవరి 2027.',
  hi: 'फ़ातिमा की पॉलिसी का प्रीमियम ₹12,000 है और नवीनीकरण तिथि 15 जनवरी 2027 है।',
  ta: 'ரவி குமாரின் மாதாந்திர SIP தொகை ₹5,000. அடுத்த தவணை 10 ஜனவரி 2027 அன்று உள்ளது.',
};

const languageSelect = document.getElementById('language-select');
const refreshCapsBtn = document.getElementById('refresh-caps-btn');
const capsSummary = document.getElementById('caps-summary');
const capsTableBody = document.getElementById('caps-table-body');

const startListenBtn = document.getElementById('start-listen-btn');
const stopListenBtn = document.getElementById('stop-listen-btn');
const cancelListenBtn = document.getElementById('cancel-listen-btn');
const bilingualPresetBtns = document.querySelectorAll('.bilingual-preset-btn');
const clearInputBtn = document.getElementById('clear-input-btn');
const interimBox = document.getElementById('interim-box');
const rawOutputCard = document.getElementById('raw-output-card');
const rawTranscriptBox = document.getElementById('raw-transcript-box');
const suggestionCard = document.getElementById('suggestion-card');
const suggestedTranscriptBox = document.getElementById('suggested-transcript-box');
const suggestionMeta = document.getElementById('suggestion-meta');
const applySuggestionBtn = document.getElementById('apply-suggestion-btn');
const transcriptInput = document.getElementById('transcript-input');
const submitQuestionBtn = document.getElementById('submit-question-btn');
const sttStatus = document.getElementById('stt-status');
const submittedPreview = document.getElementById('submitted-preview');

const loadSampleBtn = document.getElementById('load-sample-btn');
const playbackTimeoutInput = document.getElementById('playback-timeout-input');
const speakBtn = document.getElementById('speak-btn');
const stopSpeakBtn = document.getElementById('stop-speak-btn');
const ttsInput = document.getElementById('tts-input');
const visibleResponseText = document.getElementById('visible-response-text');
const ttsStatus = document.getElementById('tts-status');
const audioCapsSummary = document.getElementById('audio-caps-summary');
const maxDurationInput = document.getElementById('max-duration-input');
const minDurationInput = document.getElementById('min-duration-input');
const timesliceInput = document.getElementById('timeslice-input');
const startRecordBtn = document.getElementById('start-record-btn');
const stopRecordBtn = document.getElementById('stop-record-btn');
const cancelRecordBtn = document.getElementById('cancel-record-btn');
const recordStatus = document.getElementById('record-status');
const recordMeta = document.getElementById('record-meta');
const recordMetaText = document.getElementById('record-meta-text');
const recordedAudioPlayer = document.getElementById('recorded-audio-player');
const eventLog = document.getElementById('event-log');

const draftState = createTranscriptState('');
let pendingSuggestion = '';
let activeObjectUrl = null;

function logEvent(message) {
  const time = new Date().toLocaleTimeString();
  eventLog.textContent = `[${time}] ${message}\n${eventLog.textContent}`;
}

function setStatus(element, text, tone = '') {
  element.textContent = text;
  element.className = tone ? `status ${tone}` : 'status';
}

function syncVisibleReply() {
  visibleResponseText.textContent = ttsInput.value.trim() || '(No response text)';
}

function loadSampleReply() {
  const shortCode = toShortLanguageCode(languageSelect.value) || 'en';
  ttsInput.value = SAMPLE_REPLIES[shortCode];
  syncVisibleReply();
}

async function refreshCapabilities() {
  try {
    const audioCaps = await getAudioCaptureCapabilities();
    const mimeList = audioCaps.supportedMimeTypes.length > 0
      ? audioCaps.supportedMimeTypes.join(', ')
      : 'None reported via isTypeSupported()';
    const audioSecureHint = audioCaps.secureContextDiagnostic
      ? ` | ${audioCaps.secureContextDiagnostic}`
      : '';
    setStatus(
      audioCapsSummary,
      `MediaRecorder: ${audioCaps.supported ? 'Supported' : 'Unsupported'} | Mic Permission: ${
        audioCaps.microphonePermission
      } | Preferred MIME: ${audioCaps.preferredMimeType || 'browser default'} | Supported MIMEs: ${mimeList}${audioSecureHint}`,
      audioCaps.supported ? 'ok' : 'warn'
    );
    startRecordBtn.disabled = !audioCaps.supported;
    logEvent(
      `Audio capture capabilities: supported=${audioCaps.supported}, isSecureContext=${audioCaps.isSecureContext}, preferred=${
        audioCaps.preferredMimeType || 'none'
      }, mimes=[${mimeList}].`
    );
  } catch (err) {
    setStatus(audioCapsSummary, `Audio capability check failed: ${err?.message || err}`, 'err');
    logEvent(`Audio capability check error: ${err?.message || err}`);
  }

  try {
    const caps = await getVoiceCapabilities();
    const secureHint = caps.secureContextDiagnostic
      ? caps.secureContextDiagnostic
      : 'Secure context: OK';
    setStatus(
      capsSummary,
      `STT: ${caps.sttSupported ? 'Supported' : 'Unsupported'} | TTS: ${
        caps.ttsSupported ? 'Supported' : 'Unsupported'
      } | Mic Permission: ${caps.microphonePermission} | Voices found: ${caps.voiceCount} | ${secureHint}`,
      caps.sttSupported ? 'ok' : 'warn'
    );

    capsTableBody.innerHTML = '';
    for (const lang of Object.values(SUPPORTED_LANGUAGES)) {
      const info = caps.languages[lang.shortCode];
      const row = document.createElement('tr');
      const ttsLabel = info.ttsVoiceAvailable
        ? `${info.matchedVoiceName} (${info.matchedVoiceLang})`
        : 'Unavailable on this device';
      row.innerHTML = `
        <td>${lang.label}</td>
        <td><code>${lang.bcp47}</code></td>
        <td>${info.sttAvailableInBrowser ? 'API present' : 'Unsupported'}</td>
        <td>${ttsLabel}</td>
      `;
      capsTableBody.appendChild(row);
    }
    logEvent(`Capabilities refreshed (${caps.voiceCount} voices, permission=${caps.microphonePermission}).`);
  } catch (err) {
    setStatus(capsSummary, `Voice capability check failed: ${err?.message || err}`, 'err');
    logEvent(`Voice capability check error: ${err?.message || err}`);
  }
}

transcriptInput.addEventListener('input', () => {
  draftState.setTypedText(transcriptInput.value);
});

ttsInput.addEventListener('input', syncVisibleReply);
languageSelect.addEventListener('change', () => {
  cancelListening();
  stopSpeaking();
  cancelRecording();
  loadSampleReply();
  logEvent(`Language switched to ${languageSelect.value}; cancelled active voice sessions.`);
});
for (const presetBtn of bilingualPresetBtns) {
  presetBtn.addEventListener('click', () => {
    const targetLang = presetBtn.dataset.lang;
    const phrase = presetBtn.dataset.phrase || '';
    cancelListening();
    stopSpeaking();
    cancelRecording();
    if (targetLang) {
      languageSelect.value = targetLang;
    }
    loadSampleReply();
    ttsInput.value = phrase;
    syncVisibleReply();
    setStatus(
      sttStatus,
      `Preset loaded (${targetLang}): speak "${phrase}" into STT or Audio Capture.`,
      'ok'
    );
    logEvent(`Loaded bilingual test preset (${targetLang}): "${phrase}"`);
  });
}
refreshCapsBtn.addEventListener('click', refreshCapabilities);
loadSampleBtn.addEventListener('click', loadSampleReply);

clearInputBtn.addEventListener('click', () => {
  transcriptInput.value = '';
  draftState.setTypedText('');
  pendingSuggestion = '';
  rawOutputCard.hidden = true;
  suggestionCard.hidden = true;
  interimBox.textContent = 'Live interim transcript will appear here while speaking...';
  submittedPreview.hidden = true;
});

applySuggestionBtn.addEventListener('click', () => {
  if (!pendingSuggestion) {
    return;
  }
  const next = draftState.applyVoiceTranscript(pendingSuggestion);
  transcriptInput.value = next.text;
  setStatus(sttStatus, 'Applied mixed-script suggestion. Review/edit before submitting.', 'ok');
  logEvent(`User applied mixed-script suggestion: "${pendingSuggestion}"`);
});

startListenBtn.addEventListener('click', async () => {
  const language = languageSelect.value;
  startListenBtn.disabled = true;
  stopListenBtn.disabled = false;
  cancelListenBtn.disabled = false;
  pendingSuggestion = '';
  rawOutputCard.hidden = true;
  suggestionCard.hidden = true;
  interimBox.textContent = 'Listening...';
  setStatus(sttStatus, `Listening in ${language}...`);
  logEvent(`Started listening (${language}, maxAlternatives=5).`);

  const result = await listenDetailed(language, {
    interimResults: true,
    maxAlternatives: 5,
    preferMixedScriptAlternative: true,
    normalizeCodeSwitch: false,
    onStateChange: (state) => {
      if (state === 'listening') {
        setStatus(sttStatus, `Microphone active (${language}). Speak now...`, 'ok');
      }
    },
    onInterimResult: (interim, combined) => {
      draftState.applyInterim(interim);
      interimBox.textContent = combined ? `Interim: ${combined}` : 'Listening...';
    },
  });

  startListenBtn.disabled = false;
  stopListenBtn.disabled = true;
  cancelListenBtn.disabled = true;

  if (result.ok) {
    const next = draftState.applyVoiceTranscript(result.transcript);
    transcriptInput.value = next.text;
    rawOutputCard.hidden = false;
    rawTranscriptBox.textContent = result.alternativeSelected
      ? `${result.rawTranscript} (mixed-script alternative chosen from maxAlternatives)`
      : result.rawTranscript;

    if (result.hasSuggestions) {
      pendingSuggestion = result.suggestedTranscript;
      suggestionCard.hidden = false;
      suggestedTranscriptBox.textContent = result.suggestedTranscript;
      const changes = result.suggestions.map((s) => `${s.from} -> ${s.to}`).join(', ');
      suggestionMeta.textContent = `Suggested financial terms: ${changes}`;
    } else {
      suggestionCard.hidden = true;
    }

    interimBox.textContent = 'Transcript captured below. Review/edit before submitting.';
    setStatus(sttStatus, `Recognized (${language}). Please review/edit before confirming.`, 'ok');
    logEvent(
      `STT resolved (${language}) raw="${result.rawTranscript}" selected="${result.transcript}" suggested="${result.suggestedTranscript}"`
    );
  } else {
    const preserved = draftState.preserveOnVoiceFailure(result.error);
    transcriptInput.value = preserved.text;
    interimBox.textContent = 'Voice capture did not produce text. Typed input remains active.';
    setStatus(
      sttStatus,
      `${result.error.code}: ${result.error.message}`,
      result.error.code === 'CANCELLED' ? 'warn' : 'err'
    );
    logEvent(`STT ended [${result.error.code}]: ${result.error.message}`);
  }
});

stopListenBtn.addEventListener('click', () => {
  const stopped = stopListening();
  logEvent(`stopListening() called -> ${stopped}`);
});

cancelListenBtn.addEventListener('click', () => {
  const cancelled = cancelListening();
  logEvent(`cancelListening() called -> ${cancelled}`);
});

submitQuestionBtn.addEventListener('click', () => {
  const confirmed = draftState.confirmForSubmit();
  if (!confirmed) {
    setStatus(sttStatus, 'Please speak or type a question before submitting.', 'warn');
    return;
  }
  submittedPreview.hidden = false;
  submittedPreview.textContent = `Confirmed submission payload -> { language: "${languageSelect.value}", text: "${confirmed}" }`;
  setStatus(sttStatus, 'Question confirmed by user and ready to send to backend.', 'ok');
  logEvent(`User confirmed submission: "${confirmed}"`);
});

speakBtn.addEventListener('click', async () => {
  const language = languageSelect.value;
  const text = ttsInput.value;
  const parsedTimeout = Number(playbackTimeoutInput?.value);
  const playbackTimeoutMs =
    Number.isFinite(parsedTimeout) && parsedTimeout >= 250
      ? parsedTimeout
      : DEFAULT_PLAYBACK_TIMEOUT_MS;
  syncVisibleReply();
  speakBtn.disabled = true;
  stopSpeakBtn.disabled = false;
  setStatus(ttsStatus, `Preparing playback in ${language} (watchdog ${playbackTimeoutMs} ms)...`);
  logEvent(`speakDetailed("${text.slice(0, 40)}...", "${language}", timeout=${playbackTimeoutMs})`);

  const result = await speakDetailed(text, language, { playbackTimeoutMs });
  speakBtn.disabled = false;
  stopSpeakBtn.disabled = true;

  if (result.completed) {
    setStatus(ttsStatus, `Playback completed using ${result.voiceName} (${result.voiceLang}).`, 'ok');
    logEvent(`TTS completed (${result.voiceName} / ${result.voiceLang}).`);
  } else if (result.stopped) {
    setStatus(ttsStatus, 'Playback stopped by user. Original text remains visible.', 'warn');
    logEvent('TTS playback stopped by user.');
  } else {
    setStatus(
      ttsStatus,
      `${result.error?.code || 'UNAVAILABLE'}: ${
        result.error?.message || 'Playback unavailable. Text remains visible.'
      }`,
      'warn'
    );
    logEvent(`TTS unavailable/failed [${result.error?.code}]: ${result.error?.message}`);
  }
});

stopSpeakBtn.addEventListener('click', () => {
  const cancelled = stopSpeaking();
  logEvent(`stopSpeaking() called -> ${cancelled}`);
});

function revokeLastAudioUrl() {
  if (activeObjectUrl) {
    URL.revokeObjectURL(activeObjectUrl);
    activeObjectUrl = null;
  }
}

startRecordBtn.addEventListener('click', async () => {
  const parsedMax = Number(maxDurationInput.value);
  const maxDurationMs =
    Number.isFinite(parsedMax) && parsedMax >= 1000 ? parsedMax : DEFAULT_MAX_RECORDING_DURATION_MS;
  const parsedMin = Number(minDurationInput?.value);
  const minDurationMs = Number.isFinite(parsedMin) && parsedMin >= 0 ? parsedMin : 0;
  const parsedSlice = Number(timesliceInput?.value);
  const timesliceMs = Number.isFinite(parsedSlice) && parsedSlice > 0 ? parsedSlice : undefined;

  revokeLastAudioUrl();
  recordedAudioPlayer.removeAttribute('src');
  recordMeta.hidden = true;
  startRecordBtn.disabled = true;
  stopRecordBtn.disabled = false;
  cancelRecordBtn.disabled = false;
  setStatus(
    recordStatus,
    `Starting MediaRecorder capture (max ${maxDurationMs} ms, min ${minDurationMs} ms${timesliceMs ? `, slice ${timesliceMs} ms` : ''})...`
  );
  logEvent(`recordAudio() started (max=${maxDurationMs}, min=${minDurationMs}, slice=${timesliceMs || 'none'}).`);

  try {
    const result = await recordAudio({
      maxDurationMs,
      minDurationMs,
      timesliceMs,
      onStateChange: (state) => {
        if (state === 'recording') {
          setStatus(recordStatus, 'Recording audio... Speak now or click Stop / Cancel.', 'ok');
        }
      },
      onDurationTick: (elapsedMs) => {
        setStatus(
          recordStatus,
          `Recording audio... ${(elapsedMs / 1000).toFixed(1)}s / ${(maxDurationMs / 1000).toFixed(1)}s`,
          'ok'
        );
      },
    });

    activeObjectUrl = URL.createObjectURL(result.blob);
    recordedAudioPlayer.src = activeObjectUrl;
    recordMeta.hidden = false;
    recordMetaText.textContent =
      `Captured ${result.sizeBytes} bytes | MIME: ${result.mimeType} | Duration: ${result.durationMs} ms | ` +
      `Stopped by timeout: ${result.stoppedByTimeout} | Speech detected: unverified locally (requires ASR)`;
    setStatus(recordStatus, 'Audio capture complete and mic tracks released. Local playback ready.', 'ok');
    logEvent(
      `recordAudio() completed (${result.sizeBytes} bytes, ${result.mimeType}, ${result.durationMs} ms, timeout=${result.stoppedByTimeout}).`
    );
  } catch (error) {
    setStatus(recordStatus, `${error.code}: ${error.message}`, error.code === 'CANCELLED' ? 'warn' : 'err');
    logEvent(`recordAudio() ended [${error.code}]: ${error.message}`);
  } finally {
    startRecordBtn.disabled = false;
    stopRecordBtn.disabled = true;
    cancelRecordBtn.disabled = true;
  }
});

stopRecordBtn.addEventListener('click', () => {
  const stopped = stopRecording();
  logEvent(`stopRecording() called -> ${stopped}`);
});

cancelRecordBtn.addEventListener('click', () => {
  const cancelled = cancelRecording();
  logEvent(`cancelRecording() called -> ${cancelled}`);
});

window.addEventListener('error', (event) => {
  logEvent(`Window error: ${event?.message || 'Unknown error'}`);
});

window.addEventListener('unhandledrejection', (event) => {
  logEvent(`Unhandled promise rejection: ${event?.reason?.message || event?.reason || 'Unknown reason'}`);
});

window.addEventListener('beforeunload', () => {
  revokeLastAudioUrl();
});

if (window.speechSynthesis && typeof window.speechSynthesis.addEventListener === 'function') {
  window.speechSynthesis.addEventListener('voiceschanged', () => {
    refreshCapabilities();
  });
}

window.__FINTRIX_HARNESS_READY__ = true;
loadSampleReply();
refreshCapabilities();
