/**
 * Official FINTRIX 3-wing 'F' emblem (Deep Indigo Navy + Warm Saffron + Burnt Saffron).
 * Pass `onDark` when rendered on dark/navy surfaces so the top wing stays high-contrast.
 */
export function BrandMark({ size = 34, onDark = false }) {
  const topWingColor = onDark ? '#FFFFFF' : '#181E54';
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" fill="none" aria-hidden="true">
      {/* Top Indigo/White Wing */}
      <path
        d="M9 17.5C9.2 10.6 14.3 6.2 23.2 5.4C27.5 5 31.3 4.3 33.8 2.8C32.9 8.7 28.6 12.6 21.8 13.5C15.9 14.3 12 15.8 9 18.8V17.5Z"
        fill={topWingColor}
      />
      {/* Middle Warm Saffron Wing */}
      <path
        d="M9.6 27.6C9.8 20.6 14.6 16.5 22.8 15.7C26.7 15.3 30 14.6 32.3 13.4C31.3 19.2 27.2 22.8 20.8 23.7C15.5 24.4 12.2 25.9 9.6 28.8V27.6Z"
        fill="#F96315"
      />
      {/* Bottom Burnt Saffron Droplet */}
      <path
        d="M10.4 36.2C10.5 31.1 13.4 27.9 18.7 26.8C18.5 31.9 15.6 35.1 10.4 36.2Z"
        fill="#C94510"
      />
    </svg>
  );
}

export function BrandLockup({ size = 34, onDark = false, showSubtitle = true }) {
  return (
    <div className={`brand-lockup ${onDark ? 'on-dark' : ''}`}>
      <BrandMark size={size} onDark={onDark} />
      <div className="brand-lockup-text">
        <span className="brand-wordmark">FINTRIX</span>
        {showSubtitle && (
          <span className="brand-subtitle">Multilingual Financial Office Assistant</span>
        )}
      </div>
    </div>
  );
}

export function DecisionIcon({ decision, size = 16 }) {
  const common = {
    width: size,
    height: size,
    viewBox: '0 0 20 20',
    fill: 'none',
    'aria-hidden': true,
  };

  switch (decision) {
    case 'answer':
      return (
        <svg {...common}>
          <circle cx="10" cy="10" r="8" stroke="currentColor" strokeWidth="1.8" />
          <path
            d="M6.8 10.2L9 12.4L13.5 7.8"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      );
    case 'clarify':
      return (
        <svg {...common}>
          <circle cx="10" cy="10" r="8" stroke="currentColor" strokeWidth="1.8" />
          <path
            d="M7.8 7.8a2.3 2.3 0 0 1 4.4.8c0 1.4-2.2 1.8-2.2 3.1"
            stroke="currentColor"
            strokeWidth="1.7"
            strokeLinecap="round"
          />
          <circle cx="10" cy="14.3" r="1" fill="currentColor" />
        </svg>
      );
    case 'refuse':
      return (
        <svg {...common}>
          <path
            d="M10 2.3L16.5 5v4.6c0 4-2.7 7.2-6.5 8.2-3.8-1-6.5-4.2-6.5-8.2V5L10 2.3Z"
            stroke="currentColor"
            strokeWidth="1.7"
            strokeLinejoin="round"
          />
          <path d="M10 7v4M10 13.7v.3" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      );
    case 'draft':
      return (
        <svg {...common}>
          <path
            d="M6 3.5h5.5L15 7v9.5a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1v-12a1 1 0 0 1 1-1Z"
            stroke="currentColor"
            strokeWidth="1.7"
            strokeLinejoin="round"
          />
          <path d="M8 10.5h4M8 13.5h3" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
        </svg>
      );
    case 'confirm':
      return (
        <svg {...common}>
          <rect x="3.5" y="4.5" width="13" height="12" rx="2" stroke="currentColor" strokeWidth="1.7" />
          <path
            d="M7 2.8v2.5M13 2.8v2.5M7.5 11.2l1.8 1.8 3.4-3.6"
            stroke="currentColor"
            strokeWidth="1.7"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      );
    default:
      return (
        <svg {...common}>
          <circle cx="10" cy="10" r="8" stroke="currentColor" strokeWidth="1.8" />
          <path d="M10 9v4.5M10 6.5v.3" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      );
  }
}

export function ShieldCheckIcon({ verified = true, size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M10 2.3L16.5 5v4.6c0 4-2.7 7.2-6.5 8.2-3.8-1-6.5-4.2-6.5-8.2V5L10 2.3Z"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinejoin="round"
      />
      {verified ? (
        <path
          d="M7.2 10.2l2 2 3.8-3.8"
          stroke="currentColor"
          strokeWidth="1.7"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      ) : (
        <path d="M10 7.2v3.8M10 13.4v.3" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
      )}
    </svg>
  );
}

export function SearchIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <circle cx="8.8" cy="8.8" r="5.5" stroke="currentColor" strokeWidth="1.7" />
      <path d="M13 13l4 4" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    </svg>
  );
}

export function ChevronIcon({ expanded = false, size = 15 }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      aria-hidden="true"
      style={{
        transform: expanded ? 'rotate(180deg)' : 'rotate(0deg)',
        transition: 'transform 150ms ease',
      }}
    >
      <path
        d="M5.5 7.5L10 12l4.5-4.5"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function MicIcon({ size = 24 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <rect x="9" y="2.5" width="6" height="11" rx="3" stroke="currentColor" strokeWidth="2" />
      <path
        d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3.5M8.5 21.5h7"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function VolumeIcon({ size = 15 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M4 8.2h3l4.2-3.4v10.4L7 11.8H4V8.2Z"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
      <path
        d="M14.2 7.2a4.3 4.3 0 0 1 0 5.6M16.4 5.2a7 7 0 0 1 0 9.6"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function SunIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <circle cx="10" cy="10" r="3.6" stroke="currentColor" strokeWidth="1.7" />
      <path
        d="M10 2.4v1.8M10 15.8v1.8M2.4 10h1.8M15.8 10h1.8M4.6 4.6l1.3 1.3M14.1 14.1l1.3 1.3M15.4 4.6l-1.3 1.3M5.9 14.1l-1.3 1.3"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function MoonIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M15.8 12.6A6.5 6.5 0 0 1 7.4 4.2a6.6 6.6 0 1 0 8.4 8.4Z"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function CopyIcon({ size = 14 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <rect x="7" y="7" width="9.5" height="9.5" rx="2" stroke="currentColor" strokeWidth="1.6" />
      <path
        d="M4.5 13H4a1.5 1.5 0 0 1-1.5-1.5v-7A1.5 1.5 0 0 1 4 3h7a1.5 1.5 0 0 1 1.5 1.5V5"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  );
}
