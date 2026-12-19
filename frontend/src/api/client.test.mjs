import test from 'node:test';
import assert from 'node:assert/strict';

import { ApiError, askAssistant, checkHealth, fetchClients, loginAgent } from './client.js';

function makeMockFetch(handler) {
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url, init });
    return handler(url, init);
  };
  return { fetchImpl, calls };
}

function jsonResponse(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: {
      get: (name) => (name.toLowerCase() === 'content-type' ? 'application/json' : null),
    },
    json: async () => body,
    text: async () => JSON.stringify(body),
  };
}

test('loginAgent posts credentials to /api/login and returns token + agent', async () => {
  const { fetchImpl, calls } = makeMockFetch(async () =>
    jsonResponse(200, {
      access_token: 'jwt-123',
      token_type: 'bearer',
      expires_in: 28800,
      agent: { agent_id: 'AG1', username: 'ag1', name: 'Arun Sharma', role: 'distributor' },
    })
  );

  const res = await loginAgent('ag1', 'fintrix-ag1-demo', { fetchImpl });
  assert.equal(calls[0].url, '/api/login');
  assert.equal(calls[0].init.method, 'POST');
  assert.deepEqual(JSON.parse(calls[0].init.body), {
    username: 'ag1',
    password: 'fintrix-ag1-demo',
  });
  assert.equal(res.access_token, 'jwt-123');
  assert.equal(res.agent.agent_id, 'AG1');
});

test('fetchClients sends Bearer token to /api/clients and handles 401 errors', async () => {
  const { fetchImpl, calls } = makeMockFetch(async () =>
    jsonResponse(200, {
      agent_id: 'AG1',
      count: 1,
      clients: [{ client_id: 'C001', name: 'Ravi Kumar', town: 'Medchal' }],
    })
  );

  const data = await fetchClients('jwt-123', { fetchImpl });
  assert.equal(calls[0].url, '/api/clients');
  assert.equal(calls[0].init.headers.Authorization, 'Bearer jwt-123');
  assert.equal(data.clients[0].client_id, 'C001');

  const unauth = makeMockFetch(async () =>
    jsonResponse(401, { detail: 'Session token has expired.', code: 'unauthorized' })
  );
  await assert.rejects(
    () => fetchClients('expired', { fetchImpl: unauth.fetchImpl }),
    (err) => err instanceof ApiError && err.status === 401 && err.code === 'unauthorized'
  );
});

test('askAssistant sends selected_client_id, language, and text to /api/ask', async () => {
  const { fetchImpl, calls } = makeMockFetch(async () =>
    jsonResponse(200, {
      decision: 'answer',
      reply: "Ravi Kumar's monthly SIP is ₹5,000.",
      evidence: ['SIP001.amount_inr'],
      draft: null,
      clarification_options: [],
      selected_client_id: 'C001',
      fallback_used: true,
      reduced_functionality: true,
      callback_preview: null,
    })
  );

  const response = await askAssistant(
    'jwt-123',
    {
      text: 'What is the SIP amount?',
      language: 'en',
      selected_client_id: 'C001',
    },
    { fetchImpl }
  );

  assert.equal(calls[0].url, '/api/ask');
  assert.equal(calls[0].init.headers.Authorization, 'Bearer jwt-123');
  assert.deepEqual(JSON.parse(calls[0].init.body), {
    text: 'What is the SIP amount?',
    language: 'en',
    selected_client_id: 'C001',
  });
  assert.equal(response.decision, 'answer');
  assert.equal(response.selected_client_id, 'C001');
});

test('askAssistant rejects blank questions and maps network errors cleanly', async () => {
  await assert.rejects(
    () => askAssistant('jwt-123', { text: '   ', language: 'en' }),
    (err) => err instanceof ApiError && err.status === 422
  );

  await assert.rejects(
    () =>
      checkHealth({
        fetchImpl: async () => {
          throw new Error('ECONNREFUSED');
        },
      }),
    (err) => err instanceof ApiError && err.code === 'network_error'
  );
});

test('requestJson maps empty-body 500/502/504 proxy errors to backend_unreachable while preserving JSON 500 errors', async () => {
  for (const status of [500, 502, 504]) {
    const emptyProxyResponse = {
      ok: false,
      status,
      headers: { get: () => 'text/plain' },
      text: async () => '',
    };
    await assert.rejects(
      () => loginAgent('ag1', 'secret', { fetchImpl: async () => emptyProxyResponse }),
      (err) =>
        err instanceof ApiError &&
        err.status === status &&
        err.code === 'backend_unreachable' &&
        err.message === 'Unable to reach the FINTRIX backend server. Please verify the API service is running.'
    );
  }

  await assert.rejects(
    () =>
      loginAgent('ag1', 'secret', {
        fetchImpl: async () =>
          jsonResponse(500, { detail: 'Internal database error.', code: 'internal_error' }),
      }),
    (err) =>
      err instanceof ApiError &&
      err.status === 500 &&
      err.code === 'internal_error' &&
      err.message === 'Internal database error.'
  );
});
