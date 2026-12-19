import { useMemo, useState } from 'react';
import { SearchIcon } from './Icons.jsx';

function formatInr(amount) {
  if (typeof amount !== 'number') {
    return null;
  }
  return `₹${amount.toLocaleString('en-IN')}`;
}

function getInitials(name) {
  const parts = String(name || '')
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (parts.length === 0) {
    return 'CL';
  }
  if (parts.length === 1) {
    return parts[0].slice(0, 2).toUpperCase();
  }
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

export function ClientList({
  clients,
  selectedClientId,
  onSelectClient,
  isLoading,
  errorMessage,
  onRetry,
}) {
  const [searchQuery, setSearchQuery] = useState('');

  const filteredClients = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) {
      return clients;
    }
    return clients.filter((client) => {
      const name = (client?.name || '').toLowerCase();
      const town = (client?.town || '').toLowerCase();
      const clientId = (client?.client_id || '').toLowerCase();
      return name.includes(q) || town.includes(q) || clientId.includes(q);
    });
  }, [clients, searchQuery]);

  return (
    <aside className="client-sidebar" aria-label="Assigned Clients">
      <div className="sidebar-header">
        <div>
          <h2>Assigned Clients</h2>
          <p className="muted-copy small">
            {isLoading ? 'Loading directory...' : `${clients.length} client${clients.length === 1 ? '' : 's'}`}
          </p>
        </div>
        {selectedClientId && (
          <button
            type="button"
            className="text-btn"
            onClick={() => onSelectClient(null)}
            title="Clear selected client"
          >
            Clear
          </button>
        )}
      </div>

      <div className="search-wrap">
        <label className="sr-only" htmlFor="client-search">
          Filter clients by name, town, or ID
        </label>
        <span className="search-icon" aria-hidden="true">
          <SearchIcon />
        </span>
        <input
          id="client-search"
          type="search"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          placeholder="Search name, town, or ID..."
          disabled={isLoading}
        />
      </div>

      {isLoading && (
        <div className="state-box loading-box" role="status">
          <span className="spinner" aria-hidden="true" />
          <span>Loading your assigned clients...</span>
        </div>
      )}

      {!isLoading && errorMessage && (
        <div className="alert error" role="alert">
          <p>{errorMessage}</p>
          <button type="button" className="secondary-btn" onClick={onRetry}>
            Retry
          </button>
        </div>
      )}

      {!isLoading && !errorMessage && clients.length === 0 && (
        <div className="state-box">No clients are currently assigned to your account.</div>
      )}

      {!isLoading && !errorMessage && clients.length > 0 && filteredClients.length === 0 && (
        <div className="state-box">No assigned clients match “{searchQuery}”.</div>
      )}

      {!isLoading && !errorMessage && filteredClients.length > 0 && (
        <ul className="client-list" role="listbox" aria-label="Clients">
          {filteredClients.map((client) => {
            const isSelected = client.client_id === selectedClientId;
            const sipCount = client.sip_records?.length ?? 0;
            const policyCount = client.insurance_policies?.length ?? 0;
            const firstSip = client.sip_records?.[0];
            const firstPolicy = client.insurance_policies?.[0];
            const sipAmount = formatInr(firstSip?.amount_inr);
            const policyAmount = formatInr(firstPolicy?.premium_inr);
            const riskKey = String(client.risk_preference || 'low').toLowerCase();

            return (
              <li key={client.client_id}>
                <button
                  type="button"
                  role="option"
                  aria-selected={isSelected}
                  className={`client-card ${isSelected ? 'selected' : ''}`}
                  onClick={() => onSelectClient(client)}
                >
                  <div className="client-card-row">
                    <div className="client-avatar" aria-hidden="true">
                      {getInitials(client.name)}
                    </div>
                    <div className="client-main-info">
                      <div className="client-card-top">
                        <span className="client-name">{client.name}</span>
                        <span className="client-id">{client.client_id}</span>
                      </div>
                      <div className="client-town">{client.town} · Lang: {client.preferred_language}</div>
                    </div>
                  </div>

                  <div className="client-holdings">
                    <span className={`risk-pill risk-${riskKey}`}>Risk: {riskKey}</span>
                    <span className="holding-pill">
                      SIP: {sipCount > 0 ? `${sipCount}${sipAmount ? ` · ${sipAmount}` : ''}` : 'None'}
                    </span>
                    <span className="holding-pill">
                      Policy: {policyCount > 0 ? `${policyCount}${policyAmount ? ` · ${policyAmount}` : ''}` : 'None'}
                    </span>
                  </div>

                  {isSelected && <div className="selected-indicator">✓ Active Client</div>}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </aside>
  );
}
