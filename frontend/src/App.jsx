import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ApiError, askAssistant, checkHealth, fetchClients, loginAgent } from './api/client.js';
import { ChatPanel } from './components/ChatPanel.jsx';
import { ClientList } from './components/ClientList.jsx';
import { LoginPanel } from './components/LoginPanel.jsx';

export default function App() {
  const [backendHealth, setBackendHealth] = useState(null);
  const [session, setSession] = useState(null);

  const [loginLoading, setLoginLoading] = useState(false);
  const [loginError, setLoginError] = useState('');

  const [clients, setClients] = useState([]);
  const [clientsLoading, setClientsLoading] = useState(false);
  const [clientsError, setClientsError] = useState('');
  const [selectedClientId, setSelectedClientId] = useState(null);

  const [messages, setMessages] = useState([]);
  const [askLoading, setAskLoading] = useState(false);
  const [askError, setAskError] = useState('');

  // Incremented whenever the active client or session changes so stale responses are ignored.
  const contextVersionRef = useRef(0);

  useEffect(() => {
    let cancelled = false;
    checkHealth()
      .then((health) => {
        if (!cancelled) {
          setBackendHealth(health);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setBackendHealth({ status: 'unreachable', database: 'unknown' });
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const selectedClient = useMemo(
    () => clients.find((client) => client.client_id === selectedClientId) || null,
    [clients, selectedClientId]
  );

  const handleSignOut = useCallback((notice = '') => {
    contextVersionRef.current += 1;
    setSession(null);
    setClients([]);
    setSelectedClientId(null);
    setMessages([]);
    setClientsError('');
    setAskError('');
    setLoginError(notice);
  }, []);

  const loadClients = useCallback(
    async (accessToken) => {
      if (!accessToken) {
        return;
      }
      const versionAtStart = contextVersionRef.current;
      setClientsLoading(true);
      setClientsError('');
      try {
        const data = await fetchClients(accessToken);
        if (contextVersionRef.current !== versionAtStart) {
          return;
        }
        setClients(Array.isArray(data?.clients) ? data.clients : []);
      } catch (err) {
        if (contextVersionRef.current !== versionAtStart) {
          return;
        }
        if (err instanceof ApiError && err.status === 401) {
          handleSignOut('Your session expired. Please sign in again.');
          return;
        }
        setClientsError(err?.message || 'Failed to load assigned clients.');
      } finally {
        if (contextVersionRef.current === versionAtStart) {
          setClientsLoading(false);
        }
      }
    },
    [handleSignOut]
  );

  async function handleLogin(username, password) {
    setLoginLoading(true);
    setLoginError('');
    try {
      const auth = await loginAgent(username, password);
      contextVersionRef.current += 1;
      setSession({
        accessToken: auth.access_token,
        agent: auth.agent,
      });
      setSelectedClientId(null);
      setMessages([]);
      setAskError('');
      await loadClients(auth.access_token);
    } catch (err) {
      setLoginError(err?.message || 'Sign in failed. Please check your credentials.');
    } finally {
      setLoginLoading(false);
    }
  }

  function handleSelectClient(nextClient) {
    const nextId = nextClient ? nextClient.client_id : null;
    if (nextId === selectedClientId) {
      return;
    }
    // Invalidate in-flight requests and clear previous client-specific results immediately.
    contextVersionRef.current += 1;
    setSelectedClientId(nextId);
    setMessages([]);
    setAskError('');
    setAskLoading(false);
  }

  async function submitQuestionToBackend({ text, language, clientId, clientLabel }) {
    if (!session?.accessToken) {
      return false;
    }
    const versionAtSubmit = contextVersionRef.current;
    setAskLoading(true);
    setAskError('');

    try {
      const response = await askAssistant(session.accessToken, {
        text,
        language,
        selected_client_id: clientId,
      });
      if (contextVersionRef.current !== versionAtSubmit) {
        return false;
      }
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
          question: text,
          language,
          clientLabel,
          response,
        },
      ]);
      return true;
    } catch (err) {
      if (contextVersionRef.current !== versionAtSubmit) {
        return false;
      }
      if (err instanceof ApiError && err.status === 401) {
        handleSignOut('Your session expired. Please sign in again.');
        return false;
      }
      setAskError(err?.message || 'Failed to get a response from the assistant.');
      return false;
    } finally {
      if (contextVersionRef.current === versionAtSubmit) {
        setAskLoading(false);
      }
    }
  }

  async function handleSubmitQuestion({ text, language, clientId }) {
    const label = selectedClient ? `${selectedClient.name} (${selectedClient.town})` : null;
    return submitQuestionToBackend({
      text,
      language,
      clientId,
      clientLabel: label,
    });
  }

  async function handleClarificationChoice({ originalQuestion, language, option }) {
    // Select the clarified client, clear prior ambiguity results, and preserve the original question.
    contextVersionRef.current += 1;
    setSelectedClientId(option.client_id);
    setMessages([]);
    setAskError('');
    const expandedQuestion = `${originalQuestion} (${option.town})`;
    await submitQuestionToBackend({
      text: expandedQuestion,
      language,
      clientId: option.client_id,
      clientLabel: option.label,
    });
  }

  if (!session) {
    return (
      <LoginPanel
        onLogin={handleLogin}
        isLoading={loginLoading}
        errorMessage={loginError}
        backendHealth={backendHealth}
      />
    );
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-left">
          <span className="brand-title">FINTRIX</span>
          <span className="topbar-subtitle">Multilingual Financial Office Assistant</span>
        </div>
        <div className="topbar-right">
          <span className="agent-badge">
            {session.agent.name} ({session.agent.agent_id})
          </span>
          <button type="button" className="secondary-btn" onClick={() => handleSignOut('')}>
            Sign Out
          </button>
        </div>
      </header>

      <main className="workspace-grid">
        <ClientList
          clients={clients}
          selectedClientId={selectedClientId}
          onSelectClient={handleSelectClient}
          isLoading={clientsLoading}
          errorMessage={clientsError}
          onRetry={() => loadClients(session.accessToken)}
        />

        <ChatPanel
          selectedClient={selectedClient}
          onSubmitQuestion={handleSubmitQuestion}
          onClarificationChoice={handleClarificationChoice}
          messages={messages}
          isSubmitting={askLoading}
          errorMessage={askError}
        />
      </main>
    </div>
  );
}
