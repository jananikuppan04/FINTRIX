/**
 * FINTRIX M5 — Structured Voice Errors
 *
 * All errors explicitly signal `fallbackToText: true` so the UI always keeps
 * typed input and visible text responses available.
 */

export const VOICE_ERROR_CODES = Object.freeze({
  UNSUPPORTED_BROWSER: 'UNSUPPORTED_BROWSER',
  UNSUPPORTED_LANGUAGE: 'UNSUPPORTED_LANGUAGE',
  PERMISSION_DENIED: 'PERMISSION_DENIED',
  AUDIO_CAPTURE_ERROR: 'AUDIO_CAPTURE_ERROR',
  EMPTY_TRANSCRIPT: 'EMPTY_TRANSCRIPT',
  NETWORK_ERROR: 'NETWORK_ERROR',
  LANGUAGE_NOT_SUPPORTED: 'LANGUAGE_NOT_SUPPORTED',
  RECOGNITION_ERROR: 'RECOGNITION_ERROR',
  RECOGNITION_IN_PROGRESS: 'RECOGNITION_IN_PROGRESS',
  CANCELLED: 'CANCELLED',
  VOICE_UNAVAILABLE: 'VOICE_UNAVAILABLE',
  SYNTHESIS_ERROR: 'SYNTHESIS_ERROR',
  RECORDING_IN_PROGRESS: 'RECORDING_IN_PROGRESS',
  EMPTY_RECORDING: 'EMPTY_RECORDING',
});

export class VoiceError extends Error {
  /**
   * @param {string} code
   * @param {string} message
   * @param {object} [details]
   * @param {string | null} [details.languageTag]
   * @param {string | null} [details.nativeError]
   * @param {boolean} [details.fallbackToText]
   * @param {unknown} [details.cause]
   */
  constructor(code, message, details = {}) {
    super(message);
    this.name = 'VoiceError';
    this.code = code;
    this.languageTag = details.languageTag ?? null;
    this.nativeError = details.nativeError ?? null;
    this.fallbackToText = details.fallbackToText ?? true;
    if (details.cause !== undefined) {
      this.cause = details.cause;
    }
  }
}
