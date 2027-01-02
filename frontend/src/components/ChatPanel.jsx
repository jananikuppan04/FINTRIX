import { useEffect, useRef, useState } from 'react';
import {
  cancelListening,
  cancelRecording,
  getAudioCaptureCapabilities,
  getVoiceCapabilities,
  listenDetailed,
  normalizeLanguageTag,
  recordAudio,
  speakDetailed,
  stopListening,
  stopRecording,
  stopSpeaking,
} from '@voice/index.js';
import { EvidenceCapsule } from './EvidenceCapsule.jsx';
import { PromisePreviewPanel } from './PromisePreviewPanel.jsx';
import { CopyIcon, DecisionIcon, MicIcon, VolumeIcon } from './Icons.jsx';

export const LANGUAGE_OPTIONS = [
  { code: 'en', shortLabel: 'English', label: 'English (en)', speakHint: 'TAP TO SPEAK' },
  { code: 'te', shortLabel: 'తెలుగు', label: 'Telugu · తెలుగు (te)', speakHint: 'TAP TO SPEAK · మాట్లాడండి' },
  { code: 'hi', shortLabel: 'हिन्दी', label: 'Hindi · हिन्दी (hi)', speakHint: 'TAP TO SPEAK · बोलिए' },
  { code: 'ta', shortLabel: 'தமிழ்', label: 'Tamil · தமிழ் (ta)', speakHint: 'TAP TO SPEAK · பேசுங்கள்' },
];

const DECISION_META = {
  answer: { code: 'ANSWER', label: 'Verified Answer' },
  clarify: { code: 'CLARIFY', label: 'Conflict / Clarification' },
  unavailable: { code: 'UNAVAILABLE', label: 'Record Unavailable' },
  refuse: { code: 'REFUSE', label: 'Safety Refusal' },
  draft: { code: 'DRAFT', label: 'Message Draft Preview' },
  confirm: { code: 'CONFIRM', label: 'Confirmation Preview' },
};

export function ChatPanel({
  selectedClient,
  clients = [],
  inputLanguage = 'auto',
  responseLanguage = 'auto',
  draftLanguage = 'auto',
  onInputLanguageChange,
  onResponseLanguageChange,
  onDraftLanguageChange,
  onSubmitQuestion,
  onPreparePromise,
  onOpenClientContext,
  onOpenPromiseInLedger,
  onPromiseUnauthorized,
  onClarificationChoice,
  onTranscribeAudio,
  onConfirmCallback,
  messages,
  isSubmitting,
  errorMessage,
  isPreviewMode = false,
  previewSamples = [],
}) {
  const [questionText, setQuestionText] = useState('');
  const [voiceCaps, setVoiceCaps] = useState(null);
  const [audioCaps, setAudioCaps] = useState(null);

  const [isListening, setIsListening] = useState(false);
  const [isRecordingAudio, setIsRecordingAudio] = useState(false);
  const [isTranscribingAudio, setIsTranscribingAudio] = useState(false);
  const [speakingMessageId, setSpeakingMessageId] = useState(null);
  const [copiedDraftId, setCopiedDraftId] = useState(null);

  const [interimText, setInterimText] = useState('');
  const [voiceNotice, setVoiceNotice] = useState('');
  const [rawTranscriptNote, setRawTranscriptNote] = useState('');
  const [mixedSuggestion, setMixedSuggestion] = useState(null);
  const [confirmingMessageId, setConfirmingMessageId] = useState(null);
  const [manualCallbackDates, setManualCallbackDates] = useState({});
  const voiceContextRef = useRef(0);

  const effectiveMicLanguage =
    inputLanguage !== 'auto'
      ? inputLanguage
      : responseLanguage !== 'auto'
        ? responseLanguage
        : 'en';
  const activeInputLangMeta =
    LANGUAGE_OPTIONS.find((opt) => opt.code === effectiveMicLanguage) || LANGUAGE_OPTIONS[0];

  useEffect(() => {
    let active = true;
    const refreshCapabilities = () => {
      Promise.all([getVoiceCapabilities(), getAudioCaptureCapabilities()])
        .then(([vCaps, aCaps]) => {
          if (active) {
            setVoiceCaps(vCaps);
            setAudioCaps(aCaps);
          }
        })
        .catch(() => {
          // Typed input remains usable if capability inspection fails.
        });
    };

    refreshCapabilities();

    const synth = typeof window !== 'undefined' ? window.speechSynthesis : null;
    if (synth && typeof synth.addEventListener === 'function') {
      synth.addEventListener('voiceschanged', refreshCapabilities);
    }

    return () => {
      active = false;
      voiceContextRef.current += 1;
      if (synth && typeof synth.removeEventListener === 'function') {
        synth.removeEventListener('voiceschanged', refreshCapabilities);
      }
      cancelListening();
      stopSpeaking();
      cancelRecording();
    };
  }, []);

  // Clear pending typed input and transient voice previews whenever the active client changes.
  useEffect(() => {
    voiceContextRef.current += 1;
    setQuestionText('');
    setInterimText('');
    setVoiceNotice('');
    setRawTranscriptNote('');
    setMixedSuggestion(null);
    setIsListening(false);
    setIsRecordingAudio(false);
    setIsTranscribingAudio(false);
    setSpeakingMessageId(null);
    setCopiedDraftId(null);
  }, [selectedClient?.client_id]);

  // Reset voice UI state when input language changes.
  useEffect(() => {
    voiceContextRef.current += 1;
    setIsListening(false);
    setIsRecordingAudio(false);
    setIsTranscribingAudio(false);
    setInterimText('');
  }, [inputLanguage]);

  // Stop speech synthesis when response/draft language changes.
  useEffect(() => {
    setSpeakingMessageId(null);
  }, [responseLanguage, draftLanguage]);

  async function handleStartMic() {
    if (isListening || isRecordingAudio || isTranscribingAudio || isSubmitting) {
      return;
    }
    const contextAtStart = voiceContextRef.current;
    setVoiceNotice('');
    setInterimText('');
    setRawTranscriptNote('');
    setMixedSuggestion(null);
    setIsListening(true);

    const result = await listenDetailed(effectiveMicLanguage, {
      interimResults: true,
      maxAlternatives: 5,
      preferMixedScriptAlternative: true,
      normalizeCodeSwitch: false,
      onInterimResult: (_interim, combined) => {
        if (voiceContextRef.current === contextAtStart) {
          setInterimText(combined);
        }
      },
    });

    if (voiceContextRef.current !== contextAtStart) {
      return;
    }

    setIsListening(false);
    setInterimText('');

    if (result.ok) {
      // Populate editable textarea for manual review; NEVER auto-submit.
      setQuestionText(result.transcript);
      if (result.alternativeSelected && result.rawTranscript !== result.transcript) {
        setRawTranscriptNote(result.rawTranscript);
      }
      if (result.hasSuggestions) {
        setMixedSuggestion({
          suggestedTranscript: result.suggestedTranscript,
          suggestions: result.suggestions,
        });
      }
      setVoiceNotice('Transcript captured below. Review or edit before clicking Send Question.');
    } else if (result.error?.code !== 'CANCELLED') {
      // Preserve existing typed questionText as fallback on all voice errors.
      setVoiceNotice(result.error?.message || 'Voice input unavailable. Please type your question below.');
    }
  }

  async function handleStartCodeMixAudio() {
    if (isRecordingAudio || isListening || isTranscribingAudio || isSubmitting || !onTranscribeAudio) {
      return;
    }
    if (!isPreviewMode && !selectedClient?.client_id) {
      setVoiceNotice(
        'Select a consented client before recording M3 Code-Mix Audio, or use Browser Mic / typed input for general questions.'
      );
      return;
    }

    const contextAtStart = voiceContextRef.current;
    setVoiceNotice('');
    setInterimText('');
    setRawTranscriptNote('');
    setMixedSuggestion(null);
    setIsRecordingAudio(true);

    let capture;
    try {
      capture = await recordAudio({
        minDurationMs: 250,
        onDurationTick: (elapsedMs) => {
          if (voiceContextRef.current === contextAtStart) {
            setInterimText(`Recording audio (${(elapsedMs / 1000).toFixed(1)}s)...`);
          }
        },
      });
    } catch (err) {
      if (voiceContextRef.current !== contextAtStart) {
        return;
      }
      setIsRecordingAudio(false);
      setInterimText('');
      if (err?.code !== 'CANCELLED') {
        setVoiceNotice(err?.message || 'Audio recording unavailable. Please type your question.');
      }
      return;
    }

    if (voiceContextRef.current !== contextAtStart) {
      return;
    }

    setIsRecordingAudio(false);
    setInterimText('');
    setIsTranscribingAudio(true);

    try {
      const bcp47 =
        inputLanguage !== 'auto'
          ? normalizeLanguageTag(inputLanguage) || 'unknown'
          : 'unknown';
      const sttResponse = await onTranscribeAudio({
        blob: capture.blob,
        fileName: capture.fileName,
        languageCode: bcp47,
        clientId: selectedClient?.client_id ?? null,
      });
      if (voiceContextRef.current !== contextAtStart) {
        return;
      }
      if (sttResponse?.transcript) {
        setQuestionText(sttResponse.transcript);
        setVoiceNotice(
          `Transcribed via ${sttResponse.provider || 'M3 ASR'} (${sttResponse.detected_language || bcp47}). Review or edit before sending.`
        );
      } else {
        setVoiceNotice('No transcript returned. Please type your question below.');
      }
    } catch (err) {
      if (voiceContextRef.current !== contextAtStart) {
        return;
      }
      if (err?.code === 'voice_consent_required') {
        setVoiceNotice(
          `${err.message} Use Browser Mic or typed input for this client.`
        );
      } else if (err?.code === 'voice_provider_disabled') {
        setVoiceNotice(
          'M3 backend ASR is disabled right now. Use Browser Mic or type your question below.'
        );
      } else {
        setVoiceNotice(
          err?.message ||
            'Backend audio transcription unavailable. Try Browser Mic or type your question below.'
        );
      }
    } finally {
      if (voiceContextRef.current === contextAtStart) {
        setIsTranscribingAudio(false);
      }
    }
  }

  async function handleSpeakText(messageId, textToSpeak, targetLanguage) {
    if (!textToSpeak) {
      return;
    }
    const resolvedTtsLang =
      targetLanguage && targetLanguage !== 'auto' ? targetLanguage : 'en';
    setVoiceNotice('');
    setSpeakingMessageId(messageId);
    const result = await speakDetailed(textToSpeak, resolvedTtsLang);
    setSpeakingMessageId((current) => (current === messageId ? null : current));
    if (!result.completed && !result.stopped) {
      setVoiceNotice(
        result.error?.message || 'Speech playback unavailable for this language. Text remains visible.'
      );
    }
  }

  function handleStopSpeak() {
    stopSpeaking();
    setSpeakingMessageId(null);
  }

  async function handleCopyDraft(draftId, messageText) {
    if (!messageText || !navigator?.clipboard?.writeText) {
      return;
    }
    try {
      await navigator.clipboard.writeText(messageText);
      setCopiedDraftId(draftId);
      setTimeout(() => {
        setCopiedDraftId((curr) => (curr === draftId ? null : curr));
      }, 2000);
    } catch {
      // Clipboard blocked; text remains visible for manual copy.
    }
  }

  async function handleConfirmTaskClick(messageId, callbackPreview, overrideDue = null) {
    if (!onConfirmCallback) {
      return;
    }
    setConfirmingMessageId(messageId);
    try {
      await onConfirmCallback(messageId, callbackPreview, overrideDue);
    } finally {
      setConfirmingMessageId(null);
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    const trimmed = questionText.trim();
    if (!trimmed || isSubmitting || isListening
      || isRecordingAudio || isTranscribingAudio) {
      return;
    }
    const succeeded = await onSubmitQuestion({
      text: trimmed,
      inputLanguage,
      responseLanguage,
      draftLanguage,
      clientId: selectedClient?.client_id ?? null,
    });
    if (succeeded) {
      setQuestionText('');
      setRawTranscriptNote('');
      setMixedSuggestion(null);
      setVoiceNotice('');
    }
  }

  const sttDisabled =
    isRecordingAudio ||
    isTranscribingAudio ||
    isSubmitting ||
    (voiceCaps ? !voiceCaps.sttSupported : false);
  const secureContextDiagnostic =
    voiceCaps?.secureContextDiagnostic || audioCaps?.secureContextDiagnostic || null;
  const codeMixNeedsClient = !isPreviewMode && !selectedClient?.client_id;
  const activeResponseTtsLang =
    responseLanguage !== 'auto' ? responseLanguage : effectiveMicLanguage;
  const ttsLangCaps = voiceCaps?.languages?.[activeResponseTtsLang] || null;
  const ttsLangHint =
    voiceCaps && !voiceCaps.ttsSupported
      ? 'Speech playback unsupported in this browser — responses stay visible'
      : ttsLangCaps && !ttsLangCaps.ttsVoiceAvailable
        ? `No ${ttsLangCaps.bcp47} voice installed — responses stay visible`
        : null;

  return (
    <section className="chat-workspace glass-chat"
      aria-label="Financial Assistant Workspace">
      <header className="chat-header">
        <div className="chat-header-info">
          <div className="chat-title-row">
            <h2>Financial Assistant</h2>
            {selectedClient && (
              <span className="context-pill">
                Active: {selectedClient.name} ({selectedClient.town || '—'})
              </span>
            )}
          </div>
          {selectedClient ? (
            <p className="muted-copy small">
              Client ID: <code>{selectedClient.client_id}</code> · Risk:{' '}
              {selectedClient.risk_preference} · Client Preferred Lang: {selectedClient.preferred_language}
            </p>
          ) : (
            <p className="muted-copy small">
              Select a client or mention their name and town in your question.
            </p>
          )}
        </div>

        {onOpenClientContext && (
          <button type="button"
            className="secondary-btn glass-choose-client"
            onClick={onOpenClientContext}
            disabled={isSubmitting}>
            {selectedClient ? 'Change client' : 'Choose client'}
          </button>
        )}

        <details className="glass-language-settings">
          <summary>
            <span>Language settings</span>
            <small>
              Mic: {activeInputLangMeta.shortLabel} · Reply: {
                responseLanguage === 'auto'
                  ? 'Auto'
                  : responseLanguage.toUpperCase()
              }
            </small>
          </summary>

        <div className="response-header-actions">
          <div className="language-control">
            <label htmlFor="chat-input-language-select">Input / Mic Language</label>
            <select
              id="chat-input-language-select"
              value={inputLanguage}
              onChange={(e) => onInputLanguageChange?.(e.target.value)}
              disabled={isSubmitting || isListening || isRecordingAudio}
            >
              <option value="auto">Auto (Detect / {effectiveMicLanguage.toUpperCase()})</option>
              {LANGUAGE_OPTIONS.map((opt) => (
                <option key={opt.code} value={opt.code}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div className="language-control">
            <label htmlFor="chat-language-select">Response Language</label>
            <select
              id="chat-language-select"
              value={responseLanguage}
              onChange={(e) => onResponseLanguageChange?.(e.target.value)}
              disabled={isSubmitting}
            >
              <option value="auto">Auto (Match Input)</option>
              {LANGUAGE_OPTIONS.map((opt) => (
                <option key={opt.code} value={opt.code}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div className="language-control">
            <label htmlFor="chat-draft-language-select">Draft Language</label>
            <select
              id="chat-draft-language-select"
              value={draftLanguage}
              onChange={(e) => onDraftLanguageChange?.(e.target.value)}
              disabled={isSubmitting}
            >
              <option value="auto">Auto (Prompt / Reply)</option>
              {LANGUAGE_OPTIONS.map((opt) => (
                <option key={opt.code} value={opt.code}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
        </div>
        </details>
      </header>

      {/* Prominent Voice Section + Editable Input */}
      <div className="voice-stage-card">
        <div className="voice-stage-header">
          <span className="section-eyebrow">
            Mic: {activeInputLangMeta.shortLabel} ({effectiveMicLanguage}-IN)
          </span>
          <span className="muted-copy small">
            {secureContextDiagnostic
              ? secureContextDiagnostic
              : voiceCaps && !voiceCaps.sttSupported
                ? 'Browser speech recognition unsupported here — typed input always works'
                : ttsLangHint || 'Transcripts stay editable before sending'}
          </span>
        </div>

        <div className="voice-hero">
          <div className={`mic-waves ${isListening ? 'active' : ''}`}>
            {!isListening ? (
              <button
                type="button"
                className="saffron-mic-btn"
                disabled={sttDisabled}
                onClick={handleStartMic}
                aria-label={`Tap to speak in ${activeInputLangMeta.label}`}
                title={
                  secureContextDiagnostic
                    ? secureContextDiagnostic
                    : voiceCaps && !voiceCaps.sttSupported
                      ? 'Browser speech recognition is unavailable; type or use audio capture.'
                      : 'Tap to speak'
                }
              >
                <MicIcon size={28} />
              </button>
            ) : (
              <button
                type="button"
                className="saffron-mic-btn listening"
                onClick={() => stopListening()}
                aria-label="Stop listening"
              >
                <MicIcon size={28} />
              </button>
            )}
          </div>

          <div className="mic-caption">
            {isListening ? 'LISTENING… TAP TO STOP' : activeInputLangMeta.speakHint}
          </div>

          {onTranscribeAudio && (audioCaps ? audioCaps.supported : true) && (
            <div className="code-mix-controls">
              {!isRecordingAudio ? (
                <button
                  type="button"
                  className="secondary-btn compact-voice-btn"
                  disabled={isListening || isTranscribingAudio || isSubmitting}
                  onClick={handleStartCodeMixAudio}
                  title={
                    codeMixNeedsClient
                      ? 'Select a consented client to upload code-mix audio to /api/voice/transcribe'
                      : 'Record audio for M3 backend code-mixed ASR (/api/voice/transcribe)'
                  }
                >
                  {isTranscribingAudio
                    ? 'Transcribing Audio...'
                    : codeMixNeedsClient
                      ? 'Record Code-Mix Audio (Select Client)'
                      : 'Record Code-Mix Audio'}
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    className="primary-btn compact-voice-btn"
                    onClick={() => stopRecording()}
                  >
                    Stop &amp; Transcribe
                  </button>
                  <button
                    type="button"
                    className="danger-btn compact-voice-btn"
                    onClick={() => cancelRecording()}
                  >
                    Cancel
                  </button>
                </>
              )}
            </div>
          )}

          {interimText && (
            <div className="interim-pill" role="status">
              {interimText}
            </div>
          )}
        </div>

        {voiceNotice && (
          <div className="voice-notice" role="status">
            {voiceNotice}
          </div>
        )}

        {(rawTranscriptNote || mixedSuggestion) && (
          <div className="suggestion-bar">
            {rawTranscriptNote && (
              <div className="small muted-copy">
                Raw recognizer output: <code>{rawTranscriptNote}</code>
              </div>
            )}
            {mixedSuggestion && (
              <div className="suggestion-bar-row">
                <span className="small">
                  Suggested mixed-script: <strong>{mixedSuggestion.suggestedTranscript}</strong>
                </span>
                <button
                  type="button"
                  className="secondary-btn"
                  onClick={() => {
                    setQuestionText(mixedSuggestion.suggestedTranscript);
                    setMixedSuggestion(null);
                  }}
                >
                  Apply Suggestion
                </button>
              </div>
            )}
          </div>
        )}

        <form className="chat-composer" onSubmit={handleSubmit}>
          <label className="section-eyebrow" htmlFor="question-input">
            Message / editable transcript
          </label>
          <textarea
            id="question-input"
            rows={2}
            value={questionText}
            onChange={(e) => setQuestionText(e.target.value)}
            placeholder={
              selectedClient
                ? `Speak or type a question about ${selectedClient.name} (${selectedClient.town})...`
                : 'Speak or type your question (e.g., "Ravi Kumar Medchal SIP details")...'
            }
            disabled={isSubmitting}
          />
          <div className="composer-footer">
            <span className="muted-copy small">
              {selectedClient
                ? `Scoped to ${selectedClient.client_id} (${selectedClient.name})`
                : 'No specific client locked · Voice never auto-submits'}
            </span>
            <button className="primary-btn" type="submit" disabled={isSubmitting || isListening
              || isRecordingAudio || isTranscribingAudio
              || !questionText.trim()}>
              {isSubmitting ? 'Sending...' : 'Send Question'}
            </button>
          </div>

          {!isPreviewMode && onPreparePromise && (
            <PromisePreviewPanel
              text={questionText}
              clientId={selectedClient?.client_id || null}
              disabled={
                isSubmitting || isListening ||
                isRecordingAudio || isTranscribingAudio
              }
              onPrepare={onPreparePromise}
              onOpenLedger={onOpenPromiseInLedger}
              onUnauthorized={onPromiseUnauthorized}
            />
          )}
        </form>
      </div>


      {/* Responses & Evidence Capsule Feed */}
      <div className="chat-feed"
        aria-label="Conversation messages"
        aria-live="polite">
        <div className="feed-section-label">
          <span className="section-eyebrow">Responses &amp; Evidence Capsule</span>
        </div>

        {messages.length === 0 && !isSubmitting && !errorMessage && (
          <div className="empty-chat">
            {selectedClient ? (
              <>
                <h3>
                  Ready for questions about {selectedClient.name} ({selectedClient.town})
                </h3>
                <p className="muted-copy small">
                  Ask about SIPs, policies, or prepare client reminders.
                </p>
              </>
            ) : (
              <>
                <h3>Start a verified client inquiry</h3>
                <p className="muted-copy small">
                  Choose a client or use the message box above. Switching clients clears previous results.
                </p>
              </>
            )}

            {selectedClient && !isPreviewMode && (
              <div className="glass-question-suggestions">
                {[
                  ['SIP details', 'SIP details'],
                  ['Insurance renewal', 'insurance renewal date'],
                  ['Policy details', 'insurance policy details'],
                ].map(([label, question]) => (
                  <button type="button" className="chip-btn"
                    key={label}
                    disabled={isListening || isRecordingAudio
                      || isTranscribingAudio || isSubmitting}
                    onClick={() => {
                      setQuestionText([
                        selectedClient.name,
                        selectedClient.town,
                        question,
                      ].filter(Boolean).join(' '));
                      setRawTranscriptNote('');
                      setMixedSuggestion(null);
                      setVoiceNotice('');
                      document.getElementById('question-input')?.focus();
                    }}>
                    {label}
                  </button>
                ))}
              </div>
            )}

            {import.meta.env.DEV && isPreviewMode && previewSamples.length > 0 && (
              <div className="sample-prompts">
                <span className="muted-copy small">Quick preview prompts (click to fill input):</span>
                <div className="sample-chips">
                  {previewSamples.map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      className="chip-btn"
                      onClick={() => setQuestionText(prompt)}
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {[...messages].reverse().map((item) => {
          const decisionKey = item.response?.decision || 'unavailable';
          const meta = DECISION_META[decisionKey] || {
            code: decisionKey.toUpperCase(),
            label: decisionKey,
          };
          const matchedClient =
            clients.find((c) => c.client_id === item.response?.selected_client_id) ||
            selectedClient ||
            null;
          const isSpeakingThis = speakingMessageId === item.id;
          const draftId = `${item.id}-draft`;
          const isSpeakingDraft = speakingMessageId === draftId;

          return (
            <article key={item.id} className="exchange-card">
              <div className="question-bubble">
                <div className="bubble-meta">
                  <span>Agent Question</span>
                  <span>
                    {item.inputLanguage && item.inputLanguage !== 'auto'
                      ? `In: ${item.inputLanguage} · Out: ${item.responseLanguage || item.language}`
                      : `Lang: ${item.responseLanguage || item.language}`}
                    {item.clientLabel ? ` · ${item.clientLabel}` : ''}
                  </span>
                </div>
                <p className="bubble-text">{item.question}</p>
              </div>

              {item.response && (
                <div className={`response-card decision-${decisionKey}`}>
                  <div className="response-card-header">
                    <span className={`decision-badge ${decisionKey}`}>
                      <DecisionIcon decision={decisionKey} />
                      <span>
                        {meta.code} · {meta.label}
                      </span>
                    </span>
                    <div className="response-header-actions">
                      {item.response.fallback_used ? (
                        <span className="fallback-badge">Fallback Template Mode</span>
                      ) : item.response.reduced_functionality ? (
                        <span
                          className="fallback-badge"
                          title="Intent parsing used deterministic fallback; AI draft was generated by Gemini."
                        >
                          Reduced Functionality · AI Draft
                        </span>
                      ) : null}
                      {isSpeakingThis ? (
                        <button
                          type="button"
                          className="voice-inline-btn active"
                          onClick={handleStopSpeak}
                        >
                          Stop Audio
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="voice-inline-btn"
                          disabled={voiceCaps ? !voiceCaps.ttsSupported : false}
                          onClick={() =>
                            handleSpeakText(
                              item.id,
                              item.response.reply,
                              item.responseLanguage || item.language
                            )
                          }
                          title={`Listen to response (${item.responseLanguage || item.language})`}
                        >
                          <VolumeIcon size={15} />
                          <span>Listen</span>
                        </button>
                      )}
                    </div>
                  </div>

                  <p className="response-reply">{item.response.reply}</p>

                  <EvidenceCapsule
                    evidence={item.response.evidence}
                    decision={decisionKey}
                    client={matchedClient}
                  />

                  {decisionKey === 'clarify' &&
                    Array.isArray(item.response.clarification_options) &&
                    item.response.clarification_options.length > 0 && (
                      <div className="clarify-box">
                        <p className="small muted-copy">
                          Conflict detected — choose the matching client to continue:
                        </p>
                        <div className="clarify-actions">
                          {item.response.clarification_options.map((option) => (
                            <button
                              key={option.client_id}
                              type="button"
                              className="secondary-btn"
                              disabled={isSubmitting}
                              onClick={() =>
                                onClarificationChoice({
                                  originalQuestion: item.question,
                                  inputLanguage: item.inputLanguage,
                                  responseLanguage: item.responseLanguage || item.language,
                                  draftLanguage: item.draftLanguage,
                                  option,
                                })
                              }
                            >
                              {option.label}
                            </button>
                          ))}
                        </div>
                      </div>
                    )}

                  {item.response.draft && (
                    <div className="preview-box draft-preview">
                      <div className="preview-header">
                        <strong>WhatsApp / Message Draft ({item.response.draft.language})</strong>
                        <span className="preview-tag">Not sent automatically · Review required</span>
                      </div>
                      <p className="preview-text">{item.response.draft.message}</p>
                      <div className="draft-actions">
                        <button
                          type="button"
                          className="secondary-btn"
                          onClick={() => handleCopyDraft(draftId, item.response.draft.message)}
                        >
                          <CopyIcon size={14} />
                          <span>{copiedDraftId === draftId ? 'Copied Draft' : 'Copy Draft'}</span>
                        </button>
                        {isSpeakingDraft ? (
                          <button type="button" className="voice-inline-btn active" onClick={handleStopSpeak}>
                            Stop Audio
                          </button>
                        ) : (
                          <button
                            type="button"
                            className="voice-inline-btn"
                            disabled={voiceCaps ? !voiceCaps.ttsSupported : false}
                            onClick={() =>
                              handleSpeakText(
                                draftId,
                                item.response.draft.message,
                                item.response.draft.language ||
                                  item.draftLanguage ||
                                  item.responseLanguage ||
                                  item.language
                              )
                            }
                            title={`Listen to draft (${item.response.draft.language})`}
                          >
                            <VolumeIcon size={15} />
                            <span>Listen Draft</span>
                          </button>
                        )}
                      </div>
                    </div>
                  )}

                  {item.response.callback_preview && (() => {
                    const previewDue = item.response.callback_preview.due;
                    const chosenDue = manualCallbackDates[item.id] || '';
                    const effectiveDue = previewDue || chosenDue;
                    const hasValidDue = /^\d{4}-\d{2}-\d{2}$/.test(effectiveDue);
                    const todayIso = new Date().toISOString().slice(0, 10);
                    return (
                      <div className="preview-box confirm-preview">
                        <div className="preview-header">
                          <strong>Callback Preview</strong>
                          <span className="preview-tag">
                            {previewDue ? `Due ${previewDue}` : 'Due date required'}
                          </span>
                        </div>
                        <p className="preview-text">{item.response.callback_preview.note}</p>
                        {!previewDue && !item.callbackStatus && (
                          <div className="field-group">
                            <label className="field-label" htmlFor={`cb-date-${item.id}`}>
                              Select Callback Date (required before scheduling)
                            </label>
                            <input
                              id={`cb-date-${item.id}`}
                              type="date"
                              min={todayIso}
                              value={chosenDue}
                              onChange={(e) =>
                                setManualCallbackDates((prev) => ({
                                  ...prev,
                                  [item.id]: e.target.value,
                                }))
                              }
                            />
                          </div>
                        )}
                        {item.callbackStatus ? (
                          <div className="callback-confirmed-badge">✓ {item.callbackStatus}</div>
                        ) : (
                          onConfirmCallback && (
                            <div className="clarify-actions">
                              <button
                                type="button"
                                className="primary-btn"
                                disabled={confirmingMessageId === item.id || !hasValidDue}
                                onClick={() =>
                                  handleConfirmTaskClick(
                                    item.id,
                                    item.response.callback_preview,
                                    effectiveDue
                                  )
                                }
                              >
                                {confirmingMessageId === item.id
                                  ? 'Scheduling...'
                                  : 'Confirm & Schedule Callback'}
                              </button>
                            </div>
                          )
                        )}
                        {item.callbackError && (
                          <div className="alert error" role="alert">
                            {item.callbackError}
                          </div>
                        )}
                      </div>
                    );
                  })()}
                </div>
              )}
            </article>
          );
        })}

        {isSubmitting && (
          <div className="state-box loading-box" role="status">
            <span className="spinner" aria-hidden="true" />
            <span>Submitting question to FINTRIX assistant...</span>
          </div>
        )}

        {errorMessage && (
          <div className="alert error" role="alert">
            {errorMessage}
          </div>
        )}
      </div>

    </section>
  );
}
