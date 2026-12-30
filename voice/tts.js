/**
 * FINTRIX M5 — Browser Text-to-Speech (SpeechSynthesis API)
 *
 * Strictly handles spoken playback in the browser.
 * Never hides the original text response if playback is unavailable or fails.
 */

import { VOICE_ERROR_CODES, VoiceError } from './errors.js';
import { normalizeLanguageTag } from './languages.js';

/**
 * Default watchdog timeout for SpeechSynthesis playback when a browser never fires
 * `onend` or `onerror`. Callers can override via `options.playbackTimeoutMs`.
 */
export const DEFAULT_PLAYBACK_TIMEOUT_MS = 30000;

/**
 * @param {typeof globalThis} [env]
 * @returns {SpeechSynthesis | null}
 */
export function getSpeechSynthesisApi(env = globalThis) {
  if (!env || !env.speechSynthesis || typeof env.speechSynthesis.speak !== 'function') {
    return null;
  }
  return env.speechSynthesis;
}

/**
 * @param {typeof globalThis} [env]
 * @returns {boolean}
 */
export function isSpeechSynthesisSupported(env = globalThis) {
  return Boolean(getSpeechSynthesisApi(env) && typeof env?.SpeechSynthesisUtterance === 'function');
}

/**
 * Retrieve available browser voices, waiting briefly for `voiceschanged` when
 * Chromium hasn't populated the voice list synchronously yet.
 *
 * @param {typeof globalThis} [env]
 * @param {number} [timeoutMs]
 * @returns {Promise<SpeechSynthesisVoice[]>}
 */
export async function getAvailableVoices(env = globalThis, timeoutMs = 600) {
  const synth = getSpeechSynthesisApi(env);
  if (!synth || typeof synth.getVoices !== 'function') {
    return [];
  }

  const initial = synth.getVoices();
  if (Array.isArray(initial) && initial.length > 0) {
    return initial;
  }

  if (typeof synth.addEventListener !== 'function') {
    return Array.isArray(initial) ? initial : [];
  }

  return new Promise((resolve) => {
    let settled = false;
    let timerId = null;

    const done = () => {
      if (settled) {
        return;
      }
      settled = true;
      if (timerId !== null) {
        clearTimeout(timerId);
      }
      if (typeof synth.removeEventListener === 'function') {
        synth.removeEventListener('voiceschanged', onVoicesChanged);
      }
      const voices = synth.getVoices();
      resolve(Array.isArray(voices) ? voices : []);
    };

    const onVoicesChanged = () => {
      const updated = synth.getVoices();
      if (Array.isArray(updated) && updated.length > 0) {
        done();
      }
    };

    synth.addEventListener('voiceschanged', onVoicesChanged);
    timerId = setTimeout(done, timeoutMs);
  });
}

function scoreVoiceMatch(voice, targetTag) {
  const voiceLang = String(voice?.lang || '').trim().toLowerCase().replace(/_/g, '-');
  if (!voiceLang) {
    return 0;
  }
  const normalizedTarget = targetTag.toLowerCase();
  const targetBase = normalizedTarget.split('-')[0];
  const voiceBase = voiceLang.split('-')[0];

  if (voiceLang === normalizedTarget) {
    return 100 + (voice.localService ? 10 : 0) + (voice.default ? 5 : 0);
  }
  if (voiceBase === targetBase) {
    // For en-IN when only en-GB/en-US exists, prefer en-gb slightly over other variants,
    // and never match a completely different language.
    const regionBonus = voiceLang === 'en-gb' ? 4 : voiceLang === 'en-us' ? 3 : 1;
    return 50 + regionBonus + (voice.localService ? 5 : 0);
  }
  return 0;
}

/**
 * Select the closest matching voice for the requested language tag.
 * Returns null if no voice matches the target language's base code.
 *
 * @param {string} languageTag
 * @param {SpeechSynthesisVoice[]} voices
 * @returns {SpeechSynthesisVoice | null}
 */
export function selectClosestVoice(languageTag, voices) {
  if (!languageTag || !Array.isArray(voices) || voices.length === 0) {
    return null;
  }

  let bestVoice = null;
  let bestScore = 0;

  for (const voice of voices) {
    const score = scoreVoiceMatch(voice, languageTag);
    if (score > bestScore) {
      bestScore = score;
      bestVoice = voice;
    }
  }

  return bestScore > 0 ? bestVoice : null;
}

/**
 * Modular browser TTS engine wrapper. Future offline TTS engines can implement
 * the same `speak(text, language, options)` / `stop()` interface.
 */
export class BrowserTextToSpeech {
  /**
   * @param {typeof globalThis} [env]
   */
  constructor(env = globalThis) {
    this.env = env;
    this.activePlayback = null;
  }

  isSupported() {
    return isSpeechSynthesisSupported(this.env);
  }

  isSpeaking() {
    return Boolean(this.activePlayback);
  }

  /**
   * Speak text in the requested language and return detailed playback outcome.
   * Never throws or hides the original text on missing regional voice or unsupported browser.
   *
   * @param {string} text
   * @param {string} language
   * @param {object} [options]
   * @param {number} [options.rate]
   * @param {number} [options.pitch]
   * @param {number} [options.volume]
   * @param {number} [options.voiceLookupTimeoutMs]
   * @param {number | null | false} [options.playbackTimeoutMs]
   * @param {(state: 'speaking' | 'stopped' | 'unavailable' | 'error') => void} [options.onStateChange]
   * @param {(error: VoiceError) => void} [options.onUnavailable]
   * @param {(error: VoiceError) => void} [options.onError]
   * @returns {Promise<{possible: boolean, completed: boolean, stopped: boolean, timedOut: boolean, languageTag: string | null, voiceName: string | null, voiceLang: string | null, keepTextVisible: true, error: VoiceError | null}>}
   */
  async speakDetailed(text, language, options = {}) {
    const cleanText = typeof text === 'string' ? text.trim() : '';
    const languageTag = normalizeLanguageTag(language);
    const playbackTimeoutMs =
      options.playbackTimeoutMs === null || options.playbackTimeoutMs === false
        ? null
        : typeof options.playbackTimeoutMs === 'number' &&
            Number.isFinite(options.playbackTimeoutMs) &&
            options.playbackTimeoutMs >= 0
          ? options.playbackTimeoutMs
          : DEFAULT_PLAYBACK_TIMEOUT_MS;

    if (!languageTag) {
      const error = new VoiceError(
        VOICE_ERROR_CODES.UNSUPPORTED_LANGUAGE,
        `Unsupported language "${language}" for speech playback.`
      );
      options.onStateChange?.('unavailable');
      options.onUnavailable?.(error);
      return {
        possible: false,
        completed: false,
        stopped: false,
        timedOut: false,
        languageTag: null,
        voiceName: null,
        voiceLang: null,
        keepTextVisible: true,
        error,
      };
    }

    if (!cleanText) {
      const error = new VoiceError(VOICE_ERROR_CODES.EMPTY_TRANSCRIPT, 'No text provided for speech playback.', {
        languageTag,
      });
      options.onStateChange?.('unavailable');
      return {
        possible: false,
        completed: false,
        stopped: false,
        timedOut: false,
        languageTag,
        voiceName: null,
        voiceLang: null,
        keepTextVisible: true,
        error,
      };
    }

    const synth = getSpeechSynthesisApi(this.env);
    const UtteranceCtor = this.env?.SpeechSynthesisUtterance;
    if (!synth || typeof UtteranceCtor !== 'function') {
      const error = new VoiceError(
        VOICE_ERROR_CODES.UNSUPPORTED_BROWSER,
        'Speech synthesis is not supported in this browser. The text response remains visible.',
        { languageTag }
      );
      options.onStateChange?.('unavailable');
      options.onUnavailable?.(error);
      return {
        possible: false,
        completed: false,
        stopped: false,
        timedOut: false,
        languageTag,
        voiceName: null,
        voiceLang: null,
        keepTextVisible: true,
        error,
      };
    }

    // Cancel any previous utterance cleanly before starting new playback.
    this.stop();

    const voices = await getAvailableVoices(this.env, options.voiceLookupTimeoutMs ?? 600);
    const selectedVoice = selectClosestVoice(languageTag, voices);

    if (!selectedVoice) {
      const error = new VoiceError(
        VOICE_ERROR_CODES.VOICE_UNAVAILABLE,
        `No browser voice is installed for ${languageTag}. Showing text response instead.`,
        { languageTag }
      );
      options.onStateChange?.('unavailable');
      options.onUnavailable?.(error);
      return {
        possible: false,
        completed: false,
        stopped: false,
        timedOut: false,
        languageTag,
        voiceName: null,
        voiceLang: null,
        keepTextVisible: true,
        error,
      };
    }

    return new Promise((resolve) => {
      const utterance = new UtteranceCtor(cleanText);
      utterance.voice = selectedVoice;
      utterance.lang = selectedVoice.lang || languageTag;
      utterance.rate = typeof options.rate === 'number' ? options.rate : 1;
      utterance.pitch = typeof options.pitch === 'number' ? options.pitch : 1;
      utterance.volume = typeof options.volume === 'number' ? options.volume : 1;

      const playback = {
        utterance,
        stoppedByUser: false,
        timedOut: false,
        settled: false,
        watchdogTimerId: null,
        resolvePlayback: null,
      };
      this.activePlayback = playback;

      const cleanupPlayback = () => {
        if (playback.watchdogTimerId !== null) {
          clearTimeout(playback.watchdogTimerId);
          playback.watchdogTimerId = null;
        }
        utterance.onstart = null;
        utterance.onend = null;
        utterance.onerror = null;
        if (this.activePlayback === playback) {
          this.activePlayback = null;
        }
      };

      const settle = (result) => {
        if (playback.settled) {
          return;
        }
        playback.settled = true;
        cleanupPlayback();
        resolve(result);
      };

      playback.resolvePlayback = () => {
        options.onStateChange?.('stopped');
        settle({
          possible: true,
          completed: false,
          stopped: true,
          timedOut: false,
          languageTag,
          voiceName: selectedVoice.name || null,
          voiceLang: selectedVoice.lang || languageTag,
          keepTextVisible: true,
          error: null,
        });
      };

      utterance.onstart = () => {
        if (!playback.settled) {
          options.onStateChange?.('speaking');
        }
      };

      utterance.onend = () => {
        if (playback.settled) {
          return;
        }
        options.onStateChange?.('stopped');
        settle({
          possible: true,
          completed: true,
          stopped: false,
          timedOut: false,
          languageTag,
          voiceName: selectedVoice.name || null,
          voiceLang: selectedVoice.lang || languageTag,
          keepTextVisible: true,
          error: null,
        });
      };

      utterance.onerror = (event) => {
        if (playback.settled) {
          return;
        }
        const nativeError = event?.error || 'unknown';
        if (playback.stoppedByUser || nativeError === 'interrupted' || nativeError === 'canceled') {
          playback.resolvePlayback();
          return;
        }
        const error = new VoiceError(
          VOICE_ERROR_CODES.SYNTHESIS_ERROR,
          `Speech playback failed (${nativeError}). The text response remains visible.`,
          { languageTag, nativeError }
        );
        options.onStateChange?.('error');
        options.onError?.(error);
        settle({
          possible: false,
          completed: false,
          stopped: false,
          timedOut: false,
          languageTag,
          voiceName: selectedVoice.name || null,
          voiceLang: selectedVoice.lang || languageTag,
          keepTextVisible: true,
          error,
        });
      };

      try {
        if (synth.speaking || synth.pending) {
          synth.cancel();
        }
        if (playbackTimeoutMs !== null) {
          playback.watchdogTimerId = setTimeout(() => {
            playback.watchdogTimerId = null;
            if (playback.settled) {
              return;
            }
            playback.timedOut = true;
            playback.settled = true;
            cleanupPlayback();
            try {
              if (synth.speaking || synth.pending) {
                synth.cancel();
              }
            } catch {
              // Ignore browser cancel errors during watchdog cleanup.
            }
            const error = new VoiceError(
              VOICE_ERROR_CODES.SYNTHESIS_ERROR,
              'Speech playback timed out before completion. The text response remains visible.',
              { languageTag, nativeError: 'playback-timeout' }
            );
            options.onStateChange?.('error');
            options.onError?.(error);
            resolve({
              possible: false,
              completed: false,
              stopped: false,
              timedOut: true,
              languageTag,
              voiceName: selectedVoice.name || null,
              voiceLang: selectedVoice.lang || languageTag,
              keepTextVisible: true,
              error,
            });
          }, playbackTimeoutMs);
        }
        options.onStateChange?.('speaking');
        synth.speak(utterance);
      } catch (cause) {
        const error = new VoiceError(
          VOICE_ERROR_CODES.SYNTHESIS_ERROR,
          'Unable to start speech synthesis. The text response remains visible.',
          { languageTag, cause }
        );
        options.onStateChange?.('error');
        options.onError?.(error);
        settle({
          possible: false,
          completed: false,
          stopped: false,
          timedOut: false,
          languageTag,
          voiceName: selectedVoice.name || null,
          voiceLang: selectedVoice.lang || languageTag,
          keepTextVisible: true,
          error,
        });
      }
    });
  }

  /**
   * Speak text in the requested language.
   * Returns true when playback completed (or was possible), false when unavailable/failed/stopped.
   *
   * @param {string} text
   * @param {string} language
   * @param {Parameters<BrowserTextToSpeech['speakDetailed']>[2]} [options]
   * @returns {Promise<boolean>}
   */
  async speak(text, language, options = {}) {
    const result = await this.speakDetailed(text, language, options);
    return result.possible && result.completed;
  }

  /**
   * Immediately stop active speech playback.
   *
   * @returns {boolean} True if playback or queued synthesis was cancelled.
   */
  stop() {
    const synth = getSpeechSynthesisApi(this.env);
    const active = this.activePlayback;
    let cancelled = false;

    if (active && !active.settled) {
      active.stoppedByUser = true;
      cancelled = true;
    }

    if (synth) {
      try {
        if (synth.speaking || synth.pending || cancelled) {
          synth.cancel();
          cancelled = true;
        }
      } catch {
        // Ignore browser cancel errors when no utterance is active.
      }
    }

    if (active && !active.settled) {
      active.resolvePlayback();
    }

    return cancelled;
  }
}

export const defaultTtsEngine = new BrowserTextToSpeech();

/**
 * Speak a response in the selected language and return whether playback succeeded.
 * Never hides the original text response on failure.
 *
 * @param {string} text
 * @param {string} language
 * @param {Parameters<BrowserTextToSpeech['speakDetailed']>[2]} [options]
 * @returns {Promise<boolean>}
 */
export async function speak(text, language, options = {}) {
  return defaultTtsEngine.speak(text, language, options);
}

/**
 * Detailed variant returning voice metadata, stopped flag, and structured error.
 *
 * @param {string} text
 * @param {string} language
 * @param {Parameters<BrowserTextToSpeech['speakDetailed']>[2]} [options]
 */
export async function speakDetailed(text, language, options = {}) {
  return defaultTtsEngine.speakDetailed(text, language, options);
}

/**
 * Stop any ongoing speech synthesis playback.
 *
 * @returns {boolean}
 */
export function stopSpeaking() {
  return defaultTtsEngine.stop();
}
