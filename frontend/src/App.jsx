import { AuraMobileNav } from './components/AuraMobileNav.jsx';
import { AuraClientProfile } from './components/AuraClientProfile.jsx';
import { AuraCommandPalette } from './components/AuraCommandPalette.jsx';
import { AuraNavIcon } from './components/AuraNavIcon.jsx';
import { AuraHome, HomeNavIcon } from './components/AuraHome.jsx';
import { PulsePanel } from './components/PulsePanel.jsx';
import { CommitmentPanel } from './components/CommitmentPanel.jsx';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { cancelListening, cancelRecording, stopSpeaking } from '@voice/index.js';
import {
  ApiError,
  askAssistant,
  checkHealth,
  createClient,
  createTask,
  fetchClients,
  fetchHistory,
  fetchPolicies,
  fetchSips,
  fetchTasks,
  generateMessageDraft,
  loginAgent,
  previewCommitment,
  transcribeVoiceAudio,
  updateClient,
  updateTask,
} from './api/client.js';
import { ChatPanel, LANGUAGE_OPTIONS } from './components/ChatPanel.jsx';
import { ClientList } from './components/ClientList.jsx';
import { ClientManagerPanel } from './components/ClientManagerPanel.jsx';
import { FinancialRecordsPanel } from './components/FinancialRecordsPanel.jsx';
import { HistoryPanel } from './components/HistoryPanel.jsx';
import { BrandLockup, MoonIcon, SunIcon } from './components/Icons.jsx';
import { LoginPanel } from './components/LoginPanel.jsx';
import { MessageDraftPanel } from './components/MessageDraftPanel.jsx';
import { ScheduledTasksPanel } from './components/ScheduledTasksPanel.jsx';

const NAV_TABS = [
  { id: 'home', label: 'Home' },
  { id: 'assistant', label: 'Assistant' },
  { id: 'pulse', label: 'Pulse' },
  { id: 'ledger', label: 'Ledger' },
  { id: 'clients', label: 'Clients' },
  { id: 'sips', label: 'SIPs' },
  { id: 'insurance', label: 'Insurance' },
  { id: 'drafts', label: 'Drafts' },
  { id: 'history', label: 'History' },
];

const SESSION_STORAGE_KEY = 'fintrix-session';

function parseJwtExpiryMs(token) {
  try {
    const parts = String(token || '').split('.');
    if (parts.length !== 3) {
      return null;
    }
    const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/');
    const json = atob(base64);
    const payload = JSON.parse(json);
    return typeof payload?.exp === 'number' ? payload.exp * 1000 : null;
  } catch {
    return null;
  }
}

function readInitialSession() {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) {
      return null;
    }
    const raw = window.sessionStorage.getItem(SESSION_STORAGE_KEY);
    if (!raw) {
      return null;
    }
    const parsed = JSON.parse(raw);
    if (!parsed?.accessToken || !parsed?.agent?.agent_id) {
      window.sessionStorage.removeItem(SESSION_STORAGE_KEY);
      return null;
    }
    const jwtExpMs = parseJwtExpiryMs(parsed.accessToken);
    const storedExp = typeof parsed.expiresAt === 'number' ? parsed.expiresAt : null;
    const effectiveExp =
      jwtExpMs !== null && storedExp !== null
        ? Math.min(jwtExpMs, storedExp)
        : (jwtExpMs ?? storedExp);
    if (effectiveExp !== null && effectiveExp <= Date.now()) {
      window.sessionStorage.removeItem(SESSION_STORAGE_KEY);
      return null;
    }
    return {
      accessToken: parsed.accessToken,
      agent: parsed.agent,
      expiresAt: effectiveExp,
    };
  } catch {
    return null;
  }
}

function persistSession(nextSession) {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) {
      return;
    }
    if (!nextSession || !nextSession.accessToken || !nextSession.agent?.agent_id) {
      window.sessionStorage.removeItem(SESSION_STORAGE_KEY);
      return;
    }
    window.sessionStorage.setItem(
      SESSION_STORAGE_KEY,
      JSON.stringify({
        accessToken: nextSession.accessToken,
        agent: nextSession.agent,
        expiresAt: nextSession.expiresAt ?? null,
      })
    );
  } catch {
    // Ignore storage access restrictions.
  }
}

function buildDeterministicTaskRequestId(agentId, clientId, due, note) {
  const normalizedNote = String(note || '')
    .trim()
    .replace(/\s+/g, ' ')
    .toLowerCase();
  const seed = `${agentId || ''}|${clientId || ''}|${due || ''}|${normalizedNote}`;
  let hash = 2166136261;
  for (let i = 0; i < seed.length; i += 1) {
    hash ^= seed.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  const hex = (hash >>> 0).toString(16).padStart(8, '0');
  const cleanAgent = String(agentId || 'ag').trim().toLowerCase().replace(/[^a-z0-9_-]/g, '');
  const cleanClient = String(clientId || 'cl').trim().toLowerCase().replace(/[^a-z0-9_-]/g, '');
  return `ui-cb-${cleanAgent}-${cleanClient}-${due}-${hex}`;
}

function detectLanguageFromText(text) {
  const value = String(text || '');
  if (/[\u0B80-\u0BFF]/.test(value)) {
    return 'ta';
  }
  if (/[\u0C00-\u0C7F]/.test(value)) {
    return 'te';
  }
  if (/[\u0900-\u097F]/.test(value)) {
    return 'hi';
  }
  return null;
}

function readInitialTheme() {
  try {
    const saved = typeof window !== 'undefined' ? window.localStorage?.getItem('fintrix-theme') : null;
    if (saved === 'dark' || saved === 'light') {
      return saved;
    }
  } catch {
    // Ignore storage access restrictions.
  }
  return 'light';
}

export default function App() {
  const [theme, setTheme] = useState(readInitialTheme);
  const [backendHealth, setBackendHealth] = useState(null);
  const [session, setSession] = useState(readInitialSession);

  const [loginLoading, setLoginLoading] = useState(false);
  const [loginError, setLoginError] = useState('');

  const [clients, setClients] = useState([]);
  const [clientsLoading, setClientsLoading] = useState(false);
  const [clientsError, setClientsError] = useState('');
  const [selectedClientId, setSelectedClientId] = useState(null);

  const [tasks, setTasks] = useState([]);
  const [tasksLoading, setTasksLoading] = useState(false);
  const [tasksError, setTasksError] = useState('');

  const [activeTab, setActiveTab] = useState('home');
  const [navCollapsed, setNavCollapsed] = useState(false);
  const [contextOpen, setContextOpen] = useState(false);

  useEffect(() => {
    const media = window.matchMedia('(max-width: 768px)');

    function stopHiddenVoice() {
      if (contextOpen && media.matches) {
        cancelListening();
        cancelRecording();
        stopSpeaking();
      }
    }

    stopHiddenVoice();
    media.addEventListener('change', stopHiddenVoice);
    return () => media.removeEventListener('change', stopHiddenVoice);
  }, [contextOpen]);

  const [contextKind, setContextKind] = useState('clients');

  function openContext(kind) {
    setContextKind(kind);
    setContextOpen(true);
  }

  useEffect(() => {
    if (!contextOpen) return;

    if (window.matchMedia('(max-width: 1100px)').matches) {
      document.getElementById('aura-context-panel')
        ?.scrollIntoView({ block: 'start', behavior: 'auto' });
    }
  }, [contextOpen, contextKind]);
  const [ledgerPrefill, setLedgerPrefill] = useState(null);
  const [initialDraftTopic, setInitialDraftTopic] = useState('sip');
  const [sips, setSips] = useState([]);
  const [sipsLoading, setSipsLoading] = useState(false);
  const [sipsError, setSipsError] = useState('');

  const [policies, setPolicies] = useState([]);
  const [policiesLoading, setPoliciesLoading] = useState(false);
  const [policiesError, setPoliciesError] = useState('');

  const [historyItems, setHistoryItems] = useState([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState('');

  const [inputLanguage, setInputLanguage] = useState('auto');
  const [responseLanguage, setResponseLanguage] = useState('auto');
  const [draftLanguage, setDraftLanguage] = useState('auto');

  const [messages, setMessages] = useState([]);
  const [askLoading, setAskLoading] = useState(false);
  const [askError, setAskError] = useState('');

  const [previewMode, setPreviewMode] = useState(false);
  const [previewSamples, setPreviewSamples] = useState([]);
  const [simulateNextChatError, setSimulateNextChatError] = useState(false);

  // Incremented whenever the active client or session changes so stale responses are ignored.
  const contextVersionRef = useRef(0);

  useEffect(() => {
    if (typeof document !== 'undefined') {
      document.documentElement.setAttribute('data-theme', theme);
    }
    try {
      if (typeof window !== 'undefined') {
        window.localStorage?.setItem('fintrix-theme', theme);
      }
    } catch {
      // Ignore storage access restrictions.
    }
  }, [theme]);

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

  function handleInputLanguageChange(nextLanguage) {
    cancelListening();
    cancelRecording();
    setInputLanguage(nextLanguage);
  }

  function handleResponseLanguageChange(nextLanguage) {
    stopSpeaking();
    setResponseLanguage(nextLanguage);
  }

  function handleDraftLanguageChange(nextLanguage) {
    stopSpeaking();
    setDraftLanguage(nextLanguage);
  }

  function handleToggleTheme() {
    setTheme((prev) => (prev === 'light' ? 'dark' : 'light'));
  }

  const handleSignOut = useCallback((notice = '') => {
    cancelListening();
    stopSpeaking();
    cancelRecording();
    contextVersionRef.current += 1;
    persistSession(null);
    setSession(null);
    setPreviewMode(false);
    setPreviewSamples([]);
    setSimulateNextChatError(false);
    setClients([]);
    setSelectedClientId(null);
    setActiveTab('home');
    setContextOpen(false);
    setContextKind('clients');
    setLedgerPrefill(null);
    setTasks([]);
    setTasksError('');
    setSips([]);
    setSipsError('');
    setPolicies([]);
    setPoliciesError('');
    setHistoryItems([]);
    setHistoryError('');
    setInputLanguage('auto');
    setResponseLanguage('auto');
    setDraftLanguage('auto');
    setMessages([]);
    setClientsError('');
    setAskError('');
    setLoginError(notice);
  }, []);

  const loadTasks = useCallback(
    async (accessToken, { isPreview = false } = {}) => {
      if (!accessToken || (import.meta.env.DEV && isPreview)) {
        return;
      }
      const versionAtStart = contextVersionRef.current;
      setTasksLoading(true);
      setTasksError('');
      try {
        const data = await fetchTasks(accessToken);
        if (contextVersionRef.current !== versionAtStart) {
          return;
        }
        setTasks(Array.isArray(data?.tasks) ? data.tasks : []);
      } catch (err) {
        if (contextVersionRef.current !== versionAtStart) {
          return;
        }
        if (err instanceof ApiError && err.status === 401) {
          handleSignOut('Your session expired. Please sign in again.');
          return;
        }
        setTasksError(err?.message || 'Failed to load scheduled tasks.');
      } finally {
        if (contextVersionRef.current === versionAtStart) {
          setTasksLoading(false);
        }
      }
    },
    [handleSignOut]
  );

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

  const loadSips = useCallback(
    async (accessToken, { isPreview = false, agentId = null } = {}) => {
      if (!accessToken) {
        return;
      }
      const versionAtStart = contextVersionRef.current;
      setSipsLoading(true);
      setSipsError('');
      try {
        const data =
          import.meta.env.DEV && isPreview
            ? await (await import('./dev/previewMock.js')).previewFetchSips(agentId || 'AG1')
            : await fetchSips(accessToken);
        if (contextVersionRef.current !== versionAtStart) {
          return;
        }
        setSips(Array.isArray(data?.sip_records) ? data.sip_records : []);
      } catch (err) {
        if (contextVersionRef.current !== versionAtStart) {
          return;
        }
        if (err instanceof ApiError && err.status === 401) {
          handleSignOut('Your session expired. Please sign in again.');
          return;
        }
        setSipsError(err?.message || 'Failed to load SIP records.');
      } finally {
        if (contextVersionRef.current === versionAtStart) {
          setSipsLoading(false);
        }
      }
    },
    [handleSignOut]
  );

  const loadPolicies = useCallback(
    async (accessToken, { isPreview = false, agentId = null } = {}) => {
      if (!accessToken) {
        return;
      }
      const versionAtStart = contextVersionRef.current;
      setPoliciesLoading(true);
      setPoliciesError('');
      try {
        const data =
          import.meta.env.DEV && isPreview
            ? await (await import('./dev/previewMock.js')).previewFetchPolicies(agentId || 'AG1')
            : await fetchPolicies(accessToken);
        if (contextVersionRef.current !== versionAtStart) {
          return;
        }
        setPolicies(Array.isArray(data?.insurance_policies) ? data.insurance_policies : []);
      } catch (err) {
        if (contextVersionRef.current !== versionAtStart) {
          return;
        }
        if (err instanceof ApiError && err.status === 401) {
          handleSignOut('Your session expired. Please sign in again.');
          return;
        }
        setPoliciesError(err?.message || 'Failed to load insurance policies.');
      } finally {
        if (contextVersionRef.current === versionAtStart) {
          setPoliciesLoading(false);
        }
      }
    },
    [handleSignOut]
  );

  const loadHistory = useCallback(
    async (accessToken, { isPreview = false, agentId = null } = {}) => {
      if (!accessToken) {
        return;
      }
      const versionAtStart = contextVersionRef.current;
      setHistoryLoading(true);
      setHistoryError('');
      try {
        const data =
          import.meta.env.DEV && isPreview
            ? await (await import('./dev/previewMock.js')).previewFetchHistory(agentId || 'AG1')
            : await fetchHistory(accessToken);
        if (contextVersionRef.current !== versionAtStart) {
          return;
        }
        setHistoryItems(Array.isArray(data?.history) ? data.history : []);
      } catch (err) {
        if (contextVersionRef.current !== versionAtStart) {
          return;
        }
        if (err instanceof ApiError && err.status === 401) {
          handleSignOut('Your session expired. Please sign in again.');
          return;
        }
        setHistoryError(err?.message || 'Failed to load activity history.');
      } finally {
        if (contextVersionRef.current === versionAtStart) {
          setHistoryLoading(false);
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
        setInputLanguage('auto');
        setResponseLanguage('auto');
        setDraftLanguage('auto');
        setMessages([]);
        setAskError('');
        await Promise.all([
          loadClients(auth.access_token, { isPreview: true, agentId: auth.agent.agent_id }),
          loadSips(auth.access_token, { isPreview: true, agentId: auth.agent.agent_id }),
          loadPolicies(auth.access_token, { isPreview: true, agentId: auth.agent.agent_id }),
          loadHistory(auth.access_token, { isPreview: true, agentId: auth.agent.agent_id }),
        ]);
      } catch (err) {
        setLoginError(err?.message || 'Unable to start development preview.');
      } finally {
        setLoginLoading(false);
      }
    },
    [loadClients, loadSips, loadPolicies, loadHistory]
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

  // Hydrate clients, financial records, and tasks when an active JWT session is restored on reload.
  useEffect(() => {
    if (!session?.accessToken || previewMode) {
      return;
    }
    if (session.expiresAt && session.expiresAt <= Date.now()) {
      handleSignOut('Your session expired. Please sign in again.');
      return;
    }
    loadClients(session.accessToken);
    loadTasks(session.accessToken);
    loadSips(session.accessToken);
    loadPolicies(session.accessToken);
    loadHistory(session.accessToken);
  }, [session?.accessToken, previewMode, loadClients, loadTasks, loadSips, loadPolicies, loadHistory, handleSignOut]);

  // Automatically clear session if JWT expiry is reached while idle.
  useEffect(() => {
    if (!session?.expiresAt || previewMode) {
      return;
    }
    const remainingMs = session.expiresAt - Date.now();
    if (remainingMs <= 0) {
      handleSignOut('Your session expired. Please sign in again.');
      return;
    }
    const timer = window.setTimeout(() => {
      handleSignOut('Your session expired. Please sign in again.');
    }, Math.min(remainingMs, 2147483647));
    return () => window.clearTimeout(timer);
  }, [session?.expiresAt, previewMode, handleSignOut]);

  async function handleLogin(username, password) {
    setLoginLoading(true);
    setLoginError('');
    try {
      const auth = await loginAgent(username, password);
      contextVersionRef.current += 1;
      setPreviewMode(false);
      setPreviewSamples([]);
      setSimulateNextChatError(false);
      const jwtExpMs = parseJwtExpiryMs(auth.access_token);
      const fallbackExpMs =
        typeof auth.expires_in === 'number' ? Date.now() + auth.expires_in * 1000 : null;
      const nextSession = {
        accessToken: auth.access_token,
        agent: auth.agent,
        expiresAt:
          jwtExpMs !== null && fallbackExpMs !== null
            ? Math.min(jwtExpMs, fallbackExpMs)
            : (jwtExpMs ?? fallbackExpMs),
      };
      persistSession(nextSession);
      setSession(nextSession);
      setSelectedClientId(null);
      setActiveTab('assistant');
      setTasks([]);
      setTasksError('');
      setSips([]);
      setSipsError('');
      setPolicies([]);
      setPoliciesError('');
      setHistoryItems([]);
      setHistoryError('');
      setInputLanguage('auto');
      setResponseLanguage('auto');
      setDraftLanguage('auto');
      setMessages([]);
      setAskError('');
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
    cancelListening();
    stopSpeaking();
    cancelRecording();
    contextVersionRef.current += 1;
    setSelectedClientId(nextId);
    setLedgerPrefill(null);
    setMessages([]);
    setAskError('');
    setAskLoading(false);
  }

  async function submitQuestionToBackend({
    text,
    inputLanguage: reqInputLang,
    responseLanguage: reqRespLang,
    draftLanguage: reqDraftLang,
    clientId,
    clientLabel,
  }) {
    if (!session?.accessToken) {
      return false;
    }
    const versionAtSubmit = contextVersionRef.current;
    setAskLoading(true);
    setAskError('');

    const detectedScriptLang = detectLanguageFromText(text);
    const effectiveInputLang =
      reqInputLang && reqInputLang !== 'auto' ? reqInputLang : detectedScriptLang;
    const effectiveResponseLang =
      reqRespLang && reqRespLang !== 'auto'
        ? reqRespLang
        : effectiveInputLang || 'en';
    const effectiveDraftLang =
      reqDraftLang && reqDraftLang !== 'auto' ? reqDraftLang : null;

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
          {
            text,
            language: effectiveResponseLang,
            selected_client_id: clientId,
            draft_language: effectiveDraftLang,
          },
          { simulateError: shouldError }
        );
      } else {
        response = await askAssistant(session.accessToken, {
          text,
          language: effectiveResponseLang,
          input_language: effectiveInputLang || undefined,
          selected_client_id: clientId,
          draft_language: effectiveDraftLang,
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
          language: effectiveResponseLang,
          responseLanguage: effectiveResponseLang,
          inputLanguage: effectiveInputLang || 'auto',
          draftLanguage: effectiveDraftLang,
          clientLabel,
          response,
        },
      ]);
      loadHistory(session.accessToken, {
        isPreview: previewMode,
        agentId: session.agent.agent_id,
      });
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

  async function handleSubmitQuestion({
    text,
    inputLanguage: reqInputLang,
    responseLanguage: reqRespLang,
    draftLanguage: reqDraftLang,
    clientId,
  }) {
    const label = selectedClient ? `${selectedClient.name} (${selectedClient.town || '—'})` : null;
    return submitQuestionToBackend({
      text,
      inputLanguage: reqInputLang ?? inputLanguage,
      responseLanguage: reqRespLang ?? responseLanguage,
      draftLanguage: reqDraftLang ?? draftLanguage,
      clientId,
      clientLabel: label,
    });
  }

  async function handleClarificationChoice({
    originalQuestion,
    inputLanguage: reqInputLang,
    responseLanguage: reqRespLang,
    draftLanguage: reqDraftLang,
    option,
  }) {
    cancelListening();
    stopSpeaking();
    cancelRecording();
    contextVersionRef.current += 1;
    setSelectedClientId(option.client_id);
    setMessages([]);
    setAskError('');
    const expandedQuestion = option.town
      ? `${originalQuestion} (${option.town})`
      : originalQuestion;
    await submitQuestionToBackend({
      text: expandedQuestion,
      inputLanguage: reqInputLang ?? inputLanguage,
      responseLanguage: reqRespLang ?? responseLanguage,
      draftLanguage: reqDraftLang ?? draftLanguage,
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

  async function handleConfirmCallback(messageId, callbackPreview, overrideDue = null) {
    if (!session?.accessToken || !callbackPreview) {
      return;
    }
    const due = String(overrideDue || callbackPreview.due || '').trim();
    if (!/^\d{4}-\d{2}-\d{2}$/.test(due)) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === messageId
            ? { ...m, callbackError: 'A specific callback date (YYYY-MM-DD) is required before scheduling.' }
            : m
        )
      );
      return;
    }
    const requestId = buildDeterministicTaskRequestId(
      session.agent.agent_id,
      callbackPreview.client_id,
      due,
      callbackPreview.note
    );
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
        if (import.meta.env.DEV && previewMode && result.task) {
          setTasks((prev) => {
            const exists = prev.some((t) => t.task_id === result.task.task_id);
            return exists ? prev : [result.task, ...prev];
          });
        } else {
          await loadTasks(session.accessToken);
        }
        loadHistory(session.accessToken, {
          isPreview: previewMode,
          agentId: session.agent.agent_id,
        });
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

  async function handleUpdateTask(taskId, payload) {
    if (!session?.accessToken) {
      throw new ApiError('Authentication required.', { status: 401, code: 'unauthorized' });
    }
    try {
      const updated =
        import.meta.env.DEV && previewMode
          ? await (await import('./dev/previewMock.js')).previewUpdateTask(
              session.agent.agent_id,
              taskId,
              payload
            )
          : await updateTask(session.accessToken, taskId, payload);
      setTasks((prev) => prev.map((t) => (t.task_id === taskId ? updated : t)));
      loadHistory(session.accessToken, {
        isPreview: previewMode,
        agentId: session.agent.agent_id,
      });
      return updated;
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        handleSignOut('Your session expired. Please sign in again.');
      }
      throw err;
    }
  }

  async function handleCreateClient(payload) {
    if (!session?.accessToken) {
      throw new ApiError('Authentication required.', { status: 401, code: 'unauthorized' });
    }
    try {
      const created =
        import.meta.env.DEV && previewMode
          ? await (await import('./dev/previewMock.js')).previewCreateClient(
              session.agent.agent_id,
              payload
            )
          : await createClient(session.accessToken, payload);
      await loadClients(session.accessToken, {
        isPreview: previewMode,
        agentId: session.agent.agent_id,
      });
      setSelectedClientId(created.client_id);
      loadHistory(session.accessToken, {
        isPreview: previewMode,
        agentId: session.agent.agent_id,
      });
      return created;
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        handleSignOut('Your session expired. Please sign in again.');
      }
      throw err;
    }
  }

  async function handleUpdateClient(clientId, payload) {
    if (!session?.accessToken) {
      throw new ApiError('Authentication required.', { status: 401, code: 'unauthorized' });
    }
    try {
      const updated =
        import.meta.env.DEV && previewMode
          ? await (await import('./dev/previewMock.js')).previewUpdateClient(
              session.agent.agent_id,
              clientId,
              payload
            )
          : await updateClient(session.accessToken, clientId, payload);
      await loadClients(session.accessToken, {
        isPreview: previewMode,
        agentId: session.agent.agent_id,
      });
      loadHistory(session.accessToken, {
        isPreview: previewMode,
        agentId: session.agent.agent_id,
      });
      return updated;
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        handleSignOut('Your session expired. Please sign in again.');
      }
      throw err;
    }
  }

  async function handleGenerateStandaloneDraft(payload) {
    if (!session?.accessToken) {
      throw new ApiError('Authentication required.', { status: 401, code: 'unauthorized' });
    }
    try {
      const response =
        import.meta.env.DEV && previewMode
          ? await (await import('./dev/previewMock.js')).previewGenerateMessageDraft(
              session.agent.agent_id,
              payload
            )
          : await generateMessageDraft(session.accessToken, payload);
      loadHistory(session.accessToken, {
        isPreview: previewMode,
        agentId: session.agent.agent_id,
      });
      return response;
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        handleSignOut('Your session expired. Please sign in again.');
      }
      throw err;
    }
  }

  async function handlePreparePromise(text) {
    if (!session || previewMode) {
      throw new Error('Sign in with an agent account to prepare a payment promise.');
    }

    const result = await previewCommitment(session.accessToken, text);

    if (
      result?.agent_id !== session.agent.agent_id ||
      !['ready', 'clarify'].includes(result?.decision)
    ) {
      throw new Error('Invalid payment promise preview.');
    }

    if (result.decision === 'ready') {
      const draft = result.draft;

      if (
        !draft || draft.confirmed !== false ||
        !clients.some((client) => client.client_id === draft.client_id)
      ) {
        throw new Error('The preview does not match an assigned client.');
      }

      if (selectedClientId && selectedClientId !== draft.client_id) {
        throw new Error(
          'The spoken client differs from the selected client. Clear the selection or correct the transcript.'
        );
      }
    }

    return result;
  }

  function handleOpenPromiseInLedger(draft) {
    if (!session || previewMode || draft?.confirmed !== false) {
      throw new Error('Prepare a valid promise preview first.');
    }

    const client = clients.find(
      (item) => item.client_id === draft.client_id
    );

    if (!client || (selectedClientId && selectedClientId !== client.client_id)) {
      throw new Error('Client selection no longer matches the promise.');
    }

    handleSelectClient(client);
    handleSwitchTab('ledger');
    setLedgerPrefill(draft);
  }

  function handleSwitchTab(tabId, draftTopic = 'sip') {
    if (window.matchMedia('(max-width: 768px)').matches) {
      setContextOpen(false);
      window.scrollTo(0, 0);
    }

    setLedgerPrefill(null);
    if (tabId === 'drafts') {
      setInitialDraftTopic(draftTopic);
    }
    if (tabId !== 'assistant') {
      cancelListening();
      cancelRecording();
    }
    stopSpeaking();
    setActiveTab(tabId);
    if (tabId === 'sips') {
      loadSips(session.accessToken, { isPreview: previewMode, agentId: session.agent.agent_id });
    } else if (tabId === 'insurance') {
      loadPolicies(session.accessToken, { isPreview: previewMode, agentId: session.agent.agent_id });
    } else if (tabId === 'history') {
      loadHistory(session.accessToken, { isPreview: previewMode, agentId: session.agent.agent_id });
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
        theme={theme}
        onToggleTheme={handleToggleTheme}
      />
    );
  }

  const connectionLabel = previewMode
    ? 'Mock Preview'
    : backendHealth?.status === 'ok'
      ? 'Connected'
      : backendHealth?.status || 'Checking';

  return (
    <div className={`app-shell aura-glass-shell ${navCollapsed ? 'aura-nav-collapsed' : ''}`}>
      {import.meta.env.DEV && previewMode && (
        <div className="dev-preview-banner" role="status">
          <div className="dev-preview-banner-left">
            <strong>DEVELOPMENT PREVIEW — MOCK DATA</strong>
            <span className="small">No backend required · Agent {session.agent.agent_id}</span>
          </div>
          <div className="dev-preview-banner-actions">
            <button
              type="button"
              className="secondary-btn compact-btn"
              onClick={() => handleEnterPreview(session.agent.agent_id === 'AG1' ? 'ag2' : 'ag1')}
            >
              Switch to {session.agent.agent_id === 'AG1' ? 'AG2 (Anita)' : 'AG1 (Ravi/Fatima)'}
            </button>
            <button
              type="button"
              className="secondary-btn compact-btn"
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
              className="secondary-btn compact-btn"
              onClick={() => setSimulateNextChatError((prev) => !prev)}
            >
              {simulateNextChatError ? 'Cancel Chat Error' : 'Simulate Next Chat Error'}
            </button>
            <button
              type="button"
              className="secondary-btn compact-btn"
              onClick={() => handleSignOut('')}
            >
              Exit Preview
            </button>
          </div>
        </div>
      )}

      <header className="topbar">
        <div className="topbar-left">
          <BrandLockup size={32} onDark={theme === 'dark'} showSubtitle />
        </div>

        <div className="topbar-right">
          <AuraCommandPalette
            clients={clientsLoading || clientsError ? [] : clients}
            tabs={NAV_TABS}
            theme={theme}
            onNavigate={handleSwitchTab}
            onOpenTasks={() => openContext('tasks')}
            onSelectClient={(client) => {
              handleSelectClient(client);
              setContextOpen(false);
              handleSwitchTab('assistant');
            }}
          />

          <div className="header-lang-pills" role="group" aria-label="Response language selector">
            <button
              type="button"
              className={`lang-pill-btn ${responseLanguage === 'auto' ? 'active' : ''}`}
              aria-pressed={responseLanguage === 'auto'}
              disabled={askLoading}
              onClick={() => handleResponseLanguageChange('auto')}
            >
              Auto
            </button>
            {LANGUAGE_OPTIONS.map((opt) => (
              <button
                key={opt.code}
                type="button"
                className={`lang-pill-btn ${responseLanguage === opt.code ? 'active' : ''}`}
                aria-pressed={responseLanguage === opt.code}
                disabled={askLoading}
                onClick={() => handleResponseLanguageChange(opt.code)}
              >
                {opt.shortLabel}
              </button>
            ))}
          </div>

          <span
            className={`header-status ${previewMode || backendHealth?.status === 'ok' ? 'ok' : 'warn'}`}
          >
            <span className="status-dot" aria-hidden="true" />
            <span>{connectionLabel}</span>
          </span>

          <div className="agent-profile" aria-label="Signed-in agent">
            <span className="agent-name">{session.agent.name}</span>
            <span className="agent-id-chip">{session.agent.agent_id}</span>
          </div>

          <button
            type="button"
            className="theme-toggle-btn"
            onClick={handleToggleTheme}
            aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
            title={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
          >
            {theme === 'light' ? <MoonIcon size={16} /> : <SunIcon size={16} />}
            <span className="theme-label">{theme === 'light' ? 'Dark' : 'Light'}</span>
          </button>

          <button type="button" className="header-signout-btn" onClick={() => handleSignOut('')}>
            {previewMode ? 'Exit Preview' : 'Sign Out'}
          </button>
        </div>
      </header>

      <nav className="workspace-nav" aria-label="Workspace sections">
        <button
          type="button"
          className="glass-collapse-btn"
          aria-label={navCollapsed ? 'Expand navigation' : 'Collapse navigation'}
          aria-pressed={navCollapsed}
          onClick={() => setNavCollapsed((value) => !value)}
        >
          <span aria-hidden="true">{navCollapsed ? '›' : '‹'}</span>
          <span className="aura-nav-label">Workspace</span>
        </button>
        {NAV_TABS.map((tab) => (
          <button
            key={tab.id}
            aria-label={tab.label}
            title={tab.label}
            type="button"
            className={`nav-tab-btn ${activeTab === tab.id ? 'active' : ''}`}
            aria-current={activeTab === tab.id ? 'page' : undefined}
            onClick={() => handleSwitchTab(tab.id)}
          >
            {tab.id === 'home' ? <HomeNavIcon /> : <AuraNavIcon tab={tab.id} />}
            <span className="aura-nav-label">{tab.label}</span>
          </button>
        ))}
      </nav>

      <AuraMobileNav
        tabs={NAV_TABS}
        activeTab={activeTab}
        onNavigate={handleSwitchTab}
        onOpenTasks={() => openContext('tasks')}
      />

      <main className={`workspace-grid workspace-tab-${activeTab} ${contextOpen ? 'context-open' : 'context-closed'}`}>
        <section className="aura-overview" aria-label="Workspace summary">
          <button
            type="button"
            className="aura-stat glass-action-stat"
            aria-expanded={contextOpen && contextKind === 'clients'}
            aria-controls="aura-context-panel"
            onClick={() => openContext('clients')}
          >
            <div>
              <span className="aura-stat-label">Assigned clients</span>
              <strong className="aura-stat-value">
                {clientsLoading ? '…' : clientsError ? '—' : clients.length}
              </strong>
            </div>
            <AuraNavIcon tab="clients" />
          </button>

          <button
            type="button"
            className="aura-stat glass-action-stat"
            aria-expanded={contextOpen && contextKind === 'tasks'}
            aria-controls="aura-context-panel"
            onClick={() => openContext('tasks')}
          >
            <div>
              <span className="aura-stat-label">Scheduled tasks</span>
              <strong className="aura-stat-value">
                {tasksLoading ? '…' : tasksError ? '—' : tasks.length}
              </strong>
            </div>
            <AuraNavIcon tab="history" />
          </button>

          <button
            type="button"
            className="aura-stat aura-client-context"
            aria-expanded={contextOpen && contextKind === (selectedClient ? 'profile' : 'clients')}
            aria-controls="aura-context-panel"
            onClick={() => {
              const kind = selectedClient ? 'profile' : 'clients';
              if (contextOpen && contextKind === kind) {
                setContextOpen(false);
              } else {
                openContext(kind);
              }
            }}
          >
            <div>
              <span className="aura-stat-label">Active client</span>
              <strong className="aura-context-name">
                {selectedClient ? selectedClient.name : 'No client selected'}
                {selectedClient && (
                  <small className="aura-context-identity">
                    {selectedClient.town || 'Town unavailable'} · {selectedClient.client_id}
                  </small>
                )}
              </strong>
            </div>
            <span className="glass-context-action">
              {contextOpen && contextKind === (selectedClient ? 'profile' : 'clients')
                ? 'Hide'
                : selectedClient ? 'View' : 'Select'}
            </span>
          </button>
        </section>

        <aside className="sidebar-stack" id="aura-context-panel"
          data-context-open={contextOpen ? 'true' : 'false'}
          aria-label="Client and task context">
          <div className="glass-context-toolbar">
            <div className="glass-context-heading">
              <strong>Workspace context</strong>
              <button type="button" className="glass-context-close"
                aria-label="Close context panel"
                onClick={() => setContextOpen(false)}>
                ×
              </button>
            </div>
            <div className="glass-context-tabs" role="group"
              aria-label="Context views">
              {['clients', 'profile', 'tasks'].map((kind) => (
                <button type="button" key={kind}
                  className={contextKind === kind ? 'active' : ''}
                  aria-pressed={contextKind === kind}
                  disabled={kind === 'profile' && !selectedClient}
                  onClick={() => openContext(kind)}>
                  {{ clients: 'Clients', profile: 'Profile', tasks: 'Tasks' }[kind]}
                </button>
              ))}
            </div>
          </div>

          <div className="glass-context-view"
            hidden={contextKind !== 'clients'}>
          <ClientList
            clients={clients}
            selectedClientId={selectedClientId}
            onSelectClient={(client) => {
              handleSelectClient(client);
              if (client) openContext('profile');
            }}
            isLoading={clientsLoading}
            errorMessage={clientsError}
            onRetry={() =>
              loadClients(session.accessToken, {
                isPreview: previewMode,
                agentId: session.agent.agent_id,
              })
            }
          />
          </div>
          {contextKind === 'profile' && (
            <div className="glass-context-view">
              <AuraClientProfile
                key={selectedClient?.client_id || 'none'}
                client={clientsLoading || clientsError ? null : selectedClient}
                clientsLoading={clientsLoading}
                clientsError={clientsError}
                tasks={tasks}
                tasksLoading={tasksLoading}
                tasksError={tasksError}
                previewMode={previewMode}
                onChangeClient={() => openContext('clients')}
                onClearClient={() => {
                  handleSelectClient(null);
                  openContext('clients');
                }}
                onShowTasks={() => openContext('tasks')}
                onNavigate={(tab, topic) => {
                  setContextOpen(false);
                  handleSwitchTab(tab, topic);
                }}
              />
            </div>
          )}
          <div className="glass-context-view"
            hidden={contextKind !== 'tasks'}>
          <ScheduledTasksPanel
            tasks={tasks}
            isLoading={tasksLoading}
            errorMessage={tasksError}
            onRefresh={() => loadTasks(session.accessToken, { isPreview: previewMode })}
            onUpdateTask={handleUpdateTask}
          />
          </div>
        </aside>

        <div className="main-stage">
          {activeTab === 'home' && (
            <AuraHome
              agentName={session.agent.name}
              tasks={tasks}
              tasksLoading={tasksLoading}
              tasksError={tasksError}
              clients={clients}
              onNavigate={handleSwitchTab}
              onShowTasks={() => openContext('tasks')}
              onOpenClient={(client) => {
                handleSelectClient(client);
                setContextOpen(false);
                handleSwitchTab('assistant');
              }}
            />
          )}

          {activeTab === 'ledger' && (
            <CommitmentPanel
              key={session.agent.agent_id}
              token={session.accessToken}
              agentId={session.agent.agent_id}
              clients={clients}
              selectedClient={selectedClient}
              previewMode={previewMode}
              onSelectClient={handleSelectClient}
              onUnauthorized={handleSignOut}
              initialDraft={ledgerPrefill}
              onConsumeDraft={() => setLedgerPrefill(null)}
            />
          )}

          {activeTab === 'pulse' && (
            <PulsePanel
              key={session.agent.agent_id}
              token={session.accessToken}
              agentId={session.agent.agent_id}
              clients={clients}
              previewMode={previewMode}
              onUnauthorized={handleSignOut}
              onOpenClient={(client) => {
                handleSelectClient(client);
                handleSwitchTab('clients');
              }}
              onOpenLedger={(client) => {
                handleSelectClient(client);
                handleSwitchTab('ledger');
              }}
              onOpenDraft={(client, topic) => {
                handleSelectClient(client);
                handleSwitchTab('drafts', topic);
              }}
            />
          )}

          {activeTab === 'assistant' && (
            <ChatPanel
              selectedClient={selectedClient}
              clients={clients}
              inputLanguage={inputLanguage}
              responseLanguage={responseLanguage}
              draftLanguage={draftLanguage}
              onInputLanguageChange={handleInputLanguageChange}
              onResponseLanguageChange={handleResponseLanguageChange}
              onDraftLanguageChange={handleDraftLanguageChange}
              onSubmitQuestion={handleSubmitQuestion}
              onPreparePromise={handlePreparePromise}
              onOpenClientContext={() => openContext('clients')}
              onOpenPromiseInLedger={handleOpenPromiseInLedger}
              onPromiseUnauthorized={handleSignOut}
              onClarificationChoice={handleClarificationChoice}
              onTranscribeAudio={handleTranscribeAudio}
              onConfirmCallback={handleConfirmCallback}
              messages={messages}
              isSubmitting={askLoading}
              errorMessage={askError}
              isPreviewMode={import.meta.env.DEV && previewMode}
              previewSamples={previewSamples}
            />
          )}

          {activeTab === 'clients' && (
            <ClientManagerPanel
              clients={clients}
              selectedClient={selectedClient}
              onSelectClient={handleSelectClient}
              onCreateClient={handleCreateClient}
              onUpdateClient={handleUpdateClient}
              onOpenAssistant={(client) => {
                handleSelectClient(client);
                handleSwitchTab('assistant');
              }}
            />
          )}

          {activeTab === 'sips' && (
            <FinancialRecordsPanel
              mode="sip"
              records={sips}
              clients={clients}
              selectedClient={selectedClient}
              isLoading={sipsLoading}
              errorMessage={sipsError}
              onRefresh={() =>
                loadSips(session.accessToken, {
                  isPreview: previewMode,
                  agentId: session.agent.agent_id,
                })
              }
              onSelectClient={handleSelectClient}
              onAskAboutClient={() => handleSwitchTab('assistant')}
            />
          )}

          {activeTab === 'insurance' && (
            <FinancialRecordsPanel
              mode="insurance"
              records={policies}
              clients={clients}
              selectedClient={selectedClient}
              isLoading={policiesLoading}
              errorMessage={policiesError}
              onRefresh={() =>
                loadPolicies(session.accessToken, {
                  isPreview: previewMode,
                  agentId: session.agent.agent_id,
                })
              }
              onSelectClient={handleSelectClient}
              onAskAboutClient={() => handleSwitchTab('assistant')}
            />
          )}

          {activeTab === 'drafts' && (
            <MessageDraftPanel
              initialTopic={initialDraftTopic}
              clients={clients}
              selectedClient={selectedClient}
              language={draftLanguage !== 'auto' ? draftLanguage : (responseLanguage !== 'auto' ? responseLanguage : 'en')}
              onSelectClient={handleSelectClient}
              onGenerateDraft={handleGenerateStandaloneDraft}
            />
          )}

          {activeTab === 'history' && (
            <HistoryPanel
              history={historyItems}
              isLoading={historyLoading}
              errorMessage={historyError}
              onRefresh={() =>
                loadHistory(session.accessToken, {
                  isPreview: previewMode,
                  agentId: session.agent.agent_id,
                })
              }
            />
          )}
        </div>
      </main>
    </div>
  );
}
