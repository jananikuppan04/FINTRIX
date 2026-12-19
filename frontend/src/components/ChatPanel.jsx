import { useEffect, useState } from 'react';
import { EvidenceCapsule } from './EvidenceCapsule.jsx';
import { DecisionIcon } from './Icons.jsx';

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
  messages,
  isSubmitting,
  errorMessage,
  isPreviewMode = false,
  previewSamples = [],
}) {
  const [questionText, setQuestionText] = useState('');

  // Clear pending typed question whenever the active client changes.
  useEffect(() => {
    setQuestionText('');
  }, [selectedClient?.client_id]);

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
                  Ask about SIP instalments, insurance policy renewals, or request a draft reminder.
                </p>
              </>
            ) : (
              <>
                <h3>Start a verified client inquiry</h3>
                <p className="muted-copy small">
                  Select a client on the left or type a question below. Switching clients clears prior client results.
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
                    {item.response.fallback_used && (
                      <span className="fallback-badge">Fallback Template Mode</span>
                    )}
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
                        <span className="preview-tag">Not sent automatically · Review required</span>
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
              ? `Ask a question about ${selectedClient.name} (${selectedClient.town})...`
              : 'Type your question (e.g., "What is Ravi Kumar\'s SIP in Medchal?")...'
          }
          disabled={isSubmitting}
        />
        <div className="composer-footer">
          <span className="muted-copy small">
            {selectedClient
              ? `Scoped to ${selectedClient.client_id} (${selectedClient.name})`
              : 'No specific client locked'}
          </span>
          <button className="primary-btn" type="submit" disabled={isSubmitting || !questionText.trim()}>
            {isSubmitting ? 'Sending...' : 'Send Question'}
          </button>
        </div>
      </form>
    </section>
  );
}
