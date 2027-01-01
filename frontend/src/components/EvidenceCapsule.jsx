import { useMemo, useState } from 'react';
import { ChevronIcon, ShieldCheckIcon } from './Icons.jsx';

function parseEvidenceItem(rawEvidence, client) {
  const raw = String(rawEvidence || '').trim();
  const dotIndex = raw.indexOf('.');
  const recordId = dotIndex > 0 ? raw.slice(0, dotIndex) : raw;
  const fieldName = dotIndex > 0 ? raw.slice(dotIndex + 1) : null;

  let sourceName = recordId;
  let updatedDate = null;
  let createdDate = null;

  if (client) {
    const sip = client.sip_records?.find((r) => r.sip_id === recordId);
    const policy = client.insurance_policies?.find((r) => r.policy_id === recordId);

    if (sip) {
      sourceName = sip.fund_name || 'SIP Record';
      updatedDate = sip.updated_at ?? null;
      createdDate = sip.created_at ?? null;
    } else if (policy) {
      sourceName = policy.policy_name || 'Insurance Policy';
      updatedDate = policy.updated_at ?? null;
      createdDate = policy.created_at ?? null;
    } else if (client.client_id === recordId) {
      sourceName = `Client Profile (${client.name})`;
      updatedDate = client.updated_at ?? null;
      createdDate = client.created_at ?? null;
    }
  }

  return { raw, recordId, fieldName, sourceName, updatedDate, createdDate };
}

export function EvidenceCapsule({ evidence, decision, client }) {
  const [expanded, setExpanded] = useState(false);

  const items = useMemo(() => {
    if (!Array.isArray(evidence)) return [];

    const unique = [...new Set(
      evidence.map((entry) => String(entry || '').trim()).filter(Boolean)
    )];

    return unique.map((entry) => parseEvidenceItem(entry, client));
  }, [evidence, client]);

  const groups = useMemo(() => {
    const grouped = new Map();

    for (const item of items) {
      if (!grouped.has(item.recordId)) {
        grouped.set(item.recordId, { ...item, references: [] });
      }
      grouped.get(item.recordId).references.push(item);
    }

    return [...grouped.values()];
  }, [items]);

  if (!items.length) return null;

  const isVerified =
    decision === 'answer' || decision === 'draft' || decision === 'confirm';

  const label = isVerified ? 'Evidence Capsule' : 'Referenced Evidence';
  const recordLabel = `${groups.length} record${groups.length === 1 ? '' : 's'}`;
  const referenceLabel = `${items.length} reference${items.length === 1 ? '' : 's'}`;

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
          <span className="evidence-title">
            {label} · {recordLabel} · {referenceLabel}
          </span>
        </span>

        <span className="evidence-toggle-right">
          <span className="evidence-chips-inline">
            {groups.map((group) => (
              <code key={group.recordId} className="evidence-chip">
                {group.recordId}
              </code>
            ))}
          </span>
          <ChevronIcon expanded={expanded} />
        </span>
      </button>

      {expanded && (
        <div className="evidence-details">
          {groups.map((group) => (
            <div key={group.recordId} className="evidence-row-detail">
              <div className="record-detail-head">
                <strong>{group.sourceName}</strong>
                <code className="evidence-chip">{group.recordId}</code>
              </div>

              <span className="detail-label">Supporting references</span>

              <div className="evidence-chips-inline">
                {group.references.map((item) => (
                  <code key={item.raw} className="evidence-chip">
                    {item.fieldName || item.raw}
                  </code>
                ))}
              </div>

              {group.updatedDate ? (
                <div className="muted-copy small">
                  Updated: {group.updatedDate}
                </div>
              ) : group.createdDate ? (
                <div className="muted-copy small">
                  Recorded: {group.createdDate}
                </div>
              ) : (
                <div className="muted-copy small">
                  Timestamp unavailable
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
