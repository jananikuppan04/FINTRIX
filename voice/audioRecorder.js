/**
 * FINTRIX M5 — Browser Audio Capture (MediaRecorder + getUserMedia)
 *
 * Captures browser microphone audio cleanly for future M3 backend ASR proxying.
 * Strictly local capture only: never uploads audio, never holds ASR credentials,
 * and never infers that non-empty audio bytes contain intelligible speech.
 */

import { VOICE_ERROR_CODES, VoiceError } from './errors.js';
import { getMicrophonePermissionState, getSecureContextStatus } from './stt.js';

/**
 * Provisional default cap (28 seconds) pending M3 confirmation of backend ASR limits.
 * Callers can override via `options.maxDurationMs`.
 */
export const DEFAULT_MAX_RECORDING_DURATION_MS = 28000;
export const DEFAULT_MIN_RECORDING_DURATION_MS = 0;
export const DEFAULT_MIN_RECORDING_BYTES = 1;
export const DEFAULT_AUDIO_BITS_PER_SECOND = 24000;

export const PREFERRED_AUDIO_MIME_TYPES = Object.freeze([
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/ogg;codecs=opus',
  'audio/mp4',
]);

const MIME_TO_EXTENSION = Object.freeze({
  'audio/webm': 'webm',
  'audio/ogg': 'ogg',
  'audio/mp4': 'm4a',
});

/**
 * @param {typeof globalThis} [env]
 * @returns {boolean}
 */
export function isAudioCaptureSupported(env = globalThis) {
  return Boolean(
    env &&
      typeof env.navigator?.mediaDevices?.getUserMedia === 'function' &&
      typeof env.MediaRecorder === 'function' &&
      typeof env.Blob === 'function'
  );
}

/**
 * Probe MediaRecorder.isTypeSupported() for the first matching MIME type.
 * Note: Browser MediaRecorder support does not guarantee backend ASR acceptance;
 * M3 must validate the recorded MIME type server-side.
 *
 * @param {readonly string[]} [preferredTypes]
 * @param {typeof globalThis} [env]
 * @returns {string | null}
 */
export function selectSupportedAudioMimeType(preferredTypes = PREFERRED_AUDIO_MIME_TYPES, env = globalThis) {
  const RecorderCtor = env?.MediaRecorder;
  if (typeof RecorderCtor !== 'function') {
    return null;
  }
  if (typeof RecorderCtor.isTypeSupported !== 'function') {
    return null;
  }

  for (const type of preferredTypes) {
    try {
      if (RecorderCtor.isTypeSupported(type)) {
        return type;
      }
    } catch {
      // Ignore browser-specific TypeError on malformed MIME strings.
    }
  }
  return null;
}

/**
 * Inspect MediaRecorder, getUserMedia, supported MIME types, and mic permission.
 *
 * @param {typeof globalThis} [env]
 * @param {readonly string[]} [preferredTypes]
 */
export async function getAudioCaptureCapabilities(
  env = globalThis,
  preferredTypes = PREFERRED_AUDIO_MIME_TYPES
) {
  const secureContext = getSecureContextStatus(env);
  const mediaDevicesSupported = typeof env?.navigator?.mediaDevices?.getUserMedia === 'function';
  const mediaRecorderSupported = typeof env?.MediaRecorder === 'function';
  const apiSupported = isAudioCaptureSupported(env);
  const supported = apiSupported && !secureContext.blockedByInsecureContext;
  const microphonePermission = await getMicrophonePermissionState(env);

  const supportedMimeTypes = [];
  if (typeof env?.MediaRecorder?.isTypeSupported === 'function') {
    for (const type of preferredTypes) {
      try {
        if (env.MediaRecorder.isTypeSupported(type)) {
          supportedMimeTypes.push(type);
        }
      } catch {
        // Ignore unsupported checks.
      }
    }
  }

  return {
    supported,
    apiSupported,
    mediaDevicesSupported,
    mediaRecorderSupported,
    isSecureContext: secureContext.isSecureContext,
    isLocalhost: secureContext.isLocalhost,
    secureContextDiagnostic: secureContext.diagnostic,
    microphonePermission,
    supportedMimeTypes,
    preferredMimeType: supportedMimeTypes[0] ?? null,
  };
}

function getFileExtensionForMimeType(mimeType) {
  const base = String(mimeType || '').split(';')[0].trim().toLowerCase();
  return MIME_TO_EXTENSION[base] || 'webm';
}

function stopMediaStreamTracks(stream) {
  if (!stream || typeof stream.getTracks !== 'function') {
    return;
  }
  try {
    const tracks = stream.getTracks();
    for (const track of tracks) {
      try {
        track.stop();
      } catch {
        // Ensure remaining tracks are still stopped.
      }
    }
  } catch {
    // Ignore errors when reading tracks on already-disposed streams.
  }
}

function mapGetUserMediaError(cause) {
  const errorName = cause?.name || '';
  if (errorName === 'NotAllowedError' || errorName === 'PermissionDeniedError' || errorName === 'SecurityError') {
    return new VoiceError(
      VOICE_ERROR_CODES.PERMISSION_DENIED,
      'Microphone permission was denied. Please allow microphone access or type your question.',
      { nativeError: errorName, cause }
    );
  }
  if (
    errorName === 'NotFoundError' ||
    errorName === 'DevicesNotFoundError' ||
    errorName === 'NotReadableError' ||
    errorName === 'TrackStartError' ||
    errorName === 'OverconstrainedError'
  ) {
    return new VoiceError(
      VOICE_ERROR_CODES.AUDIO_CAPTURE_ERROR,
      'No usable microphone was found or the microphone is busy. Please check your device or type your question.',
      { nativeError: errorName, cause }
    );
  }
  return new VoiceError(
    VOICE_ERROR_CODES.AUDIO_CAPTURE_ERROR,
    `Could not access microphone (${errorName || 'unknown error'}). Please type your question instead.`,
    { nativeError: errorName || 'unknown', cause }
  );
}

/**
 * Modular browser audio capture wrapper using MediaRecorder + getUserMedia.
 * Guarantees synchronous session locking, microphone track release on all
 * termination paths, configurable duration limits, and safe fallback settlement.
 */
export class BrowserAudioRecorder {
  /**
   * @param {typeof globalThis} [env]
   */
  constructor(env = globalThis) {
    this.env = env;
    this.activeSession = null;
  }

  isSupported() {
    return isAudioCaptureSupported(this.env);
  }

  isRecording() {
    return Boolean(this.activeSession);
  }

  /**
   * Start microphone audio capture and resolve when stopped (or timed out).
   * Rejects with VoiceError (`fallbackToText: true`) on failure, cancellation, or empty capture.
   *
   * @param {object} [options]
   * @param {number} [options.maxDurationMs]
   * @param {number} [options.minDurationMs]
   * @param {number} [options.minBytes]
   * @param {number} [options.audioBitsPerSecond]
   * @param {number} [options.timesliceMs]
   * @param {number} [options.stopTimeoutMs]
   * @param {readonly string[]} [options.preferredMimeTypes]
   * @param {MediaTrackConstraints | boolean} [options.audioConstraints]
   * @param {(state: 'requesting-permission' | 'recording' | 'stopping' | 'stopped' | 'cancelled' | 'error') => void} [options.onStateChange]
   * @param {(elapsedMs: number) => void} [options.onDurationTick]
   * @param {(error: VoiceError) => void} [options.onError]
   * @param {AbortSignal} [options.signal]
   * @returns {Promise<{
   *   blob: Blob,
   *   mimeType: string,
   *   fileName: string,
   *   durationMs: number,
   *   sizeBytes: number,
   *   stoppedByTimeout: boolean,
   *   speechDetected: null
   * }>}
   */
  async record(options = {}) {
    const secureContext = getSecureContextStatus(this.env);
    if (secureContext.blockedByInsecureContext) {
      const error = new VoiceError(
        VOICE_ERROR_CODES.PERMISSION_DENIED,
        secureContext.diagnostic,
        { nativeError: 'insecure-context' }
      );
      options.onStateChange?.('error');
      options.onError?.(error);
      throw error;
    }

    if (!isAudioCaptureSupported(this.env)) {
      const error = new VoiceError(
        VOICE_ERROR_CODES.UNSUPPORTED_BROWSER,
        'Audio recording (MediaRecorder) is not supported in this browser. Please use typed input or browser speech recognition.'
      );
      options.onStateChange?.('error');
      options.onError?.(error);
      throw error;
    }

    if (this.activeSession) {
      const error = new VoiceError(
        VOICE_ERROR_CODES.RECORDING_IN_PROGRESS,
        'Audio recording is already active. Stop or cancel the current recording first.'
      );
      options.onError?.(error);
      throw error;
    }

    if (options.signal?.aborted) {
      const error = new VoiceError(VOICE_ERROR_CODES.CANCELLED, 'Audio recording was cancelled.');
      options.onStateChange?.('cancelled');
      throw error;
    }

    const maxDurationMs =
      typeof options.maxDurationMs === 'number' && Number.isFinite(options.maxDurationMs) && options.maxDurationMs > 0
        ? options.maxDurationMs
        : DEFAULT_MAX_RECORDING_DURATION_MS;
    const minDurationMs =
      typeof options.minDurationMs === 'number' && Number.isFinite(options.minDurationMs) && options.minDurationMs >= 0
        ? options.minDurationMs
        : DEFAULT_MIN_RECORDING_DURATION_MS;
    const minBytes =
      typeof options.minBytes === 'number' && Number.isFinite(options.minBytes) && options.minBytes >= 1
        ? Math.floor(options.minBytes)
        : DEFAULT_MIN_RECORDING_BYTES;
    const stopTimeoutMs =
      typeof options.stopTimeoutMs === 'number' && Number.isFinite(options.stopTimeoutMs) && options.stopTimeoutMs >= 0
        ? options.stopTimeoutMs
        : 800;
    const preferredMimeTypes = Array.isArray(options.preferredMimeTypes) && options.preferredMimeTypes.length > 0
      ? options.preferredMimeTypes
      : PREFERRED_AUDIO_MIME_TYPES;
    const audioBitsPerSecond =
      typeof options.audioBitsPerSecond === 'number' && Number.isFinite(options.audioBitsPerSecond) && options.audioBitsPerSecond > 0
        ? options.audioBitsPerSecond
        : DEFAULT_AUDIO_BITS_PER_SECOND;
    const audioConstraints = options.audioConstraints ?? {
      channelCount: 1,
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    };

    return new Promise((resolve, reject) => {
      const session = {
        stream: null,
        recorder: null,
        chunks: [],
        mimeType: '',
        startedAt: 0,
        fallbackStartedAt: 0,
        stopRequestedAt: 0,
        emittedRecordingState: false,
        stopRequested: false,
        cancelRequested: false,
        stoppedByTimeout: false,
        settled: false,
        maxDurationTimerId: null,
        tickTimerId: null,
        stopTimerId: null,
        stopTimeoutMs,
        cleanup: () => {},
        finalizeChunks: null,
        fail: null,
      };

      // Lock immediately before async permission/getUserMedia awaits.
      this.activeSession = session;

      const clearTimers = () => {
        if (session.maxDurationTimerId !== null) {
          clearTimeout(session.maxDurationTimerId);
          session.maxDurationTimerId = null;
        }
        if (session.tickTimerId !== null) {
          clearInterval(session.tickTimerId);
          session.tickTimerId = null;
        }
        if (session.stopTimerId !== null) {
          clearTimeout(session.stopTimerId);
          session.stopTimerId = null;
        }
      };

      const finish = (err, payload) => {
        if (session.settled) {
          return;
        }
        session.settled = true;
        clearTimers();
        session.cleanup();
        session.chunks = [];
        stopMediaStreamTracks(session.stream);
        session.stream = null;
        session.recorder = null;

        if (this.activeSession === session) {
          this.activeSession = null;
        }

        if (err) {
          options.onStateChange?.(err.code === VOICE_ERROR_CODES.CANCELLED ? 'cancelled' : 'error');
          options.onError?.(err);
          reject(err);
          return;
        }

        options.onStateChange?.('stopped');
        resolve(payload);
      };

      const finalizeChunks = () => {
        if (session.settled) {
          return;
        }
        if (session.cancelRequested) {
          session.chunks = [];
          finish(new VoiceError(VOICE_ERROR_CODES.CANCELLED, 'Audio recording was cancelled.'), null);
          return;
        }

        const BlobCtor = this.env.Blob;
        const resolvedMime =
          session.mimeType ||
          session.recorder?.mimeType ||
          session.chunks.find((c) => c?.type)?.type ||
          'audio/webm';
        const blob = new BlobCtor(session.chunks, { type: resolvedMime });
        session.chunks = [];

        if (!blob || blob.size < minBytes) {
          finish(
            new VoiceError(
              VOICE_ERROR_CODES.EMPTY_RECORDING,
              'Recorded audio was empty. Please speak into the microphone or type your question.',
              { nativeError: 'empty-blob' }
            ),
            null
          );
          return;
        }

        const effectiveStart = session.startedAt > 0 ? session.startedAt : session.fallbackStartedAt;
        const effectiveEnd = session.stopRequestedAt > 0 ? session.stopRequestedAt : Date.now();
        const durationMs = effectiveStart > 0 ? Math.max(0, effectiveEnd - effectiveStart) : 0;

        if (minDurationMs > 0 && durationMs < minDurationMs) {
          finish(
            new VoiceError(
              VOICE_ERROR_CODES.EMPTY_RECORDING,
              `Recording was too short (${durationMs} ms; minimum ${minDurationMs} ms required). Please speak longer or type your question.`,
              { nativeError: 'below-min-duration' }
            ),
            null
          );
          return;
        }

        const ext = getFileExtensionForMimeType(resolvedMime);

        finish(null, {
          blob,
          mimeType: resolvedMime,
          fileName: `fintrix-query.${ext}`,
          durationMs,
          sizeBytes: blob.size,
          stoppedByTimeout: session.stoppedByTimeout,
          // Non-empty audio bytes do NOT prove speech was spoken; ASR must verify speech content.
          speechDetected: null,
        });
      };

      session.finalizeChunks = finalizeChunks;
      session.fail = (err) => finish(err, null);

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
        if (session.recorder) {
          session.recorder.ondataavailable = null;
          session.recorder.onerror = null;
          session.recorder.onstop = null;
          session.recorder.onstart = null;
        }
      };

      options.onStateChange?.('requesting-permission');

      Promise.resolve()
        .then(() => getMicrophonePermissionState(this.env))
        .then((permissionState) => {
          if (session.settled) {
            return null;
          }
          if (session.cancelRequested || session.stopRequested) {
            finalizeChunks();
            return null;
          }
          if (permissionState === 'denied') {
            finish(
              new VoiceError(
                VOICE_ERROR_CODES.PERMISSION_DENIED,
                'Microphone permission is denied. Please enable it in browser settings or type your question.',
                { nativeError: 'permission-denied' }
              ),
              null
            );
            return null;
          }
          return this.env.navigator.mediaDevices.getUserMedia({ audio: audioConstraints });
        })
        .then((stream) => {
          if (!stream) {
            return;
          }
          if (session.settled) {
            // If session was already cancelled/stopped while getUserMedia was pending, release tracks immediately.
            stopMediaStreamTracks(stream);
            return;
          }
          session.stream = stream;

          if (session.cancelRequested || session.stopRequested) {
            finalizeChunks();
            return;
          }

          const selectedMime = selectSupportedAudioMimeType(preferredMimeTypes, this.env);
          const RecorderCtor = this.env.MediaRecorder;
          const recorderOptions = {};
          if (selectedMime) {
            recorderOptions.mimeType = selectedMime;
          }
          if (audioBitsPerSecond) {
            recorderOptions.audioBitsPerSecond = audioBitsPerSecond;
          }

          let recorder;
          try {
            recorder = new RecorderCtor(stream, recorderOptions);
          } catch (cause) {
            // Retry without optional bitrate/mime options if constructor rejects options object.
            try {
              recorder = new RecorderCtor(stream);
            } catch (fallbackCause) {
              finish(
                new VoiceError(
                  VOICE_ERROR_CODES.AUDIO_CAPTURE_ERROR,
                  'Unable to initialize audio recorder in this browser. Please type your question.',
                  { cause: fallbackCause || cause }
                ),
                null
              );
              return;
            }
          }

          session.recorder = recorder;
          session.mimeType = recorder.mimeType || selectedMime || '';

          recorder.ondataavailable = (event) => {
            if (session.settled || session.cancelRequested) {
              return;
            }
            if (event?.data && event.data.size > 0) {
              session.chunks.push(event.data);
            }
          };

          recorder.onerror = (event) => {
            if (session.settled) {
              return;
            }
            const errCause = event?.error || event;
            const errName = errCause?.name || 'MediaRecorderError';
            finish(
              new VoiceError(
                VOICE_ERROR_CODES.AUDIO_CAPTURE_ERROR,
                `Audio recording failed (${errName}). Please try again or type your question.`,
                { nativeError: errName, cause: errCause }
              ),
              null
            );
          };

          recorder.onstop = () => {
            finalizeChunks();
          };

          recorder.onstart = () => {
            if (session.settled) {
              return;
            }
            session.startedAt = Date.now();
            if (!session.emittedRecordingState) {
              session.emittedRecordingState = true;
              options.onStateChange?.('recording');
            }
          };

          try {
            session.fallbackStartedAt = Date.now();
            if (typeof options.timesliceMs === 'number' && options.timesliceMs > 0) {
              recorder.start(options.timesliceMs);
            } else {
              recorder.start();
            }
            if (recorder.state === 'recording' && !session.emittedRecordingState) {
              session.emittedRecordingState = true;
              options.onStateChange?.('recording');
            }
          } catch (cause) {
            finish(
              new VoiceError(
                VOICE_ERROR_CODES.AUDIO_CAPTURE_ERROR,
                'Could not start audio recording. Please type your question instead.',
                { cause }
              ),
              null
            );
            return;
          }

          if (typeof options.onDurationTick === 'function') {
            session.tickTimerId = setInterval(() => {
              const effectiveStart = session.startedAt > 0 ? session.startedAt : session.fallbackStartedAt;
              if (!session.settled && effectiveStart > 0) {
                options.onDurationTick(Math.max(0, Date.now() - effectiveStart));
              }
            }, 250);
          }

          session.maxDurationTimerId = setTimeout(() => {
            if (!session.settled && !session.stopRequested && !session.cancelRequested) {
              session.stoppedByTimeout = true;
              this.stop();
            }
          }, maxDurationMs);
        })
        .catch((cause) => {
          if (session.settled) {
            return;
          }
          finish(mapGetUserMediaError(cause), null);
        });
    });
  }

  /**
   * Stop active recording and resolve with the captured audio Blob.
   *
   * @returns {boolean}
   */
  stop() {
    const session = this.activeSession;
    if (!session || session.settled) {
      return false;
    }
    session.stopRequested = true;
    if (session.stopRequestedAt === 0) {
      session.stopRequestedAt = Date.now();
    }
    if (session.tickTimerId !== null) {
      clearInterval(session.tickTimerId);
      session.tickTimerId = null;
    }

    if (!session.recorder) {
      session.finalizeChunks?.();
      return true;
    }

    try {
      if (session.recorder.state !== 'inactive') {
        session.recorder.stop();
      } else {
        session.finalizeChunks?.();
        return true;
      }
    } catch {
      session.finalizeChunks?.();
      return true;
    }

    if (!session.settled && session.stopTimerId === null) {
      session.stopTimerId = setTimeout(() => {
        session.stopTimerId = null;
        session.finalizeChunks?.();
      }, session.stopTimeoutMs);
    }
    return true;
  }

  /**
   * Cancel active recording, discard chunks, release mic tracks, and reject with CANCELLED.
   *
   * @returns {boolean}
   */
  cancel() {
    const session = this.activeSession;
    if (!session || session.settled || session.cancelRequested) {
      return false;
    }
    session.cancelRequested = true;
    session.chunks = [];

    if (!session.recorder) {
      session.finalizeChunks?.();
      return true;
    }

    try {
      if (session.recorder.state !== 'inactive') {
        session.recorder.stop();
      } else {
        session.finalizeChunks?.();
        return true;
      }
    } catch {
      session.finalizeChunks?.();
      return true;
    }

    if (!session.settled && session.stopTimerId === null) {
      session.stopTimerId = setTimeout(() => {
        session.stopTimerId = null;
        session.finalizeChunks?.();
      }, session.stopTimeoutMs);
    }
    return true;
  }
}

export const defaultAudioRecorder = new BrowserAudioRecorder();

/**
 * Start capturing microphone audio using the default recorder instance.
 *
 * @param {Parameters<BrowserAudioRecorder['record']>[0]} [options]
 */
export async function recordAudio(options = {}) {
  return defaultAudioRecorder.record(options);
}

/**
 * Stop active audio recording and return the captured audio via `recordAudio`.
 *
 * @returns {boolean}
 */
export function stopRecording() {
  return defaultAudioRecorder.stop();
}

/**
 * Cancel active audio recording, release mic tracks, and discard captured audio.
 *
 * @returns {boolean}
 */
export function cancelRecording() {
  return defaultAudioRecorder.cancel();
}
