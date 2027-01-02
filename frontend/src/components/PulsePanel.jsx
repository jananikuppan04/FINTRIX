import { useEffect, useState } from 'react';
import { fetchPulse } from '../api/client.js';
import '../pulse.css';

const FILTERS = [
  ['all', 'All alerts'],
  ['high', 'Needs attention'],
  ['sip_due', 'SIPs'],
  ['insurance_renewal', 'Insurance'],
  ['callback', 'Follow-ups'],
  ['commitment_review', 'Commitments'],
];

const KIND_LABELS = {
  sip_due: 'SIP instalment',
  insurance_renewal: 'Insurance renewal',
  callback: 'Client follow-up',
  commitment_review: 'Commitment review',
};

const currency = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  maximumFractionDigits: 2,
});

function formatDate(value) {
  return new Intl.DateTimeFormat('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(new Date(value + 'T00:00:00Z'));
}

function dueLabel(days) {
  if (days < 0) {
    return `${Math.abs(days)} day(s) overdue`;
  }
  if (days === 0) return 'Due today';
  if (days === 1) return 'Due tomorrow';
  return `Due in ${days} days`;
}

export function PulsePanel({
  token, agentId, clients, previewMode,
  onUnauthorized, onOpenClient, onOpenDraft, onOpenLedger,
}) {
  const [windowDays, setWindowDays] = useState(14);
  const [filter, setFilter] = useState('all');
  const [query, setQuery] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    if (previewMode || !token) return;

    let cancelled = false;
    setLoading(true);
    setData(null);
    setError('');

    fetchPulse(token, windowDays)
      .then((result) => {
        if (cancelled) return;

        if (result?.agent_id !== agentId ||
            !Array.isArray(result?.alerts) ||
            !result?.summary) {
          throw new Error('Invalid Pulse response.');
        }

        setData(result);
      })
      .catch((err) => {
        if (cancelled) return;

        if (err?.status === 401) {
          onUnauthorized('Your session expired. Please sign in again.');
          return;
        }

        setError(err?.message || 'Unable to load alerts.');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => { cancelled = true; };
  }, [token, agentId, windowDays, refresh, previewMode, onUnauthorized]);

  const snapshot = data?.window_days === windowDays ? data : null;
  const summary = snapshot?.summary;

  const normalizedQuery = query.trim().toLowerCase();

  const metricFilters = {
    high: 'high',
    sip: 'sip_due',
    insurance: 'insurance_renewal',
    callback: 'callback',
    commitment: 'commitment_review',
  };

  const visibleAlerts = (snapshot?.alerts || []).filter((alert) => {
    const matchesFilter = filter === 'all' ||
      (filter === 'high'
        ? alert.priority === 'high'
        : alert.kind === filter);

    const matchesSearch = [
      alert.client_name, alert.client_id,
      alert.town, alert.record_id,
      alert.title, alert.description,
    ].some((value) =>
      String(value || '').toLowerCase().includes(normalizedQuery)
    );

    return matchesFilter && matchesSearch;
  });

  return (
    <section className="pulse-panel">
      <header className="pulse-header">
        <div>

          <h1>FINTRIX Pulse</h1>
          <p>Upcoming financial events, follow-ups and payment commitment reviews.</p>
        </div>
        {!previewMode && (
          <div className="pulse-controls">
            <select
              aria-label="Alert monitoring window"
              value={windowDays}
              onChange={(event) => setWindowDays(Number(event.target.value))}
            >
              <option value={7}>Next 7 days</option>
              <option value={14}>Next 14 days</option>
              <option value={30}>Next 30 days</option>
              <option value={90}>Next 90 days</option>
            </select>
            <button
              type="button"
              className="pulse-button"
              disabled={loading}
              onClick={() => setRefresh((value) => value + 1)}
            >
              Refresh
            </button>
          </div>
        )}
      </header>

      {previewMode ? (
        <div className="pulse-empty">
          Sign in with a real agent account to retrieve financial alerts.
          Pulse does not generate mock financial records.
        </div>
      ) : error ? (
        <div className="pulse-empty" role="alert">
          <p>{error}</p>
          <button
            type="button"
            className="pulse-button"
            onClick={() => setRefresh((value) => value + 1)}
          >
            Retry
          </button>
        </div>
      ) : loading || !snapshot ? (
        <div className="pulse-empty" role="status">
          Loading your financial alerts...
        </div>
      ) : (
        <>
          <div className="pulse-snapshot">
            As of {formatDate(snapshot.as_of)} · {windowDays}-day window
          </div>
          <div className="pulse-metrics">
            {[
              ['Needs attention', summary.needs_attention, 'high'],
              ['Upcoming SIPs', summary.upcoming_sips, 'sip'],
              ['Insurance renewals', summary.upcoming_renewals, 'insurance'],
              ['Pending follow-ups',
                summary.today_followups + summary.overdue_followups +
                summary.upcoming_followups, 'callback'],
              ['Commitment reviews',
                snapshot.commitments_available
                  ? summary.commitment_reviews
                  : '—', 'commitment'],
            ].map(([label, count, style]) => (
              <button type="button"
                className={`pulse-metric glass-filter-metric ${style}`}
                key={label}
                aria-pressed={filter === metricFilters[style]}
                disabled={style === 'commitment'
                  && !snapshot.commitments_available}
                onClick={() => setFilter(
                  filter === metricFilters[style]
                    ? 'all'
                    : metricFilters[style]
                )}>
                <span>{label}</span>
                <strong>{count}</strong>
              </button>
            ))}
          </div>

          {!snapshot.commitments_available ? (
            <p className="pulse-data-note" role="status">
              Commitment reviews are currently unavailable.
              Other financial alerts remain active.
            </p>
          ) : (
            <p className="pulse-data-note">
              Commitment reviews are included regardless of the selected date window.
            </p>
          )}

          <div className="pulse-feed-header">
            <h2>Action feed</h2>
            <span>
              {filter === 'all' && !normalizedQuery
                ? `${snapshot.alerts.length} alerts`
                : `${visibleAlerts.length} of ${snapshot.alerts.length} alerts`}
            </span>
          </div>

          <div className="glass-filter-toolbar">
            <input type="search"
              aria-label="Search financial alerts"
              placeholder="Search client, town or record ID"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
            {(query || filter !== 'all') && (
              <button type="button" className="pulse-button"
                onClick={() => {
                  setQuery('');
                  setFilter('all');
                }}>
                Clear filters
              </button>
            )}
          </div>

          <div className="pulse-filters" aria-label="Filter alerts">
            {FILTERS.map(([value, label]) => (
              <button
                type="button"
                key={value}
                aria-pressed={filter === value}
                onClick={() => setFilter(value)}
              >
                {label}
              </button>
            ))}
          </div>

          {summary.records_without_valid_date > 0 && (
            <p className="pulse-data-note">
              {summary.records_without_valid_date} active or pending record(s)
              have no valid due date and require review.
            </p>
          )}

          <div className="pulse-feed">
            {visibleAlerts.length === 0 && (
              <div className="pulse-empty">
                {filter === 'commitment_review' && !snapshot.commitments_available
                  ? 'Commitment review data is unavailable.'
                  : 'No alerts match this filter.'}
              </div>
            )}

            {visibleAlerts.map((alert) => {
              const client = clients.find(
                (item) => item.client_id === alert.client_id
              );

              return (
                <article
                  className={`pulse-alert priority-${alert.priority}`}
                  key={alert.alert_id}
                >
                  <div className="pulse-alert-top">
                    <span className={`pulse-priority ${alert.priority}`}>
                      {alert.priority.toUpperCase()} PRIORITY
                    </span>
                    <span className="pulse-due">
                      {alert.kind === 'commitment_review' ? 'Promise · ' : ''}
                      {dueLabel(alert.days_until_due)}
                    </span>
                  </div>

                  <div className="pulse-alert-body">
                    <div>
                      <span className="pulse-category">
                        {alert.kind === 'commitment_review'
                          ? alert.title
                          : KIND_LABELS[alert.kind]}
                      </span>
                      <h3>{alert.client_name}</h3>
                      <p>{alert.town || 'Location not recorded'} · {alert.client_id}</p>
                    </div>
                    <div className="pulse-record-value">
                      {alert.amount_inr != null && (
                        <strong>{currency.format(alert.amount_inr)}</strong>
                      )}
                      <span>{formatDate(alert.due_date)}</span>
                    </div>
                  </div>

                  <p className="pulse-description">{alert.description}</p>

                  <details className="pulse-evidence">
                    <summary>
                      Evidence · {alert.evidence.length} references
                    </summary>
                    <div className="pulse-reference-list">
                      {alert.evidence.map((reference) =>
                        <code key={reference}>{reference}</code>
                      )}
                    </div>
                  </details>

                  <div className="pulse-alert-footer">
                    <span className={
                      alert.messaging_consent
                        ? 'pulse-consent granted'
                        : 'pulse-consent denied'
                    }>
                      {alert.messaging_consent
                        ? 'Messaging consent on file'
                        : 'No messaging consent'}
                    </span>
                    <div className="pulse-actions">
                      <button
                        type="button"
                        className="pulse-button"
                        disabled={!client}
                        onClick={() => onOpenClient(client)}
                      >
                        Open client
                      </button>
                      {alert.kind === 'commitment_review' && (
                        <button
                          type="button"
                          className="pulse-button primary"
                          disabled={!client}
                          onClick={() => onOpenLedger(client)}
                        >
                          Open Ledger
                        </button>
                      )}
                      {(alert.kind === 'sip_due' ||
                        alert.kind === 'insurance_renewal') && (
                        <button
                          type="button"
                          className="pulse-button primary"
                          disabled={!client || !alert.messaging_consent}
                          onClick={() => onOpenDraft(
                            client,
                            alert.kind === 'insurance_renewal'
                              ? 'insurance'
                              : 'sip'
                          )}
                        >
                          Prepare reminder
                        </button>
                      )}
                    </div>
                  </div>
                </article>
              );
            })}
          </div>

          <p className="pulse-data-note">
            Financial due dates do not confirm payment status.
            All reminders require review and consent validation.
            Nothing is sent automatically.
          </p>
        </>
      )}
    </section>
  );
}
