import { useMemo, useState } from 'react';

export function HistoryPanel({
  history,
  isLoading,
  errorMessage,
  onRefresh,
}) {
  const [filterDecision, setFilterDecision] = useState('all');

  const filteredHistory = useMemo(() => {
    const items = Array.isArray(history) ? history : [];
    if (filterDecision === 'all') {
      return items;
    }
    return items.filter(
      (item) => String(item.decision || '').toLowerCase() === filterDecision
    );
  }, [history, filterDecision]);

  return (
    <section className="panel-card" aria-label="Agent Activity History">
      <div className="panel-header-row">
        <div>
          <h2>Activity & Interaction History</h2>
          <p className="muted-copy small">
            Agent-scoped compliance audit trail (GET /api/history). No raw audio or customer secrets are stored here.
          </p>
        </div>
        <div className="panel-actions-row">
          <select
            aria-label="Filter activity by decision"
            value={filterDecision}
            onChange={(e) => setFilterDecision(e.target.value)}
            className="compact-select"
          >
            <option value="all">All Decisions</option>
            <option value="allow">Allow / Committed</option>
            <option value="answer">Answer</option>
            <option value="draft">Draft</option>
            <option value="confirm">Confirm</option>
            <option value="clarify">Clarify</option>
            <option value="refuse">Refuse / Deny</option>
            <option value="deny">Deny</option>
          </select>
          <button type="button" className="secondary-btn" onClick={onRefresh} disabled={isLoading}>
            {isLoading ? 'Loading...' : 'Refresh'}
          </button>
        </div>
      </div>

      {isLoading && filteredHistory.length === 0 && (
        <div className="state-box loading-box" role="status">
          <span className="spinner" aria-hidden="true" />
          <span>Loading audit history...</span>
        </div>
      )}

      {!isLoading && errorMessage && (
        <div className="alert error" role="alert">
          <p>{errorMessage}</p>
          <button type="button" className="secondary-btn" onClick={onRefresh}>
            Retry
          </button>
        </div>
      )}

      {!isLoading && !errorMessage && filteredHistory.length === 0 && (
        <div className="state-box">No recorded audit history entries match this view.</div>
      )}

      {!isLoading && !errorMessage && filteredHistory.length > 0 && (
        <ul className="history-list" aria-label="Audit history entries">
          {filteredHistory.map((item) => {
            const decisionKey = String(item.decision || 'allow').toLowerCase();
            return (
              <li key={item.audit_id} className="history-item-card">
                <div className="record-row-top">
                  <strong>{item.operation || item.action}</strong>
                  <span className={`task-status-pill decision-pill-${decisionKey}`}>
                    {item.decision || item.status}
                  </span>
                </div>
                <div className="record-row-meta">
                  <span>
                    Target: {item.target_id || '—'} · Status: {item.status} · Reason:{' '}
                    {item.reason_code || 'ok'}
                  </span>
                  <span>{item.timestamp || item.created_at}</span>
                </div>
                <div className="small muted-copy">
                  Audit ID: {item.audit_id} · Agent: {item.agent_id}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
