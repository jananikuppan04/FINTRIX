import { useState } from 'react';
import { BrandLockup, MoonIcon, SunIcon } from './Icons.jsx';

export function LoginPanel({
  onLogin,
  onEnterPreview,
  isLoading,
  errorMessage,
  backendHealth,
  theme = 'light',
  onToggleTheme,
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
      <section className="aura-login-intro">
        <div className="aura-login-art" aria-hidden="true">
          <div className="aura-login-orb"></div>
        </div>
        <div className="aura-login-content">
          <h2>Financial intelligence, in your language.</h2>
          <p>Verified client records, multilingual assistance and smarter follow-ups.</p>
          <p>English · தமிழ் · हिन्दी · తెలుగు</p>
        </div>
      </section>

      <section className="login-card" aria-labelledby="login-heading">
        <div className="login-brand-bar">
          <BrandLockup size={34} onDark showSubtitle />
          {onToggleTheme && (
            <button
              type="button"
              className="theme-toggle-btn"
              onClick={onToggleTheme}
              aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
            >
              {theme === 'light' ? <MoonIcon size={16} /> : <SunIcon size={16} />}
            </button>
          )}
        </div>

        <div className="login-body">
          <h1 id="login-heading">Agent Sign In</h1>
          <p className="muted-copy">
            Access your assigned clients, verified mutual fund &amp; insurance records, and multilingual assistant.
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
                Preview all screens and mock multilingual responses without running the FastAPI backend.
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
                  <option value="ag2">AG2 — Priya Nair (C004 Anita)</option>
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
