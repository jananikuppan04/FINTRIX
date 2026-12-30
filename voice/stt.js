/**
 * FINTRIX M5 — Browser Speech-to-Text (Web Speech API)
 *
 * Strictly handles microphone speech recognition in the browser.
 * Never automatically submits transcripts and always leaves typed input usable.
 */

import { VOICE_ERROR_CODES, VoiceError } from './errors.js';
import { normalizeLanguageTag } from './languages.js';
import { selectMixedScriptAlternative, suggestMixedScriptNormalization } from './codeSwitch.js';

/**
 * Inspect whether the current page context allows microphone access.
 * Treats the environment as insecure only when `isSecureContext === false` or an explicit
 * non-localhost `http:` location is provided, preserving localhost origins and Node test mocks.
 *
 * @param {typeof globalThis} [env]
 */
export function getSecureContextStatus(env = globalThis) {
  const rawFlag =
    typeof env?.isSecureContext === 'boolean'
      ? env.isSecureContext
      : typeof env?.window?.isSecureContext === 'boolean'
        ? env.window.isSecureContext
        : null;
  const loc = env?.location || env?.window?.location || null;
  const protocol = typeof loc?.protocol === 'string' ? loc.protocol.toLowerCase() : '';
  const hostname = typeof loc?.hostname === 'string' ? loc.hostname.toLowerCase() : '';
  const isLocalhost =
    hostname === 'localhost' ||
    hostname === '127.0.0.1' ||
    hostname === '[::1]' ||
    hostname === '::1' ||
    hostname.endsWith('.localhost');

  let isSecureContext;
  if (rawFlag !== null) {
    isSecureContext = rawFlag;
  } else if (protocol === 'https:' || isLocalhost) {
    isSecureContext = true;
  } else if (protocol === 'http:' && hostname && !isLocalhost) {
    isSecureContext = false;
  } else {
    isSecureContext = null;
  }

  const blockedByInsecureContext = isSecureContext === false;
  const diagnostic = blockedByInsecureContext
    ? 'Microphone access requires a secure context (HTTPS or http://localhost). Open FINTRIX over HTTPS or localhost, or type your question.'
    : null;

  return {
    isSecureContext,
    isLocalhost,
    protocol: protocol || null,
    hostname: hostname || null,
    blockedByInsecureContext,
    diagnostic,
  };
}

/**
 * @param {typeof globalThis} [env]
 * @returns {any | null}
 */
export function getSpeechRecognitionConstructor(env = globalThis) {
  if (!env) {
    return null;
  }
  return env.SpeechRecognition || env.webkitSpeechRecognition || null;
}

/**
 * @param {typeof globalThis} [env]
 * @returns {boolean}
 */
export function isSpeechRecognitionSupported(env = globalThis) {
  return Boolean(getSpeechRecognitionConstructor(env));
}

/**
 * Query microphone permission state when Permissions API supports it.
 * Falls back to 'unknown' on browsers (e.g. Safari) that reject 'microphone'.
 *
 * @param {typeof globalThis} [env]
 * @returns {Promise<'granted' | 'denied' | 'prompt' | 'unknown'>}
 */
export async function getMicrophonePermissionState(env = globalThis, timeoutMs = 400) {
  const query = env?.navigator?.permissions?.query;
  if (typeof query !== 'function') {
    return 'unknown';
  }
  let timerId = null;
  try {
    const queryPromise = Promise.resolve(query.call(env.navigator.permissions, { name: 'microphone' }));
    const timeoutPromise = new Promise((resolve) => {
      timerId = setTimeout(() => resolve(null), timeoutMs);
    });
    const status = await Promise.race([queryPromise, timeoutPromise]);
    if (status && (status.state === 'granted' || status.state === 'denied' || status.state === 'prompt')) {
      return status.state;
    }
    return 'unknown';
  } catch {
    return 'unknown';
  } finally {
    if (timerId !== null) {
      clearTimeout(timerId);
    }
  }
}

/**
 * Map a Web Speech API error string into a structured VoiceError.
 *
 * @param {string} nativeError
 * @param {string} languageTag
 * @returns {VoiceError}
 */
export function mapRecognitionError(nativeError, languageTag) {
  switch (nativeError) {
    case 'not-allowed':
    case 'service-not-allowed':
      return new VoiceError(
        VOICE_ERROR_CODES.PERMISSION_DENIED,
        'Microphone permission was denied. Please allow microphone access or type your question.',
        { languageTag, nativeError }
      );
    case 'audio-capture':
      return new VoiceError(
        VOICE_ERROR_CODES.AUDIO_CAPTURE_ERROR,
        'No working microphone was detected. Please check your microphone or type your question.',
        { languageTag, nativeError }
      );
    case 'no-speech':
      return new VoiceError(
        VOICE_ERROR_CODES.EMPTY_TRANSCRIPT,
        'No speech was detected. Please try speaking again or type your question.',
        { languageTag, nativeError }
      );
    case 'network':
      return new VoiceError(
        VOICE_ERROR_CODES.NETWORK_ERROR,
        'Speech recognition requires a network connection in this browser. You can type your question instead.',
        { languageTag, nativeError }
      );
    case 'language-not-supported':
      return new VoiceError(
        VOICE_ERROR_CODES.LANGUAGE_NOT_SUPPORTED,
        `Speech recognition for ${languageTag} is not supported on this browser/device. Please type your question.`,
        { languageTag, nativeError }
      );
    case 'aborted':
      return new VoiceError(
        VOICE_ERROR_CODES.CANCELLED,
        'Speech recognition was cancelled.',
        { languageTag, nativeError }
      );
    default:
      return new VoiceError(
        VOICE_ERROR_CODES.RECOGNITION_ERROR,
        `Speech recognition failed (${nativeError || 'unknown error'}). Please type your question instead.`,
        { languageTag, nativeError: nativeError || 'unknown' }
      );
  }
}

/**
 * Extract combined final and interim transcripts from a SpeechRecognitionResultList.
 * Iterating from index 0 avoids duplicated segments on mobile Chrome.
 * Preserves exact `result[0]` raw transcripts alongside mixed-script alternatives.
 *
 * @param {ArrayLike<any>} results
 * @param {object} [options]
 * @param {string} [options.languageTag]
 * @param {boolean} [options.preferMixedScriptAlternative]
 * @returns {{
 *   finalTranscript: string,
 *   interimTranscript: string,
 *   combinedTranscript: string,
 *   rawFinalTranscript: string,
 *   rawInterimTranscript: string,
 *   rawCombinedTranscript: string,
 *   alternativeSelected: boolean
 * }}
 */
export function extractTranscriptFromResults(results, options = {}) {
  if (!results || typeof results.length !== 'number') {
    return {
      finalTranscript: '',
      interimTranscript: '',
      combinedTranscript: '',
      rawFinalTranscript: '',
      rawInterimTranscript: '',
      rawCombinedTranscript: '',
      alternativeSelected: false,
    };
  }

  const languageTag = options.languageTag || '';
  const preferMixed = options.preferMixedScriptAlternative !== false;

  const finalParts = [];
  const interimParts = [];
  const rawFinalParts = [];
  const rawInterimParts = [];
  let alternativeSelected = false;

  for (let i = 0; i < results.length; i += 1) {
    const result = results[i];
    const rawText = typeof result?.[0]?.transcript === 'string' ? result[0].transcript.trim() : '';
    let selectedText = rawText;

    if (preferMixed && languageTag && result && typeof result.length === 'number' && result.length > 1) {
      const choice = selectMixedScriptAlternative(result, languageTag);
      selectedText = choice.transcript;
      if (choice.alternativeSelected) {
        alternativeSelected = true;
      }
    }

    if (result?.isFinal) {
      if (selectedText) {
        finalParts.push(selectedText);
      }
      if (rawText) {
        rawFinalParts.push(rawText);
      }
    } else {
      if (selectedText) {
        interimParts.push(selectedText);
      }
      if (rawText) {
        rawInterimParts.push(rawText);
      }
    }
  }

  const finalTranscript = finalParts.join(' ').trim();
  const interimTranscript = interimParts.join(' ').trim();
  const combinedTranscript = [finalTranscript, interimTranscript].filter(Boolean).join(' ').trim();

  const rawFinalTranscript = rawFinalParts.join(' ').trim();
  const rawInterimTranscript = rawInterimParts.join(' ').trim();
  const rawCombinedTranscript = [rawFinalTranscript, rawInterimTranscript].filter(Boolean).join(' ').trim();

  return {
    finalTranscript,
    interimTranscript,
    combinedTranscript,
    rawFinalTranscript,
    rawInterimTranscript,
    rawCombinedTranscript,
    alternativeSelected,
  };
}

/**
 * Modular browser STT engine wrapper. Future offline STT engines can implement
 * the same `listen(language, options)` / `stop()` interface.
 */
export class BrowserSpeechToText {
  /**
   * @param {typeof globalThis} [env]
   */
  constructor(env = globalThis) {
    this.env = env;
    this.activeSession = null;
  }

  isSupported() {
    return isSpeechRecognitionSupported(this.env);
  }

  isListening() {
    return Boolean(this.activeSession);
  }

  /**
   * Start speech recognition for the selected language.
   * Resolves with the recognized transcript string for manual review and editing.
   *
   * @param {string} language
   * @param {object} [options]
   * @param {(interim: string, combined: string) => void} [options.onInterimResult]
   * @param {(finalText: string) => void} [options.onFinalResult]
   * @param {(state: 'requesting-permission' | 'listening' | 'stopped' | 'error') => void} [options.onStateChange]
   * @param {(error: VoiceError) => void} [options.onError]
   * @param {boolean} [options.interimResults]
   * @param {boolean} [options.continuous]
   * @param {number} [options.maxAlternatives]
   * @param {boolean} [options.preferMixedScriptAlternative]
   * @param {boolean} [options.normalizeCodeSwitch]
   * @param {(details: {
   *   transcript: string,
   *   rawTranscript: string,
   *   suggestedTranscript: string,
   *   suggestions: Array<{ from: string, to: string, index: number }>,
   *   alternativeSelected: boolean,
   *   normalizedApplied: boolean
   * }) => void} [options.onResultDetails]
   * @param {number} [options.stopTimeoutMs]
   * @param {AbortSignal} [options.signal]
   * @returns {Promise<string>}
   */
  async listen(language, options = {}) {
    const languageTag = normalizeLanguageTag(language);
    if (!languageTag) {
      const error = new VoiceError(
        VOICE_ERROR_CODES.UNSUPPORTED_LANGUAGE,
        `Unsupported language "${language}". Supported languages: en-IN, te-IN, hi-IN, ta-IN.`
      );
      options.onError?.(error);
      throw error;
    }

    const secureContext = getSecureContextStatus(this.env);
    if (secureContext.blockedByInsecureContext) {
      const error = new VoiceError(
        VOICE_ERROR_CODES.PERMISSION_DENIED,
        secureContext.diagnostic,
        { languageTag, nativeError: 'insecure-context' }
      );
      options.onStateChange?.('error');
      options.onError?.(error);
      throw error;
    }

    const RecognitionCtor = getSpeechRecognitionConstructor(this.env);
    if (!RecognitionCtor) {
      const error = new VoiceError(
        VOICE_ERROR_CODES.UNSUPPORTED_BROWSER,
        'Speech recognition is not supported in this browser. Please type your question.',
        { languageTag }
      );
      options.onStateChange?.('error');
      options.onError?.(error);
      throw error;
    }

    if (this.activeSession) {
      const error = new VoiceError(
        VOICE_ERROR_CODES.RECOGNITION_IN_PROGRESS,
        'Microphone recognition is already active. Stop the current session before starting another.',
        { languageTag }
      );
      options.onError?.(error);
      throw error;
    }

    if (options.signal?.aborted) {
      const error = new VoiceError(VOICE_ERROR_CODES.CANCELLED, 'Speech recognition was cancelled.', { languageTag });
      options.onStateChange?.('stopped');
      throw error;
    }

    const stopTimeoutMs =
      typeof options.stopTimeoutMs === 'number' && options.stopTimeoutMs >= 0
        ? options.stopTimeoutMs
        : 800;
    const requestedMaxAlternatives =
      typeof options.maxAlternatives === 'number' && Number.isFinite(options.maxAlternatives) && options.maxAlternatives >= 1
        ? Math.floor(options.maxAlternatives)
        : 5;
    const preferMixedScriptAlternative = options.preferMixedScriptAlternative !== false;
    const normalizeCodeSwitch = options.normalizeCodeSwitch === true;

    return new Promise((resolve, reject) => {
      const session = {
        recognition: null,
        languageTag,
        finalTranscript: '',
        latestInterimTranscript: '',
        rawFinalTranscript: '',
        rawLatestInterimTranscript: '',
        alternativeSelected: false,
        stopRequested: false,
        cancelRequested: false,
        settled: false,
        stopTimerId: null,
        stopTimeoutMs,
        cleanup: () => {},
        finish: null,
        settleStopFallback: null,
      };

      // Lock immediately before any async permission check to prevent concurrent listen() calls.
      this.activeSession = session;

      const buildCompletedOutput = (selectedText) => {
        const rawText = (
          session.rawFinalTranscript ||
          (session.stopRequested ? session.rawLatestInterimTranscript : '') ||
          selectedText
        ).trim();
        const suggestionResult = suggestMixedScriptNormalization(selectedText, languageTag);
        const finalOutput =
          normalizeCodeSwitch && suggestionResult.hasChanges
            ? suggestionResult.suggestedTranscript
            : selectedText;

        return {
          transcript: finalOutput,
          rawTranscript: rawText,
          suggestedTranscript: suggestionResult.suggestedTranscript,
          suggestions: suggestionResult.suggestions,
          alternativeSelected: session.alternativeSelected,
          normalizedApplied: Boolean(normalizeCodeSwitch && suggestionResult.hasChanges),
        };
      };

      const finish = (err, transcript) => {
        if (session.settled) {
          return;
        }
        session.settled = true;
        if (session.stopTimerId !== null) {
          clearTimeout(session.stopTimerId);
          session.stopTimerId = null;
        }
        session.cleanup();
        if (this.activeSession === session) {
          this.activeSession = null;
        }

        if (err) {
          options.onStateChange?.(err.code === VOICE_ERROR_CODES.CANCELLED ? 'stopped' : 'error');
          options.onError?.(err);
          reject(err);
          return;
        }

        const details = buildCompletedOutput(transcript);
        options.onResultDetails?.(details);
        options.onStateChange?.('stopped');
        resolve(details.transcript);
      };

      const settleStopFallback = () => {
        if (session.settled) {
          return;
        }
        if (session.cancelRequested) {
          finish(
            new VoiceError(VOICE_ERROR_CODES.CANCELLED, 'Speech recognition was cancelled.', { languageTag }),
            ''
          );
          return;
        }
        const captured = (session.finalTranscript || session.latestInterimTranscript).trim();
        if (captured) {
          finish(null, captured);
          return;
        }
        finish(
          new VoiceError(
            VOICE_ERROR_CODES.EMPTY_TRANSCRIPT,
            'No speech was detected. Please try speaking again or type your question.',
            { languageTag }
          ),
          ''
        );
      };

      session.finish = finish;
      session.settleStopFallback = settleStopFallback;

      const onAbortSignal = () => {
        this.cancel();
      };

      if (options.signal) {
        options.signal.addEventListener('abort', onAbortSignal, { once: true });
      }

      session.cleanup = () => {
        if (options.signal) {
          options.signal.removeEventListener('abort', onAbortSignal);
        }
        if (session.recognition) {
          session.recognition.onstart = null;
          session.recognition.onresult = null;
          session.recognition.onerror = null;
          session.recognition.onend = null;
        }
      };

      options.onStateChange?.('requesting-permission');

      Promise.resolve()
        .then(() => getMicrophonePermissionState(this.env))
        .then((permissionState) => {
          if (session.settled) {
            return;
          }
          if (session.cancelRequested || session.stopRequested) {
            settleStopFallback();
            return;
          }
          if (permissionState === 'denied') {
            finish(
              new VoiceError(
                VOICE_ERROR_CODES.PERMISSION_DENIED,
                'Microphone permission is denied. Please enable it in browser settings or type your question.',
                { languageTag, nativeError: 'permission-denied' }
              ),
              ''
            );
            return;
          }

          let recognition;
          try {
            recognition = new RecognitionCtor();
          } catch (cause) {
            finish(
              new VoiceError(
                VOICE_ERROR_CODES.UNSUPPORTED_BROWSER,
                'Unable to initialize browser speech recognition. Please type your question.',
                { languageTag, cause }
              ),
              ''
            );
            return;
          }

          session.recognition = recognition;
          recognition.lang = languageTag;
          recognition.interimResults = options.interimResults ?? true;
          recognition.continuous = options.continuous ?? false;
          try {
            recognition.maxAlternatives = requestedMaxAlternatives;
          } catch {
            recognition.maxAlternatives = 1;
          }

          recognition.onstart = () => {
            if (!session.settled) {
              options.onStateChange?.('listening');
            }
          };

          recognition.onresult = (event) => {
            if (session.settled || session.cancelRequested) {
              return;
            }
            const extracted = extractTranscriptFromResults(event?.results, {
              languageTag,
              preferMixedScriptAlternative,
            });
            const previousFinal = session.finalTranscript;
            session.finalTranscript = extracted.finalTranscript;
            session.latestInterimTranscript = extracted.interimTranscript;
            session.rawFinalTranscript = extracted.rawFinalTranscript;
            session.rawLatestInterimTranscript = extracted.rawInterimTranscript;
            if (extracted.alternativeSelected) {
              session.alternativeSelected = true;
            }

            if (extracted.interimTranscript || extracted.combinedTranscript) {
              options.onInterimResult?.(extracted.interimTranscript, extracted.combinedTranscript);
            }
            if (extracted.finalTranscript && extracted.finalTranscript !== previousFinal) {
              options.onFinalResult?.(extracted.finalTranscript);
            }
          };

          recognition.onerror = (event) => {
            if (session.settled) {
              return;
            }
            const nativeError = event?.error || 'unknown';
            if (session.cancelRequested) {
              finish(
                new VoiceError(VOICE_ERROR_CODES.CANCELLED, 'Speech recognition was cancelled.', {
                  languageTag,
                  nativeError,
                }),
                ''
              );
              return;
            }
            // If user clicked Stop and browser fires 'aborted' before onend, resolve captured speech if any.
            if (nativeError === 'aborted' && session.stopRequested && !session.cancelRequested) {
              const captured = (session.finalTranscript || session.latestInterimTranscript).trim();
              if (captured) {
                finish(null, captured);
                return;
              }
            }
            const voiceError = mapRecognitionError(nativeError, languageTag);
            finish(voiceError, '');
          };

          recognition.onend = () => {
            if (session.settled) {
              return;
            }
            if (session.cancelRequested) {
              finish(
                new VoiceError(VOICE_ERROR_CODES.CANCELLED, 'Speech recognition was cancelled.', { languageTag }),
                ''
              );
              return;
            }
            const transcript = (
              session.finalTranscript ||
              (session.stopRequested ? session.latestInterimTranscript : '')
            ).trim();

            if (!transcript) {
              finish(
                new VoiceError(
                  VOICE_ERROR_CODES.EMPTY_TRANSCRIPT,
                  'No speech was detected. Please try speaking again or type your question.',
                  { languageTag }
                ),
                ''
              );
              return;
            }

            finish(null, transcript);
          };

          try {
            recognition.start();
          } catch (cause) {
            finish(
              new VoiceError(
                VOICE_ERROR_CODES.RECOGNITION_ERROR,
                'Could not start microphone recognition. Please type your question instead.',
                { languageTag, cause }
              ),
              ''
            );
          }
        })
        .catch((cause) => {
          finish(
            new VoiceError(
              VOICE_ERROR_CODES.RECOGNITION_ERROR,
              'Could not initialize speech recognition. Please type your question instead.',
              { languageTag, cause }
            ),
            ''
          );
        });
    });
  }

  /**
   * Stop active listening and flush recognized speech if available.
   * Reliably settles the promise even if recognition.stop() throws or onend never fires.
   *
   * @returns {boolean} True if an active session was stopped.
   */
  stop() {
    const session = this.activeSession;
    if (!session || session.settled) {
      return false;
    }
    session.stopRequested = true;

    if (!session.recognition) {
      session.settleStopFallback?.();
      return true;
    }

    try {
      session.recognition.stop();
    } catch {
      session.settleStopFallback?.();
      return true;
    }

    if (!session.settled && session.stopTimerId === null) {
      session.stopTimerId = setTimeout(() => {
        session.stopTimerId = null;
        session.settleStopFallback?.();
      }, session.stopTimeoutMs);
    }
    return true;
  }

  /**
   * Cancel active listening and discard pending speech.
   * Reliably settles the promise even if recognition.abort() throws or onend never fires.
   *
   * @returns {boolean} True if an active session was cancelled.
   */
  cancel() {
    const session = this.activeSession;
    if (!session || session.settled || session.cancelRequested) {
      return false;
    }
    session.cancelRequested = true;
    session.finalTranscript = '';
    session.latestInterimTranscript = '';
    session.rawFinalTranscript = '';
    session.rawLatestInterimTranscript = '';

    if (!session.recognition) {
      session.settleStopFallback?.();
      return true;
    }

    try {
      session.recognition.abort();
    } catch {
      session.settleStopFallback?.();
      return true;
    }

    if (!session.settled && session.stopTimerId === null) {
      session.stopTimerId = setTimeout(() => {
        session.stopTimerId = null;
        session.settleStopFallback?.();
      }, session.stopTimeoutMs);
    }
    return true;
  }
}

export const defaultSttEngine = new BrowserSpeechToText();

/**
 * Start speech recognition in the requested language and return the recognized transcript.
 * Never submits automatically; rejects with VoiceError (fallbackToText: true) on failure.
 *
 * @param {string} language
 * @param {Parameters<BrowserSpeechToText['listen']>[1]} [options]
 * @returns {Promise<string>}
 */
export async function listen(language, options = {}) {
  return defaultSttEngine.listen(language, options);
}

/**
 * Stop the currently active speech recognition session.
 *
 * @returns {boolean}
 */
export function stopListening() {
  return defaultSttEngine.stop();
}

/**
 * Cancel the currently active speech recognition session and discard unfinished speech.
 * Safe to call repeatedly or when idle.
 *
 * @returns {boolean} True if an active session was cancelled.
 */
export function cancelListening() {
  return defaultSttEngine.cancel();
}

/**
 * Non-throwing wrapper around `listen` for UI components that need raw recognizer
 * output, mixed-script suggestions, and structured error/fallback metadata.
 *
 * @param {string} language
 * @param {Parameters<BrowserSpeechToText['listen']>[1]} [options]
 * @returns {Promise<{
 *   ok: boolean,
 *   transcript: string,
 *   rawTranscript: string,
 *   suggestedTranscript: string,
 *   suggestions: Array<{ from: string, to: string, index: number }>,
 *   hasSuggestions: boolean,
 *   alternativeSelected: boolean,
 *   normalizedApplied: boolean,
 *   languageTag: string | null,
 *   needsReview: boolean,
 *   autoSubmitted: false,
 *   fallbackToText: boolean,
 *   error: VoiceError | null
 * }>}
 */
export async function listenDetailed(language, options = {}) {
  const languageTag = normalizeLanguageTag(language);
  let capturedDetails = null;
  try {
    const transcript = await listen(language, {
      ...options,
      onResultDetails: (details) => {
        capturedDetails = details;
        options.onResultDetails?.(details);
      },
    });
    const rawTranscript = capturedDetails?.rawTranscript ?? transcript;
    const suggestedTranscript = capturedDetails?.suggestedTranscript ?? transcript;
    const suggestions = capturedDetails?.suggestions ?? [];
    return {
      ok: true,
      transcript,
      rawTranscript,
      suggestedTranscript,
      suggestions,
      hasSuggestions: suggestions.length > 0,
      alternativeSelected: Boolean(capturedDetails?.alternativeSelected),
      normalizedApplied: Boolean(capturedDetails?.normalizedApplied),
      languageTag,
      needsReview: true,
      autoSubmitted: false,
      fallbackToText: true,
      error: null,
    };
  } catch (error) {
    const voiceError =
      error instanceof VoiceError
        ? error
        : new VoiceError(VOICE_ERROR_CODES.RECOGNITION_ERROR, String(error), { languageTag, cause: error });
    return {
      ok: false,
      transcript: '',
      rawTranscript: '',
      suggestedTranscript: '',
      suggestions: [],
      hasSuggestions: false,
      alternativeSelected: false,
      normalizedApplied: false,
      languageTag,
      needsReview: false,
      autoSubmitted: false,
      fallbackToText: true,
      error: voiceError,
    };
  }
}

/**
 * Helper to manage editable transcript and typed-input fallback state without auto-submitting.
 *
 * @param {string} [initialText]
 */
export function createTranscriptState(initialText = '') {
  const state = {
    text: typeof initialText === 'string' ? initialText : '',
    interimText: '',
    source: 'typed',
    needsConfirmation: false,
    lastVoiceError: null,
  };

  return {
    getState() {
      return { ...state };
    },
    setTypedText(nextText) {
      state.text = typeof nextText === 'string' ? nextText : '';
      state.source = 'typed';
      state.needsConfirmation = false;
      state.lastVoiceError = null;
      return this.getState();
    },
    applyInterim(interimText) {
      state.interimText = typeof interimText === 'string' ? interimText : '';
      return this.getState();
    },
    applyVoiceTranscript(transcript) {
      const clean = typeof transcript === 'string' ? transcript.trim() : '';
      if (clean) {
        state.text = clean;
        state.interimText = '';
        state.source = 'voice';
        state.needsConfirmation = true;
        state.lastVoiceError = null;
      }
      return this.getState();
    },
    preserveOnVoiceFailure(error) {
      // Explicitly keep existing typed text intact and clear only transient interim preview.
      state.interimText = '';
      state.lastVoiceError = error ?? null;
      return this.getState();
    },
    confirmForSubmit() {
      const trimmed = state.text.trim();
      if (!trimmed) {
        return null;
      }
      state.needsConfirmation = false;
      return trimmed;
    },
  };
}
