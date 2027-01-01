import { useEffect, useState } from 'react';
import { LANGUAGE_OPTIONS } from './ChatPanel.jsx';

const CLIENT_LANGUAGE_OPTIONS = [
  ...LANGUAGE_OPTIONS,
  { code: 'ur', label: 'Urdu · اردو (ur)' },
];

const RISK_OPTIONS = [
  { value: 'low', label: 'Low Risk' },
  { value: 'moderate', label: 'Moderate Risk' },
  { value: 'high', label: 'High Risk' },
];

export function ClientManagerPanel({
  clients,
  selectedClient,
  onSelectClient,
  onCreateClient,
  onUpdateClient,
  onOpenAssistant,
}) {
  const [formMode, setFormMode] = useState(selectedClient ? 'edit' : 'create');
  const [name, setName] = useState('');
  const [town, setTown] = useState('');
  const [riskPreference, setRiskPreference] = useState('low');
  const [preferredLanguage, setPreferredLanguage] = useState('en');
  const [messagingConsent, setMessagingConsent] = useState(false);

  const [isSaving, setIsSaving] = useState(false);
  const [formError, setFormError] = useState('');
  const [formSuccess, setFormSuccess] = useState('');

  useEffect(() => {
    setFormError('');
    if (formMode === 'edit' && selectedClient) {
      setName(selectedClient.name || '');
      setTown(selectedClient.town || '');
      setRiskPreference(selectedClient.risk_preference || 'low');
      setPreferredLanguage(selectedClient.preferred_language || 'en');
      setMessagingConsent(selectedClient.messaging_consent === true);
    } else if (formMode === 'create') {
      setName('');
      setTown('');
      setRiskPreference('low');
      setPreferredLanguage('en');
      setMessagingConsent(false);
    }
  }, [formMode, selectedClient?.client_id]);

  function startCreate() {
    setFormSuccess('');
    setFormError('');
    setFormMode('create');
  }

  function startEdit() {
    if (!selectedClient) {
      return;
    }
    setFormSuccess('');
    setFormError('');
    setFormMode('edit');
  }

  async function handleSubmit(event) {
    event.preventDefault();
    const cleanName = name.trim();
    const cleanTown = town.trim();
    if (cleanName.length < 2 || cleanTown.length < 2) {
      setFormError('Client name and town must each have at least 2 characters.');
      return;
    }

    setIsSaving(true);
    setFormError('');
    setFormSuccess('');
    try {
      if (formMode === 'create') {
        const created = await onCreateClient({
          name: cleanName,
          town: cleanTown,
          risk_preference: riskPreference,
          preferred_language: preferredLanguage,
          messaging_consent: messagingConsent,
        });
        setFormSuccess(`Created client ${created.name} (${created.client_id}).`);
        setFormMode('edit');
      } else if (selectedClient) {
        const updated = await onUpdateClient(selectedClient.client_id, {
          name: cleanName,
          town: cleanTown,
          risk_preference: riskPreference,
          preferred_language: preferredLanguage,
          ...(messagingConsent !== selectedClient.messaging_consent
            ? { messaging_consent: messagingConsent }
            : {}),
        });
        setFormSuccess(`Updated profile for ${updated.name} (${updated.client_id}).`);
      }
    } catch (err) {
      setFormError(err?.message || 'Unable to save client changes.');
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <section className="panel-card" aria-label="Client Management">
      <div className="panel-header-row">
        <div>
          <h2>Client Directory & Profile</h2>
          <p className="muted-copy small">
            View assigned client details, add new clients, or update existing client profiles.
          </p>
        </div>
        <div className="panel-actions-row">
          <button
            type="button"
            className={formMode === 'create' ? 'primary-btn' : 'secondary-btn'}
            onClick={startCreate}
          >
            + Add Client
          </button>
          {selectedClient && (
            <button
              type="button"
              className={formMode === 'edit' ? 'primary-btn' : 'secondary-btn'}
              onClick={startEdit}
            >
              Edit Selected
            </button>
          )}
        </div>
      </div>

      {selectedClient && (
        <div className="client-profile-banner">
          <div className="client-profile-summary">
            <div>
              <strong>
                {selectedClient.name} · {selectedClient.client_id}
              </strong>
              <p className="small muted-copy">
                {selectedClient.town || 'No town'} · Risk: {selectedClient.risk_preference} · Language:{' '}
                {selectedClient.preferred_language} · SIPs: {selectedClient.sip_records?.length ?? 0} ·
                Policies: {selectedClient.insurance_policies?.length ?? 0}
              </p>
            </div>
            <button
              type="button"
              className="secondary-btn"
              onClick={() => onOpenAssistant(selectedClient)}
            >
              Ask AI About {selectedClient.name}
            </button>
          </div>
        </div>
      )}

      <div className="client-crud-layout">
        <form className="crud-form-card" onSubmit={handleSubmit}>
          <h3>
            {formMode === 'create'
              ? 'Create Assigned Client (POST /api/clients)'
              : selectedClient
                ? `Edit ${selectedClient.name} (${selectedClient.client_id})`
                : 'Select a Client to Edit'}
          </h3>

          {formMode === 'edit' && !selectedClient ? (
            <div className="state-box">
              Select a client from the sidebar list or click <strong>+ Add Client</strong> above.
            </div>
          ) : (
            <>
              <div className="form-grid-two">
                <div className="field-group">
                  <label htmlFor="client-form-name">Client Name</label>
                  <input
                    id="client-form-name"
                    type="text"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="e.g. Suresh Reddy"
                    disabled={isSaving}
                    required
                  />
                </div>
                <div className="field-group">
                  <label htmlFor="client-form-town">Town / Location</label>
                  <input
                    id="client-form-town"
                    type="text"
                    value={town}
                    onChange={(e) => setTown(e.target.value)}
                    placeholder="e.g. Medchal"
                    disabled={isSaving}
                    required
                  />
                </div>
                <div className="field-group">
                  <label htmlFor="client-form-risk">Risk Preference</label>
                  <select
                    id="client-form-risk"
                    value={riskPreference}
                    onChange={(e) => setRiskPreference(e.target.value)}
                    disabled={isSaving}
                  >
                    {RISK_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field-group">
                  <label htmlFor="client-form-lang">Preferred Language</label>
                  <select
                    id="client-form-lang"
                    value={preferredLanguage}
                    onChange={(e) => setPreferredLanguage(e.target.value)}
                    disabled={isSaving}
                  >
                    {CLIENT_LANGUAGE_OPTIONS.map((opt) => (
                      <option key={opt.code} value={opt.code}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={messagingConsent}
                  onChange={(e) => setMessagingConsent(e.target.checked)}
                  disabled={isSaving}
                />
                <span>Client messaging consent enabled (for reviewable reminder drafts)</span>
              </label>

              {formError && (
                <div className="alert error" role="alert">
                  {formError}
                </div>
              )}
              {formSuccess && (
                <div className="alert success" role="status">
                  {formSuccess}
                </div>
              )}

              <div className="panel-actions-row">
                <button type="submit" className="primary-btn" disabled={isSaving}>
                  {isSaving
                    ? 'Saving...'
                    : formMode === 'create'
                      ? 'Create Client'
                      : 'Save Client Changes'}
                </button>
              </div>
            </>
          )}
        </form>

        <div className="quick-pick-card">
          <h3>Quick Select Client ({clients.length})</h3>
          {clients.length === 0 ? (
            <div className="state-box">No clients assigned yet.</div>
          ) : (
            <ul className="quick-client-pills">
              {clients.map((client) => (
                <li key={client.client_id}>
                  <button
                    type="button"
                    className={`secondary-btn ${
                      selectedClient?.client_id === client.client_id ? 'active-filter' : ''
                    }`}
                    onClick={() => {
                      onSelectClient(client);
                      setFormMode('edit');
                      setFormSuccess('');
                    }}
                  >
                    {client.name} ({client.town || '—'})
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </section>
  );
}
