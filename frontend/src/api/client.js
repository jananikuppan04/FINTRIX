/**
 * FINTRIX M2 — Backend REST API Client
 *
 * Strictly adheres to M3 contracts (`docs/API_CONTRACTS.md`):
 *   - GET   /api/health
 *   - POST  /api/login
 *   - GET   /api/clients
 *   - GET   /api/sip
 *   - GET   /api/insurance
 *   - POST  /api/ask
 *   - POST  /api/messages/draft
 *   - POST  /api/tasks
 *   - GET   /api/tasks
 *   - PATCH /api/tasks/{task_id}
 *   - GET   /api/history
 *   - POST  /api/voice/transcribe
 */

const DEFAULT_BASE_URL =
  (typeof import.meta !== 'undefined' && import.meta.env?.VITE_API_BASE_URL) || '';

export class ApiError extends Error {
  /**
   * @param {string} message
   * @param {object} [details]
   * @param {number} [details.status]
   * @param {string} [details.code]
   * @param {unknown} [details.cause]
   */
  constructor(message, details = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = details.status ?? 0;
    this.code = details.code ?? 'network_error';
    if (details.cause !== undefined) {
      this.cause = details.cause;
    }
  }
}

function buildUrl(path, baseUrl = DEFAULT_BASE_URL) {
  const cleanBase = String(baseUrl || '').replace(/\/+$/, '');
  const cleanPath = path.startsWith('/') ? path : `/${path}`;
  return `${cleanBase}${cleanPath}`;
}

async function parseResponseBody(response) {
  const contentType = response.headers?.get?.('content-type') || '';
  if (contentType.includes('application/json')) {
    return response.json();
  }
  const text = await response.text();
  if (!text) {
    return null;
  }
  try {
    return JSON.parse(text);
  } catch {
    return { detail: text };
  }
}

async function requestJson(
  path,
  {
    method = 'GET',
    token = null,
    body = undefined,
    formData = undefined,
    baseUrl = DEFAULT_BASE_URL,
    fetchImpl = fetch,
  } = {}
) {
  const headers = {
    Accept: 'application/json',
  };
  if (body !== undefined && formData === undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  let requestBody;
  if (formData !== undefined) {
    requestBody = formData;
  } else if (body !== undefined) {
    requestBody = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetchImpl(buildUrl(path, baseUrl), {
      method,
      headers,
      body: requestBody,
    });
  } catch (cause) {
    throw new ApiError(
      'Unable to reach the FINTRIX backend server. Please verify the API service is running.',
      { status: 0, code: 'network_error', cause }
    );
  }

  let payload = null;
  try {
    payload = await parseResponseBody(response);
  } catch (cause) {
    if (!response.ok) {
      throw new ApiError(`Request failed with status ${response.status}.`, {
        status: response.status,
        code: 'invalid_response',
        cause,
      });
    }
    throw new ApiError('Received an unreadable response from the server.', {
      status: response.status,
      code: 'invalid_response',
      cause,
    });
  }

  if (!response.ok) {
    const isProxyGatewayError =
      response.status === 500 || response.status === 502 || response.status === 504;
    if (isProxyGatewayError && (!payload || (!payload.detail && !payload.code))) {
      throw new ApiError(
        'Unable to reach the FINTRIX backend server. Please verify the API service is running.',
        { status: response.status, code: 'backend_unreachable' }
      );
    }
    const detail = payload?.detail || `Request failed with status ${response.status}.`;
    const code = payload?.code || (response.status === 401 ? 'unauthorized' : 'http_error');
    throw new ApiError(detail, { status: response.status, code });
  }

  return payload;
}

let _healthCache = {
  promise: null,
  timestamp: 0,
};

/**
 * Check backend health (`GET /api/health`), coalescing duplicate React StrictMode mount checks.
 */
export async function checkHealth(options = {}) {
  const isDefaultCall =
    (!options.baseUrl || options.baseUrl === DEFAULT_BASE_URL) &&
    (!options.fetchImpl || options.fetchImpl === fetch);

  if (isDefaultCall) {
    const now = Date.now();
    if (_healthCache.promise && now - _healthCache.timestamp < 1500) {
      return _healthCache.promise;
    }
    const reqPromise = requestJson('/api/health', { method: 'GET', ...options }).catch((err) => {
      if (_healthCache.promise === reqPromise) {
        _healthCache = { promise: null, timestamp: 0 };
      }
      throw err;
    });
    _healthCache = { promise: reqPromise, timestamp: now };
    return reqPromise;
  }

  return requestJson('/api/health', { method: 'GET', ...options });
}

/**
 * Authenticate an agent (`POST /api/login`).
 *
 * @param {string} username
 * @param {string} password
 */
export async function loginAgent(username, password, options = {}) {
  const cleanUser = String(username || '').trim();
  const cleanPassword = String(password || '');
  if (!cleanUser || !cleanPassword) {
    throw new ApiError('Username and password are required.', {
      status: 422,
      code: 'validation_error',
    });
  }

  return requestJson('/api/login', {
    method: 'POST',
    body: {
      username: cleanUser,
      password: cleanPassword,
    },
    ...options,
  });
}

/**
 * Fetch clients assigned exclusively to the authenticated agent (`GET /api/clients`).
 *
 * @param {string} token
 */
export async function fetchClients(token, options = {}) {
  if (!token) {
    throw new ApiError('Authentication required.', { status: 401, code: 'unauthorized' });
  }
  return requestJson('/api/clients', {
    method: 'GET',
    token,
    ...options,
  });
}

/**
 * Submit a typed question to the FINTRIX AI assistant (`POST /api/ask`).
 *
 * @param {string} token
 * @param {{ text: string, language?: string, selected_client_id?: string | null, draft_language?: string | null }} payload
 */
export async function askAssistant(token, payload, options = {}) {
  if (!token) {
    throw new ApiError('Authentication required.', { status: 401, code: 'unauthorized' });
  }
  const cleanText = String(payload?.text || '').trim();
  if (!cleanText) {
    throw new ApiError('Please enter a question before submitting.', {
      status: 422,
      code: 'validation_error',
    });
  }

  const requestBody = {
    text: cleanText,
    language: String(payload?.language || 'en').trim().toLowerCase(),
    selected_client_id: payload?.selected_client_id ?? null,
  };
  if (payload?.draft_language) {
    requestBody.draft_language = String(payload.draft_language).trim().toLowerCase();
  }

  return requestJson('/api/ask', {
    method: 'POST',
    token,
    body: requestBody,
    ...options,
  });
}

/**
 * Retrieve SIP records scoped to the authenticated agent (`GET /api/sip`).
 */
export async function fetchSips(token, clientId = null, options = {}) {
  if (!token) {
    throw new ApiError('Authentication required.', { status: 401, code: 'unauthorized' });
  }
  const query = clientId ? `?client_id=${encodeURIComponent(clientId)}` : '';
  return requestJson(`/api/sip${query}`, { method: 'GET', token, ...options });
}

/**
 * Retrieve insurance policies scoped to the authenticated agent (`GET /api/insurance`).
 */
export async function fetchPolicies(token, clientId = null, options = {}) {
  if (!token) {
    throw new ApiError('Authentication required.', { status: 401, code: 'unauthorized' });
  }
  const query = clientId ? `?client_id=${encodeURIComponent(clientId)}` : '';
  return requestJson(`/api/insurance${query}`, { method: 'GET', token, ...options });
}

/**
 * Request a personalised message draft (`POST /api/messages/draft`). Never auto-sent.
 */
export async function generateMessageDraft(token, payload, options = {}) {
  if (!token) {
    throw new ApiError('Authentication required.', { status: 401, code: 'unauthorized' });
  }
  return requestJson('/api/messages/draft', {
    method: 'POST',
    token,
    body: {
      client_id: payload.client_id,
      language: String(payload.language || 'en').trim().toLowerCase(),
      topic: payload.topic || 'sip',
      custom_note: payload.custom_note ?? null,
    },
    ...options,
  });
}

/**
 * Create or preview a callback task (`POST /api/tasks`).
 */
export async function createTask(token, payload, options = {}) {
  if (!token) {
    throw new ApiError('Authentication required.', { status: 401, code: 'unauthorized' });
  }
  return requestJson('/api/tasks', {
    method: 'POST',
    token,
    body: {
      client_id: payload.client_id,
      due: payload.due,
      note: payload.note,
      confirmed: Boolean(payload.confirmed),
      request_id: payload.request_id,
    },
    ...options,
  });
}

/**
 * List callback tasks (`GET /api/tasks`).
 */
export async function fetchTasks(token, statusFilter = null, options = {}) {
  if (!token) {
    throw new ApiError('Authentication required.', { status: 401, code: 'unauthorized' });
  }
  const query = statusFilter ? `?status=${encodeURIComponent(statusFilter)}` : '';
  return requestJson(`/api/tasks${query}`, { method: 'GET', token, ...options });
}

/**
 * Update a callback task (`PATCH /api/tasks/{task_id}`).
 */
export async function updateTask(token, taskId, payload, options = {}) {
  if (!token) {
    throw new ApiError('Authentication required.', { status: 401, code: 'unauthorized' });
  }
  return requestJson(`/api/tasks/${encodeURIComponent(taskId)}`, {
    method: 'PATCH',
    token,
    body: payload,
    ...options,
  });
}

/**
 * Fetch agent-scoped activity history (`GET /api/history`).
 */
export async function fetchHistory(token, limit = 50, options = {}) {
  if (!token) {
    throw new ApiError('Authentication required.', { status: 401, code: 'unauthorized' });
  }
  return requestJson(`/api/history?limit=${encodeURIComponent(limit)}`, {
    method: 'GET',
    token,
    ...options,
  });
}

/**
 * Upload recorded audio to M3's Sarvam proxy endpoint (`POST /api/voice/transcribe`).
 * Returned transcript always requires explicit human review (`review_required: true`).
 */
export async function transcribeVoiceAudio(
  token,
  { file, fileName = 'fintrix-query.webm', languageCode = 'unknown', clientId = null, clientRequestId = null },
  options = {}
) {
  if (!token) {
    throw new ApiError('Authentication required.', { status: 401, code: 'unauthorized' });
  }
  if (!file) {
    throw new ApiError('Audio recording file is required.', {
      status: 422,
      code: 'validation_error',
    });
  }

  const FormDataCtor = options.FormDataImpl || globalThis.FormData;
  const formData = new FormDataCtor();
  formData.append('file', file, fileName);
  if (languageCode) {
    formData.append('language_code', languageCode);
  }
  if (clientId) {
    formData.append('client_id', clientId);
  }
  if (clientRequestId) {
    formData.append('client_request_id', clientRequestId);
  }

  return requestJson('/api/voice/transcribe', {
    method: 'POST',
    token,
    formData,
    ...options,
  });
}
