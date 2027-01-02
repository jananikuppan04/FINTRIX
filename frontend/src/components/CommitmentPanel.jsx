import { useEffect, useRef, useState } from 'react';
import {
  fetchCommitments,
  createCommitment,
  verifyCommitmentPayment,
} from '../api/client.js';
import '../commitments.css';

const STATE_LABELS = {
  awaiting_evidence: 'Awaiting evidence',
  candidate_found: 'Matching payment found',
  overdue_review: 'Overdue — review needed',
  verified: 'Payment verified',
  proof_invalidated: 'Proof invalidated',
  cancelled: 'Cancelled',
};

const currency = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
});

const money = (paise) => currency.format(paise / 100);

function getProducts(client) {
  if (!client) return [];

  return [
    ...(client.sip_records || []).map((item) => ({
      type: 'sip',
      id: item.sip_id,
      name: item.fund_name,
      amount: item.amount_inr,
      status: item.status,
    })),
    ...(client.insurance_policies || []).map((item) => ({
      type: 'insurance',
      id: item.policy_id,
      name: item.policy_name,
      amount: item.premium_inr,
      status: item.status,
    })),
  ]
    .filter((item) =>
      String(item.status).toLowerCase() === 'active' &&
      item.amount != null &&
      Number.isFinite(Number(item.amount)) &&
      Number(item.amount) > 0
    )
    .map((item) => ({
      ...item,
      key: `${item.type}:${item.id}`,
      amountPaise: Math.round(Number(item.amount) * 100),
    }))
    .filter((item) =>
      Number.isSafeInteger(item.amountPaise) &&
      item.amountPaise > 0 &&
      item.amountPaise <= 100_000_000_000
    );
}

function CommitmentCard({ item, busy, onVerify }) {
  const [paymentId, setPaymentId] = useState('');
  const [confirmed, setConfirmed] = useState(false);

  const selected = item.payment_candidates.find(
    (payment) => payment.payment_id === paymentId
  );

  return (
    <article className="ledger-card">
      <div className="ledger-card-top">
        <span className={`ledger-status ${item.verification_state}`}>
          {STATE_LABELS[item.verification_state]}
        </span>
        <code>{item.product_id}</code>
      </div>

      <div className="pulse-alert-body">
        <div>
          <span className="pulse-category">
            {item.product_type === 'sip' ? 'SIP commitment' : 'Insurance commitment'}
          </span>
          <h3>{item.client_name}</h3>
          <p>{item.town || 'Location unavailable'} · {item.client_id}</p>
        </div>
        <div className="pulse-record-value">
          <strong>{money(item.amount_paise)}</strong>
          <span>Promised by {item.due_date}</span>
        </div>
      </div>

      {item.verification_state !== 'cancelled' && (
        <ol className="glass-ledger-lifecycle"
          aria-label="Payment verification progress">
          <li className="done">Recorded</li>
          <li className={
            item.verification_state === 'proof_invalidated'
              ? 'invalid'
              : item.verification_state === 'verified'
                ? 'done'
                : item.verification_state === 'candidate_found'
                  ? 'current'
                  : 'pending'
          }>
            {item.verification_state === 'proof_invalidated'
              ? 'Evidence invalidated'
              : ['verified', 'candidate_found'].includes(item.verification_state)
                ? 'Evidence found'
                : 'Awaiting evidence'}
          </li>
          <li className={
            item.verification_state === 'verified' && item.proof
              ? 'done'
              : 'pending'
          }>
            {item.verification_state === 'verified' && item.proof
              ? 'Verified'
              : 'Not verified'}
          </li>
        </ol>
      )}

      <div className="ledger-meta">
        Recorded: {item.confirmed_on} · {item.commitment_id}
      </div>

      {item.is_overdue && (
        <p className="ledger-warning">
          Promised date passed. Payment status requires verification.
        </p>
      )}

      {item.verification_state === 'awaiting_evidence' && (
        <p className="ledger-warning">
          No eligible matching payment evidence recorded yet.
        </p>
      )}

      {item.verification_state === 'proof_invalidated' && (
        <p className="ledger-warning">
          Previously linked payment evidence is no longer valid.
          Review the underlying payment record; do not treat this
          commitment as fulfilled.
        </p>
      )}

      {item.proof && item.verification_state === 'verified' && (
        <details className="ledger-proof glass-proof-detail">
          <summary>Confirmed payment evidence</summary>
          <div>{item.proof.payment_id} · {money(item.proof.amount_paise)}</div>
          <div>{item.proof.payment_date} · {item.proof.payment_status}</div>
          <div>
            {item.paid_on_time ? 'Paid by promised date' : 'Paid after promised date'}
          </div>
        </details>
      )}

      {item.payment_candidates.length > 0 && item.status === 'OPEN' && (
        <div className="ledger-proof candidate">
          <strong>Eligible payment records</strong>
          <p>Matching records are not proof until reviewed and confirmed.</p>

          {item.payment_candidates.map((payment) => (
            <label className="ledger-option" key={payment.payment_id}>
              <input
                type="radio"
                name={`proof-${item.commitment_id}`}
                checked={paymentId === payment.payment_id}
                disabled={busy}
                onChange={() => {
                  setPaymentId(payment.payment_id);
                  setConfirmed(false);
                }}
              />
              <span>
                {payment.payment_id} · {money(payment.amount_paise)}
                <small>{payment.payment_date} · Recorded as PAID</small>
              </span>
            </label>
          ))}

          {selected && (
            <label className="ledger-check">
              <input
                type="checkbox"
                checked={confirmed}
                disabled={busy}
                onChange={(event) => setConfirmed(event.target.checked)}
              />
              I reviewed this payment and confirm it belongs to this commitment.
            </label>
          )}

          <button
            type="button"
            className="pulse-button primary"
            disabled={!selected || !confirmed || busy}
            onClick={() => onVerify(item.commitment_id, paymentId)}
          >
            Confirm payment proof
          </button>
        </div>
      )}
    </article>
  );
}

export function CommitmentPanel({
  token, agentId, clients, selectedClient,
  previewMode, onSelectClient, onUnauthorized,
  initialDraft, onConsumeDraft,
}) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refresh, setRefresh] = useState(0);
  const [loadError, setLoadError] = useState('');
  const [actionError, setActionError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [productKey, setProductKey] = useState('');
  const [dueDate, setDueDate] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const requestRef = useRef(null);
  const mounted = useRef(false);

  const clientId = selectedClient?.client_id || '';
  const client = clients.find((item) => item.client_id === clientId);
  const products = getProducts(client);
  const product = products.find((item) => item.key === productKey);
  const items = data?.commitments || [];

  const [recordOpen, setRecordOpen] = useState(Boolean(initialDraft));
  const [ledgerFilter, setLedgerFilter] = useState('all');
  const [recordQuery, setRecordQuery] = useState('');

  const ledgerMetricFilters = {
    'Verified': 'verified',
    'Evidence ready': 'candidate_found',
    'Awaiting evidence': 'awaiting_evidence',
    'Review needed': 'review',
  };

  const normalizedQuery = recordQuery.trim().toLowerCase();

  const visibleItems = items.filter((item) => {
    const matchesFilter = ledgerFilter === 'all' ||
      (ledgerFilter === 'review'
        ? item.is_overdue ||
          item.verification_state === 'proof_invalidated'
        : item.verification_state === ledgerFilter);

    const matchesSearch = [
      item.client_name, item.town, item.client_id,
      item.product_id, item.commitment_id,
    ].some((value) =>
      String(value || '').toLowerCase().includes(normalizedQuery)
    );

    return matchesFilter && matchesSearch;
  });

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  useEffect(() => {
    setProductKey('');
    setDueDate('');
    setConfirmed(false);
    requestRef.current = null;
    setNotice('');
    setActionError('');
  }, [clientId]);

  useEffect(() => {
    if (!initialDraft) return;
    setRecordOpen(true);

    const importedProduct = getProducts(client).find((item) =>
      item.type === initialDraft.product_type &&
      item.id === initialDraft.product_id &&
      item.amountPaise === initialDraft.amount_paise
    );

    setConfirmed(false);
    requestRef.current = null;

    if (
      initialDraft.client_id !== clientId ||
      initialDraft.confirmed !== false ||
      !importedProduct ||
      !/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(initialDraft.due_date)
    ) {
      setActionError(
        'The imported promise no longer matches available client records. Prepare a new preview.'
      );
    } else {
      setProductKey(importedProduct.key);
      setDueDate(initialDraft.due_date);
      setNotice(
        'Promise imported from the transcript. Review the exact details and confirm before saving.'
      );
    }

    onConsumeDraft?.();
  }, [initialDraft, clientId, client, onConsumeDraft]);

  useEffect(() => {
    if (previewMode || !token) return;

    let cancelled = false;
    setLoading(true);
    setData(null);
    setLoadError('');

    fetchCommitments(token)
      .then((result) => {
        if (cancelled) return;

        if (
          result?.agent_id !== agentId ||
          !Array.isArray(result?.commitments)
        ) {
          throw new Error('Invalid commitment response.');
        }

        setData(result);
      })
      .catch((err) => {
        if (cancelled) return;
        if (err?.status === 401) {
          onUnauthorized('Your session expired. Please sign in again.');
        } else {
          setLoadError(err?.message || 'Unable to load commitments.');
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => { cancelled = true; };
  }, [token, agentId, refresh, previewMode, onUnauthorized]);

  async function runMutation(operation) {
    setBusy(true);
    setNotice('');
    setActionError('');

    try {
      const result = await operation();
      if (!mounted.current) return;
      setNotice(
        result.duplicate_prevented
          ? 'Existing confirmation retrieved. No duplicate was created.'
          : 'Commitment updated successfully.'
      );
      setRefresh((value) => value + 1);
      return result;
    } catch (err) {
      if (!mounted.current) return;
      if (err?.status === 401) {
        onUnauthorized('Your session expired. Please sign in again.');
      } else {
        setActionError(err?.message || 'Commitment operation failed.');
      }
    } finally {
      if (mounted.current) setBusy(false);
    }
  }

  async function handleCreate(event) {
    event.preventDefault();

    if (!client || !product || !dueDate || !confirmed || busy) return;
    if (data?.as_of && dueDate < data.as_of) return;

    const body = {
      client_id: client.client_id,
      product_type: product.type,
      product_id: product.id,
      amount_paise: product.amountPaise,
      due_date: dueDate,
      confirmed: true,
    };

    const key = JSON.stringify(body);

    if (requestRef.current?.key !== key) {
      requestRef.current = {
        key,
        id: window.crypto.randomUUID(),
      };
    }

    const result = await runMutation(() =>
      createCommitment(token, {
        ...body,
        request_id: requestRef.current.id,
      })
    );

    if (result && mounted.current) {
      setConfirmed(false);
      setDueDate('');
      requestRef.current = null;
    }
  }

  function handleVerify(commitmentId, paymentId) {
    if (busy) return;

    return runMutation(() =>
      verifyCommitmentPayment(token, commitmentId, {
        payment_id: paymentId,
        confirmed: true,
      })
    );
  }

  return (
    <section className="pulse-panel ledger-panel">
      <header className="pulse-header">
        <div>
          <h1>Promise-to-Proof</h1>
          <p>Track client promises and verify payment evidence.</p>
        </div>
        {!previewMode && (
          <div className="pulse-controls">
            <button type="button" className="pulse-button"
              disabled={loading || busy}
              onClick={() => setRefresh((value) => value + 1)}>
              Refresh
            </button>
            <button type="button" className="pulse-button primary"
              disabled={busy}
              aria-expanded={recordOpen}
              aria-controls="record-commitment-form"
              onClick={() => {
                if (recordOpen) setConfirmed(false);
                setRecordOpen(!recordOpen);
              }}>
              {recordOpen ? 'Close form' : '+ Record commitment'}
            </button>
          </div>
        )}
      </header>

      {previewMode ? (
        <div className="pulse-empty">
          Sign in with an agent account to access commitment records.
        </div>
      ) : (
        <>
          {loadError ? (
            <div className="pulse-empty" role="alert">{loadError}</div>
          ) : loading ? (
            <div className="pulse-empty" role="status">Loading ledger...</div>
          ) : (
            <div className="pulse-metrics ledger-metrics">
              {[
                ['Verified', items.filter(
                  (item) => item.verification_state === 'verified'
                ).length],
                ['Evidence ready', items.filter(
                  (item) => item.verification_state === 'candidate_found'
                ).length],
                ['Awaiting evidence', items.filter(
                  (item) => item.verification_state === 'awaiting_evidence'
                ).length],
                ['Review needed', items.filter(
                  (item) => item.is_overdue ||
                    item.verification_state === 'proof_invalidated'
                ).length],
              ].map(([label, count]) => (
                <button type="button"
                  className="pulse-metric glass-filter-metric"
                  key={label}
                  disabled={busy}
                  aria-pressed={ledgerFilter === ledgerMetricFilters[label]}
                  onClick={() => setLedgerFilter(
                    ledgerFilter === ledgerMetricFilters[label]
                      ? 'all'
                      : ledgerMetricFilters[label]
                  )}>
                  <span>{label}</span>
                  <strong>{count}</strong>
                </button>
              ))}
            </div>
          )}

          <form className="ledger-form"
            id="record-commitment-form"
            hidden={!recordOpen}
            onSubmit={handleCreate}>
            <h2>Record payment commitment</h2>

            <div className="ledger-form-grid">
              <label>
                Client
                <select
                  value={clientId}
                  disabled={busy}
                  onChange={(event) => onSelectClient(
                    clients.find(
                      (item) => item.client_id === event.target.value
                    ) || null
                  )}
                >
                  <option value="">Select assigned client</option>
                  {clients.map((item) => (
                    <option key={item.client_id} value={item.client_id}>
                      {item.name} · {item.town || '—'} · {item.client_id}
                    </option>
                  ))}
                </select>
              </label>

              <label>
                Financial record
                <select
                  value={productKey}
                  disabled={busy || !client}
                  onChange={(event) => {
                    setProductKey(event.target.value);
                    setConfirmed(false);
                  }}
                >
                  <option value="">Select active SIP or policy</option>
                  {products.map((item) => (
                    <option key={item.key} value={item.key}>
                      {item.id} · {item.name}
                    </option>
                  ))}
                </select>
              </label>

              <label>
                Recorded amount
                <input
                  readOnly
                  value={product ? money(product.amountPaise) : '—'}
                />
              </label>

              <label>
                Promised payment date
                <input
                  type="date"
                  min={data?.as_of}
                  value={dueDate}
                  disabled={busy}
                  onChange={(event) => {
                    setDueDate(event.target.value);
                    setConfirmed(false);
                  }}
                />
              </label>
            </div>

            <label className="ledger-check">
              <input
                type="checkbox"
                checked={confirmed}
                disabled={!client || !product || !dueDate || busy}
                onChange={(event) => setConfirmed(event.target.checked)}
              />
              I confirm the client promised this exact payment by the selected date.
            </label>

            <button
              type="submit"
              className="pulse-button primary"
              disabled={
                loading || busy || !!loadError ||
                !client || !product || !dueDate || !confirmed ||
                (data?.as_of && dueDate < data.as_of)
              }
            >
              {busy ? 'Processing...' : 'Save confirmed commitment'}
            </button>
          </form>

          {notice && <p className="ledger-notice" role="status">{notice}</p>}
          {actionError && <p className="ledger-warning" role="alert">{actionError}</p>}

          <div className="pulse-feed-header">
            <h2>Payment commitments</h2>
            <span>{visibleItems.length} of {items.length} records</span>
          </div>

          {!loading && !loadError && items.length === 0 && (
            <div className="pulse-empty">No structured payment commitments yet.</div>
          )}

          <div className="glass-filter-toolbar">
            <input type="search"
              aria-label="Search payment commitments"
              placeholder="Search client or financial record ID"
              value={recordQuery}
              disabled={busy}
              onChange={(event) => setRecordQuery(event.target.value)}
            />
            <button type="button"
              className="pulse-button"
              disabled={busy}
              aria-pressed={ledgerFilter === 'all' && !recordQuery}
              onClick={() => {
                setLedgerFilter('all');
                setRecordQuery('');
              }}>
              All records
            </button>
          </div>

          {!loading && !loadError && items.length > 0
            && visibleItems.length === 0 && (
              <div className="pulse-empty">
                No commitments match your filters.
              </div>
          )}

          <div className="pulse-feed">
            {visibleItems.map((item) => (
              <CommitmentCard
                key={item.commitment_id}
                item={item}
                busy={busy || loading}
                onVerify={handleVerify}
              />
            ))}
          </div>

          <p className="pulse-data-note">
            Missing records do not establish non-payment.
            Only recorded, eligible payments can be confirmed as evidence.
            This ledger does not initiate payments or send messages.
          </p>
        </>
      )}
    </section>
  );
}
