import { useEffect, useRef, useState } from 'react';

export function AuraCommandPalette({
  clients, tabs, theme, onNavigate,
  onOpenTasks, onSelectClient,
}) {
  const dialog = useRef(null);
  const input = useRef(null);
  const [query, setQuery] = useState('');

  function open() {
    const node = dialog.current;
    if (!node || node.open) return;
    setQuery('');
    node.showModal();
    input.current?.focus();
  }

  function close() {
    dialog.current?.close();
  }

  useEffect(() => {
    function shortcut(event) {
      if (
        (event.metaKey || event.ctrlKey) &&
        event.key.toLowerCase() === 'k'
      ) {
        event.preventDefault();
        if (!event.repeat) open();
      }
    }

    window.addEventListener('keydown', shortcut);
    return () => window.removeEventListener('keydown', shortcut);
  }, []);

  const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean);

  function matches(value) {
    const text = String(value).toLowerCase();
    return terms.every((term) => text.includes(term));
  }

  const aliases = {
    assistant: 'ask voice question',
    ledger: 'promise payment commitment evidence',
    pulse: 'alerts monitoring',
    clients: 'customer directory',
    insurance: 'policy renewal',
    sips: 'investment fund',
    drafts: 'messages reminders',
    history: 'activity',
  };

  const pages = tabs.filter((tab) =>
    matches(`${tab.label} ${aliases[tab.id] || ''}`)
  );

  const showTasks = matches('scheduled tasks follow ups callbacks');

  const clientMatches = terms.length
    ? clients.filter((client) =>
        matches(`${client.name} ${client.town || ''} ${client.client_id}`)
      )
    : [];

  const visibleClients = clientMatches.slice(0, 12);

  function activate(action) {
    close();
    action();
  }

  function navigateKeys(event) {
    if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return;

    const results = [...dialog.current.querySelectorAll(
      'button[data-aura-result]'
    )];

    if (!results.length) return;

    event.preventDefault();

    const current = results.indexOf(document.activeElement);
    const next = event.key === 'ArrowDown'
      ? (current + 1) % results.length
      : current <= 0 ? results.length - 1 : current - 1;

    results[next].focus();
  }

  return (
    <>
      <button
        type="button"
        className="aura-search-trigger"
        title="Search FINTRIX"
        aria-label="Search FINTRIX"
        aria-keyshortcuts="Meta+K Control+K"
        onClick={open}
      >
        <span aria-hidden="true">⌕</span>
        <span>Search</span>
      </button>

      <dialog
        ref={dialog}
        className={`aura-command-dialog ${theme === 'dark' ? 'is-dark' : ''}`}
        aria-labelledby="aura-command-title"
        onClose={() => setQuery('')}
        onKeyDown={navigateKeys}
      >
        <header className="aura-command-header">
          <h2 id="aura-command-title">Search FINTRIX</h2>
          <button type="button" onClick={close} aria-label="Close search">
            Esc
          </button>
        </header>

        <input
          ref={input}
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Client, town, ID or page..."
          aria-label="Search assigned clients and workspace pages"
        />

        <div className="aura-command-results">
          {visibleClients.length > 0 && (
            <>
              <h3>Assigned clients</h3>
              {visibleClients.map((client) => (
                <button
                  key={client.client_id}
                  type="button"
                  data-aura-result
                  onClick={() => activate(() => onSelectClient(client))}
                >
                  <span>
                    <strong>{client.name}</strong>
                    <small>{client.town || 'Town unavailable'} · {client.client_id}</small>
                  </span>
                  <span aria-hidden="true">↗</span>
                </button>
              ))}
              {clientMatches.length > 12 && (
                <small>Showing 12 of {clientMatches.length}. Refine your search.</small>
              )}
            </>
          )}

          {(pages.length > 0 || showTasks) && (
            <h3>Workspace</h3>
          )}

          {pages.map((tab) => (
            <button
              type="button"
              key={tab.id}
              data-aura-result
              onClick={() => activate(() => onNavigate(tab.id))}
            >
              <strong>{tab.label}</strong>
              <span aria-hidden="true">›</span>
            </button>
          ))}

          {showTasks && (
            <button
              type="button"
              data-aura-result
              onClick={() => activate(onOpenTasks)}
            >
              <strong>Scheduled tasks</strong>
              <span aria-hidden="true">›</span>
            </button>
          )}

          {!pages.length && !showTasks && !visibleClients.length && (
            <p role="status">No matching clients or pages.</p>
          )}
        </div>

        <footer>↑ ↓ Navigate · Enter to open · Esc to close</footer>
      </dialog>
    </>
  );
}
