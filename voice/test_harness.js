import {
  SUPPORTED_LANGUAGES,
  createTranscriptState,
  getVoiceCapabilities,
  listen,
  speakDetailed,
  stopListening,
  stopSpeaking,
  toShortLanguageCode,
} from './index.js';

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
const clearInputBtn = document.getElementById('clear-input-btn');
const interimBox = document.getElementById('interim-box');
const transcriptInput = document.getElementById('transcript-input');
const submitQuestionBtn = document.getElementById('submit-question-btn');
const sttStatus = document.getElementById('stt-status');
const submittedPreview = document.getElementById('submitted-preview');

const loadSampleBtn = document.getElementById('load-sample-btn');
const speakBtn = document.getElementById('speak-btn');
const stopSpeakBtn = document.getElementById('stop-speak-btn');
const ttsInput = document.getElementById('tts-input');
const visibleResponseText = document.getElementById('visible-response-text');
const ttsStatus = document.getElementById('tts-status');
const eventLog = document.getElementById('event-log');

const draftState = createTranscriptState('');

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
  const caps = await getVoiceCapabilities();
  const secureHint = window.isSecureContext
    ? 'Secure context: OK'
    : 'Non-secure origin: microphone/Web Speech API requires HTTPS or localhost';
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
}

transcriptInput.addEventListener('input', () => {
  draftState.setTypedText(transcriptInput.value);
});

ttsInput.addEventListener('input', syncVisibleReply);
languageSelect.addEventListener('change', loadSampleReply);
refreshCapsBtn.addEventListener('click', refreshCapabilities);
loadSampleBtn.addEventListener('click', loadSampleReply);

clearInputBtn.addEventListener('click', () => {
  transcriptInput.value = '';
  draftState.setTypedText('');
  interimBox.textContent = 'Live interim transcript will appear here while speaking...';
  submittedPreview.hidden = true;
});

startListenBtn.addEventListener('click', async () => {
  const language = languageSelect.value;
  startListenBtn.disabled = true;
  stopListenBtn.disabled = false;
  interimBox.textContent = 'Listening...';
  setStatus(sttStatus, `Listening in ${language}...`);
  logEvent(`Started listening (${language}).`);

  try {
    const transcript = await listen(language, {
      interimResults: true,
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

    const next = draftState.applyVoiceTranscript(transcript);
    transcriptInput.value = next.text;
    interimBox.textContent = 'Transcript captured below. Review/edit before submitting.';
    setStatus(sttStatus, `Recognized (${language}). Please review/edit before confirming.`, 'ok');
    logEvent(`STT resolved (${language}): "${transcript}"`);
  } catch (error) {
    const preserved = draftState.preserveOnVoiceFailure(error);
    transcriptInput.value = preserved.text;
    interimBox.textContent = 'Voice capture did not produce text. Typed input remains active.';
    setStatus(sttStatus, `${error.code}: ${error.message}`, 'err');
    logEvent(`STT error [${error.code}]: ${error.message}`);
  } finally {
    startListenBtn.disabled = false;
    stopListenBtn.disabled = true;
  }
});

stopListenBtn.addEventListener('click', () => {
  const stopped = stopListening();
  logEvent(`stopListening() called -> ${stopped}`);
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
  syncVisibleReply();
  speakBtn.disabled = true;
  stopSpeakBtn.disabled = false;
  setStatus(ttsStatus, `Preparing playback in ${language}...`);
  logEvent(`speakDetailed("${text.slice(0, 40)}...", "${language}")`);

  const result = await speakDetailed(text, language);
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

loadSampleReply();
refreshCapabilities();
