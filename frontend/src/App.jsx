import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { cancelRecording, stopListening, stopSpeaking } from '@voice/index.js';
import {
  ApiError,
  askAssistant,
  checkHealth,
  createTask,
  fetchClients,
  loginAgent,
  transcribeVoiceAudio,
} from './api/client.js';
import { ChatPanel, LANGUAGE_OPTIONS } from './components/ChatPanel.jsx';
import { ClientList } from './components/ClientList.jsx';
import { BrandMark } from './components/Icons.jsx';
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

  const [language, setLanguage] = useState('en');
  const manualLanguageRef = useRef(false);
  const prevClientIdRef = useRef(null);

  const [messages, setMessages] = useState([]);
  const [askLoading, setAskLoading] = useState(false);
  const [askError, setAskError] = useState('');

  const [previewMode, setPreviewMode] = useState(false);
  const [previewSamples, setPreviewSamples] = useState([]);
  const [simulateNextChatError, setSimulateNextChatError] = useState(false);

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

  // Reset to English when an active client selection is cleared, and sync
  // preferred language unless the agent manually selected a language.
  useEffect(() => {
    const nextClientId = selectedClient?.client_id ?? null;
    const prevClientId = prevClientIdRef.current;
    prevClientIdRef.current = nextClientId;

    if (nextClientId === null) {
      if (prevClientId !== null) {
        setLanguage('en');
        manualLanguageRef.current = false;
      }
      return;
    }

    if (!manualLanguageRef.current) {
      const preferred = selectedClient?.preferred_language;
      setLanguage(preferred && ['en', 'te', 'hi', 'ta'].includes(preferred) ? preferred : 'en');
    }
  }, [selectedClient?.client_id]);

  function handleLanguageChange(nextLanguage) {
    stopListening();
    stopSpeaking();
    cancelRecording();
    manualLanguageRef.current = true;
    setLanguage(nextLanguage);
  }

  const handleSignOut = useCallback((notice = '') => {
    stopListening();
    stopSpeaking();
    cancelRecording();
    contextVersionRef.current += 1;
    setSession(null);
    setPreviewMode(false);
    setPreviewSamples([]);
    setSimulateNextChatError(false);
    setClients([]);
    setSelectedClientId(null);
    setLanguage('en');
    manualLanguageRef.current = false;
    setMessages([]);
    setClientsError('');
    setAskError('');
    setLoginError(notice);
  }, []);

  const loadClients = useCallback(
    async (accessToken, { isPreview = false, agentId = null, simulateError = false } = {}) => {
      if (!accessToken) {
        return;
      }
      const versionAtStart = contextVersionRef.current;
      setClientsLoading(true);
      setClientsError('');
      try {
        let data;
        if (import.meta.env.DEV && isPreview) {
          const { previewFetchClients } = await import('./dev/previewMock.js');
          data = await previewFetchClients(agentId || 'AG1', { simulateError });
        } else {
          data = await fetchClients(accessToken);
        }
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

  const handleEnterPreview = useCallback(
    async (agentKey = 'ag1') => {
      if (!import.meta.env.DEV) {
        return;
      }
      setLoginLoading(true);
      setLoginError('');
      try {
        const { PREVIEW_SAMPLE_PROMPTS, previewLogin } = await import('./dev/previewMock.js');
        const auth = await previewLogin(agentKey);
        contextVersionRef.current += 1;
        setPreviewMode(true);
        setPreviewSamples(PREVIEW_SAMPLE_PROMPTS);
        setSimulateNextChatError(false);
        setSession({
          accessToken: auth.access_token,
          agent: auth.agent,
        });
        setSelectedClientId(null);
        setLanguage('en');
        manualLanguageRef.current = false;
        setMessages([]);
        setAskError('');
        await loadClients(auth.access_token, { isPreview: true, agentId: auth.agent.agent_id });
      } catch (err) {
        setLoginError(err?.message || 'Unable to start development preview.');
      } finally {
        setLoginLoading(false);
      }
    },
    [loadClients]
  );

  // Support optional ?preview=1 URL parameter exclusively in development builds.
  useEffect(() => {
    if (!import.meta.env.DEV) {
      return;
    }
    const params = new URLSearchParams(window.location.search);
    if (params.get('preview') === '1') {
      handleEnterPreview(params.get('agent') || 'ag1');
    }
  }, [handleEnterPreview]);

  async function handleLogin(username, password) {
    setLoginLoading(true);
    setLoginError('');
    try {
      const auth = await loginAgent(username, password);
      contextVersionRef.current += 1;
      setPreviewMode(false);
      setPreviewSamples([]);
      setSimulateNextChatError(false);
      setSession({
        accessToken: auth.access_token,
        agent: auth.agent,
      });
      setSelectedClientId(null);
      setLanguage('en');
      manualLanguageRef.current = false;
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
    // Stop active voice sessions and clear previous client-specific results immediately.
    stopListening();
    stopSpeaking();
    cancelRecording();
    contextVersionRef.current += 1;
    setSelectedClientId(nextId);
    setMessages([]);
    setAskError('');
    setAskLoading(false);
  }

  async function submitQuestionToBackend({ text, language: queryLang, clientId, clientLabel }) {
    if (!session?.accessToken) {
      return false;
    }
    const versionAtSubmit = contextVersionRef.current;
    setAskLoading(true);
    setAskError('');

    try {
      let response;
      if (import.meta.env.DEV && previewMode) {
        const { previewAskAssistant } = await import('./dev/previewMock.js');
        const shouldError = simulateNextChatError;
        if (shouldError) {
          setSimulateNextChatError(false);
        }
        response = await previewAskAssistant(
          session.agent.agent_id,
          { text, language: queryLang, selected_client_id: clientId },
          { simulateError: shouldError }
        );
      } else {
        response = await askAssistant(session.accessToken, {
          text,
          language: queryLang,
          selected_client_id: clientId,
        });
      }
      if (contextVersionRef.current !== versionAtSubmit) {
        return false;
      }
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
          question: text,
          language: queryLang,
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

  async function handleSubmitQuestion({ text, language: queryLang, clientId }) {
    const label = selectedClient ? `${selectedClient.name} (${selectedClient.town})` : null;
    return submitQuestionToBackend({
      text,
      language: queryLang,
      clientId,
      clientLabel: label,
    });
  }

  async function handleClarificationChoice({ originalQuestion, language: queryLang, option }) {
    // Select the clarified client, clear prior ambiguity results, and preserve the original question.
    stopListening();
    stopSpeaking();
    contextVersionRef.current += 1;
    setSelectedClientId(option.client_id);
    setMessages([]);
    setAskError('');
    const expandedQuestion = `${originalQuestion} (${option.town})`;
    await submitQuestionToBackend({
      text: expandedQuestion,
      language: queryLang,
      clientId: option.client_id,
      clientLabel: option.label,
    });
  }

  async function handleTranscribeAudio({ blob, fileName, languageCode, clientId }) {
    if (!session?.accessToken) {
      throw new ApiError('Authentication required.', { status: 401, code: 'unauthorized' });
    }
    const clientRequestId = `ui-voice-${session.agent.agent_id}-${Date.now()}`;
    if (import.meta.env.DEV && previewMode) {
      const { previewTranscribeAudio } = await import('./dev/previewMock.js');
      return previewTranscribeAudio({ languageCode, clientRequestId });
    }
    try {
      return await transcribeVoiceAudio(session.accessToken, {
        file: blob,
        fileName,
        languageCode,
        clientId,
        clientRequestId,
      });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        handleSignOut('Your session expired. Please sign in again.');
      }
      throw err;
    }
  }

  async function handleConfirmCallback(messageId, callbackPreview) {
    if (!session?.accessToken || !callbackPreview) {
      return;
    }
    const requestId = `ui-${session.agent.agent_id}-${callbackPreview.client_id}-${messageId}`;
    const due = callbackPreview.due || '2027-01-09';
    try {
      const result =
        import.meta.env.DEV && previewMode
          ? await (await import('./dev/previewMock.js')).previewCreateTask(session.agent.agent_id, {
              client_id: callbackPreview.client_id,
              due,
              note: callbackPreview.note,
              confirmed: true,
              request_id: requestId,
            })
          : await createTask(session.accessToken, {
              client_id: callbackPreview.client_id,
              due,
              note: callbackPreview.note,
              confirmed: true,
              request_id: requestId,
            });

      if (result?.saved) {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === messageId
              ? {
                  ...m,
                  callbackStatus: result.duplicate_prevented ? 'Already scheduled' : 'Scheduled',
                  callbackError: null,
                }
              : m
          )
        );
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        handleSignOut('Your session expired. Please sign in again.');
        return;
      }
      setMessages((prev) =>
        prev.map((m) =>
          m.id === messageId
            ? { ...m, callbackError: err?.message || 'Unable to schedule callback.' }
            : m
        )
      );
    }
  }

  if (!session) {
    return (
      <LoginPanel
        onLogin={handleLogin}
        onEnterPreview={import.meta.env.DEV ? handleEnterPreview : null}
        isLoading={loginLoading}
        errorMessage={loginError}
        backendHealth={backendHealth}
      />
    );
  }

  const connectionLabel = previewMode
    ? 'Mock Preview'
    : backendHealth?.status === 'ok'
      ? 'API Connected'
      : backendHealth?.status || 'API';

  return (
    <div className="app-shell">
      {import.meta.env.DEV && previewMode && (
        <div className="dev-preview-banner" role="status">
          <div className="dev-preview-banner-left">
            <strong>DEVELOPMENT PREVIEW — MOCK DATA</strong>
            <span className="small">No backend required · Agent {session.agent.agent_id}</span>
          </div>
          <div className="dev-preview-banner-actions">
            <button
              type="button"
              className="secondary-btn"
              onClick={() => handleEnterPreview(session.agent.agent_id === 'AG1' ? 'ag2' : 'ag1')}
            >
              Switch to {session.agent.agent_id === 'AG1' ? 'AG2 (Anita)' : 'AG1 (Ravi/Fatima)'}
            </button>
            <button
              type="button"
              className="secondary-btn"
              onClick={() =>
                loadClients(session.accessToken, {
                  isPreview: true,
                  agentId: session.agent.agent_id,
                  simulateError: true,
                })
              }
            >
              Simulate Client Error
            </button>
            <button
              type="button"
              className="secondary-btn"
              onClick={() => setSimulateNextChatError((prev) => !prev)}
            >
              {simulateNextChatError ? 'Cancel Chat Error' : 'Simulate Next Chat Error'}
            </button>
            <button type="button" className="secondary-btn" onClick={() => handleSignOut('')}>
              Exit Preview
            </button>
          </div>
        </div>
      )}

      <header className="topbar">
        <div className="topbar-left">
          <BrandMark size={28} />
          <div className="topbar-brand-text">
            <span className="brand-title">FINTRIX</span>
            <span className="topbar-subtitle">Multilingual Financial Office Assistant</span>
          </div>
        </div>

        <div className="topbar-right">
          <div className="header-lang-wrap">
            <label className="sr-only" htmlFor="header-language-select">
              Response Language
            </label>
            <select
              id="header-language-select"
              className="header-select"
              value={language}
              onChange={(e) => handleLanguageChange(e.target.value)}
              disabled={askLoading}
            >
              {LANGUAGE_OPTIONS.map((opt) => (
                <option key={opt.code} value={opt.code}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <span className={`header-status ${previewMode || backendHealth?.status === 'ok' ? 'ok' : 'warn'}`}>
            <span className="status-dot" aria-hidden="true" />
            <span>{connectionLabel}</span>
          </span>

          <div className="agent-profile" aria-label="Signed-in agent">
            <span className="agent-name">{session.agent.name}</span>
            <span className="agent-id-chip">{session.agent.agent_id}</span>
          </div>

          <button type="button" className="header-signout-btn" onClick={() => handleSignOut('')}>
            {previewMode ? 'Exit Preview' : 'Sign Out'}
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
          onRetry={() =>
            loadClients(session.accessToken, {
              isPreview: previewMode,
              agentId: session.agent.agent_id,
            })
          }
        />

        <ChatPanel
          selectedClient={selectedClient}
          clients={clients}
          language={language}
          onLanguageChange={handleLanguageChange}
          onSubmitQuestion={handleSubmitQuestion}
          onClarificationChoice={handleClarificationChoice}
          onTranscribeAudio={handleTranscribeAudio}
          onConfirmCallback={handleConfirmCallback}
          messages={messages}
          isSubmitting={askLoading}
          errorMessage={askError}
          isPreviewMode={import.meta.env.DEV && previewMode}
          previewSamples={previewSamples}
        />
      </main>
    </div>
  );
}
