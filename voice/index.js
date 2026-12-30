/**
 * FINTRIX M5 — Browser Voice AI Public Entry Point
 *
 * Exports the shared M5 <-> M2 integration contracts:
 *   - listen(language, options?)
 *   - speak(text, language, options?)
 *   - stopListening()
 *   - stopSpeaking()
 *
 * Keeps STT and TTS engines strictly separated and preserves typed/text fallbacks.
 */

import { VOICE_ERROR_CODES, VoiceError } from './errors.js';
import {
  BrowserAudioRecorder,
  DEFAULT_AUDIO_BITS_PER_SECOND,
  DEFAULT_MAX_RECORDING_DURATION_MS,
  DEFAULT_MIN_RECORDING_BYTES,
  DEFAULT_MIN_RECORDING_DURATION_MS,
  PREFERRED_AUDIO_MIME_TYPES,
  cancelRecording,
  defaultAudioRecorder,
  getAudioCaptureCapabilities,
  isAudioCaptureSupported,
  recordAudio,
  selectSupportedAudioMimeType,
  stopRecording,
} from './audioRecorder.js';
import {
  isMixedIndicAndEnglish,
  selectMixedScriptAlternative,
  suggestMixedScriptNormalization,
} from './codeSwitch.js';
import {
  SUPPORTED_LANGUAGES,
  normalizeLanguageTag,
  resolveLanguageConfig,
  toShortLanguageCode,
} from './languages.js';
import {
  BrowserSpeechToText,
  cancelListening,
  createTranscriptState,
  defaultSttEngine,
  getMicrophonePermissionState,
  getSecureContextStatus,
  getSpeechRecognitionConstructor,
  isSpeechRecognitionSupported,
  listen,
  listenDetailed,
  stopListening,
} from './stt.js';
import {
  BrowserTextToSpeech,
  DEFAULT_PLAYBACK_TIMEOUT_MS,
  defaultTtsEngine,
  getAvailableVoices,
  getSpeechSynthesisApi,
  isSpeechSynthesisSupported,
  selectClosestVoice,
  speak,
  speakDetailed,
  stopSpeaking,
} from './tts.js';

/**
 * Inspect browser STT, TTS, microphone permission, and per-language voice availability.
 *
 * @param {typeof globalThis} [env]
 */
export async function getVoiceCapabilities(env = globalThis) {
  const secureContext = getSecureContextStatus(env);
  const sttApiSupported = isSpeechRecognitionSupported(env);
  const sttSupported = sttApiSupported && !secureContext.blockedByInsecureContext;
  const ttsSupported = isSpeechSynthesisSupported(env);
  const microphonePermission = await getMicrophonePermissionState(env);
  const voices = ttsSupported ? await getAvailableVoices(env) : [];

  const languages = {};
  for (const [shortCode, config] of Object.entries(SUPPORTED_LANGUAGES)) {
    const matchedVoice = selectClosestVoice(config.bcp47, voices);
    languages[shortCode] = {
      shortCode,
      bcp47: config.bcp47,
      label: config.label,
      sttAvailableInBrowser: sttSupported,
      ttsVoiceAvailable: Boolean(matchedVoice),
      matchedVoiceName: matchedVoice?.name ?? null,
      matchedVoiceLang: matchedVoice?.lang ?? null,
    };
  }

  return {
    sttSupported,
    sttApiSupported,
    ttsSupported,
    isSecureContext: secureContext.isSecureContext,
    isLocalhost: secureContext.isLocalhost,
    secureContextDiagnostic: secureContext.diagnostic,
    microphonePermission,
    voiceCount: voices.length,
    languages,
  };
}

export {
  // Core M5 -> M2 contracts
  listen,
  speak,
  stopListening,
  cancelListening,
  stopSpeaking,
  // Detailed variants & state helpers
  listenDetailed,
  speakDetailed,
  createTranscriptState,
  // Modular engines (for future hybrid/offline engine swapping without changing M2 calls)
  BrowserSpeechToText,
  BrowserTextToSpeech,
  defaultSttEngine,
  defaultTtsEngine,
  DEFAULT_PLAYBACK_TIMEOUT_MS,
  // Capability & voice inspection
  isSpeechRecognitionSupported,
  isSpeechSynthesisSupported,
  getSpeechRecognitionConstructor,
  getSpeechSynthesisApi,
  getMicrophonePermissionState,
  getSecureContextStatus,
  getAvailableVoices,
  selectClosestVoice,
  // Language mapping
  SUPPORTED_LANGUAGES,
  resolveLanguageConfig,
  normalizeLanguageTag,
  toShortLanguageCode,
  // Code-switching helpers (mixed-script alternatives & opt-in loanword suggestions)
  isMixedIndicAndEnglish,
  selectMixedScriptAlternative,
  suggestMixedScriptNormalization,
  // Audio capture (MediaRecorder preparation for future M3 ASR proxy)
  BrowserAudioRecorder,
  defaultAudioRecorder,
  recordAudio,
  stopRecording,
  cancelRecording,
  isAudioCaptureSupported,
  selectSupportedAudioMimeType,
  getAudioCaptureCapabilities,
  PREFERRED_AUDIO_MIME_TYPES,
  DEFAULT_MAX_RECORDING_DURATION_MS,
  DEFAULT_MIN_RECORDING_DURATION_MS,
  DEFAULT_MIN_RECORDING_BYTES,
  DEFAULT_AUDIO_BITS_PER_SECOND,
  // Errors
  VoiceError,
  VOICE_ERROR_CODES,
};
