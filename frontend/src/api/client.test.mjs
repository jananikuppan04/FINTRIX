import test from 'node:test';
import assert from 'node:assert/strict';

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
  transcribeVoiceAudio,
  updateClient,
  updateTask,
} from './client.js';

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

test('createTask, fetchTasks, and generateMessageDraft match M3 API contracts and 409 conflict errors', async () => {
  const { fetchImpl, calls } = makeMockFetch(async (url) => {
    if (url === '/api/tasks') {
      return jsonResponse(200, { status: 'scheduled', saved: true, duplicate_prevented: false });
    }
    if (url === '/api/tasks?status=pending') {
      return jsonResponse(200, { agent_id: 'AG1', count: 1, tasks: [{ task_id: 'T1' }] });
    }
    return jsonResponse(200, {
      decision: 'draft',
      draft: { client_id: 'C001', language: 'te', message: 'Draft', auto_sent: false },
    });
  });

  const taskRes = await createTask(
    'jwt-123',
    {
      client_id: 'C003',
      due: '2027-01-09',
      note: 'Call Fatima',
      confirmed: true,
      request_id: 'req-001',
    },
    { fetchImpl }
  );
  assert.equal(calls[0].url, '/api/tasks');
  assert.equal(calls[0].init.method, 'POST');
  assert.equal(taskRes.saved, true);

  const listRes = await fetchTasks('jwt-123', 'pending', { fetchImpl });
  assert.equal(calls[1].url, '/api/tasks?status=pending');
  assert.equal(listRes.count, 1);

  const draftRes = await generateMessageDraft(
    'jwt-123',
    { client_id: 'C001', language: 'te', topic: 'sip' },
    { fetchImpl }
  );
  assert.equal(calls[2].url, '/api/messages/draft');
  assert.equal(draftRes.draft.auto_sent, false);

  const conflictFetch = makeMockFetch(async () =>
    jsonResponse(409, { detail: 'Idempotency conflict', code: 'idempotency_conflict' })
  );
  await assert.rejects(
    () =>
      createTask(
        'jwt-123',
        { client_id: 'C003', due: '2027-01-09', note: 'Changed', confirmed: true, request_id: 'req-001' },
        { fetchImpl: conflictFetch.fetchImpl }
      ),
    (err) => err instanceof ApiError && err.status === 409 && err.code === 'idempotency_conflict'
  );
});

test('transcribeVoiceAudio sends multipart FormData without JSON Content-Type and handles 403/503 errors', async () => {
  class MockFormData {
    constructor() {
      this.fields = [];
    }
    append(name, value, filename) {
      this.fields.push({ name, value, filename });
    }
  }

  const { fetchImpl, calls } = makeMockFetch(async () =>
    jsonResponse(200, {
      transcript_id: 'VTR-1',
      transcript: 'ரவி குமார் account balance',
      detected_language: 'ta-IN',
      review_required: true,
    })
  );

  const blob = new Blob(['audio'], { type: 'audio/webm' });
  const res = await transcribeVoiceAudio(
    'jwt-123',
    {
      file: blob,
      fileName: 'query.webm',
      languageCode: 'ta-IN',
      clientId: 'C001',
      clientRequestId: 'ui-1',
    },
    { fetchImpl, FormDataImpl: MockFormData }
  );

  assert.equal(calls[0].url, '/api/voice/transcribe');
  assert.equal(calls[0].init.headers.Authorization, 'Bearer jwt-123');
  assert.equal(calls[0].init.headers['Content-Type'], undefined);
  assert.equal(calls[0].init.body.fields[0].name, 'file');
  assert.equal(res.review_required, true);

  const disabledFetch = makeMockFetch(async () =>
    jsonResponse(503, { detail: 'Sarvam STT disabled', code: 'voice_provider_disabled' })
  );
  await assert.rejects(
    () =>
      transcribeVoiceAudio(
        'jwt-123',
        { file: blob, languageCode: 'te-IN' },
        { fetchImpl: disabledFetch.fetchImpl, FormDataImpl: MockFormData }
      ),
    (err) => err instanceof ApiError && err.status === 503 && err.code === 'voice_provider_disabled'
  );
});

test('createClient, updateClient, fetchSips, fetchPolicies, updateTask, and fetchHistory match M3 contracts', async () => {
  const { fetchImpl, calls } = makeMockFetch(async (url, init) => {
    if (url === '/api/clients' && init.method === 'POST') {
      return jsonResponse(201, { client_id: 'C099', name: 'Suresh', town: 'Medchal' });
    }
    if (url === '/api/clients/C099' && init.method === 'PUT') {
      return jsonResponse(200, { client_id: 'C099', name: 'Suresh Reddy', town: 'Warangal' });
    }
    if (url === '/api/sip?client_id=C001') {
      return jsonResponse(200, { agent_id: 'AG1', count: 1, sip_records: [{ sip_id: 'SIP001' }] });
    }
    if (url === '/api/insurance') {
      return jsonResponse(200, { agent_id: 'AG1', count: 1, insurance_policies: [{ policy_id: 'POL003' }] });
    }
    if (url === '/api/tasks/TASK-1' && init.method === 'PATCH') {
      return jsonResponse(200, { task_id: 'TASK-1', status: 'completed', note: 'Called client' });
    }
    if (url === '/api/history?limit=25') {
      return jsonResponse(200, { agent_id: 'AG1', count: 1, history: [{ audit_id: 'AUD-1' }] });
    }
    return jsonResponse(404, { detail: 'Unexpected URL' });
  });

  const created = await createClient(
    'jwt-123',
    { name: '  Suresh  ', town: 'Medchal', risk_preference: 'low', preferred_language: 'te', messaging_consent: true },
    { fetchImpl }
  );
  assert.equal(created.client_id, 'C099');
  assert.equal(JSON.parse(calls[0].init.body).name, 'Suresh');

  const updated = await updateClient(
    'jwt-123',
    'C099',
    { name: 'Suresh Reddy', town: 'Warangal' },
    { fetchImpl }
  );
  assert.equal(updated.name, 'Suresh Reddy');
  assert.equal(calls[1].init.method, 'PUT');

  const sips = await fetchSips('jwt-123', 'C001', { fetchImpl });
  assert.equal(sips.sip_records[0].sip_id, 'SIP001');

  const policies = await fetchPolicies('jwt-123', null, { fetchImpl });
  assert.equal(policies.insurance_policies[0].policy_id, 'POL003');

  const patched = await updateTask(
    'jwt-123',
    'TASK-1',
    { status: 'completed', note: 'Called client' },
    { fetchImpl }
  );
  assert.equal(patched.status, 'completed');

  const history = await fetchHistory('jwt-123', 25, { fetchImpl });
  assert.equal(history.history[0].audit_id, 'AUD-1');

  await assert.rejects(
    () => createClient('jwt-123', { name: 'A', town: 'Medchal' }),
    (err) => err instanceof ApiError && err.status === 422
  );
  await assert.rejects(
    () => updateClient('jwt-123', 'C099', {}),
    (err) => err instanceof ApiError && err.status === 422
  );
});

test('askAssistant forwards independent input_language and draft_language and maps AbortError timeouts', async () => {
  const { fetchImpl, calls } = makeMockFetch(async () =>
    jsonResponse(200, {
      decision: 'draft',
      reply: 'Prepared draft.',
      evidence: ['SIP001.amount_inr'],
      draft: { client_id: 'C001', client_name: 'Ravi Kumar', language: 'hi', message: 'Draft', auto_sent: false },
    })
  );

  await askAssistant(
    'jwt-123',
    {
      text: 'ரவி குமார் மெட்சல் நினைவூட்டல்',
      language: 'en',
      input_language: 'ta',
      draft_language: 'hi',
      selected_client_id: 'C001',
    },
    { fetchImpl }
  );

  assert.deepEqual(JSON.parse(calls[0].init.body), {
    text: 'ரவி குமார் மெட்சல் நினைவூட்டல்',
    language: 'en',
    selected_client_id: 'C001',
    input_language: 'ta',
    draft_language: 'hi',
  });

  await assert.rejects(
    () =>
      askAssistant(
        'jwt-123',
        { text: 'Ravi Kumar Medchal SIP', language: 'en' },
        {
          fetchImpl: async () => {
            const err = new Error('The operation was aborted.');
            err.name = 'AbortError';
            throw err;
          },
        }
      ),
    (err) => err instanceof ApiError && err.status === 504 && err.code === 'request_timeout'
  );
});


import { test as testPulseApi } from 'node:test';
import pulseAssert from 'node:assert/strict';
import { fetchPulse as fetchPulseForTest } from './client.js';

testPulseApi('fetchPulse sends authenticated monitoring window', async () => {
  const payload = {
    agent_id: 'AG1',
    window_days: 7,
    summary: { total_alerts: 0 },
    alerts: [],
  };

  const result = await fetchPulseForTest('test-token', 7, {
    baseUrl: 'http://example.test',
    fetchImpl: async (url, options) => {
      pulseAssert.equal(url, 'http://example.test/api/pulse?window_days=7');
      pulseAssert.equal(options.method, 'GET');
      pulseAssert.equal(options.headers.Authorization, 'Bearer test-token');

      return new Response(JSON.stringify(payload), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    },
  });

  pulseAssert.deepEqual(result, payload);
});

testPulseApi('fetchPulse handles expired authentication', async () => {
  await pulseAssert.rejects(
    fetchPulseForTest('test-token', 14, {
      fetchImpl: async () => new Response(
        JSON.stringify({ detail: 'Authentication required.' }),
        {
          status: 401,
          headers: { 'Content-Type': 'application/json' },
        }
      ),
    }),
    (error) => error.status === 401
  );
});


import {
  fetchCommitments as fetchLedgerForTest,
  createCommitment as createLedgerForTest,
  verifyCommitmentPayment as verifyLedgerForTest,
} from './client.js';

testPulseApi('fetchCommitments retrieves authenticated ledger', async () => {
  const response = { agent_id: 'AG1', count: 0, commitments: [] };

  const result = await fetchLedgerForTest('test-token', {
    baseUrl: 'http://example.test',
    fetchImpl: async (url, options) => {
      pulseAssert.equal(url, 'http://example.test/api/commitments');
      pulseAssert.equal(options.method, 'GET');
      pulseAssert.equal(options.headers.Authorization, 'Bearer test-token');

      return new Response(JSON.stringify(response), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    },
  });

  pulseAssert.deepEqual(result, response);
});

testPulseApi('createCommitment forwards exact confirmed promise', async () => {
  const payload = {
    client_id: 'C002',
    product_type: 'sip',
    product_id: 'SIP002',
    amount_paise: 300000,
    due_date: '2027-01-12',
    request_id: 'frontend-promise-001',
    confirmed: true,
  };

  await createLedgerForTest('test-token', payload, {
    baseUrl: 'http://example.test',
    fetchImpl: async (url, options) => {
      pulseAssert.equal(url, 'http://example.test/api/commitments');
      pulseAssert.equal(options.method, 'POST');
      pulseAssert.equal(options.headers.Authorization, 'Bearer test-token');
      pulseAssert.deepEqual(JSON.parse(options.body), payload);

      return new Response(JSON.stringify({ commitment: payload }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    },
  });
});

testPulseApi('verifyCommitmentPayment requires explicit proof payload', async () => {
  const payload = {
    payment_id: 'PAY-001',
    confirmed: true,
  };

  await verifyLedgerForTest('test-token', 'PROM-001', payload, {
    baseUrl: 'http://example.test',
    fetchImpl: async (url, options) => {
      pulseAssert.equal(
        url,
        'http://example.test/api/commitments/PROM-001/verify'
      );
      pulseAssert.equal(options.method, 'POST');
      pulseAssert.equal(options.headers.Authorization, 'Bearer test-token');
      pulseAssert.deepEqual(JSON.parse(options.body), payload);

      return new Response(JSON.stringify({
        commitment: { verification_state: 'verified' },
      }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    },
  });
});

testPulseApi('verifyCommitmentPayment preserves proof conflict errors', async () => {
  await pulseAssert.rejects(
    verifyLedgerForTest(
      'test-token',
      'PROM-001',
      { payment_id: 'PAY-001', confirmed: true },
      {
        fetchImpl: async () => new Response(
          JSON.stringify({ detail: 'Payment proof unavailable.' }),
          {
            status: 409,
            headers: { 'Content-Type': 'application/json' },
          }
        ),
      }
    ),
    (error) => error.status === 409
  );
});


import {
  previewCommitment as previewVoicePromiseForTest,
} from './client.js';

testPulseApi('previewCommitment sends transcript without confirmation', async () => {
  const text = 'C002 SIP002 promised 3000 rupees tomorrow';
  const response = {
    agent_id: 'AG1',
    decision: 'ready',
    draft: {
      client_id: 'C002',
      product_id: 'SIP002',
      amount_paise: 300000,
      confirmed: false,
    },
  };

  const result = await previewVoicePromiseForTest('test-token', text, {
    baseUrl: 'http://example.test',
    fetchImpl: async (url, options) => {
      pulseAssert.equal(
        url,
        'http://example.test/api/commitments/preview'
      );
      pulseAssert.equal(options.method, 'POST');
      pulseAssert.equal(
        options.headers.Authorization,
        'Bearer test-token'
      );
      pulseAssert.deepEqual(JSON.parse(options.body), { text });

      return new Response(JSON.stringify(response), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    },
  });

  pulseAssert.deepEqual(result, response);
  pulseAssert.equal(result.draft.confirmed, false);
});

testPulseApi('previewCommitment preserves authentication errors', async () => {
  await pulseAssert.rejects(
    previewVoicePromiseForTest('expired-token', 'A payment promise', {
      fetchImpl: async () => new Response(
        JSON.stringify({ detail: 'Authentication required.' }),
        {
          status: 401,
          headers: { 'Content-Type': 'application/json' },
        }
      ),
    }),
    (error) => error.status === 401
  );
});
