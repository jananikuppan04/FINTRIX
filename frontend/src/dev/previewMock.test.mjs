import test from 'node:test';
import assert from 'node:assert/strict';

import {
  previewAskAssistant,
  previewCreateClient,
  previewCreateTask,
  previewFetchClients,
  previewFetchHistory,
  previewFetchPolicies,
  previewFetchSips,
  previewGenerateMessageDraft,
  previewLogin,
  previewTranscribeAudio,
  previewUpdateClient,
  previewUpdateTask,
} from './previewMock.js';

test('previewFetchClients enforces AG1 vs AG2 client isolation', async () => {
  const ag1Auth = await previewLogin('ag1', 0);
  assert.equal(ag1Auth.agent.agent_id, 'AG1');

  const ag1Clients = await previewFetchClients('AG1', { delayMs: 0 });
  assert.deepEqual(
    ag1Clients.clients.map((c) => `${c.client_id}:${c.name}:${c.town}`),
    ['C001:Ravi Kumar:Medchal', 'C002:Ravi Kumar:Warangal', 'C003:Fatima:Medchal']
  );

  const ag2Clients = await previewFetchClients('AG2', { delayMs: 0 });
  assert.deepEqual(
    ag2Clients.clients.map((c) => `${c.client_id}:${c.name}:${c.town}`),
    ['C004:Anita:Hyderabad']
  );

  await assert.rejects(
    () => previewFetchClients('AG1', { simulateError: true, delayMs: 0 }),
    /Simulated client directory failure/
  );
});

test('previewAskAssistant returns answer, clarify, draft, refuse, and unavailable responses accurately', async () => {
  // Duplicate Ravi Kumar clarification when no client or town is specified
  const clarify = await previewAskAssistant(
    'AG1',
    { text: "What is Ravi Kumar's SIP?", language: 'en' },
    { delayMs: 0 }
  );
  assert.equal(clarify.decision, 'clarify');
  assert.equal(clarify.clarification_options.length, 2);

  // Medchal SIP answer with evidence
  const medchalAnswer = await previewAskAssistant(
    'AG1',
    { text: 'What is the monthly SIP amount?', language: 'en', selected_client_id: 'C001' },
    { delayMs: 0 }
  );
  assert.equal(medchalAnswer.decision, 'answer');
  assert.match(medchalAnswer.reply, /5,000/);
  assert.deepEqual(medchalAnswer.evidence, ['SIP001.amount_inr', 'SIP001.next_due']);

  // Warangal SIP answer with evidence (no Medchal leakage)
  const warangalAnswer = await previewAskAssistant(
    'AG1',
    { text: 'What is the monthly SIP amount?', language: 'en', selected_client_id: 'C002' },
    { delayMs: 0 }
  );
  assert.equal(warangalAnswer.decision, 'answer');
  assert.match(warangalAnswer.reply, /3,000/);
  assert.deepEqual(warangalAnswer.evidence, ['SIP002.amount_inr', 'SIP002.next_due']);

  // Draft preview (never auto-sent)
  const draft = await previewAskAssistant(
    'AG1',
    { text: 'Prepare a reminder in Telugu', language: 'en', selected_client_id: 'C001' },
    { delayMs: 0 }
  );
  assert.equal(draft.decision, 'draft');
  assert.equal(draft.draft.auto_sent, false);
  assert.equal(draft.draft.language, 'te');

  // AG1 cannot discover AG2's Anita
  const isolated = await previewAskAssistant(
    'AG1',
    { text: "Check Anita's SIP", language: 'en' },
    { delayMs: 0 }
  );
  assert.equal(isolated.decision, 'unavailable');

  // Simulated error path
  await assert.rejects(
    () => previewAskAssistant('AG1', { text: 'test', language: 'en' }, { simulateError: true, delayMs: 0 }),
    /Simulated assistant API error/
  );
});

test('previewCreateTask preserves idempotency and previewTranscribeAudio requires review', async () => {
  const first = await previewCreateTask(
    'AG1',
    { client_id: 'C003', due: '2027-01-09', note: 'Call Fatima', confirmed: true, request_id: 'req-1' },
    { delayMs: 0 }
  );
  assert.equal(first.saved, true);
  assert.equal(first.duplicate_prevented, false);

  const retry = await previewCreateTask(
    'AG1',
    { client_id: 'C003', due: '2027-01-09', note: 'Call Fatima', confirmed: true, request_id: 'req-1' },
    { delayMs: 0 }
  );
  assert.equal(retry.saved, true);
  assert.equal(retry.duplicate_prevented, true);

  const voice = await previewTranscribeAudio({ languageCode: 'ta-IN' }, { delayMs: 0 });
  assert.equal(voice.review_required, true);
  assert.equal(voice.detected_language, 'ta-IN');
});

test('preview CRUD, financial records, task update, standalone draft, and history workflows succeed', async () => {
  const sips = await previewFetchSips('AG1', null, { delayMs: 0 });
  assert.equal(sips.count, 2);

  const policies = await previewFetchPolicies('AG1', 'C003', { delayMs: 0 });
  assert.equal(policies.count, 1);

  const created = await previewCreateClient(
    'AG1',
    { name: 'Kiran', town: 'Medchal', preferred_language: 'ta', messaging_consent: true },
    { delayMs: 0 }
  );
  assert.equal(created.name, 'Kiran');

  const updatedClient = await previewUpdateClient(
    'AG1',
    created.client_id,
    { town: 'Warangal', messaging_consent: false },
    { delayMs: 0 }
  );
  assert.equal(updatedClient.town, 'Warangal');

  const refusedDraft = await previewGenerateMessageDraft(
    'AG1',
    { client_id: created.client_id, language: 'ta', topic: 'general' },
    { delayMs: 0 }
  );
  assert.equal(refusedDraft.decision, 'refuse');
  assert.equal(refusedDraft.draft, null);

  const okDraft = await previewGenerateMessageDraft(
    'AG1',
    { client_id: 'C001', language: 'ta', topic: 'sip' },
    { delayMs: 0 }
  );
  assert.equal(okDraft.decision, 'draft');
  assert.equal(okDraft.draft.auto_sent, false);

  const scheduled = await previewCreateTask(
    'AG1',
    { client_id: 'C001', due: '2027-02-01', note: 'Call Ravi', confirmed: true, request_id: 'req-upd' },
    { delayMs: 0 }
  );
  const completedTask = await previewUpdateTask(
    'AG1',
    scheduled.task.task_id,
    { status: 'completed', note: 'Done' },
    { delayMs: 0 }
  );
  assert.equal(completedTask.status, 'completed');
  assert.equal(completedTask.note, 'Done');

  const history = await previewFetchHistory('AG1', { delayMs: 0 });
  assert.ok(history.count >= 3);
});
