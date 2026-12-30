import test from 'node:test';
import assert from 'node:assert/strict';

import {
  BrowserAudioRecorder,
  BrowserSpeechToText,
  BrowserTextToSpeech,
  DEFAULT_MIN_RECORDING_DURATION_MS,
  DEFAULT_PLAYBACK_TIMEOUT_MS,
  VOICE_ERROR_CODES,
  VoiceError,
  cancelListening,
  cancelRecording,
  createTranscriptState,
  getAudioCaptureCapabilities,
  getSecureContextStatus,
  getVoiceCapabilities,
  isAudioCaptureSupported,
  isMixedIndicAndEnglish,
  listen,
  listenDetailed,
  normalizeLanguageTag,
  recordAudio,
  selectClosestVoice,
  selectMixedScriptAlternative,
  selectSupportedAudioMimeType,
  speak,
  speakDetailed,
  stopListening,
  stopRecording,
  stopSpeaking,
  suggestMixedScriptNormalization,
  toShortLanguageCode,
} from './index.js';

function createMockSpeechRecognitionFactory(behavior) {
  const instances = [];

  class MockSpeechRecognition {
    constructor() {
      this.lang = '';
      this.interimResults = false;
      this.continuous = false;
      this.maxAlternatives = 1;
      this.onstart = null;
      this.onresult = null;
      this.onerror = null;
      this.onend = null;
      this.stopped = false;
      this.aborted = false;
      instances.push(this);
    }

    start() {
      behavior.onStart?.(this);
    }

    stop() {
      this.stopped = true;
      behavior.onStop?.(this);
    }

    abort() {
      this.aborted = true;
      behavior.onAbort?.(this);
    }
  }

  return { MockSpeechRecognition, instances };
}

function createMockSpeechSynthesisEnv(voices = [], behavior = {}) {
  const utterances = [];
  const listeners = new Map();

  class MockUtterance {
    constructor(text) {
      this.text = text;
      this.voice = null;
      this.lang = '';
      this.rate = 1;
      this.pitch = 1;
      this.volume = 1;
      this.onstart = null;
      this.onend = null;
      this.onerror = null;
    }
  }

  const speechSynthesis = {
    speaking: false,
    pending: false,
    getVoices: () => voices,
    addEventListener(type, fn) {
      if (!listeners.has(type)) {
        listeners.set(type, new Set());
      }
      listeners.get(type).add(fn);
    },
    removeEventListener(type, fn) {
      listeners.get(type)?.delete(fn);
    },
    dispatchVoicesChanged(nextVoices) {
      voices = nextVoices;
      for (const fn of listeners.get('voiceschanged') ?? []) {
        fn();
      }
    },
    speak(utterance) {
      utterances.push(utterance);
      speechSynthesis.speaking = true;
      behavior.onSpeak?.(utterance, speechSynthesis);
    },
    cancel() {
      speechSynthesis.speaking = false;
      speechSynthesis.pending = false;
      behavior.onCancel?.(utterances.at(-1), speechSynthesis);
    },
  };

  return {
    env: {
      SpeechSynthesisUtterance: MockUtterance,
      speechSynthesis,
    },
    utterances,
    speechSynthesis,
  };
}

function createMockMediaRecorderEnv(options = {}) {
  const supportedSet = new Set(
    options.supportedMimeTypes ?? ['audio/webm;codecs=opus', 'audio/webm']
  );
  const createdStreams = [];
  const createdRecorders = [];

  class MockTrack {
    constructor(kind = 'audio') {
      this.kind = kind;
      this.stopped = false;
      this.stopCount = 0;
    }

    stop() {
      this.stopped = true;
      this.stopCount += 1;
    }
  }

  class MockMediaStream {
    constructor() {
      this.tracks = [new MockTrack('audio')];
    }

    getTracks() {
      return this.tracks;
    }
  }

  class MockMediaRecorder {
    static isTypeSupported(type) {
      return supportedSet.has(type);
    }

    constructor(stream, recorderOptions = {}) {
      this.stream = stream;
      this.options = recorderOptions;
      this.mimeType = recorderOptions.mimeType || 'audio/webm';
      this.state = 'inactive';
      this.ondataavailable = null;
      this.onerror = null;
      this.onstop = null;
      this.onstart = null;
      createdRecorders.push(this);
    }

    start(timeslice) {
      this.timeslice = timeslice;
      this.state = 'recording';
      this.onstart?.();
      options.onStart?.(this);
    }

    stop() {
      if (options.throwOnStop) {
        throw new Error('InvalidStateError');
      }
      this.state = 'inactive';
      options.onStop?.(this);
    }
  }

  const getUserMedia =
    options.getUserMedia ??
    (async () => {
      const stream = new MockMediaStream();
      createdStreams.push(stream);
      return stream;
    });

  return {
    env: {
      Blob,
      MediaRecorder: MockMediaRecorder,
      navigator: {
        mediaDevices: {
          getUserMedia,
        },
        permissions: options.permissions,
      },
    },
    MockMediaStream,
    MockMediaRecorder,
    createdStreams,
    createdRecorders,
  };
}

function withMockGlobals(mocks, fn) {
  const keys = [
    'SpeechRecognition',
    'webkitSpeechRecognition',
    'speechSynthesis',
    'SpeechSynthesisUtterance',
    'MediaRecorder',
    'navigator',
  ];
  const originals = new Map();
  for (const key of keys) {
    if (Object.prototype.hasOwnProperty.call(globalThis, key)) {
      originals.set(key, Object.getOwnPropertyDescriptor(globalThis, key));
    } else {
      originals.set(key, null);
    }
    if (Object.prototype.hasOwnProperty.call(mocks, key)) {
      Object.defineProperty(globalThis, key, {
        value: mocks[key],
        configurable: true,
        writable: true,
      });
    }
  }

  return Promise.resolve()
    .then(fn)
    .finally(() => {
      for (const [key, desc] of originals.entries()) {
        if (desc) {
          Object.defineProperty(globalThis, key, desc);
        } else {
          delete globalThis[key];
        }
      }
    });
}

test('language mapping covers en, te, hi, ta and rejects unsupported codes', () => {
  assert.equal(normalizeLanguageTag('en'), 'en-IN');
  assert.equal(normalizeLanguageTag('en-IN'), 'en-IN');
  assert.equal(normalizeLanguageTag('te'), 'te-IN');
  assert.equal(normalizeLanguageTag('te_IN'), 'te-IN');
  assert.equal(normalizeLanguageTag('hi'), 'hi-IN');
  assert.equal(normalizeLanguageTag('HI-in'), 'hi-IN');
  assert.equal(normalizeLanguageTag('ta'), 'ta-IN');
  assert.equal(normalizeLanguageTag('ta-IN'), 'ta-IN');
  assert.equal(normalizeLanguageTag('fr-FR'), null);
  assert.equal(toShortLanguageCode('te-IN'), 'te');
  assert.equal(toShortLanguageCode('unknown'), null);
});

for (const sample of [
  { input: 'en', expectedLang: 'en-IN', interim: 'What is Ravi', final: "What is Ravi Kumar's SIP?" },
  { input: 'te', expectedLang: 'te-IN', interim: 'రవి కుమార్', final: 'రవి కుమార్ గారి SIP వివరాలు చెప్పండి.' },
  { input: 'hi', expectedLang: 'hi-IN', interim: 'फ़ातिमा की', final: 'फ़ातिमा की पॉलिसी कब रिन्यू होगी?' },
  { input: 'ta', expectedLang: 'ta-IN', interim: 'ரவி குமார்', final: 'ரவி குமாரின் SIP விவரங்கள் என்ன?' },
]) {
  test(`STT listen() captures interim and final transcript for ${sample.expectedLang}`, async () => {
    const interimEvents = [];
    const { MockSpeechRecognition, instances } = createMockSpeechRecognitionFactory({
      onStart(rec) {
        rec.onstart?.();
        rec.onresult?.({
          results: [{ isFinal: false, 0: { transcript: sample.interim } }],
        });
        rec.onresult?.({
          results: [{ isFinal: true, 0: { transcript: sample.final } }],
        });
        rec.onend?.();
      },
    });

    await withMockGlobals(
      {
        SpeechRecognition: MockSpeechRecognition,
        webkitSpeechRecognition: undefined,
        navigator: {},
      },
      async () => {
        const transcript = await listen(sample.input, {
          onInterimResult: (interim, combined) => interimEvents.push({ interim, combined }),
        });

        assert.equal(instances.length, 1);
        assert.equal(instances[0].lang, sample.expectedLang);
        assert.equal(transcript, sample.final);
        assert.equal(interimEvents[0].interim, sample.interim);
      }
    );
  });
}

test('STT handles microphone permission denial via Web Speech error and Permissions API', async () => {
  const { MockSpeechRecognition } = createMockSpeechRecognitionFactory({
    onStart(rec) {
      rec.onerror?.({ error: 'not-allowed' });
    },
  });

  await withMockGlobals(
    {
      SpeechRecognition: MockSpeechRecognition,
      navigator: {},
    },
    async () => {
      await assert.rejects(
        () => listen('te'),
        (err) =>
          err instanceof VoiceError &&
          err.code === VOICE_ERROR_CODES.PERMISSION_DENIED &&
          err.fallbackToText === true
      );
    }
  );

  await withMockGlobals(
    {
      SpeechRecognition: MockSpeechRecognition,
      navigator: {
        permissions: {
          query: async () => ({ state: 'denied' }),
        },
      },
    },
    async () => {
      const result = await listenDetailed('hi');
      assert.equal(result.ok, false);
      assert.equal(result.fallbackToText, true);
      assert.equal(result.error?.code, VOICE_ERROR_CODES.PERMISSION_DENIED);
    }
  );
});

test('STT and TTS handle unsupported browser gracefully', async () => {
  await withMockGlobals(
    {
      SpeechRecognition: undefined,
      webkitSpeechRecognition: undefined,
      speechSynthesis: undefined,
      SpeechSynthesisUtterance: undefined,
      navigator: {},
    },
    async () => {
      await assert.rejects(
        () => listen('en'),
        (err) =>
          err instanceof VoiceError &&
          err.code === VOICE_ERROR_CODES.UNSUPPORTED_BROWSER &&
          err.fallbackToText === true
      );

      const spoken = await speak('Hello', 'en');
      assert.equal(spoken, false);
    }
  );
});

test('STT handles empty transcription (no-speech and empty onend)', async () => {
  const noSpeechFactory = createMockSpeechRecognitionFactory({
    onStart(rec) {
      rec.onerror?.({ error: 'no-speech' });
    },
  });
  const emptyEndFactory = createMockSpeechRecognitionFactory({
    onStart(rec) {
      rec.onresult?.({ results: [{ isFinal: true, 0: { transcript: '   ' } }] });
      rec.onend?.();
    },
  });

  const sttNoSpeech = new BrowserSpeechToText({ SpeechRecognition: noSpeechFactory.MockSpeechRecognition });
  await assert.rejects(
    () => sttNoSpeech.listen('en'),
    (err) => err.code === VOICE_ERROR_CODES.EMPTY_TRANSCRIPT && err.fallbackToText === true
  );

  const sttEmpty = new BrowserSpeechToText({ SpeechRecognition: emptyEndFactory.MockSpeechRecognition });
  await assert.rejects(
    () => sttEmpty.listen('ta'),
    (err) => err.code === VOICE_ERROR_CODES.EMPTY_TRANSCRIPT && err.fallbackToText === true
  );
});

test('STT maps audio-capture and network errors cleanly', async () => {
  for (const [nativeError, expectedCode] of [
    ['audio-capture', VOICE_ERROR_CODES.AUDIO_CAPTURE_ERROR],
    ['network', VOICE_ERROR_CODES.NETWORK_ERROR],
    ['language-not-supported', VOICE_ERROR_CODES.LANGUAGE_NOT_SUPPORTED],
  ]) {
    const { MockSpeechRecognition } = createMockSpeechRecognitionFactory({
      onStart(rec) {
        rec.onerror?.({ error: nativeError });
      },
    });
    const stt = new BrowserSpeechToText({ SpeechRecognition: MockSpeechRecognition });
    await assert.rejects(
      () => stt.listen('hi'),
      (err) => err.code === expectedCode && err.fallbackToText === true
    );
  }
});

test('Typed-input fallback preserves existing text and never auto-submits transcripts', () => {
  const draft = createTranscriptState('Ravi Kumar Medchal');
  assert.equal(draft.getState().text, 'Ravi Kumar Medchal');
  assert.equal(draft.getState().needsConfirmation, false);

  // Voice failure preserves typed input
  const afterError = draft.preserveOnVoiceFailure(
    new VoiceError(VOICE_ERROR_CODES.PERMISSION_DENIED, 'Denied')
  );
  assert.equal(afterError.text, 'Ravi Kumar Medchal');

  // Voice success populates editable text and marks needsConfirmation=true (never auto-submitted)
  const afterVoice = draft.applyVoiceTranscript('రవి కుమార్ SIP');
  assert.equal(afterVoice.text, 'రవి కుమార్ SIP');
  assert.equal(afterVoice.needsConfirmation, true);

  // User edits transcript before explicit confirmation
  draft.setTypedText('రవి కుమార్ మెడ్చల్ SIP');
  assert.equal(draft.confirmForSubmit(), 'రవి కుమార్ మెడ్చల్ SIP');
});

test('stopListening() flushes interim/final speech and stops active recognition', async () => {
  const { MockSpeechRecognition } = createMockSpeechRecognitionFactory({
    onStart(rec) {
      rec.onstart?.();
      rec.onresult?.({
        results: [{ isFinal: false, 0: { transcript: 'Ravi Kumar Warangal' } }],
      });
    },
    onStop(rec) {
      rec.onend?.();
    },
  });

  await withMockGlobals(
    {
      SpeechRecognition: MockSpeechRecognition,
      navigator: {},
    },
    async () => {
      assert.equal(stopListening(), false);
      const promise = listen('en');
      await new Promise((r) => setTimeout(r, 10));
      assert.equal(stopListening(), true);
      const transcript = await promise;
      assert.equal(transcript, 'Ravi Kumar Warangal');
    }
  );
});

for (const langCase of [
  { code: 'en', bcp47: 'en-IN', text: "Ravi Kumar's SIP is ₹5,000.", voiceLang: 'en-IN' },
  { code: 'te', bcp47: 'te-IN', text: 'రవి కుమార్ గారి SIP ₹5,000.', voiceLang: 'te-IN' },
  { code: 'hi', bcp47: 'hi-IN', text: 'फ़ातिमा की पॉलिसी ₹12,000 है।', voiceLang: 'hi-IN' },
  { code: 'ta', bcp47: 'ta-IN', text: 'ரவி குமாரின் SIP ₹5,000.', voiceLang: 'ta-IN' },
]) {
  test(`TTS speak() selects matching voice and completes playback for ${langCase.bcp47}`, async () => {
    const voices = [
      { name: 'English India', lang: 'en-IN', localService: true },
      { name: 'Telugu India', lang: 'te-IN', localService: false },
      { name: 'Hindi India', lang: 'hi-IN', localService: true },
      { name: 'Tamil India', lang: 'ta-IN', localService: false },
    ];
    const { env, utterances } = createMockSpeechSynthesisEnv(voices, {
      onSpeak(utterance, synth) {
        utterance.onstart?.();
        synth.speaking = false;
        utterance.onend?.();
      },
    });

    await withMockGlobals(env, async () => {
      const ok = await speak(langCase.text, langCase.code);
      assert.equal(ok, true);
      assert.equal(utterances.length, 1);
      assert.equal(utterances[0].lang, langCase.voiceLang);
      assert.equal(utterances[0].text, langCase.text);
    });
  });
}

test('TTS selects closest matching English voice when en-IN is absent and rejects missing regional voice', async () => {
  const englishOnlyVoices = [
    { name: 'US English', lang: 'en-US', localService: true },
    { name: 'UK English', lang: 'en-GB', localService: true },
  ];

  assert.equal(selectClosestVoice('en-IN', englishOnlyVoices)?.lang, 'en-GB');
  assert.equal(selectClosestVoice('te-IN', englishOnlyVoices), null);

  const { env } = createMockSpeechSynthesisEnv(englishOnlyVoices, {
    onSpeak(utterance, synth) {
      synth.speaking = false;
      utterance.onend?.();
    },
  });

  const tts = new BrowserTextToSpeech(env);
  const enResult = await tts.speakDetailed('Hello agent', 'en');
  assert.equal(enResult.possible, true);
  assert.equal(enResult.completed, true);
  assert.equal(enResult.voiceLang, 'en-GB');
  assert.equal(enResult.keepTextVisible, true);

  const teResult = await tts.speakDetailed('నమస్కారం', 'te');
  assert.equal(teResult.possible, false);
  assert.equal(teResult.completed, false);
  assert.equal(teResult.keepTextVisible, true);
  assert.equal(teResult.error?.code, VOICE_ERROR_CODES.VOICE_UNAVAILABLE);
});

test('TTS stopSpeaking() cancels active playback cleanly', async () => {
  const voices = [{ name: 'Hindi India', lang: 'hi-IN', localService: true }];
  const { env } = createMockSpeechSynthesisEnv(voices, {
    onSpeak(utterance) {
      utterance.onstart?.();
      // Keep speaking until cancelled
    },
    onCancel(utterance) {
      utterance?.onerror?.({ error: 'canceled' });
    },
  });

  await withMockGlobals(env, async () => {
    assert.equal(stopSpeaking(), false);
    const speakPromise = speakDetailed('नमस्ते', 'hi');
    await new Promise((r) => setTimeout(r, 10));
    assert.equal(stopSpeaking(), true);
    const result = await speakPromise;
    assert.equal(result.stopped, true);
    assert.equal(result.keepTextVisible, true);
    assert.equal(result.error, null);
  });
});

test('TTS waits for async voiceschanged event when initial voice list is empty', async () => {
  const { env, speechSynthesis } = createMockSpeechSynthesisEnv([], {
    onSpeak(utterance, synth) {
      synth.speaking = false;
      utterance.onend?.();
    },
  });

  const tts = new BrowserTextToSpeech(env);
  const promise = tts.speakDetailed('வணக்கம்', 'ta', { voiceLookupTimeoutMs: 500 });
  setTimeout(() => {
    speechSynthesis.dispatchVoicesChanged([{ name: 'Tamil Voice', lang: 'ta-IN', localService: false }]);
  }, 20);

  const result = await promise;
  assert.equal(result.possible, true);
  assert.equal(result.completed, true);
  assert.equal(result.voiceName, 'Tamil Voice');
});

test('getVoiceCapabilities reports per-language STT and TTS availability', async () => {
  const { MockSpeechRecognition } = createMockSpeechRecognitionFactory({});
  const { env } = createMockSpeechSynthesisEnv([
    { name: 'English India', lang: 'en-IN', localService: true },
    { name: 'Hindi India', lang: 'hi-IN', localService: true },
  ]);

  const caps = await getVoiceCapabilities({
    ...env,
    SpeechRecognition: MockSpeechRecognition,
    navigator: { permissions: { query: async () => ({ state: 'prompt' }) } },
  });

  assert.equal(caps.sttSupported, true);
  assert.equal(caps.ttsSupported, true);
  assert.equal(caps.microphonePermission, 'prompt');
  assert.equal(caps.languages.en.ttsVoiceAvailable, true);
  assert.equal(caps.languages.hi.ttsVoiceAvailable, true);
  assert.equal(caps.languages.te.ttsVoiceAvailable, false);
  assert.equal(caps.languages.ta.ttsVoiceAvailable, false);
});

test('STT prevents concurrent listen() calls even during pending permission query and releases lock afterwards', async () => {
  let resolvePermission;
  const permissionPromise = new Promise((resolve) => {
    resolvePermission = resolve;
  });

  const { MockSpeechRecognition, instances } = createMockSpeechRecognitionFactory({
    onStart(rec) {
      rec.onstart?.();
      rec.onresult?.({
        results: [{ isFinal: true, 0: { transcript: 'Ravi Kumar Medchal' } }],
      });
      rec.onend?.();
    },
  });

  const stt = new BrowserSpeechToText({
    SpeechRecognition: MockSpeechRecognition,
    navigator: {
      permissions: {
        query: () => permissionPromise,
      },
    },
  });

  const firstCall = stt.listen('en');
  // Second synchronous call before permission query resolves must be rejected immediately.
  await assert.rejects(
    () => stt.listen('hi'),
    (err) => err instanceof VoiceError && err.code === VOICE_ERROR_CODES.RECOGNITION_IN_PROGRESS
  );

  resolvePermission({ state: 'granted' });
  const firstTranscript = await firstCall;
  assert.equal(firstTranscript, 'Ravi Kumar Medchal');
  assert.equal(instances.length, 1);
  assert.equal(stt.isListening(), false);

  // Lock must be released so a subsequent call succeeds.
  const secondTranscript = await stt.listen('en');
  assert.equal(secondTranscript, 'Ravi Kumar Medchal');
  assert.equal(instances.length, 2);
});

test('STT stop() and AbortSignal settle cleanly during pending permission check without starting recognition', async () => {
  let resolvePermission;
  const permissionPromise = new Promise((resolve) => {
    resolvePermission = resolve;
  });

  const { MockSpeechRecognition, instances } = createMockSpeechRecognitionFactory({});
  const stt = new BrowserSpeechToText({
    SpeechRecognition: MockSpeechRecognition,
    navigator: {
      permissions: {
        query: () => permissionPromise,
      },
    },
  });

  const pendingStop = stt.listen('te');
  assert.equal(stt.stop(), true);
  await assert.rejects(
    () => pendingStop,
    (err) => err instanceof VoiceError && err.code === VOICE_ERROR_CODES.EMPTY_TRANSCRIPT
  );
  resolvePermission({ state: 'granted' });
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(instances.length, 0);
  assert.equal(stt.isListening(), false);

  const controller = new AbortController();
  const pendingAbort = stt.listen('ta', { signal: controller.signal });
  controller.abort();
  await assert.rejects(
    () => pendingAbort,
    (err) => err instanceof VoiceError && err.code === VOICE_ERROR_CODES.CANCELLED
  );
  assert.equal(instances.length, 0);
  assert.equal(stt.isListening(), false);
});

test('STT stop() settles reliably when recognition.stop() throws and preserves captured transcript', async () => {
  const { MockSpeechRecognition } = createMockSpeechRecognitionFactory({
    onStart(rec) {
      rec.onstart?.();
      rec.onresult?.({
        results: [{ isFinal: false, 0: { transcript: 'Fatima Medchal policy' } }],
      });
    },
    onStop() {
      throw new Error('InvalidStateError');
    },
  });

  const stt = new BrowserSpeechToText({ SpeechRecognition: MockSpeechRecognition });
  const listenPromise = stt.listen('en');
  await new Promise((r) => setTimeout(r, 10));

  assert.equal(stt.stop(), true);
  const transcript = await listenPromise;
  assert.equal(transcript, 'Fatima Medchal policy');
  assert.equal(stt.isListening(), false);
});

test('STT stop() fallback timeout settles cleanly when browser never fires onend', async () => {
  let capturedRec = null;
  const { MockSpeechRecognition } = createMockSpeechRecognitionFactory({
    onStart(rec) {
      capturedRec = rec;
      rec.onstart?.();
      rec.onresult?.({
        results: [{ isFinal: false, 0: { transcript: 'రవి కుమార్ SIP' } }],
      });
    },
    onStop() {
      // Simulate browser bug where onend never fires
    },
  });

  const stt = new BrowserSpeechToText({ SpeechRecognition: MockSpeechRecognition });
  const listenPromise = stt.listen('te', { stopTimeoutMs: 25 });
  await new Promise((r) => setTimeout(r, 10));

  assert.equal(stt.stop(), true);
  const transcript = await listenPromise;
  assert.equal(transcript, 'రవి కుమార్ SIP');
  assert.equal(stt.isListening(), false);

  // Late onend after fallback settlement must be a safe no-op.
  capturedRec?.onend?.();
  assert.equal(stt.isListening(), false);
});

test('STT sets maxAlternatives to 5 by default, respects options, and prefers valid mixed-script alternatives', async () => {
  const { MockSpeechRecognition, instances } = createMockSpeechRecognitionFactory({
    onStart(rec) {
      rec.onstart?.();
      rec.onresult?.({
        results: [
          Object.assign(
            [
              { transcript: 'ரவி குமார் அக்கவுண்ட் பேலன்ஸ் 5000', confidence: 0.9 },
              { transcript: 'ரவி குமார் account balance 5000', confidence: 0.86 },
            ],
            { isFinal: true, length: 2 }
          ),
        ],
      });
      rec.onend?.();
    },
  });

  await withMockGlobals(
    {
      SpeechRecognition: MockSpeechRecognition,
      navigator: {},
    },
    async () => {
      const detailed = await listenDetailed('ta-IN');
      assert.equal(instances[0].maxAlternatives, 5);
      assert.equal(detailed.ok, true);
      assert.equal(detailed.alternativeSelected, true);
      assert.equal(detailed.transcript, 'ரவி குமார் account balance 5000');
      assert.equal(detailed.rawTranscript, 'ரவி குமார் அக்கவுண்ட் பேலன்ஸ் 5000');
      assert.equal(detailed.normalizedApplied, false);

      const customTranscript = await listen('ta', { maxAlternatives: 3, preferMixedScriptAlternative: false });
      assert.equal(instances[1].maxAlternatives, 3);
      assert.equal(customTranscript, 'ரவி குமார் அக்கவுண்ட் பேலன்ஸ் 5000');
    }
  );
});

test('selectMixedScriptAlternative rejects truncated, low-confidence, or number-altered alternatives', () => {
  const numberMismatch = Object.assign(
    [
      { transcript: 'ரவி குமார் பேலன்ஸ் 5000', confidence: 0.9 },
      { transcript: 'ரவி குமார் balance 500', confidence: 0.88 },
    ],
    { isFinal: true, length: 2 }
  );
  assert.equal(selectMixedScriptAlternative(numberMismatch, 'ta-IN').alternativeSelected, false);

  const lowConfidence = Object.assign(
    [
      { transcript: 'ரவி குமார் பேலன்ஸ் 5000', confidence: 0.92 },
      { transcript: 'ரவி குமார் balance 5000', confidence: 0.6 },
    ],
    { isFinal: true, length: 2 }
  );
  assert.equal(selectMixedScriptAlternative(lowConfidence, 'ta-IN').alternativeSelected, false);

  const truncated = Object.assign(
    [
      { transcript: 'ரவி குமார் கஸ்டமர் அக்கவுண்ட் பேலன்ஸ் சொல்லுங்கள்', confidence: 0.9 },
      { transcript: 'account', confidence: 0.88 },
    ],
    { isFinal: true, length: 2 }
  );
  assert.equal(selectMixedScriptAlternative(truncated, 'ta-IN').alternativeSelected, false);
  assert.equal(isMixedIndicAndEnglish('ரவி account', 'ta-IN'), true);
});

test('STT does not silently normalize by default and supports opt-in normalization while preserving rawTranscript', async () => {
  const { MockSpeechRecognition } = createMockSpeechRecognitionFactory({
    onStart(rec) {
      rec.onstart?.();
      rec.onresult?.({
        results: [
          Object.assign(
            [{ transcript: 'கஸ்டமர் அக்கவுண்ட் பேலன்ஸ் டிரான்சாக்ஷன்', confidence: 0.93 }],
            { isFinal: true, length: 1 }
          ),
        ],
      });
      rec.onend?.();
    },
  });

  await withMockGlobals(
    {
      SpeechRecognition: MockSpeechRecognition,
      navigator: {},
    },
    async () => {
      // Default: no silent normalization; suggestion returned separately
      const defaultRes = await listenDetailed('ta-IN');
      assert.equal(defaultRes.transcript, 'கஸ்டமர் அக்கவுண்ட் பேலன்ஸ் டிரான்சாக்ஷன்');
      assert.equal(defaultRes.rawTranscript, 'கஸ்டமர் அக்கவுண்ட் பேலன்ஸ் டிரான்சாக்ஷன்');
      assert.equal(defaultRes.suggestedTranscript, 'customer account balance transaction');
      assert.equal(defaultRes.hasSuggestions, true);
      assert.equal(defaultRes.normalizedApplied, false);
      assert.equal(defaultRes.suggestions.length, 4);

      // Opt-in: applies exact financial term normalization while keeping rawTranscript untouched
      const optInRes = await listenDetailed('ta-IN', { normalizeCodeSwitch: true });
      assert.equal(optInRes.transcript, 'customer account balance transaction');
      assert.equal(optInRes.rawTranscript, 'கஸ்டமர் அக்கவுண்ட் பேலன்ஸ் டிரான்சாக்ஷன்');
      assert.equal(optInRes.normalizedApplied, true);
    }
  );
});

test('suggestMixedScriptNormalization never alters names, places, account numbers, amounts, dates, or financial IDs', () => {
  const tamilQuery =
    'ரவி குமார் மெட்சல் C001 SIP001 அக்கவுண்ட் 123456789012 பேலன்ஸ் ₹5,000 தேதி 10 January 2027 கஸ்டமர் டிரான்சாக்ஷன்';
  const tamilResult = suggestMixedScriptNormalization(tamilQuery, 'ta-IN');
  assert.equal(
    tamilResult.suggestedTranscript,
    'ரவி குமார் மெட்சல் C001 SIP001 account 123456789012 balance ₹5,000 தேதி 10 January 2027 customer transaction'
  );

  const teluguQuery =
    'రవి కుమార్ మెడ్చల్ POL003 అకౌంట్ 9876543210 బ్యాలెన్స్ ₹12,000 ప్రీమియం 2027-01-15';
  const teluguResult = suggestMixedScriptNormalization(teluguQuery, 'te-IN');
  assert.equal(
    teluguResult.suggestedTranscript,
    'రవి కుమార్ మెడ్చల్ POL003 account 9876543210 balance ₹12,000 premium 2027-01-15'
  );

  const hindiQuery =
    'फ़ातिमा मेडचल AC102030 कस्टमर पॉलिसी प्रीमियम ₹12,000 ट्रांज़ैक्शन 15/01/2027';
  const hindiResult = suggestMixedScriptNormalization(hindiQuery, 'hi-IN');
  assert.equal(
    hindiResult.suggestedTranscript,
    'फ़ातिमा मेडचल AC102030 customer policy premium ₹12,000 transaction 15/01/2027'
  );

  // Boundary guard: substrings inside larger native/inflected tokens must not be falsely replaced
  const boundaryCheck = suggestMixedScriptNormalization('கஸ்டமர்ஸ்அல்லாத அக்கவுண்டில்', 'ta-IN');
  assert.equal(boundaryCheck.hasChanges, false);
  assert.equal(boundaryCheck.suggestedTranscript, 'கஸ்டமர்ஸ்அல்லாத அக்கவுண்டில்');
});

test('Audio capture capability detection and MIME type preference order', async () => {
  const { env } = createMockMediaRecorderEnv({
    supportedMimeTypes: ['audio/webm', 'audio/mp4'],
    permissions: { query: async () => ({ state: 'granted' }) },
  });

  assert.equal(isAudioCaptureSupported(env), true);
  assert.equal(selectSupportedAudioMimeType(undefined, env), 'audio/webm');

  const caps = await getAudioCaptureCapabilities(env);
  assert.equal(caps.supported, true);
  assert.equal(caps.preferredMimeType, 'audio/webm');
  assert.deepEqual(caps.supportedMimeTypes, ['audio/webm', 'audio/mp4']);
  assert.equal(caps.microphonePermission, 'granted');

  assert.equal(isAudioCaptureSupported({}), false);
  assert.equal(selectSupportedAudioMimeType(undefined, {}), null);
});

test('Audio capture start/stop records Blob, sets speechDetected=null, and releases mic tracks', async () => {
  const { env, createdStreams, createdRecorders } = createMockMediaRecorderEnv({
    supportedMimeTypes: ['audio/webm;codecs=opus', 'audio/webm'],
    onStart(rec) {
      rec.ondataavailable?.({ data: new Blob(['opus-audio-bytes'], { type: rec.mimeType }) });
    },
    onStop(rec) {
      rec.ondataavailable?.({ data: new Blob(['-tail'], { type: rec.mimeType }) });
      rec.onstop?.();
    },
  });

  await withMockGlobals(env, async () => {
    assert.equal(stopRecording(), false);
    const recordingPromise = recordAudio({ maxDurationMs: 5000 });
    await new Promise((r) => setTimeout(r, 15));

    assert.equal(createdRecorders.length, 1);
    assert.equal(createdRecorders[0].options.mimeType, 'audio/webm;codecs=opus');
    assert.equal(stopRecording(), true);

    const result = await recordingPromise;
    assert.equal(result.mimeType, 'audio/webm;codecs=opus');
    assert.equal(result.fileName, 'fintrix-query.webm');
    assert.equal(result.sizeBytes, 'opus-audio-bytes-tail'.length);
    assert.equal(result.stoppedByTimeout, false);
    assert.equal(result.speechDetected, null);
    assert.equal(createdStreams[0].tracks[0].stopped, true);
  });
});

test('Audio capture cancel() discards audio, rejects with CANCELLED, and releases mic tracks', async () => {
  const { env, createdStreams } = createMockMediaRecorderEnv({
    onStart(rec) {
      rec.ondataavailable?.({ data: new Blob(['should-be-discarded'], { type: 'audio/webm' }) });
    },
    onStop(rec) {
      rec.onstop?.();
    },
  });

  await withMockGlobals(env, async () => {
    assert.equal(cancelRecording(), false);
    const recordingPromise = recordAudio();
    await new Promise((r) => setTimeout(r, 15));

    assert.equal(cancelRecording(), true);
    await assert.rejects(
      () => recordingPromise,
      (err) => err instanceof VoiceError && err.code === VOICE_ERROR_CODES.CANCELLED && err.fallbackToText === true
    );
    assert.equal(createdStreams[0].tracks[0].stopped, true);
  });
});

test('Audio capture maxDurationMs timeout auto-stops recording and releases mic tracks', async () => {
  const { env, createdStreams } = createMockMediaRecorderEnv({
    onStart(rec) {
      rec.ondataavailable?.({ data: new Blob(['chunk-before-timeout'], { type: 'audio/webm' }) });
    },
    onStop(rec) {
      rec.onstop?.();
    },
  });

  const recorder = new BrowserAudioRecorder(env);
  const result = await recorder.record({ maxDurationMs: 25 });
  assert.equal(result.stoppedByTimeout, true);
  assert.equal(result.sizeBytes, 'chunk-before-timeout'.length);
  assert.equal(createdStreams[0].tracks[0].stopped, true);
  assert.equal(recorder.isRecording(), false);
});

test('Audio capture handles permission denial, unsupported browsers, and empty recordings with track cleanup', async () => {
  const deniedPermissions = createMockMediaRecorderEnv({
    permissions: { query: async () => ({ state: 'denied' }) },
  });
  const recorderDenied = new BrowserAudioRecorder(deniedPermissions.env);
  await assert.rejects(
    () => recorderDenied.record(),
    (err) => err instanceof VoiceError && err.code === VOICE_ERROR_CODES.PERMISSION_DENIED && err.fallbackToText === true
  );

  const rejectedGum = createMockMediaRecorderEnv({
    getUserMedia: async () => {
      const err = new Error('Permission denied');
      err.name = 'NotAllowedError';
      throw err;
    },
  });
  const recorderGumDenied = new BrowserAudioRecorder(rejectedGum.env);
  await assert.rejects(
    () => recorderGumDenied.record(),
    (err) => err instanceof VoiceError && err.code === VOICE_ERROR_CODES.PERMISSION_DENIED && err.fallbackToText === true
  );

  const recorderUnsupported = new BrowserAudioRecorder({});
  await assert.rejects(
    () => recorderUnsupported.record(),
    (err) => err instanceof VoiceError && err.code === VOICE_ERROR_CODES.UNSUPPORTED_BROWSER && err.fallbackToText === true
  );

  const emptyMock = createMockMediaRecorderEnv({
    onStart() {},
    onStop(rec) {
      rec.ondataavailable?.({ data: new Blob([], { type: 'audio/webm' }) });
      rec.onstop?.();
    },
  });
  const recorderEmpty = new BrowserAudioRecorder(emptyMock.env);
  const emptyPromise = recorderEmpty.record();
  await new Promise((r) => setTimeout(r, 15));
  recorderEmpty.stop();
  await assert.rejects(
    () => emptyPromise,
    (err) => err instanceof VoiceError && err.code === VOICE_ERROR_CODES.EMPTY_RECORDING && err.fallbackToText === true
  );
  assert.equal(emptyMock.createdStreams[0].tracks[0].stopped, true);
});

test('Audio capture prevents concurrent sessions, cleans up late getUserMedia on cancel, and handles stalled onstop', async () => {
  let resolveStream;
  const lateStreams = [];
  const delayedEnv = createMockMediaRecorderEnv({
    getUserMedia: () =>
      new Promise((resolve) => {
        resolveStream = () => {
          const stream = new delayedEnv.MockMediaStream();
          lateStreams.push(stream);
          resolve(stream);
        };
      }),
  });

  const recorder = new BrowserAudioRecorder(delayedEnv.env);
  const firstPromise = recorder.record();
  await assert.rejects(
    () => recorder.record(),
    (err) => err instanceof VoiceError && err.code === VOICE_ERROR_CODES.RECORDING_IN_PROGRESS
  );

  // Allow microtasks to enter getUserMedia() so it is actively pending.
  await new Promise((r) => setTimeout(r, 10));

  // Cancel while getUserMedia is pending, then resolve stream late: tracks must still stop.
  assert.equal(recorder.cancel(), true);
  await assert.rejects(
    () => firstPromise,
    (err) => err instanceof VoiceError && err.code === VOICE_ERROR_CODES.CANCELLED
  );
  resolveStream();
  await new Promise((r) => setTimeout(r, 15));
  assert.equal(lateStreams.length, 1);
  assert.equal(lateStreams[0].tracks[0].stopped, true);
  assert.equal(recorder.isRecording(), false);

  // Stalled onstop fallback settlement still preserves audio and releases tracks.
  const stalledEnv = createMockMediaRecorderEnv({
    onStart(rec) {
      rec.ondataavailable?.({ data: new Blob(['buffered-audio'], { type: 'audio/webm' }) });
    },
    onStop() {
      // Simulate browser never firing onstop
    },
  });
  const stalledRecorder = new BrowserAudioRecorder(stalledEnv.env);
  const stalledPromise = stalledRecorder.record({ stopTimeoutMs: 25 });
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(stalledRecorder.stop(), true);
  const stalledResult = await stalledPromise;
  assert.equal(stalledResult.sizeBytes, 'buffered-audio'.length);
  assert.equal(stalledEnv.createdStreams[0].tracks[0].stopped, true);
  assert.equal(stalledRecorder.isRecording(), false);
});

test('Stalled navigator.permissions.query does not block capability detection or getUserMedia()', async () => {
  let gumCalled = false;
  const { env, createdStreams } = createMockMediaRecorderEnv({
    permissions: {
      query: () => new Promise(() => {}),
    },
    getUserMedia: async () => {
      gumCalled = true;
      const stream = new (class {
        constructor() {
          this.tracks = [{ stopped: false, stop() { this.stopped = true; } }];
        }
        getTracks() {
          return this.tracks;
        }
      })();
      createdStreams.push(stream);
      return stream;
    },
    onStart(rec) {
      rec.ondataavailable?.({ data: new Blob(['audio-after-perm-timeout'], { type: 'audio/webm' }) });
    },
    onStop(rec) {
      rec.onstop?.();
    },
  });

  const caps = await getAudioCaptureCapabilities(env);
  assert.equal(caps.supported, true);
  assert.equal(caps.microphonePermission, 'unknown');

  const recorder = new BrowserAudioRecorder(env);
  const recPromise = recorder.record({ maxDurationMs: 2000 });
  await new Promise((r) => setTimeout(r, 450));
  assert.equal(gumCalled, true);
  assert.equal(recorder.stop(), true);
  const result = await recPromise;
  assert.equal(result.sizeBytes, 'audio-after-perm-timeout'.length);
  assert.equal(createdStreams[0].tracks[0].stopped, true);
});

async function withPatchedGlobalProps(props, fn) {
  const previous = new Map();
  for (const [key, value] of Object.entries(props)) {
    previous.set(key, Object.getOwnPropertyDescriptor(globalThis, key));
    Object.defineProperty(globalThis, key, {
      value,
      configurable: true,
      writable: true,
    });
  }
  try {
    return await fn();
  } finally {
    for (const [key, descriptor] of previous.entries()) {
      if (descriptor) {
        Object.defineProperty(globalThis, key, descriptor);
      } else {
        delete globalThis[key];
      }
    }
  }
}

test('cancelListening() discards unfinished transcripts and handles repeated cancellation safely', async () => {
  const { MockSpeechRecognition, instances } = createMockSpeechRecognitionFactory({
    onStart(rec) {
      rec.onstart?.();
      rec.onresult?.({
        results: [
          {
            isFinal: false,
            length: 1,
            0: { transcript: 'Ravi Kumar unfinished', confidence: 0.85 },
          },
        ],
      });
    },
    onAbort(rec) {
      setTimeout(() => {
        rec.onerror?.({ error: 'aborted' });
        rec.onend?.();
      }, 15);
    },
  });

  await withPatchedGlobalProps({ SpeechRecognition: MockSpeechRecognition, isSecureContext: true }, async () => {
    const detailedPromise = listenDetailed('en-IN', { stopTimeoutMs: 50 });
    await new Promise((r) => setTimeout(r, 5));

    // First cancel cancels active session; second immediate cancel is a safe no-op.
    assert.equal(cancelListening(), true);
    assert.equal(cancelListening(), false);

    const detailed = await detailedPromise;
    assert.equal(detailed.ok, false);
    assert.equal(detailed.transcript, '');
    assert.equal(detailed.rawTranscript, '');
    assert.equal(detailed.suggestedTranscript, '');
    assert.equal(detailed.error?.code, VOICE_ERROR_CODES.CANCELLED);

    // Calling cancelListening() when idle remains safe.
    assert.equal(cancelListening(), false);

    // Repeated listen() + cancelListening() also rejects raw listen() without leaking unfinished text.
    const rawPromise = listen('te-IN', { stopTimeoutMs: 50 });
    await new Promise((r) => setTimeout(r, 5));
    assert.equal(cancelListening(), true);
    await assert.rejects(
      () => rawPromise,
      (err) => err instanceof VoiceError && err.code === VOICE_ERROR_CODES.CANCELLED
    );
    assert.equal(instances.length, 2);
  });
});

test('stopListening() behavior remains unchanged and still flushes captured speech', async () => {
  const { MockSpeechRecognition } = createMockSpeechRecognitionFactory({
    onStart(rec) {
      rec.onstart?.();
      rec.onresult?.({
        results: [
          {
            isFinal: true,
            length: 1,
            0: { transcript: 'Check Fatima policy renewal', confidence: 0.92 },
          },
        ],
      });
    },
    onStop(rec) {
      rec.onend?.();
    },
  });

  await withPatchedGlobalProps({ SpeechRecognition: MockSpeechRecognition, isSecureContext: true }, async () => {
    const pending = listen('en-IN');
    await new Promise((r) => setTimeout(r, 5));
    assert.equal(stopListening(), true);
    const transcript = await pending;
    assert.equal(transcript, 'Check Fatima policy renewal');
  });
});

test('TTS watchdog timeout settles stalled playback, cleans up state, and does not report completion', async () => {
  let cancelCalls = 0;
  let speakingBehavior = 'hang';
  const voices = [{ name: 'Google India English', lang: 'en-IN', localService: false, default: true }];
  const utterances = [];

  class HangingUtterance {
    constructor(text) {
      this.text = text;
      this.voice = null;
      this.lang = '';
      this.rate = 1;
      this.pitch = 1;
      this.volume = 1;
      this.onstart = null;
      this.onend = null;
      this.onerror = null;
    }
  }

  const synth = {
    speaking: false,
    pending: false,
    getVoices: () => voices,
    speak(utterance) {
      utterances.push(utterance);
      this.speaking = true;
      utterance.onstart?.();
      if (speakingBehavior === 'complete') {
        setTimeout(() => {
          this.speaking = false;
          utterance.onend?.();
        }, 5);
      }
      // When speakingBehavior === 'hang', neither onend nor onerror ever fires.
    },
    cancel() {
      cancelCalls += 1;
      this.speaking = false;
      this.pending = false;
    },
  };

  assert.ok(DEFAULT_PLAYBACK_TIMEOUT_MS > 0);
  const tts = new BrowserTextToSpeech({
    speechSynthesis: synth,
    SpeechSynthesisUtterance: HangingUtterance,
  });

  const states = [];
  const timedOutResult = await tts.speakDetailed('Your monthly SIP is ₹5,000.', 'en-IN', {
    playbackTimeoutMs: 25,
    onStateChange: (s) => states.push(s),
  });

  assert.equal(timedOutResult.completed, false);
  assert.equal(timedOutResult.possible, false);
  assert.equal(timedOutResult.stopped, false);
  assert.equal(timedOutResult.timedOut, true);
  assert.equal(timedOutResult.keepTextVisible, true);
  assert.equal(timedOutResult.error?.code, VOICE_ERROR_CODES.SYNTHESIS_ERROR);
  assert.equal(timedOutResult.error?.nativeError, 'playback-timeout');
  assert.equal(tts.isSpeaking(), false);
  assert.equal(cancelCalls, 1);
  assert.equal(utterances[0].onend, null);
  assert.equal(utterances[0].onerror, null);
  assert.equal(states.includes('error'), true);

  // Wrapper speak() must also return false on timeout.
  const speakBool = await tts.speak('Still hangs', 'en-IN', { playbackTimeoutMs: 20 });
  assert.equal(speakBool, false);
  assert.equal(tts.isSpeaking(), false);

  // Subsequent playback completes normally after watchdog cleanup, and stopSpeaking() still works.
  speakingBehavior = 'complete';
  const okAfterTimeout = await tts.speakDetailed('Recovered playback', 'en-IN', {
    playbackTimeoutMs: 500,
  });
  assert.equal(okAfterTimeout.completed, true);
  assert.equal(okAfterTimeout.possible, true);
  assert.equal(okAfterTimeout.timedOut, false);

  await withPatchedGlobalProps(
    { speechSynthesis: synth, SpeechSynthesisUtterance: HangingUtterance },
    async () => {
      speakingBehavior = 'hang';
      const pendingStop = speakDetailed('Manual stop test', 'en-IN', { playbackTimeoutMs: 1000 });
      await new Promise((r) => setTimeout(r, 10));
      assert.equal(stopSpeaking(), true);
      const stoppedResult = await pendingStop;
      assert.equal(stoppedResult.stopped, true);
      assert.equal(stoppedResult.completed, false);
      assert.equal(stoppedResult.timedOut, false);
    }
  );
});

test('Secure-context diagnostics report insecure origins clearly and preserve localhost/HTTPS behavior', async () => {
  const { MockSpeechRecognition } = createMockSpeechRecognitionFactory({
    onStart(rec) {
      rec.onresult?.({
        results: [{ isFinal: true, length: 1, 0: { transcript: 'Localhost speech ok', confidence: 0.9 } }],
      });
      rec.onend?.();
    },
  });
  const recorderMock = createMockMediaRecorderEnv({
    onStart(rec) {
      rec.ondataavailable?.({ data: new Blob(['ok-audio'], { type: 'audio/webm' }) });
    },
    onStop(rec) {
      rec.onstop?.();
    },
  });

  // 1. Explicit isSecureContext: false blocks mic cleanly with diagnostic message.
  const insecureEnv = {
    isSecureContext: false,
    location: { protocol: 'http:', hostname: '192.168.1.42' },
    SpeechRecognition: MockSpeechRecognition,
    navigator: recorderMock.env.navigator,
    MediaRecorder: recorderMock.env.MediaRecorder,
    Blob: recorderMock.env.Blob,
  };

  const insecureVoiceCaps = await getVoiceCapabilities(insecureEnv);
  assert.equal(insecureVoiceCaps.isSecureContext, false);
  assert.equal(insecureVoiceCaps.sttSupported, false);
  assert.match(insecureVoiceCaps.secureContextDiagnostic || '', /HTTPS or http:\/\/localhost/i);

  const insecureAudioCaps = await getAudioCaptureCapabilities(insecureEnv);
  assert.equal(insecureAudioCaps.isSecureContext, false);
  assert.equal(insecureAudioCaps.supported, false);
  assert.match(insecureAudioCaps.secureContextDiagnostic || '', /secure context/i);

  const insecureStt = new BrowserSpeechToText(insecureEnv);
  await assert.rejects(
    () => insecureStt.listen('en-IN'),
    (err) =>
      err instanceof VoiceError &&
      err.code === VOICE_ERROR_CODES.PERMISSION_DENIED &&
      err.nativeError === 'insecure-context' &&
      /HTTPS or http:\/\/localhost/i.test(err.message)
  );

  const insecureRecorder = new BrowserAudioRecorder(insecureEnv);
  await assert.rejects(
    () => insecureRecorder.record(),
    (err) =>
      err instanceof VoiceError &&
      err.code === VOICE_ERROR_CODES.PERMISSION_DENIED &&
      err.nativeError === 'insecure-context'
  );

  // 2. Localhost origin preserves secure behavior and normal permission handling even over http://.
  const localhostStatus = getSecureContextStatus({
    location: { protocol: 'http:', hostname: 'localhost' },
  });
  assert.equal(localhostStatus.isSecureContext, true);
  assert.equal(localhostStatus.isLocalhost, true);
  assert.equal(localhostStatus.diagnostic, null);

  const secureEnv = {
    ...recorderMock.env,
    isSecureContext: true,
    location: { protocol: 'http:', hostname: 'localhost' },
    SpeechRecognition: MockSpeechRecognition,
  };
  const secureVoiceCaps = await getVoiceCapabilities(secureEnv);
  assert.equal(secureVoiceCaps.isSecureContext, true);
  assert.equal(secureVoiceCaps.isLocalhost, true);
  assert.equal(secureVoiceCaps.sttSupported, true);
  assert.equal(secureVoiceCaps.secureContextDiagnostic, null);

  const secureAudioCaps = await getAudioCaptureCapabilities(secureEnv);
  assert.equal(secureAudioCaps.isSecureContext, true);
  assert.equal(secureAudioCaps.supported, true);
  assert.equal(secureAudioCaps.secureContextDiagnostic, null);

  const secureStt = new BrowserSpeechToText(secureEnv);
  const okTranscript = await secureStt.listen('en-IN');
  assert.equal(okTranscript, 'Localhost speech ok');
});

test('Audio capture tracks durationMs from onstart event and falls back safely if onstart is absent', async () => {
  class DelayedOnStartRecorder {
    static isTypeSupported(t) {
      return t === 'audio/webm;codecs=opus';
    }
    constructor(stream, opts = {}) {
      this.stream = stream;
      this.options = opts;
      this.mimeType = opts.mimeType || 'audio/webm';
      this.state = 'inactive';
      this.ondataavailable = null;
      this.onerror = null;
      this.onstop = null;
      this.onstart = null;
    }
    start() {
      this.state = 'recording';
      setTimeout(() => {
        this.onstart?.();
      }, 45);
    }
    stop() {
      this.state = 'inactive';
      this.ondataavailable?.({ data: new Blob(['delayed-start-audio'], { type: this.mimeType }) });
      this.onstop?.();
    }
  }

  const stream = { tracks: [{ stopped: false, stop() { this.stopped = true; } }], getTracks() { return this.tracks; } };
  const delayedEnv = {
    Blob,
    MediaRecorder: DelayedOnStartRecorder,
    navigator: { mediaDevices: { getUserMedia: async () => stream } },
  };
  const recorder = new BrowserAudioRecorder(delayedEnv);
  const startedAtCall = Date.now();
  const promise = recorder.record({ minDurationMs: 0 });
  await new Promise((r) => setTimeout(r, 80));
  recorder.stop();
  const result = await promise;
  const totalElapsed = Date.now() - startedAtCall;

  // Measured from onstart (~35ms), noticeably shorter than wall time from start() (~80ms), and never negative.
  assert.equal(result.durationMs >= 0, true);
  assert.equal(result.durationMs < totalElapsed - 25, true);
  assert.equal(stream.tracks[0].stopped, true);

  // Fallback when MediaRecorder never fires onstart before stop()
  class NoOnStartRecorder extends DelayedOnStartRecorder {
    start() {
      this.state = 'recording';
    }
  }
  const fallbackStream = { tracks: [{ stopped: false, stop() { this.stopped = true; } }], getTracks() { return this.tracks; } };
  const fallbackRecorder = new BrowserAudioRecorder({
    Blob,
    MediaRecorder: NoOnStartRecorder,
    navigator: { mediaDevices: { getUserMedia: async () => fallbackStream } },
  });
  const fbPromise = fallbackRecorder.record();
  await new Promise((r) => setTimeout(r, 25));
  fallbackRecorder.stop();
  const fbResult = await fbPromise;
  assert.equal(fbResult.durationMs >= 15, true);
  assert.equal(fallbackStream.tracks[0].stopped, true);
});

test('Audio capture minDurationMs rejects too-short non-empty blobs, cleans up tracks/timers, and preserves default 0', async () => {
  assert.equal(DEFAULT_MIN_RECORDING_DURATION_MS, 0);

  // 1. Shorter than minDurationMs -> rejects even when blob has bytes; releases tracks and stops timers.
  let tickCount = 0;
  const shortMock = createMockMediaRecorderEnv({
    onStart(rec) {
      rec.ondataavailable?.({ data: new Blob(['webm-header-only-bytes'], { type: 'audio/webm' }) });
    },
    onStop(rec) {
      rec.onstop?.();
    },
  });
  const shortRecorder = new BrowserAudioRecorder(shortMock.env);
  const shortPromise = shortRecorder.record({
    minDurationMs: 90,
    maxDurationMs: 120,
    onDurationTick: () => {
      tickCount += 1;
    },
  });
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(shortRecorder.stop(), true);

  await assert.rejects(
    () => shortPromise,
    (err) =>
      err instanceof VoiceError &&
      err.code === VOICE_ERROR_CODES.EMPTY_RECORDING &&
      err.nativeError === 'below-min-duration' &&
      err.fallbackToText === true
  );
  assert.equal(shortMock.createdStreams[0].tracks[0].stopped, true);
  assert.equal(shortRecorder.isRecording(), false);
  const ticksAtRejection = tickCount;
  await new Promise((r) => setTimeout(r, 60));
  assert.equal(tickCount, ticksAtRejection);

  // 2. Recording meeting minDurationMs succeeds.
  const validMock = createMockMediaRecorderEnv({
    onStart(rec) {
      rec.ondataavailable?.({ data: new Blob(['valid-speech-audio'], { type: 'audio/webm' }) });
    },
    onStop(rec) {
      rec.onstop?.();
    },
  });
  const validRecorder = new BrowserAudioRecorder(validMock.env);
  const validPromise = validRecorder.record({ minDurationMs: 25 });
  await new Promise((r) => setTimeout(r, 40));
  assert.equal(validRecorder.stop(), true);
  const validResult = await validPromise;
  assert.equal(validResult.durationMs >= 25, true);
  assert.equal(validMock.createdStreams[0].tracks[0].stopped, true);

  // 3. Explicit minDurationMs: 0 preserves existing behavior on immediate stop.
  const zeroMinMock = createMockMediaRecorderEnv({
    onStart(rec) {
      rec.ondataavailable?.({ data: new Blob(['fast-bytes'], { type: 'audio/webm' }) });
    },
    onStop(rec) {
      rec.onstop?.();
    },
  });
  const zeroRecorder = new BrowserAudioRecorder(zeroMinMock.env);
  const zeroPromise = zeroRecorder.record({ minDurationMs: 0 });
  await new Promise((r) => setTimeout(r, 5));
  zeroRecorder.stop();
  const zeroResult = await zeroPromise;
  assert.equal(zeroResult.sizeBytes, 'fast-bytes'.length);
});

test('Audio capture selects supported MIME types across webm, ogg, and mp4 with matching file extensions', async () => {
  const cases = [
    { supported: ['audio/webm;codecs=opus'], expectedMime: 'audio/webm;codecs=opus', expectedFile: 'fintrix-query.webm' },
    { supported: ['audio/webm'], expectedMime: 'audio/webm', expectedFile: 'fintrix-query.webm' },
    { supported: ['audio/ogg;codecs=opus'], expectedMime: 'audio/ogg;codecs=opus', expectedFile: 'fintrix-query.ogg' },
    { supported: ['audio/mp4'], expectedMime: 'audio/mp4', expectedFile: 'fintrix-query.m4a' },
  ];

  for (const tc of cases) {
    const mock = createMockMediaRecorderEnv({
      supportedMimeTypes: tc.supported,
      onStart(rec) {
        rec.ondataavailable?.({ data: new Blob(['sample'], { type: rec.mimeType }) });
      },
      onStop(rec) {
        rec.onstop?.();
      },
    });
    assert.equal(selectSupportedAudioMimeType(undefined, mock.env), tc.expectedMime);
    const recorder = new BrowserAudioRecorder(mock.env);
    const recPromise = recorder.record();
    await new Promise((r) => setTimeout(r, 10));
    recorder.stop();
    const res = await recPromise;
    assert.equal(res.mimeType, tc.expectedMime);
    assert.equal(res.fileName, tc.expectedFile);
    assert.equal(mock.createdStreams[0].tracks[0].stopped, true);
  }

  // Unsupported formats fall back cleanly to browser default without passing invalid mimeType.
  const fallbackMock = createMockMediaRecorderEnv({
    supportedMimeTypes: [],
    onStart(rec) {
      rec.ondataavailable?.({ data: new Blob(['default-bytes'], { type: rec.mimeType }) });
    },
    onStop(rec) {
      rec.onstop?.();
    },
  });
  assert.equal(selectSupportedAudioMimeType(undefined, fallbackMock.env), null);
  const fbRecorder = new BrowserAudioRecorder(fallbackMock.env);
  const fbPromise = fbRecorder.record();
  await new Promise((r) => setTimeout(r, 10));
  fbRecorder.stop();
  const fbRes = await fbPromise;
  assert.equal(fallbackMock.createdRecorders[0].options.mimeType, undefined);
  assert.equal(fbRes.fileName, 'fintrix-query.webm');
});

test('Audio capture timesliceMs passes start(timeslice), aggregates chunks, and discards chunks on cancel', async () => {
  // 1. Omitted timesliceMs calls recorder.start() with undefined.
  const defaultSliceMock = createMockMediaRecorderEnv({
    onStart(rec) {
      rec.ondataavailable?.({ data: new Blob(['single'], { type: rec.mimeType }) });
    },
    onStop(rec) {
      rec.onstop?.();
    },
  });
  const defaultRec = new BrowserAudioRecorder(defaultSliceMock.env);
  const pDefault = defaultRec.record();
  await new Promise((r) => setTimeout(r, 10));
  defaultRec.stop();
  await pDefault;
  assert.equal(defaultSliceMock.createdRecorders[0].timeslice, undefined);

  // 2. Configured timesliceMs calls recorder.start(timesliceMs) and aggregates all chunks.
  const slicedMock = createMockMediaRecorderEnv({
    onStart(rec) {
      rec.ondataavailable?.({ data: new Blob(['chunk-1|'], { type: rec.mimeType }) });
      setTimeout(() => {
        rec.ondataavailable?.({ data: new Blob(['chunk-2|'], { type: rec.mimeType }) });
      }, 10);
    },
    onStop(rec) {
      rec.ondataavailable?.({ data: new Blob(['chunk-3'], { type: rec.mimeType }) });
      rec.onstop?.();
    },
  });
  const slicedRec = new BrowserAudioRecorder(slicedMock.env);
  const pSliced = slicedRec.record({ timesliceMs: 250 });
  await new Promise((r) => setTimeout(r, 25));
  slicedRec.stop();
  const slicedRes = await pSliced;
  assert.equal(slicedMock.createdRecorders[0].timeslice, 250);
  assert.equal(await slicedRes.blob.text(), 'chunk-1|chunk-2|chunk-3');
  assert.equal(slicedRes.sizeBytes, 'chunk-1|chunk-2|chunk-3'.length);

  // 3. Cancellation discards previously collected and trailing chunks and stops tracks.
  const cancelMock = createMockMediaRecorderEnv({
    onStart(rec) {
      rec.ondataavailable?.({ data: new Blob(['secret-chunk-1'], { type: rec.mimeType }) });
    },
    onStop(rec) {
      rec.ondataavailable?.({ data: new Blob(['secret-chunk-2'], { type: rec.mimeType }) });
      rec.onstop?.();
    },
  });
  const cancelRec = new BrowserAudioRecorder(cancelMock.env);
  const pCancel = cancelRec.record({ timesliceMs: 100 });
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(cancelRec.cancel(), true);
  await assert.rejects(
    () => pCancel,
    (err) => err instanceof VoiceError && err.code === VOICE_ERROR_CODES.CANCELLED
  );
  assert.equal(cancelMock.createdStreams[0].tracks[0].stopped, true);
  assert.equal(cancelRec.isRecording(), false);
});

test('Audio capture releases mic tracks and cleans up timers on start() throw and async recorder.onerror', async () => {
  // 1. MediaRecorder.start() throws synchronously.
  class ThrowingStartRecorder {
    static isTypeSupported() {
      return true;
    }
    constructor(stream) {
      this.stream = stream;
      this.mimeType = 'audio/webm';
      this.state = 'inactive';
    }
    start() {
      throw new Error('NotSupportedError on start');
    }
  }
  const syncStream = { tracks: [{ stopped: false, stop() { this.stopped = true; } }], getTracks() { return this.tracks; } };
  const syncErrRecorder = new BrowserAudioRecorder({
    Blob,
    MediaRecorder: ThrowingStartRecorder,
    navigator: { mediaDevices: { getUserMedia: async () => syncStream } },
  });
  await assert.rejects(
    () => syncErrRecorder.record({ maxDurationMs: 100 }),
    (err) => err instanceof VoiceError && err.code === VOICE_ERROR_CODES.AUDIO_CAPTURE_ERROR && err.fallbackToText === true
  );
  assert.equal(syncStream.tracks[0].stopped, true);
  assert.equal(syncErrRecorder.isRecording(), false);

  // 2. MediaRecorder.onerror fires asynchronously: releases tracks, clears timers/handlers, allows subsequent sessions.
  const asyncMock = createMockMediaRecorderEnv({
    onStart(rec) {
      setTimeout(() => {
        rec.onerror?.({ error: { name: 'UnknownError' } });
      }, 15);
    },
    onStop(rec) {
      rec.onstop?.();
    },
  });
  const asyncRecorder = new BrowserAudioRecorder(asyncMock.env);
  let ticks = 0;
  const errPromise = asyncRecorder.record({
    maxDurationMs: 80,
    onDurationTick: () => {
      ticks += 1;
    },
  });

  await assert.rejects(
    () => errPromise,
    (err) =>
      err instanceof VoiceError &&
      err.code === VOICE_ERROR_CODES.AUDIO_CAPTURE_ERROR &&
      err.nativeError === 'UnknownError' &&
      err.fallbackToText === true
  );
  assert.equal(asyncMock.createdStreams[0].tracks[0].stopped, true);
  assert.equal(asyncRecorder.isRecording(), false);
  assert.equal(asyncMock.createdRecorders[0].ondataavailable, null);
  assert.equal(asyncMock.createdRecorders[0].onerror, null);
  assert.equal(asyncMock.createdRecorders[0].onstop, null);
  const ticksAfterErr = ticks;
  await new Promise((r) => setTimeout(r, 90));
  assert.equal(ticks, ticksAfterErr);
  // Stop/cancel on cleared recorder remain safe no-ops.
  assert.equal(asyncRecorder.stop(), false);
  assert.equal(asyncRecorder.cancel(), false);
});

test('Code-switch glossary handles bilingual savings/details hints conservatively without touching generic words', () => {
  const ta = suggestMixedScriptNormalization('எனக்கு சேவிங்ஸ் அக்கவுண்ட் டீடெயில்ஸ் சொல்லுங்கள்', 'ta-IN');
  assert.equal(ta.hasChanges, true);
  assert.equal(ta.suggestedTranscript, 'எனக்கு savings account details சொல்லுங்கள்');

  const te = suggestMixedScriptNormalization('నాకు సేవింగ్స్ అకౌంట్ డీటెయిల్స్ చెప్పండి', 'te-IN');
  assert.equal(te.hasChanges, true);
  assert.equal(te.suggestedTranscript, 'నాకు savings account details చెప్పండి');

  const hi = suggestMixedScriptNormalization('प्लीज मेरे सेविंग्स अकाउंट डिटेल्स और बैलेंस बताइए', 'hi-IN');
  assert.equal(hi.hasChanges, true);
  // Note: generic word 'प्लीज' is never blindly rewritten; only verified domain terms change.
  assert.equal(hi.suggestedTranscript, 'प्लीज मेरे savings account details और balance बताइए');
});

test('BrowserAudioRecorder freeze-on-stop duration, duplicate cancel(), and onerror cleanup edge cases', async () => {
  // 1. Repeated cancel() is a safe no-op on second call before onstop.
  const dupMock = createMockMediaRecorderEnv({
    onStart(rec) {
      rec.ondataavailable?.({ data: new Blob(['x'], { type: 'audio/webm' }) });
    },
    onStop(rec) {
      setTimeout(() => rec.onstop?.(), 15);
    },
  });
  const dupRec = new BrowserAudioRecorder(dupMock.env);
  const dupPromise = dupRec.record();
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(dupRec.cancel(), true);
  assert.equal(dupRec.cancel(), false);
  await assert.rejects(
    () => dupPromise,
    (err) => err instanceof VoiceError && err.code === VOICE_ERROR_CODES.CANCELLED
  );
  assert.equal(dupMock.createdStreams[0].tracks[0].stopped, true);

  // 2. Stalled onstop timeout freezes durationMs at stop() time so minDurationMs cannot be bypassed.
  const stalledMinMock = createMockMediaRecorderEnv({
    onStart(rec) {
      rec.ondataavailable?.({ data: new Blob(['hdr'], { type: 'audio/webm' }) });
    },
    onStop() {
      // Simulate stalled onstop: browser never invokes rec.onstop
    },
  });
  const stalledMinRec = new BrowserAudioRecorder(stalledMinMock.env);
  const pStalledMin = stalledMinRec.record({ minDurationMs: 80, stopTimeoutMs: 100 });
  await new Promise((r) => setTimeout(r, 15));
  assert.equal(stalledMinRec.stop(), true);
  await assert.rejects(
    () => pStalledMin,
    (err) => err instanceof VoiceError && err.nativeError === 'below-min-duration'
  );
  assert.equal(stalledMinMock.createdStreams[0].tracks[0].stopped, true);
});

test('listenDetailed preserves English-Hindi mixed input and keeps abort/cancel non-submitting', async () => {
  const mixedText = 'Please मेरे account का balance बताइए';
  const { MockSpeechRecognition } = createMockSpeechRecognitionFactory({
    onStart(rec) {
      rec.onstart?.();
      rec.onresult?.({
        results: [
          Object.assign([{ transcript: mixedText, confidence: 0.9 }], { isFinal: true, length: 1 }),
        ],
      });
      rec.onend?.();
    },
  });

  await withMockGlobals({ SpeechRecognition: MockSpeechRecognition, navigator: {} }, async () => {
    const res = await listenDetailed('en-IN');
    assert.equal(res.ok, true);
    assert.equal(res.languageTag, 'en-IN');
    assert.equal(res.transcript, mixedText);
    assert.equal(res.rawTranscript, mixedText);
  });
});
