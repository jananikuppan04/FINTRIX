import { useEffect, useState } from 'react';
import {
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
import { DecisionIcon, MicIcon, VolumeIcon } from './Icons.jsx';

export const LANGUAGE_OPTIONS = [
  { code: 'en', label: 'English (en)' },
  { code: 'te', label: 'Telugu · తెలుగు (te)' },
  { code: 'hi', label: 'Hindi · हिन्दी (hi)' },
  { code: 'ta', label: 'Tamil · தமிழ் (ta)' },
];

const DECISION_META = {
  answer: { code: 'ANSWER', label: 'Verified Answer' },
  clarify: { code: 'CLARIFY', label: 'Clarification Needed' },
  unavailable: { code: 'UNAVAILABLE', label: 'Record Unavailable' },
  refuse: { code: 'REFUSE', label: 'Safety Refusal' },
  draft: { code: 'DRAFT', label: 'Draft Preview' },
  confirm: { code: 'CONFIRM', label: 'Confirmation Preview' },
};

export function ChatPanel({
  selectedClient,
  clients = [],
  language,
  onLanguageChange,
  onSubmitQuestion,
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

  const [interimText, setInterimText] = useState('');
  const [voiceNotice, setVoiceNotice] = useState('');
  const [rawTranscriptNote, setRawTranscriptNote] = useState('');
  const [mixedSuggestion, setMixedSuggestion] = useState(null);
  const [confirmingMessageId, setConfirmingMessageId] = useState(null);

  useEffect(() => {
    let active = true;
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
    return () => {
      active = false;
      stopListening();
      stopSpeaking();
      cancelRecording();
    };
  }, []);

  // Clear pending typed input and transient voice previews whenever the active client changes.
  useEffect(() => {
    setQuestionText('');
    setInterimText('');
    setVoiceNotice('');
    setRawTranscriptNote('');
    setMixedSuggestion(null);
    setIsListening(false);
    setIsRecordingAudio(false);
    setSpeakingMessageId(null);
  }, [selectedClient?.client_id]);

  // Reset speaking state when language changes.
  useEffect(() => {
    setSpeakingMessageId(null);
    setIsListening(false);
    setIsRecordingAudio(false);
    setInterimText('');
  }, [language]);

  async function handleStartMic() {
    if (isListening || isRecordingAudio || isSubmitting) {
      return;
    }
    setVoiceNotice('');
    setInterimText('');
    setRawTranscriptNote('');
    setMixedSuggestion(null);
    setIsListening(true);

    const result = await listenDetailed(language, {
      interimResults: true,
      maxAlternatives: 5,
      preferMixedScriptAlternative: true,
      normalizeCodeSwitch: false,
      onInterimResult: (_interim, combined) => {
        setInterimText(combined);
      },
    });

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
    if (isRecordingAudio || isListening || isSubmitting || !onTranscribeAudio) {
      return;
    }
    setVoiceNotice('');
    setInterimText('');
    setRawTranscriptNote('');
    setMixedSuggestion(null);
    setIsRecordingAudio(true);

    let capture;
    try {
      capture = await recordAudio({
        onDurationTick: (elapsedMs) => {
          setInterimText(`Recording code-mixed audio (${(elapsedMs / 1000).toFixed(1)}s)...`);
        },
      });
    } catch (err) {
      setIsRecordingAudio(false);
      setInterimText('');
      if (err?.code !== 'CANCELLED') {
        setVoiceNotice(err?.message || 'Audio recording unavailable. Please type your question.');
      }
      return;
    }

    setIsRecordingAudio(false);
    setInterimText('');
    setIsTranscribingAudio(true);

    try {
      const bcp47 = normalizeLanguageTag(language) || 'unknown';
      const sttResponse = await onTranscribeAudio({
        blob: capture.blob,
        fileName: capture.fileName,
        languageCode: bcp47,
        clientId: selectedClient?.client_id ?? null,
      });
      if (sttResponse?.transcript) {
        setQuestionText(sttResponse.transcript);
        setVoiceNotice(
          `Transcribed via ${sttResponse.provider || 'M3 ASR'} (${sttResponse.detected_language || bcp47}). Review or edit before sending.`
        );
      } else {
        setVoiceNotice('No transcript returned. Please type your question below.');
      }
    } catch (err) {
      setVoiceNotice(
        err?.message ||
          'Backend audio transcription unavailable. Try Browser Mic or type your question below.'
      );
    } finally {
      setIsTranscribingAudio(false);
    }
  }

  async function handleSpeakText(messageId, textToSpeak) {
    if (!textToSpeak) {
      return;
    }
    setVoiceNotice('');
    setSpeakingMessageId(messageId);
    const result = await speakDetailed(textToSpeak, language);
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

  async function handleConfirmTaskClick(messageId, callbackPreview) {
    if (!onConfirmCallback) {
      return;
    }
    setConfirmingMessageId(messageId);
    try {
      await onConfirmCallback(messageId, callbackPreview);
    } finally {
      setConfirmingMessageId(null);
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    const trimmed = questionText.trim();
    if (!trimmed || isSubmitting) {
      return;
    }
    const succeeded = await onSubmitQuestion({
      text: trimmed,
      language,
      clientId: selectedClient?.client_id ?? null,
    });
    if (succeeded) {
      setQuestionText('');
      setRawTranscriptNote('');
      setMixedSuggestion(null);
      setVoiceNotice('');
    }
  }

  return (
    <section className="chat-workspace" aria-label="Financial Assistant Workspace">
      <header className="chat-header">
        <div className="chat-header-info">
          <h2>Ask Financial Assistant</h2>
          {selectedClient ? (
            <div className="selected-context-bar">
              <span className="context-pill">Active Client</span>
              <span>
                <strong>{selectedClient.name}</strong> · {selectedClient.town} ·{' '}
                <code>{selectedClient.client_id}</code> · Risk: {selectedClient.risk_preference}
              </span>
            </div>
          ) : (
            <p className="muted-copy small">
              No client selected — pick a client from the sidebar or mention their name in your question.
            </p>
          )}
        </div>

        <div className="language-control">
          <label htmlFor="chat-language-select">Response Language</label>
          <select
            id="chat-language-select"
            value={language}
            onChange={(e) => onLanguageChange(e.target.value)}
            disabled={isSubmitting}
          >
            {LANGUAGE_OPTIONS.map((opt) => (
              <option key={opt.code} value={opt.code}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      </header>

      <div className="chat-feed" aria-live="polite">
        {messages.length === 0 && !isSubmitting && !errorMessage && (
          <div className="empty-chat">
            {selectedClient ? (
              <>
                <h3>
                  Ready for questions about {selectedClient.name} ({selectedClient.town})
                </h3>
                <p className="muted-copy small">
                  Ask via voice or text about SIP instalments, policy renewals, or draft reminders.
                </p>
              </>
            ) : (
              <>
                <h3>Start a verified client inquiry</h3>
                <p className="muted-copy small">
                  Select a client on the left or type/speak a question below. Switching clients clears prior client results.
                </p>
              </>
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

        {messages.map((item) => {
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
                    Lang: {item.language}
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
                      {item.response.fallback_used && (
                        <span className="fallback-badge">Fallback Template Mode</span>
                      )}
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
                          onClick={() => handleSpeakText(item.id, item.response.reply)}
                          title="Read response aloud"
                        >
                          <VolumeIcon size={14} />
                          <span>Speak</span>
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
                        <p className="small muted-copy">Select the matching client to continue:</p>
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
                                  language: item.language,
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
                        <strong>Draft Message ({item.response.draft.language})</strong>
                        <div className="response-header-actions">
                          <span className="preview-tag">Not sent automatically · Review required</span>
                          {isSpeakingDraft ? (
                            <button type="button" className="voice-inline-btn active" onClick={handleStopSpeak}>
                              Stop
                            </button>
                          ) : (
                            <button
                              type="button"
                              className="voice-inline-btn"
                              disabled={voiceCaps ? !voiceCaps.ttsSupported : false}
                              onClick={() => handleSpeakText(draftId, item.response.draft.message)}
                            >
                              <VolumeIcon size={14} />
                              <span>Speak Draft</span>
                            </button>
                          )}
                        </div>
                      </div>
                      <p className="preview-text">{item.response.draft.message}</p>
                    </div>
                  )}

                  {item.response.callback_preview && (
                    <div className="preview-box confirm-preview">
                      <div className="preview-header">
                        <strong>Callback Preview</strong>
                        <span className="preview-tag">
                          Due {item.response.callback_preview.due || 'unscheduled'}
                        </span>
                      </div>
                      <p className="preview-text">{item.response.callback_preview.note}</p>
                      {item.callbackStatus ? (
                        <div className="callback-confirmed-badge">✓ {item.callbackStatus}</div>
                      ) : (
                        onConfirmCallback && (
                          <div className="clarify-actions">
                            <button
                              type="button"
                              className="primary-btn"
                              disabled={confirmingMessageId === item.id}
                              onClick={() =>
                                handleConfirmTaskClick(item.id, item.response.callback_preview)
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
                  )}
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

      <form className="chat-composer" onSubmit={handleSubmit}>
        <div className="voice-toolbar">
          <div className="voice-toolbar-actions">
            {!isListening ? (
              <button
                type="button"
                className="secondary-btn voice-btn"
                disabled={isRecordingAudio || isTranscribingAudio || isSubmitting || (voiceCaps ? !voiceCaps.sttSupported : false)}
                onClick={handleStartMic}
                title={
                  voiceCaps && !voiceCaps.sttSupported
                    ? 'Browser speech recognition is unavailable; type or use audio capture.'
                    : 'Start browser speech recognition'
                }
              >
                <MicIcon size={15} />
                <span>Speak ({language})</span>
              </button>
            ) : (
              <button type="button" className="danger-btn voice-btn" onClick={() => stopListening()}>
                <span>Stop Mic</span>
              </button>
            )}

            {onTranscribeAudio && (audioCaps ? audioCaps.supported : true) && (
              <>
                {!isRecordingAudio ? (
                  <button
                    type="button"
                    className="secondary-btn voice-btn"
                    disabled={isListening || isTranscribingAudio || isSubmitting}
                    onClick={handleStartCodeMixAudio}
                    title="Record audio for M3 backend code-mixed ASR (/api/voice/transcribe)"
                  >
                    <span>{isTranscribingAudio ? 'Transcribing Audio...' : 'Record Code-Mix'}</span>
                  </button>
                ) : (
                  <>
                    <button
                      type="button"
                      className="primary-btn voice-btn"
                      onClick={() => stopRecording()}
                    >
                      <span>Stop &amp; Transcribe</span>
                    </button>
                    <button
                      type="button"
                      className="danger-btn voice-btn"
                      onClick={() => cancelRecording()}
                    >
                      <span>Cancel</span>
                    </button>
                  </>
                )}
              </>
            )}
          </div>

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

        <label className="sr-only" htmlFor="question-input">
          Type your financial question
        </label>
        <textarea
          id="question-input"
          rows={3}
          value={questionText}
          onChange={(e) => setQuestionText(e.target.value)}
          placeholder={
            selectedClient
              ? `Speak or type a question about ${selectedClient.name} (${selectedClient.town})...`
              : 'Speak or type your question (e.g., "What is Ravi Kumar\'s SIP in Medchal?")...'
          }
          disabled={isSubmitting}
        />
        <div className="composer-footer">
          <span className="muted-copy small">
            {selectedClient
              ? `Scoped to ${selectedClient.client_id} (${selectedClient.name})`
              : 'No specific client locked · Review voice transcripts before sending'}
          </span>
          <button className="primary-btn" type="submit" disabled={isSubmitting || !questionText.trim()}>
            {isSubmitting ? 'Sending...' : 'Send Question'}
          </button>
        </div>
      </form>
    </section>
  );
}
