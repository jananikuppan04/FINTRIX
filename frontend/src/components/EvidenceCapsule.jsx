import { useMemo, useState } from 'react';
import { ChevronIcon, ShieldCheckIcon } from './Icons.jsx';

function parseEvidenceItem(rawEvidence, client) {
  const text = String(rawEvidence || '').trim();
  const dotIndex = text.indexOf('.');
  const recordId = dotIndex > 0 ? text.slice(0, dotIndex) : text;
  const fieldName = dotIndex > 0 ? text.slice(dotIndex + 1) : null;

  let sourceLabel = fieldName ? `${recordId} (${fieldName})` : text;
  let updatedDate = null;
  let createdDate = null;

  if (client) {
    const sip = client.sip_records?.find((s) => s.sip_id === recordId);
    if (sip) {
      sourceLabel = `${sip.fund_name || 'SIP Record'} · ${fieldName || 'sip_records'}`;
      updatedDate = sip.updated_at ?? null;
      createdDate = sip.created_at ?? null;
    } else {
      const policy = client.insurance_policies?.find((p) => p.policy_id === recordId);
      if (policy) {
        sourceLabel = `${policy.policy_name || 'Insurance Policy'} · ${fieldName || 'insurance_policies'}`;
        updatedDate = policy.updated_at ?? null;
        createdDate = policy.created_at ?? null;
      } else if (client.client_id === recordId) {
        sourceLabel = `Client Profile (${client.name}) · ${fieldName || 'record'}`;
        updatedDate = client.updated_at ?? null;
        createdDate = client.created_at ?? null;
      }
    }
  }

  return {
    raw: text,
    recordId,
    sourceLabel,
    updatedDate,
    createdDate,
  };
}

export function EvidenceCapsule({ evidence, decision, client }) {
  const [expanded, setExpanded] = useState(false);

  const items = useMemo(() => {
    if (!Array.isArray(evidence)) {
      return [];
    }
    return evidence.map((entry) => parseEvidenceItem(entry, client));
  }, [evidence, client]);

  if (items.length === 0) {
    return null;
  }

  const isVerified = decision === 'answer' || decision === 'draft' || decision === 'confirm';
  const capsuleLabel = isVerified
    ? `Evidence Capsule (${items.length} verified source${items.length === 1 ? '' : 's'})`
    : `Referenced Record${items.length === 1 ? '' : 's'} (${items.length})`;

  return (
    <div className={`evidence-capsule ${isVerified ? 'verified' : 'unverified'}`}>
      <button
        type="button"
        className="evidence-toggle"
        aria-expanded={expanded}
        onClick={() => setExpanded((prev) => !prev)}
      >
        <span className="evidence-toggle-left">
          <span className={`evidence-icon ${isVerified ? 'verified' : 'neutral'}`}>
            <ShieldCheckIcon verified={isVerified} />
          </span>
          <span className="evidence-title">{capsuleLabel}</span>
        </span>
        <span className="evidence-toggle-right">
          <span className="evidence-chips-inline">
            {items.map((item) => (
              <code key={item.raw} className="evidence-chip">
                {item.recordId}
              </code>
            ))}
          </span>
          <ChevronIcon expanded={expanded} />
        </span>
      </button>

      {expanded && (
        <div className="evidence-details">
          {items.map((item) => (
            <div key={item.raw} className="evidence-row-detail">
              <div>
                <span className="detail-label">Record ID:</span>{' '}
                <code className="evidence-chip">{item.recordId}</code>
              </div>
              <div>
                <span className="detail-label">Source:</span> <span>{item.sourceLabel}</span>
              </div>
              {item.updatedDate ? (
                <div>
                  <span className="detail-label">Updated Date:</span> <span>{item.updatedDate}</span>
                </div>
              ) : item.createdDate ? (
                <div>
                  <span className="detail-label">Recorded Date:</span>{' '}
                  <span>{item.createdDate}</span>{' '}
                  <span className="muted-copy small">(No separate update timestamp)</span>
                </div>
              ) : (
                <div>
                  <span className="detail-label">Timestamp:</span>{' '}
                  <span className="muted-copy">Unavailable in source record</span>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
