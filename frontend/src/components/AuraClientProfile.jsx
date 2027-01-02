import { AuraNavIcon } from './AuraNavIcon.jsx';

const money = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
});

const languages = {
  en: 'English',
  te: 'Telugu',
  hi: 'Hindi',
  ta: 'Tamil',
  ur: 'Urdu',
};

function formatAmount(value) {
  return typeof value === 'number' && Number.isFinite(value)
    ? money.format(value)
    : 'Amount unavailable';
}

function isActive(record) {
  return String(record.status).toLowerCase() === 'active';
}

function RecordList({ records, type }) {
  const sip = type === 'sip';

  return (
    <details className="aura-profile-section" open>
      <summary>
        {sip ? 'SIP records' : 'Insurance policies'}
        <span>{records.length}</span>
      </summary>

      {!records.length && (
        <p className="aura-profile-muted">No recorded {sip ? 'SIPs' : 'policies'}.</p>
      )}

      {records.map((record) => (
        <div className="aura-profile-record"
          key={sip ? record.sip_id : record.policy_id}>
          <div className="aura-profile-record-top">
            <small>{sip ? record.sip_id : record.policy_id}</small>
            <small>{record.status || 'Status unavailable'}</small>
          </div>

          <strong>{sip ? record.fund_name : record.policy_name}</strong>

          <div className="aura-profile-amount">
            {formatAmount(sip ? record.amount_inr : record.premium_inr)}
          </div>

          <small>
            {sip ? 'Next due' : 'Renewal'}: {(
              sip ? record.next_due : record.renewal_date
            ) || 'Not recorded'}
          </small>
        </div>
      ))}
    </details>
  );
}

export function AuraClientProfile({
  client, clientsLoading, clientsError,
  tasks, tasksLoading, tasksError, previewMode,
  onChangeClient, onClearClient, onShowTasks, onNavigate,
}) {
  if (!client) {
    return (
      <section className="aura-profile">
        <p role="status">
          {clientsLoading
            ? 'Loading client details...'
            : clientsError
              ? 'Client details are unavailable. Retry in Clients.'
              : 'Select a client to view their financial records.'}
        </p>
        <button className="secondary-btn" onClick={onChangeClient}>
          Choose client
        </button>
      </section>
    );
  }

  const sips = client.sip_records || [];
  const policies = client.insurance_policies || [];
  const consent = client.messaging_consent === true;

  const followups = tasks
    .filter((task) =>
      task.client_id === client.client_id &&
      String(task.status).toLowerCase() === 'pending'
    )
    .sort((a, b) =>
      String(a.due || '9999').localeCompare(String(b.due || '9999'))
    );

  const initials = String(client.name || 'Client')
    .split(/\s+/)
    .map((part) => part[0] || '')
    .slice(0, 2)
    .join('')
    .toUpperCase();

  return (
    <section className="aura-profile" aria-label="Selected client profile">
      <div className="aura-profile-identity">
        <div className="aura-profile-avatar" aria-hidden="true">
          {initials}
        </div>
        <div>
          <h2>{client.name}</h2>
          <p>{client.town || 'Town unavailable'} · {client.client_id}</p>
        </div>
      </div>

      <div className="aura-profile-tags">
        <span>Risk: {client.risk_preference || 'Unknown'}</span>
        <span>{languages[client.preferred_language]
          || client.preferred_language || 'Language unknown'}</span>
      </div>

      <p className={`aura-profile-consent ${consent ? 'granted' : 'denied'}`}>
        {consent ? 'Messaging consent on file' : 'Messaging consent unavailable'}
      </p>

      <div className="aura-profile-actions">
        <button type="button" className="primary-btn"
          onClick={() => onNavigate('assistant')}>
          <AuraNavIcon tab="assistant" />
          Ask Assistant
        </button>

        <button type="button" className="secondary-btn"
          disabled={previewMode}
          onClick={() => onNavigate('ledger')}>
          Open Ledger
        </button>

        <button type="button" className="secondary-btn"
          onClick={() => onNavigate('clients')}>
          Full profile
        </button>
      </div>

      <RecordList records={sips} type="sip" />

      <RecordList records={policies} type="insurance" />

      <details className="aura-profile-section" open>
        <summary>
          Pending follow-ups
          <span>{tasksLoading || tasksError ? '—' : followups.length}</span>
        </summary>

        {tasksLoading ? (
          <p role="status">Loading follow-ups...</p>
        ) : tasksError ? (
          <p role="status">Follow-ups unavailable.</p>
        ) : !followups.length ? (
          <p className="aura-profile-muted">No pending follow-ups recorded.</p>
        ) : (
          followups.map((task) => (
            <div className="aura-profile-record" key={task.task_id}>
              <small>Due: {task.due || 'Not recorded'}</small>
              <p>{task.note}</p>
            </div>
          ))
        )}

        <button type="button" className="text-btn" onClick={onShowTasks}>
          Manage scheduled tasks
        </button>
      </details>

      <div className="aura-profile-reminders">
        <h3>Prepare reminders</h3>

        <button type="button" className="secondary-btn"
          disabled={!consent || !sips.some(isActive)}
          onClick={() => onNavigate('drafts', 'sip')}>
          SIP reminder
        </button>

        <button type="button" className="secondary-btn"
          disabled={!consent || !policies.some(isActive)}
          onClick={() => onNavigate('drafts', 'insurance')}>
          Policy reminder
        </button>

        {!consent && (
          <small className="aura-profile-muted">
            Messaging consent is required.
          </small>
        )}
      </div>

      <footer className="aura-profile-footer">
        <button type="button" className="secondary-btn" onClick={onChangeClient}>
          Change client
        </button>
        <button type="button" className="text-btn" onClick={onClearClient}>
          Clear
        </button>
      </footer>
    </section>
  );
}
