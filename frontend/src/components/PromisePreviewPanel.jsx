
import { useEffect, useRef, useState } from 'react';
import '../promise-preview.css';

const money = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
});

export function PromisePreviewPanel({
  text, clientId, disabled,
  onPrepare, onOpenLedger, onUnauthorized,
}) {
  const cleanText = text.trim();
  const key = JSON.stringify([cleanText, clientId]);
  const requestRef = useRef(0);
  const [state, setState] = useState(null);

  useEffect(() => {
    requestRef.current += 1;
    setState(null);
    return () => { requestRef.current += 1; };
  }, [key]);

  const current = state?.key === key ? state : null;
  const loading = current?.status === 'loading';
  const result = current?.result;
  const draft = result?.decision === 'ready' ? result.draft : null;

  async function prepare() {
    if (!cleanText || disabled || loading) return;

    const id = ++requestRef.current;
    setState({ key, status: 'loading' });

    try {
      const response = await onPrepare(cleanText);

      if (requestRef.current !== id) return;

      setState({
        key,
        status: 'complete',
        result: response,
      });
    } catch (error) {
      if (requestRef.current !== id) return;

      if (error?.status === 401) {
        onUnauthorized?.('Your session expired. Please sign in again.');
        return;
      }

      setState({
        key,
        status: 'error',
        error: error?.message || 'Unable to prepare payment promise.',
      });
    }
  }

  function openLedger() {
    if (!draft || disabled || loading) return;

    try {
      onOpenLedger(draft);
    } catch (error) {
      setState({
        key,
        status: 'error',
        error: error?.message || 'Unable to open Ledger.',
      });
    }
  }

  return (
    <section className="promise-preview" aria-label="Voice-to-Promise">
      <div className="promise-preview-actions">
        <span className="muted-copy small">
          Recording a payment promise? Include the client, product,
          exact amount in rupees and promised date.
        </span>
        <button
          type="button"
          className="secondary-btn"
          disabled={!cleanText || disabled || loading}
          onClick={prepare}
        >
          {loading ? 'Preparing...' : 'Prepare Promise'}
        </button>
      </div>

      {current?.error && (
        <p className="promise-error" role="alert">{current.error}</p>
      )}

      {result && (
        <div className="promise-result" aria-live="polite">
          <div className="promise-result-header">
            <strong>{draft ? 'Payment promise preview' : 'Clarification required'}</strong>
            <span className="muted-copy small">Not saved</span>
          </div>

          <p>{result.message}</p>

          {draft && (
            <>
              <dl className="promise-fields">
                <div>
                  <dt>Client</dt>
                  <dd>{draft.client_name} · {draft.client_id}</dd>
                  <dd>{draft.town || 'Location not recorded'}</dd>
                </div>
                <div>
                  <dt>Financial record</dt>
                  <dd>{draft.product_id}</dd>
                  <dd>{draft.product_label}</dd>
                </div>
                <div>
                  <dt>Promised amount</dt>
                  <dd>{money.format(draft.amount_paise / 100)}</dd>
                </div>
                <div>
                  <dt>Promised date</dt>
                  <dd>{draft.due_date}</dd>
                </div>
              </dl>

              {(result.notes || []).map((note) => (
                <p key={note} className="muted-copy small">{note}</p>
              ))}

              <button
                type="button"
                className="primary-btn"
                disabled={disabled || loading}
                onClick={openLedger}
              >
                Review in Ledger
              </button>
            </>
          )}

          {!draft && (
            <>
              {(result.client_options || []).map((client) => (
                <p key={client.client_id} className="promise-option">
                  {client.name} · {client.town || '—'} · {client.client_id}
                </p>
              ))}

              {(result.product_options || []).map((product) => (
                <p key={product.product_id} className="promise-option">
                  {product.product_id} · {product.label} ·
                  {' '}{money.format(product.amount_paise / 100)}
                </p>
              ))}

              <p className="muted-copy small">
                Edit the transcript and prepare the promise again.
              </p>
            </>
          )}
        </div>
      )}
    </section>
  );
}
