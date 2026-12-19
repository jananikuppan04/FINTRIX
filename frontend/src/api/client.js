/**
 * FINTRIX M2 — Backend REST API Client
 *
 * Strictly adheres to M3 contracts (`docs/API_CONTRACTS.md`):
 *   - GET  /api/health
 *   - POST /api/login
 *   - GET  /api/clients
 *   - POST /api/ask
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
  { method = 'GET', token = null, body = undefined, baseUrl = DEFAULT_BASE_URL, fetchImpl = fetch } = {}
) {
  const headers = {
    Accept: 'application/json',
  };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  let response;
  try {
    response = await fetchImpl(buildUrl(path, baseUrl), {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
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

/**
 * Check backend health (`GET /api/health`).
 */
export async function checkHealth(options = {}) {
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
