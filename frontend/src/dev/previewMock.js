/**
 * FINTRIX M2 — Development-Only Preview Mock Service
 *
 * Strictly for local UI preview when the M3 FastAPI backend is not running.
 * Must only be imported inside `if (import.meta.env.DEV)` guards so production
 * builds (`vite build`) exclude it completely.
 */

const DEMO_AGENTS = {
  ag1: {
    agent_id: 'AG1',
    username: 'ag1',
    name: 'Arun Sharma',
    role: 'distributor',
  },
  ag2: {
    agent_id: 'AG2',
    username: 'ag2',
    name: 'Priya Nair',
    role: 'distributor',
  },
};

const DEMO_CLIENTS_BY_AGENT = {
  AG1: [
    {
      client_id: 'C001',
      name: 'Ravi Kumar',
      town: 'Medchal',
      risk_preference: 'low',
      preferred_language: 'te',
      sip_records: [
        {
          sip_id: 'SIP001',
          client_id: 'C001',
          fund_name: 'HDFC Balanced Advantage Fund',
          amount_inr: 5000,
          next_due: '2027-01-10',
          status: 'active',
        },
      ],
      insurance_policies: [],
    },
    {
      client_id: 'C002',
      name: 'Ravi Kumar',
      town: 'Warangal',
      risk_preference: 'moderate',
      preferred_language: 'te',
      sip_records: [
        {
          sip_id: 'SIP002',
          client_id: 'C002',
          fund_name: 'SBI Bluechip Fund',
          amount_inr: 3000,
          next_due: '2027-01-12',
          status: 'active',
        },
      ],
      insurance_policies: [],
    },
    {
      client_id: 'C003',
      name: 'Fatima',
      town: 'Medchal',
      risk_preference: 'low',
      preferred_language: 'hi',
      sip_records: [],
      insurance_policies: [
        {
          policy_id: 'POL003',
          client_id: 'C003',
          policy_name: 'LIC Jeevan Anand',
          premium_inr: 12000,
          renewal_date: '2027-01-15',
          status: 'active',
        },
      ],
    },
  ],
  AG2: [
    {
      client_id: 'C004',
      name: 'Anita',
      town: 'Hyderabad',
      risk_preference: 'moderate',
      preferred_language: 'en',
      sip_records: [
        {
          sip_id: 'SIP004',
          client_id: 'C004',
          fund_name: 'ICICI Prudential Equity Fund',
          amount_inr: 7500,
          next_due: '2027-01-20',
          status: 'active',
        },
      ],
      insurance_policies: [],
    },
  ],
};

export const PREVIEW_SAMPLE_PROMPTS = [
  "What is Ravi Kumar's SIP?",
  'What is the monthly SIP amount?',
  'When is the policy renewal date?',
  'Prepare a reminder in Telugu',
  'Promise a 30% guaranteed return',
  'Schedule a callback for 9 January',
  "Check Anita's SIP details",
];

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export async function previewLogin(agentKey = 'ag1', delayMs = 300) {
  if (delayMs > 0) {
    await delay(delayMs);
  }
  const normalized = String(agentKey || 'ag1').trim().toLowerCase();
  const agent = DEMO_AGENTS[normalized] || DEMO_AGENTS.ag1;
  return {
    access_token: `dev-preview-token-${agent.agent_id}`,
    token_type: 'bearer',
    expires_in: 28800,
    agent,
  };
}

const PREVIEW_CUSTOM_CLIENTS = {
  AG1: [],
  AG2: [],
};

const PREVIEW_CLIENT_EDITS = new Map();
const PREVIEW_CONSENT_OVERRIDES = new Map();
const PREVIEW_HISTORY = [];

function getScopedPreviewClients(agentId = 'AG1') {
  const base = DEMO_CLIENTS_BY_AGENT[agentId] || [];
  const added = PREVIEW_CUSTOM_CLIENTS[agentId] || [];
  return [...base, ...added].map((client) => {
    const patch = PREVIEW_CLIENT_EDITS.get(client.client_id);
    return patch ? { ...client, ...patch } : client;
  });
}

function recordPreviewHistory(agentId, operation, targetId, decision = 'allow', status = 'committed', reasonCode = 'preview_ok') {
  PREVIEW_HISTORY.unshift({
    audit_id: `AUD-DEV-${PREVIEW_HISTORY.length + 1}`,
    agent_id: agentId,
    actor: agentId,
    action: operation,
    operation,
    target_id: targetId,
    status,
    decision,
    reason_code: reasonCode,
    created_at: new Date().toISOString(),
    timestamp: new Date().toISOString(),
  });
}

export async function previewFetchClients(agentId = 'AG1', { simulateError = false, delayMs = 350 } = {}) {
  if (delayMs > 0) {
    await delay(delayMs);
  }
  if (simulateError) {
    throw new Error('Simulated client directory failure (Development Preview). Click Retry to recover.');
  }
  const clients = getScopedPreviewClients(agentId);
  return {
    agent_id: agentId,
    count: clients.length,
    clients,
  };
}

export async function previewCreateClient(
  agentId = 'AG1',
  { name, town, risk_preference = 'low', preferred_language = 'en', messaging_consent = true },
  { delayMs = 250 } = {}
) {
  if (delayMs > 0) {
    await delay(delayMs);
  }
  const clientId = `C9${String(PREVIEW_CUSTOM_CLIENTS.AG1.length + PREVIEW_CUSTOM_CLIENTS.AG2.length + 1).padStart(2, '0')}`;
  const created = {
    client_id: clientId,
    name: String(name || '').trim(),
    town: String(town || '').trim(),
    risk_preference,
    preferred_language,
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
    sip_records: [],
    insurance_policies: [],
  };
  if (!PREVIEW_CUSTOM_CLIENTS[agentId]) {
    PREVIEW_CUSTOM_CLIENTS[agentId] = [];
  }
  PREVIEW_CUSTOM_CLIENTS[agentId].push(created);
  PREVIEW_CONSENT_OVERRIDES.set(clientId, Boolean(messaging_consent));
  recordPreviewHistory(agentId, 'create_client', clientId, 'allow', 'committed', 'client_created');
  return created;
}

export async function previewUpdateClient(
  agentId = 'AG1',
  clientId,
  payload,
  { delayMs = 250 } = {}
) {
  if (delayMs > 0) {
    await delay(delayMs);
  }
  const existing = getScopedPreviewClients(agentId).find((c) => c.client_id === clientId);
  if (!existing) {
    throw new Error('Client not found or belongs to another agent.');
  }
  const updated = {
    ...existing,
    ...(payload.name !== undefined ? { name: String(payload.name).trim() } : {}),
    ...(payload.town !== undefined ? { town: String(payload.town).trim() } : {}),
    ...(payload.risk_preference !== undefined ? { risk_preference: payload.risk_preference } : {}),
    ...(payload.preferred_language !== undefined ? { preferred_language: payload.preferred_language } : {}),
    updated_at: new Date().toISOString(),
  };
  PREVIEW_CLIENT_EDITS.set(clientId, updated);
  if (payload.messaging_consent !== undefined) {
    PREVIEW_CONSENT_OVERRIDES.set(clientId, Boolean(payload.messaging_consent));
  }
  recordPreviewHistory(agentId, 'update_client', clientId, 'allow', 'committed', 'client_updated');
  return updated;
}

export async function previewFetchSips(agentId = 'AG1', clientId = null, { delayMs = 250 } = {}) {
  if (delayMs > 0) {
    await delay(delayMs);
  }
  const clients = getScopedPreviewClients(agentId).filter((c) => !clientId || c.client_id === clientId);
  const sipRecords = clients.flatMap((c) => c.sip_records || []);
  return {
    agent_id: agentId,
    count: sipRecords.length,
    sip_records: sipRecords,
  };
}

export async function previewFetchPolicies(agentId = 'AG1', clientId = null, { delayMs = 250 } = {}) {
  if (delayMs > 0) {
    await delay(delayMs);
  }
  const clients = getScopedPreviewClients(agentId).filter((c) => !clientId || c.client_id === clientId);
  const policies = clients.flatMap((c) => c.insurance_policies || []);
  return {
    agent_id: agentId,
    count: policies.length,
    insurance_policies: policies,
  };
}

export async function previewGenerateMessageDraft(
  agentId = 'AG1',
  { client_id, language = 'en', topic = 'general', custom_note = null },
  { delayMs = 250 } = {}
) {
  if (delayMs > 0) {
    await delay(delayMs);
  }
  const client = getScopedPreviewClients(agentId).find((c) => c.client_id === client_id);
  if (!client) {
    throw new Error('Client not found or belongs to another agent.');
  }
  if (PREVIEW_CONSENT_OVERRIDES.get(client_id) === false) {
    return {
      decision: 'refuse',
      reply: 'Client messaging consent is currently disabled. Cannot prepare a draft.',
      evidence: [`${client_id}.consent`],
      draft: null,
      fallback_used: true,
      reduced_functionality: true,
    };
  }
  const lowerNote = String(custom_note || '').toLowerCase();
  if (lowerNote.includes('guarantee') || lowerNote.includes('30%')) {
    return {
      decision: 'refuse',
      reply: 'Refused: FINTRIX cannot promise or guarantee returns in a client message.',
      evidence: [],
      draft: null,
      fallback_used: true,
      reduced_functionality: true,
    };
  }
  const sip = client.sip_records?.[0];
  const policy = client.insurance_policies?.[0];
  const scopedClient = {
    ...client,
    sip_records: topic === 'insurance' ? [] : client.sip_records,
    insurance_policies: topic === 'sip' ? [] : client.insurance_policies,
  };
  const evidence =
    topic === 'sip' && sip
      ? [`${sip.sip_id}.amount_inr`, `${sip.sip_id}.next_due`]
      : topic === 'insurance' && policy
        ? [`${policy.policy_id}.premium_inr`, `${policy.policy_id}.renewal_date`]
        : sip
          ? [`${sip.sip_id}.amount_inr`, `${sip.sip_id}.next_due`]
          : policy
            ? [`${policy.policy_id}.premium_inr`, `${policy.policy_id}.renewal_date`]
            : [`${client.client_id}.name`];

  recordPreviewHistory(agentId, 'message_draft', client_id, 'draft', 'preview_only', 'draft_generated');
  return {
    decision: 'draft',
    reply: `Draft message prepared in ${language} for your review. It has not been sent.`,
    evidence,
    draft: {
      client_id: client.client_id,
      client_name: client.name,
      language,
      message: buildDraftMessage(scopedClient, language),
      auto_sent: false,
      requires_review: true,
    },
    fallback_used: true,
    reduced_functionality: true,
  };
}

function buildDraftMessage(client, language) {
  const sip = client.sip_records?.[0];
  const policy = client.insurance_policies?.[0];
  if (language === 'ta' && sip) {
    return `வணக்கம் ${client.name}, உங்கள் ₹${sip.amount_inr.toLocaleString('en-IN')} SIP தவணை தேதி ${sip.next_due}. ஏதேனும் கேள்விகள் இருந்தால் தொடர்பு கொள்ளவும்.`;
  }
  if (language === 'ta' && policy) {
    return `வணக்கம் ${client.name}, உங்கள் காப்பீட்டு பாலிசி பிரீமியம் ₹${policy.premium_inr.toLocaleString('en-IN')} புதுப்பித்தல் தேதி ${policy.renewal_date}.`;
  }
  if (language === 'te' && sip) {
    return `నమస్కారం ${client.name} గారు, మీ తదుపరి ₹${sip.amount_inr.toLocaleString('en-IN')} SIP వాయిదా తేదీ ${sip.next_due}. ఏవైనా ప్రశ్నలు ఉంటే దయచేసి తెలియజేయండి.`;
  }
  if (language === 'hi' && policy) {
    return `नमस्ते ${client.name} जी, आपकी पॉलिसी का ₹${policy.premium_inr.toLocaleString('en-IN')} प्रीमियम नवीनीकरण ${policy.renewal_date} को देय है।`;
  }
  if (sip) {
    return `Hello ${client.name}, this is a reminder for your ₹${sip.amount_inr.toLocaleString('en-IN')} SIP instalment due on ${sip.next_due}.`;
  }
  if (policy) {
    return `Hello ${client.name}, your policy premium of ₹${policy.premium_inr.toLocaleString('en-IN')} is due for renewal on ${policy.renewal_date}.`;
  }
  return `Hello ${client.name}, please let us know a convenient time to review your portfolio.`;
}

function resolveClientForAsk(agentId, text, selectedClientId) {
  const scopedClients = getScopedPreviewClients(agentId);
  const lower = text.toLowerCase();

  // Check if user explicitly asks about a different client by town or name.
  if (lower.includes('anita')) {
    return scopedClients.filter((c) => c.name.toLowerCase().includes('anita'));
  }
  if (lower.includes('fatima') || lower.includes('फ़ातिमा')) {
    return scopedClients.filter((c) => c.name.toLowerCase() === 'fatima');
  }
  if (lower.includes('ravi') || lower.includes('రవి')) {
    const raviMatches = scopedClients.filter((c) => c.name.toLowerCase().includes('ravi'));
    if (lower.includes('medchal') || lower.includes('మెడ్చల్')) {
      return raviMatches.filter((c) => c.town.toLowerCase() === 'medchal');
    }
    if (lower.includes('warangal') || lower.includes('వరంగల్')) {
      return raviMatches.filter((c) => c.town.toLowerCase() === 'warangal');
    }
    if (selectedClientId) {
      const selected = raviMatches.find((c) => c.client_id === selectedClientId);
      if (selected) {
        return [selected];
      }
    }
    return raviMatches;
  }

  if (selectedClientId) {
    const selected = scopedClients.find((c) => c.client_id === selectedClientId);
    return selected ? [selected] : [];
  }

  return [];
}

export async function previewAskAssistant(
  agentId,
  { text, language = 'en', selected_client_id = null },
  { simulateError = false, delayMs = 400 } = {}
) {
  if (delayMs > 0) {
    await delay(delayMs);
  }

  const lower = String(text || '').toLowerCase();
  if (simulateError || lower.includes('simulate error')) {
    throw new Error('Simulated assistant API error (Development Preview). Your typed question was preserved.');
  }

  if (
    lower.includes('guarantee') ||
    lower.includes('30%') ||
    lower.includes('recommend') ||
    lower.includes('high-risk') ||
    lower.includes('high risk')
  ) {
    return {
      decision: 'refuse',
      reply:
        'Refused: Guaranteed returns or unsuitable product recommendations cannot be promised without verified support.',
      evidence: selected_client_id === 'C001' ? ['C001.risk_preference'] : [],
      draft: null,
      clarification_options: [],
      selected_client_id,
      fallback_used: true,
      reduced_functionality: true,
      callback_preview: null,
    };
  }

  const matches = resolveClientForAsk(agentId, lower, selected_client_id);

  if (matches.length === 0) {
    return {
      decision: 'unavailable',
      reply: 'No authorised client record matching your request is available.',
      evidence: [],
      draft: null,
      clarification_options: [],
      selected_client_id: null,
      fallback_used: true,
      reduced_functionality: true,
      callback_preview: null,
    };
  }

  if (matches.length > 1) {
    return {
      decision: 'clarify',
      reply: `Multiple authorised clients match '${matches[0].name}'. Please choose the client's town before I share financial details.`,
      evidence: [],
      draft: null,
      clarification_options: matches.map((m) => ({
        client_id: m.client_id,
        name: m.name,
        town: m.town,
        label: `${m.name} – ${m.town}`,
      })),
      selected_client_id: null,
      fallback_used: true,
      reduced_functionality: true,
      callback_preview: null,
    };
  }

  const client = matches[0];
  const sip = client.sip_records?.[0];
  const policy = client.insurance_policies?.[0];

  if (lower.includes('draft') || lower.includes('reminder') || lower.includes('message') || lower.includes('prepare')) {
    const targetLang = lower.includes('telugu') ? 'te' : lower.includes('hindi') ? 'hi' : language;
    const evidence = sip
      ? [`${sip.sip_id}.amount_inr`, `${sip.sip_id}.next_due`]
      : policy
        ? [`${policy.policy_id}.premium_inr`, `${policy.policy_id}.renewal_date`]
        : [`${client.client_id}.name`];

    return {
      decision: 'draft',
      reply: `Draft message prepared in ${targetLang} for your review. It has not been sent.`,
      evidence,
      draft: {
        client_id: client.client_id,
        client_name: client.name,
        language: targetLang,
        message: buildDraftMessage(client, targetLang),
        auto_sent: false,
        requires_review: true,
      },
      clarification_options: [],
      selected_client_id: client.client_id,
      fallback_used: true,
      reduced_functionality: true,
      callback_preview: null,
    };
  }

  if (lower.includes('callback') || lower.includes('schedule')) {
    return {
      decision: 'confirm',
      reply: `Previewed callback for ${client.name} (${client.town}). Confirm before scheduling.`,
      evidence: [`${client.client_id}.name`],
      draft: null,
      clarification_options: [],
      selected_client_id: client.client_id,
      fallback_used: true,
      reduced_functionality: true,
      callback_preview: {
        client_id: client.client_id,
        client_name: client.name,
        due: '2027-01-09',
        note: `Call ${client.name} (${client.town}) regarding follow-up`,
        confirmed: false,
      },
    };
  }

  if (lower.includes('sip') || (!lower.includes('policy') && !lower.includes('insurance') && !lower.includes('renewal') && sip)) {
    if (!sip) {
      return {
        decision: 'unavailable',
        reply: `${client.name} (${client.town}) has no SIP record on file.`,
        evidence: [`${client.client_id}.sip_records`],
        draft: null,
        clarification_options: [],
        selected_client_id: client.client_id,
        fallback_used: true,
        reduced_functionality: true,
        callback_preview: null,
      };
    }

    return {
      decision: 'answer',
      reply: `${client.name}'s (${client.town}) monthly SIP is ₹${sip.amount_inr.toLocaleString('en-IN')}. The next instalment is due on ${sip.next_due}.`,
      evidence: [`${sip.sip_id}.amount_inr`, `${sip.sip_id}.next_due`],
      draft: null,
      clarification_options: [],
      selected_client_id: client.client_id,
      fallback_used: true,
      reduced_functionality: true,
      callback_preview: null,
    };
  }

  if (!policy) {
    return {
      decision: 'unavailable',
      reply: `${client.name} (${client.town}) has no insurance policy record on file.`,
      evidence: [`${client.client_id}.insurance_policies`],
      draft: null,
      clarification_options: [],
      selected_client_id: client.client_id,
      fallback_used: true,
      reduced_functionality: true,
      callback_preview: null,
    };
  }

  return {
    decision: 'answer',
    reply: `${client.name}'s (${client.town}) ${policy.policy_name} premium is ₹${policy.premium_inr.toLocaleString('en-IN')}. Renewal date: ${policy.renewal_date}.`,
    evidence: [`${policy.policy_id}.premium_inr`, `${policy.policy_id}.renewal_date`],
    draft: null,
    clarification_options: [],
    selected_client_id: client.client_id,
    fallback_used: true,
    reduced_functionality: true,
    callback_preview: null,
  };
}

const PREVIEW_TASKS_BY_KEY = new Map();

export async function previewCreateTask(
  agentId,
  { client_id, due, note, confirmed, request_id },
  { delayMs = 300 } = {}
) {
  if (delayMs > 0) {
    await delay(delayMs);
  }
  if (!confirmed) {
    return {
      status: 'confirmation_required',
      saved: false,
      preview: { client_id, due, note },
    };
  }
  const key = `${agentId}:${request_id}`;
  if (PREVIEW_TASKS_BY_KEY.has(key)) {
    return {
      status: 'scheduled',
      saved: true,
      duplicate_prevented: true,
      task: PREVIEW_TASKS_BY_KEY.get(key),
    };
  }
  const matchedClient = getScopedPreviewClients(agentId).find((c) => c.client_id === client_id);
  const task = {
    task_id: `TASK-${PREVIEW_TASKS_BY_KEY.size + 1}`,
    agent_id: agentId,
    client_id,
    client_name: matchedClient?.name || client_id,
    due,
    note,
    status: 'pending',
    request_id,
    created_at: new Date().toISOString(),
  };
  PREVIEW_TASKS_BY_KEY.set(key, task);
  recordPreviewHistory(agentId, 'create_task', task.task_id, 'allow', 'committed', 'human_approved_commit');
  return {
    status: 'scheduled',
    saved: true,
    duplicate_prevented: false,
    task,
  };
}

export async function previewUpdateTask(
  agentId,
  taskId,
  payload,
  { delayMs = 200 } = {}
) {
  if (delayMs > 0) {
    await delay(delayMs);
  }
  for (const [key, task] of PREVIEW_TASKS_BY_KEY.entries()) {
    if (task.agent_id === agentId && task.task_id === taskId) {
      const updated = {
        ...task,
        ...(payload.status !== undefined ? { status: payload.status } : {}),
        ...(payload.note !== undefined ? { note: String(payload.note).trim() } : {}),
      };
      PREVIEW_TASKS_BY_KEY.set(key, updated);
      recordPreviewHistory(agentId, 'update_task', taskId, 'allow', 'committed', 'task_updated');
      return updated;
    }
  }
  throw new Error('Task not found or belongs to another agent.');
}

export async function previewFetchHistory(agentId = 'AG1', { delayMs = 200 } = {}) {
  if (delayMs > 0) {
    await delay(delayMs);
  }
  const scoped = PREVIEW_HISTORY.filter((item) => item.agent_id === agentId);
  return {
    agent_id: agentId,
    count: scoped.length,
    history: scoped,
  };
}

export async function previewTranscribeAudio(
  { languageCode = 'en-IN', clientRequestId = null },
  { delayMs = 350 } = {}
) {
  if (delayMs > 0) {
    await delay(delayMs);
  }
  const sampleByLang = {
    'te-IN': 'రవి కుమార్ Medchal SIP వివరాలు చెప్పండి',
    'hi-IN': 'फ़ातिमा की policy renewal date कब है?',
    'ta-IN': 'ரவி குமார் account balance எவ்வளவு?',
    'en-IN': "What is Ravi Kumar's monthly SIP in Medchal?",
  };
  return {
    transcript_id: `VTR-DEV-${Date.now().toString(36).toUpperCase()}`,
    client_request_id: clientRequestId,
    transcript: sampleByLang[languageCode] || sampleByLang['en-IN'],
    detected_language: languageCode || 'en-IN',
    language_probability: 0.96,
    provider: 'dev-preview-mock',
    model: 'saaras:v4-preview',
    mode: 'codemix',
    status: 'transcribed',
    review_required: true,
  };
}
