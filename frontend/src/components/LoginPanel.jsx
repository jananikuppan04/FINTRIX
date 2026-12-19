import { useState } from 'react';

export function LoginPanel({ onLogin, isLoading, errorMessage, backendHealth }) {
  const [username, setUsername] = useState('ag1');
  const [password, setPassword] = useState('');

  async function handleSubmit(event) {
    event.preventDefault();
    await onLogin(username, password);
  }

  return (
    <main className="login-shell">
      <section className="login-card" aria-labelledby="login-heading">
        <div className="brand-badge">FINTRIX · M2 Frontend</div>
        <h1 id="login-heading">Financial Office Assistant</h1>
        <p className="muted-copy">
          Sign in with your agent credentials to access your assigned clients and ask verified questions.
        </p>

        {backendHealth && (
          <div className={`health-pill ${backendHealth.status === 'ok' ? 'ok' : 'warn'}`}>
            Backend: {backendHealth.status === 'ok' ? 'Connected' : backendHealth.status} · Database:{' '}
            {backendHealth.database || 'unknown'}
          </div>
        )}

        <form className="login-form" onSubmit={handleSubmit}>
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

          {errorMessage && (
            <div className="alert error" role="alert">
              {errorMessage}
            </div>
          )}

          <button className="primary-btn" type="submit" disabled={isLoading || !username.trim() || !password}>
            {isLoading ? 'Signing in...' : 'Sign In'}
          </button>
        </form>
      </section>
    </main>
  );
}
