import { useEffect, useState } from 'react';

const LANGUAGE_OPTIONS = [
  { code: 'en', label: 'English (en)' },
  { code: 'te', label: 'Telugu (te)' },
  { code: 'hi', label: 'Hindi (hi)' },
  { code: 'ta', label: 'Tamil (ta)' },
];

const DECISION_LABELS = {
  answer: 'Verified Answer',
  clarify: 'Clarification Needed',
  unavailable: 'Unavailable',
  refuse: 'Safety Refusal',
  draft: 'Draft Preview',
  confirm: 'Confirmation Preview',
};

export function ChatPanel({
  selectedClient,
  onSubmitQuestion,
  onClarificationChoice,
  messages,
  isSubmitting,
  errorMessage,
}) {
  const [questionText, setQuestionText] = useState('');
  const [language, setLanguage] = useState('en');

  // Clear pending input and sync default query language whenever the selected client changes.
  useEffect(() => {
    setQuestionText('');
    if (selectedClient?.preferred_language && ['en', 'te', 'hi', 'ta'].includes(selectedClient.preferred_language)) {
      setLanguage(selectedClient.preferred_language);
    }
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
    <section className="chat-workspace" aria-label="Financial Assistant Chat">
      <header className="chat-header">
        <div>
          <h2>Ask Financial Assistant</h2>
          {selectedClient ? (
            <p className="selected-context">
              Active Client: <strong>{selectedClient.name}</strong> ({selectedClient.town} ·{' '}
              <code>{selectedClient.client_id}</code>)
            </p>
          ) : (
            <p className="muted-copy small">
              No client selected — select a client from the list or ask a question naming your client.
            </p>
          )}
        </div>

        <div className="language-control">
          <label htmlFor="chat-language-select">Response Language</label>
          <select
            id="chat-language-select"
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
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
                <p>
                  Ready for questions about <strong>{selectedClient.name}</strong> ({selectedClient.town}).
                </p>
                <p className="muted-copy small">
                  Try asking about SIP instalments, insurance policy renewal dates, or a follow-up reminder.
                </p>
              </>
            ) : (
              <>
                <p>Select a client on the left or type a question below to get started.</p>
                <p className="muted-copy small">
                  Switching clients clears previous client-specific results automatically.
                </p>
              </>
            )}
          </div>
        )}

        {messages.map((item) => (
          <article key={item.id} className="exchange-card">
            <div className="question-bubble">
              <div className="bubble-meta">
                <span>Your Question</span>
                <span>
                  Lang: {item.language}
                  {item.clientLabel ? ` · Client: ${item.clientLabel}` : ''}
                </span>
              </div>
              <p className="bubble-text">{item.question}</p>
            </div>

            {item.response && (
              <div className={`response-bubble decision-${item.response.decision}`}>
                <div className="bubble-meta">
                  <span className={`decision-badge ${item.response.decision}`}>
                    {DECISION_LABELS[item.response.decision] || item.response.decision}
                  </span>
                  {item.response.fallback_used && (
                    <span className="fallback-badge">Verified Fallback Mode</span>
                  )}
                </div>

                <p className="bubble-text">{item.response.reply}</p>

                {Array.isArray(item.response.evidence) && item.response.evidence.length > 0 && (
                  <div className="evidence-row">
                    <span className="evidence-label">Evidence:</span>
                    {item.response.evidence.map((ev) => (
                      <code key={ev} className="evidence-chip">
                        {ev}
                      </code>
                    ))}
                  </div>
                )}

                {item.response.decision === 'clarify' &&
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
                  <div className="preview-box">
                    <div className="small">
                      <strong>Draft Preview ({item.response.draft.language}):</strong> Not sent automatically
                    </div>
                    <p className="preview-text">{item.response.draft.message}</p>
                  </div>
                )}

                {item.response.callback_preview && (
                  <div className="preview-box">
                    <div className="small">
                      <strong>Callback Preview:</strong> Due {item.response.callback_preview.due || 'unscheduled'}
                    </div>
                    <p className="preview-text">{item.response.callback_preview.note}</p>
                  </div>
                )}
              </div>
            )}
          </article>
        ))}

        {isSubmitting && (
          <div className="state-box" role="status">
            Submitting question to FINTRIX assistant...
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
