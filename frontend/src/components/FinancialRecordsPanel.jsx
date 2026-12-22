import { useMemo, useState } from 'react';

function formatInrValue(value) {
  if (typeof value !== 'number') {
    return 'Unavailable';
  }
  return `₹${value.toLocaleString('en-IN')}`;
}

/**
 * Shared SIP & Insurance policy management view powered by /api/sip and /api/insurance.
 */
export function FinancialRecordsPanel({
  mode,
  records,
  clients,
  selectedClient,
  isLoading,
  errorMessage,
  onRefresh,
  onSelectClient,
  onAskAboutClient,
}) {
  const isSip = mode === 'sip';
  const [scopeToSelected, setScopeToSelected] = useState(false);
  const [activeRecordId, setActiveRecordId] = useState(null);

  const clientMap = useMemo(() => {
    const map = new Map();
    for (const c of clients || []) {
      map.set(c.client_id, c);
    }
    return map;
  }, [clients]);

  const visibleRecords = useMemo(() => {
    const list = Array.isArray(records) ? records : [];
    if (scopeToSelected && selectedClient?.client_id) {
      return list.filter((item) => item.client_id === selectedClient.client_id);
    }
    return list;
  }, [records, scopeToSelected, selectedClient?.client_id]);

  const activeRecord = useMemo(() => {
    if (visibleRecords.length === 0) {
      return null;
    }
    return (
      visibleRecords.find((item) => (isSip ? item.sip_id : item.policy_id) === activeRecordId) ||
      visibleRecords[0]
    );
  }, [visibleRecords, activeRecordId, isSip]);

  const title = isSip ? 'SIP Records' : 'Insurance Policies';
  const subtitle = isSip
    ? 'Agent-scoped mutual fund Systematic Investment Plans (GET /api/sip)'
    : 'Agent-scoped client insurance policies and renewal dates (GET /api/insurance)';

  return (
    <section className="panel-card" aria-label={title}>
      <div className="panel-header-row">
        <div>
          <h2>{title}</h2>
          <p className="muted-copy small">{subtitle}</p>
        </div>
        <div className="panel-actions-row">
          {selectedClient && (
            <button
              type="button"
              className={`secondary-btn ${scopeToSelected ? 'active-filter' : ''}`}
              aria-pressed={scopeToSelected}
              onClick={() => setScopeToSelected((prev) => !prev)}
            >
              {scopeToSelected
                ? `Filtered: ${selectedClient.name}`
                : `Filter by ${selectedClient.name}`}
            </button>
          )}
          <button type="button" className="secondary-btn" onClick={onRefresh} disabled={isLoading}>
            {isLoading ? 'Refreshing...' : 'Refresh'}
          </button>
        </div>
      </div>

      {isLoading && visibleRecords.length === 0 && (
        <div className="state-box loading-box" role="status">
          <span className="spinner" aria-hidden="true" />
          <span>Loading {isSip ? 'SIP records' : 'insurance policies'}...</span>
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

      {!isLoading && !errorMessage && visibleRecords.length === 0 && (
        <div className="state-box">
          {scopeToSelected && selectedClient
            ? `No ${isSip ? 'SIP records' : 'insurance policies'} found for ${selectedClient.name}.`
            : `No ${isSip ? 'SIP records' : 'insurance policies'} assigned to your clients.`}
        </div>
      )}

      {!isLoading && !errorMessage && visibleRecords.length > 0 && (
        <div className="records-split-grid">
          <ul className="records-list" aria-label={`${title} list`}>
            {visibleRecords.map((item) => {
              const id = isSip ? item.sip_id : item.policy_id;
              const owner = clientMap.get(item.client_id);
              const isSelected = activeRecord && (isSip ? activeRecord.sip_id : activeRecord.policy_id) === id;
              const amount = isSip ? formatInrValue(item.amount_inr) : formatInrValue(item.premium_inr);
              const dateLabel = isSip ? item.next_due : item.renewal_date;
              const titleText = isSip ? item.fund_name : item.policy_name;

              return (
                <li key={id}>
                  <button
                    type="button"
                    className={`record-row-card ${isSelected ? 'selected' : ''}`}
                    onClick={() => setActiveRecordId(id)}
                  >
                    <div className="record-row-top">
                      <strong>{titleText}</strong>
                      <span className="task-status-pill status-pending">{item.status || 'active'}</span>
                    </div>
                    <div className="record-row-meta">
                      <span>{owner ? `${owner.name} (${owner.town || 'Unknown'})` : item.client_id}</span>
                      <span>
                        {amount} · {isSip ? 'Due' : 'Renewal'}: {dateLabel || 'Unavailable'}
                      </span>
                    </div>
                    <div className="small muted-copy">{id} · Client {item.client_id}</div>
                  </button>
                </li>
              );
            })}
          </ul>

          {activeRecord && (
            <aside className="record-detail-card" aria-label="Selected record details">
              <div className="record-detail-head">
                <span className="record-id-tag">
                  {isSip ? activeRecord.sip_id : activeRecord.policy_id}
                </span>
                <span className="task-status-pill status-pending">{activeRecord.status || 'active'}</span>
              </div>
              <h3>{isSip ? activeRecord.fund_name : activeRecord.policy_name}</h3>

              <dl className="detail-kv-grid">
                <div>
                  <dt>Client</dt>
                  <dd>
                    {clientMap.get(activeRecord.client_id)?.name || activeRecord.client_id} (
                    {activeRecord.client_id})
                  </dd>
                </div>
                <div>
                  <dt>Town</dt>
                  <dd>{clientMap.get(activeRecord.client_id)?.town || 'Unavailable'}</dd>
                </div>
                <div>
                  <dt>{isSip ? 'SIP Amount' : 'Premium'}</dt>
                  <dd>
                    {formatInrValue(isSip ? activeRecord.amount_inr : activeRecord.premium_inr)}
                  </dd>
                </div>
                <div>
                  <dt>{isSip ? 'Next Instalment Date' : 'Renewal Date'}</dt>
                  <dd>{(isSip ? activeRecord.next_due : activeRecord.renewal_date) || 'Unavailable'}</dd>
                </div>
              </dl>

              <div className="panel-actions-row">
                {clientMap.get(activeRecord.client_id) && (
                  <button
                    type="button"
                    className="primary-btn"
                    onClick={() => {
                      const owner = clientMap.get(activeRecord.client_id);
                      if (owner) {
                        onSelectClient(owner);
                        onAskAboutClient();
                      }
                    }}
                  >
                    Ask Assistant About {clientMap.get(activeRecord.client_id)?.name}
                  </button>
                )}
              </div>
            </aside>
          )}
        </div>
      )}
    </section>
  );
}
