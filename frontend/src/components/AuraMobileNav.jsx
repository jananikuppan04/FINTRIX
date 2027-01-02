import { useEffect, useRef } from 'react';
import { AuraNavIcon } from './AuraNavIcon.jsx';

const primaryIds = ['home', 'assistant', 'pulse', 'ledger'];

export function AuraMobileNav({ tabs, activeTab, onNavigate, onOpenTasks }) {
  const moreDialog = useRef(null);

  useEffect(() => {
    const media = window.matchMedia('(max-width: 768px)');

    function closeOnDesktop() {
      if (!media.matches && moreDialog.current?.open) {
        moreDialog.current.close();
      }
    }

    media.addEventListener('change', closeOnDesktop);
    return () => media.removeEventListener('change', closeOnDesktop);
  }, []);


  const primary = primaryIds
    .map((id) => tabs.find((tab) => tab.id === id))
    .filter(Boolean);

  const secondary = tabs.filter((tab) =>
    !primaryIds.includes(tab.id)
  );

  const secondaryActive = !primaryIds.includes(activeTab);

  function navigate(id) {
    moreDialog.current?.close();
    onNavigate(id);
  }

  return (
    <nav className="aura-mobile-navigation" aria-label="Mobile navigation">
      {primary.map((tab) => (
        <button
          type="button"
          key={tab.id}
          className={activeTab === tab.id ? 'active' : ''}
          aria-current={activeTab === tab.id ? 'page' : undefined}
          onClick={() => navigate(tab.id)}
        >
          <AuraNavIcon tab={tab.id} />
          <span>{tab.id === 'assistant' ? 'Ask' : tab.label}</span>
        </button>
      ))}

      <button
        type="button"
        className={secondaryActive ? 'active' : ''}
        aria-haspopup="dialog"
        aria-label="More workspace sections"
        onClick={() => moreDialog.current?.showModal()}
      >
        <span className="aura-more-icon" aria-hidden="true">•••</span>
        <span>More</span>
      </button>

      <dialog
        ref={moreDialog}
        className="aura-mobile-more"
        aria-labelledby="aura-mobile-more-title"
      >
        <header>
          <h2 id="aura-mobile-more-title">Workspace</h2>
          <button
            type="button"
            className="secondary-btn"
            onClick={() => moreDialog.current?.close()}
            aria-label="Close menu"
          >
            ×
          </button>
        </header>

        {secondary.map((tab) => (
          <button
            type="button"
            key={tab.id}
            className={`aura-more-row ${activeTab === tab.id ? 'active' : ''}`}
            aria-current={activeTab === tab.id ? 'page' : undefined}
            onClick={() => navigate(tab.id)}
          >
            <AuraNavIcon tab={tab.id} />
            <span>{tab.label}</span>
            <span aria-hidden="true">›</span>
          </button>
        ))}
        <button
          type="button"
          className="aura-more-row"
          onClick={() => {
            moreDialog.current?.close();
            onOpenTasks();
          }}
        >
          <AuraNavIcon tab="history" />
          <span>Scheduled tasks</span>
          <span aria-hidden="true">›</span>
        </button>
      </dialog>
    </nav>
  );
}
