import { useState } from 'react';
import { BrandMark } from './Icons.jsx';

export function LoginPanel({
  onLogin,
  onEnterPreview,
  isLoading,
  errorMessage,
  backendHealth,
}) {
  const [username, setUsername] = useState('ag1');
  const [password, setPassword] = useState('');
  const [previewAgent, setPreviewAgent] = useState('ag1');

  async function handleSubmit(event) {
    event.preventDefault();
    await onLogin(username, password);
  }

  return (
    <main className="login-shell">
      <section className="login-card" aria-labelledby="login-heading">
        <div className="login-brand-bar">
          <BrandMark size={32} />
          <div>
            <div className="login-brand-name">FINTRIX</div>
            <div className="login-brand-sub">Multilingual Financial Office Assistant</div>
          </div>
        </div>

        <div className="login-body">
          <h1 id="login-heading">Agent Sign In</h1>
          <p className="muted-copy">
            Sign in with your agent credentials to access assigned clients and verified financial records.
          </p>

          {backendHealth && (
            <div className={`health-pill ${backendHealth.status === 'ok' ? 'ok' : 'warn'}`}>
              <span className="status-dot" aria-hidden="true" />
              <span>
                API: {backendHealth.status === 'ok' ? 'Connected' : backendHealth.status} · Database:{' '}
                {backendHealth.database || 'unknown'}
              </span>
            </div>
          )}

          <form className="login-form" onSubmit={handleSubmit}>
            <div className="field-group">
              <label className="field-label" htmlFor="agent-username">
                Agent Username or ID
              </label>
              <input
                id="agent-username"
                type="text"
                autoComplete="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="e.g. ag1"
                disabled={isLoading}
                required
              />
            </div>

            <div className="field-group">
              <label className="field-label" htmlFor="agent-password">
                Password
              </label>
              <input
                id="agent-password"
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter agent password"
                disabled={isLoading}
                required
              />
            </div>

            {errorMessage && (
              <div className="alert error" role="alert">
                {errorMessage}
              </div>
            )}

            <button
              className="primary-btn full-width"
              type="submit"
              disabled={isLoading || !username.trim() || !password}
            >
              {isLoading ? 'Signing in...' : 'Sign In'}
            </button>
          </form>

          {import.meta.env.DEV && onEnterPreview && (
            <div className="dev-preview-box">
              <div className="dev-badge">DEVELOPMENT PREVIEW — MOCK DATA</div>
              <p className="muted-copy small">
                Preview all Day 1 screens without running the FastAPI backend.
              </p>
              <div className="field-group">
                <label className="field-label" htmlFor="preview-agent-select">
                  Preview Agent Scope
                </label>
                <select
                  id="preview-agent-select"
                  value={previewAgent}
                  onChange={(e) => setPreviewAgent(e.target.value)}
                  disabled={isLoading}
                >
                  <option value="ag1">AG1 — Arun Sharma (C001, C002, C003)</option>
                  <option value="ag2">AG2 — Meera Nair (C004 Anita)</option>
                </select>
              </div>
              <button
                type="button"
                className="secondary-btn full-width"
                disabled={isLoading}
                onClick={() => onEnterPreview(previewAgent)}
              >
                Enter Development Preview
              </button>
            </div>
          )}
        </div>
      </section>
    </main>
  );
}
