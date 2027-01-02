export function AuraNavIcon({ tab }) {
  const paths = {
    home: <><path d="M3 10 12 3l9 7v11h-6v-7H9v7H3z"/></>,
    ledger: <><rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6M9 12h6m-6 4 2 2 4-4"/></>,
    pulse: <><path d="M2 12h4l3-7 5 14 3-7h5"/></>,
    assistant: <><path d="M12 2v4M12 18v4M2 12h4M18 12h4"/><circle cx="12" cy="12" r="5"/><path d="m4.9 4.9 2.8 2.8m8.6 8.6 2.8 2.8m0-14.2-2.8 2.8m-8.6 8.6-2.8 2.8"/></>,
    clients: <><circle cx="9" cy="8" r="3"/><path d="M3 21v-3a6 6 0 0 1 12 0v3M17 5a3 3 0 0 1 0 6m4 10v-3a6 6 0 0 0-4-5.5"/></>,
    sips: <><path d="M3 3v18h18M7 16l5-5 4 3 5-8"/><path d="M17 6h4v4"/></>,
    insurance: <><path d="m12 3 8 4v5c0 5-3.5 8-8 10-4.5-2-8-5-8-10V7z"/><path d="m8.5 12 2.5 2.5 5-5"/></>,
    drafts: <><path d="M5 3h10l4 4v14H5zM14 3v5h5M8 12h8M8 16h6"/></>,
    history: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l4 2"/></>,
  };

  return (
    <svg className="aura-nav-icon"
      width="21" height="21" viewBox="0 0 24 24"
      fill="none" stroke="currentColor" strokeWidth="1.5"
      strokeLinecap="round" strokeLinejoin="round"
      aria-hidden="true">
      {paths[tab] || paths.assistant}
    </svg>
  );
}
