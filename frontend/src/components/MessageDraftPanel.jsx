import { useEffect, useState } from 'react';
import { getVoiceCapabilities, speakDetailed, stopSpeaking } from '@voice/index.js';
import { LANGUAGE_OPTIONS } from './ChatPanel.jsx';
import { EvidenceCapsule } from './EvidenceCapsule.jsx';
import { CopyIcon, DecisionIcon, VolumeIcon } from './Icons.jsx';

const TOPIC_OPTIONS = [
  { value: 'sip', label: 'SIP Instalment Reminder' },
  { value: 'insurance', label: 'Insurance Renewal Reminder' },
  { value: 'general', label: 'General Follow-up' },
];

export function MessageDraftPanel({
  clients,
  selectedClient,
  language,
  onSelectClient,
  onGenerateDraft,
  initialTopic = 'sip',
}) {
  const [clientId, setClientId] = useState(selectedClient?.client_id || clients[0]?.client_id || '');
  const [draftLanguage, setDraftLanguage] = useState(language || 'en');
  const [topic, setTopic] = useState(() =>
    TOPIC_OPTIONS.some((option) => option.value === initialTopic)
      ? initialTopic
      : 'sip'
  );
  const [customNote, setCustomNote] = useState('');

  const [isGenerating, setIsGenerating] = useState(false);
  const [errorMessage, setErrorMessage] = useState('');
  const [result, setResult] = useState(null);
  const [copied, setCopied] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [ttsSupported, setTtsSupported] = useState(true);

  useEffect(() => {
    if (selectedClient?.client_id) {
      setClientId(selectedClient.client_id);
    } else if (!clientId && clients[0]?.client_id) {
      setClientId(clients[0].client_id);
    }
  }, [selectedClient?.client_id, clients]);

  useEffect(() => {
    setDraftLanguage(language || 'en');
  }, [language]);

  useEffect(() => {
    getVoiceCapabilities()
      .then((caps) => setTtsSupported(Boolean(caps?.ttsSupported)))
      .catch(() => setTtsSupported(false));
    return () => {
      stopSpeaking();
    };
  }, []);

  const targetClient = (clients || []).find((c) => c.client_id === clientId) || null;

  async function handleSubmit(event) {
    event.preventDefault();
    if (!clientId) {
      setErrorMessage('Please select an assigned client before generating a draft.');
      return;
    }
    setIsGenerating(true);
    setErrorMessage('');
    setCopied(false);
    stopSpeaking();
    setIsSpeaking(false);

    try {
      const response = await onGenerateDraft({
        client_id: clientId,
        language: draftLanguage,
        topic,
        custom_note: customNote.trim() || null,
      });
      setResult(response);
    } catch (err) {
      setErrorMessage(err?.message || 'Failed to generate message draft.');
    } finally {
      setIsGenerating(false);
    }
  }

  async function handleCopy() {
    const text = result?.draft?.message;
    if (!text) {
      return;
    }
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  async function handleSpeak() {
    const text = result?.draft?.message;
    if (!text) {
      return;
    }
    stopSpeaking();
    setIsSpeaking(true);
    await speakDetailed(text, result?.draft?.language || draftLanguage);
    setIsSpeaking(false);
  }

  function handleStopSpeak() {
    stopSpeaking();
    setIsSpeaking(false);
  }

  return (
    <section className="panel-card" aria-label="Standalone Message Draft Generator">
      <div className="panel-header-row">
        <div>
          <h2>Message Draft Studio</h2>
          <p className="muted-copy small">
            Prepare personalized reminders using verified client records. Drafts require manual review and are never sent automatically.
          </p>
        </div>
      </div>

      <form className="crud-form-card" onSubmit={handleSubmit}>
        <div className="form-grid-two">
          <div className="field-group">
            <label htmlFor="draft-client-select">Target Client</label>
            <select
              id="draft-client-select"
              value={clientId}
              onChange={(e) => {
                const nextId = e.target.value;
                setClientId(nextId);
                const found = clients.find((c) => c.client_id === nextId);
                if (found) {
                  onSelectClient(found);
                }
              }}
              disabled={isGenerating || clients.length === 0}
            >
              {clients.length === 0 && <option value="">No assigned clients</option>}
              {clients.map((client) => (
                <option key={client.client_id} value={client.client_id}>
                  {client.name} ({client.town || '—'}) · {client.client_id}
                </option>
              ))}
            </select>
          </div>

          <div className="field-group">
            <label htmlFor="draft-language-select">Draft Language</label>
            <select
              id="draft-language-select"
              value={draftLanguage}
              onChange={(e) => setDraftLanguage(e.target.value)}
              disabled={isGenerating}
            >
              {LANGUAGE_OPTIONS.map((opt) => (
                <option key={opt.code} value={opt.code}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div className="field-group">
            <label htmlFor="draft-topic-select">Topic</label>
            <select
              id="draft-topic-select"
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              disabled={isGenerating}
            >
              {TOPIC_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div className="field-group">
            <label htmlFor="draft-custom-note">Optional Agent Note (subject to safety rules)</label>
            <input
              id="draft-custom-note"
              type="text"
              value={customNote}
              onChange={(e) => setCustomNote(e.target.value)}
              placeholder="e.g. Mention office hours Monday–Friday"
              disabled={isGenerating}
              maxLength={300}
            />
          </div>
        </div>

        {errorMessage && (
          <div className="alert error" role="alert">
            {errorMessage}
          </div>
        )}

        <div className="panel-actions-row">
          <button
            type="submit"
            className="primary-btn"
            disabled={isGenerating || clients.length === 0}
          >
            {isGenerating ? 'Generating Draft...' : 'Generate Draft Preview'}
          </button>
        </div>
      </form>

      {result && (
        <article className={`response-card decision-${result.decision}`} aria-label="Generated draft result">
          <div className="response-card-header">
            <span className={`decision-badge decision-${result.decision}`}>
              <DecisionIcon decision={result.decision} />
              <span>{String(result.decision || 'draft').toUpperCase()}</span>
            </span>
            {result.fallback_used ? (
              <span className="meta-pill">Deterministic Fallback</span>
            ) : result.reduced_functionality ? (
              <span className="meta-pill">Reduced Functionality</span>
            ) : null}
          </div>

          <p className="response-reply">{result.reply}</p>

          <EvidenceCapsule
            evidence={result.evidence}
            decision={result.decision}
            client={targetClient}
          />

          {result.draft && (
            <div className="preview-box draft-preview">
              <div className="preview-header">
                <strong>Reviewable Draft ({result.draft.language})</strong>
                <span className="preview-tag">Not sent automatically · Review required</span>
              </div>
              <p className="preview-text">{result.draft.message}</p>
              <div className="draft-actions">
                <button type="button" className="secondary-btn" onClick={handleCopy}>
                  <CopyIcon size={14} />
                  <span>{copied ? 'Copied Draft' : 'Copy Draft'}</span>
                </button>
                {isSpeaking ? (
                  <button type="button" className="voice-inline-btn active" onClick={handleStopSpeak}>
                    Stop Audio
                  </button>
                ) : (
                  <button
                    type="button"
                    className="voice-inline-btn"
                    disabled={!ttsSupported}
                    onClick={handleSpeak}
                  >
                    <VolumeIcon size={15} />
                    <span>Listen Draft</span>
                  </button>
                )}
              </div>
            </div>
          )}
        </article>
      )}
    </section>
  );
}
