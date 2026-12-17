# FINTRIX M3 API Contract (For M2 Frontend & M5 Voice Integration)

Base URL (local dev): `http://127.0.0.1:8000/api`

All endpoints except `/api/health` and `/api/login` require an `Authorization: Bearer <access_token>` header.
The backend **always** derives `agent_id` from the verified JWT—any `agent_id` passed by the client is ignored.

---

## 1. Health Check — `GET /api/health`

**Response (`200 OK`)**
```json
{
  "status": "ok",
  "service": "FINTRIX Backend API",
  "environment": "development",
  "database": "connected",
  "gemini_configured": false,
  "integrations": {
    "m1_ai": "temporary_m3_ai_double",
    "m4_database": "temporary_m3_sqlite_double"
  }
}
```

---

## 2. Agent Login — `POST /api/login`

Accepts either `username` or `agent_id`, plus `password`.

**Request**
```json
{
  "username": "ag1",
  "password": "fintrix-ag1-demo"
}
```

**Response (`200 OK`)**
```json
{
  "access_token": "<jwt>",
  "token_type": "bearer",
  "expires_in": 28800,
  "agent": {
    "agent_id": "AG1",
    "username": "ag1",
    "name": "Arun Sharma",
    "role": "distributor"
  }
}
```

**Errors**: `401 Unauthorized` (`{"detail": "Invalid agent credentials.", "code": "unauthorized"}`)

---

## 3. List Assigned Clients — `GET /api/clients`

Returns only clients assigned to the authenticated agent. Also available: `GET /api/clients/{client_id}` (returns `404` if missing or owned by another agent).

**Response (`200 OK`)**
```json
{
  "agent_id": "AG1",
  "count": 3,
  "clients": [
    {
      "client_id": "C001",
      "name": "Ravi Kumar",
      "town": "Medchal",
      "risk_preference": "low",
      "preferred_language": "te",
      "sip_records": [
        {
          "sip_id": "SIP001",
          "client_id": "C001",
          "fund_name": "Balanced Advantage Fund",
          "amount_inr": 5000,
          "next_due": "2027-01-10",
          "status": "active"
        }
      ],
      "insurance_policies": []
    }
  ]
}
```

---

## 4. Ask AI Assistant — `POST /api/ask`

Receives text or M5 editable voice transcript + language from M2.

**Request**
```json
{
  "text": "Ravi Kumar Medchal SIP",
  "language": "en",
  "selected_client_id": null,
  "draft_language": null
}
```

**Supported `decision` values**: `"answer"`, `"clarify"`, `"unavailable"`, `"refuse"`, `"draft"`, `"confirm"`.

**Answer Response (`200 OK`)**
```json
{
  "decision": "answer",
  "reply": "Ravi Kumar's monthly SIP is ₹5,000. The next instalment is due on 10 January 2027.",
  "evidence": ["SIP001.amount_inr", "SIP001.next_due"],
  "draft": null,
  "clarification_options": [],
  "selected_client_id": "C001",
  "fallback_used": false,
  "reduced_functionality": false,
  "callback_preview": null
}
```

**Clarify Response (Duplicate Names — No Financial Details Disclosed)**
```json
{
  "decision": "clarify",
  "reply": "Multiple authorised clients match 'Ravi Kumar'. Please choose the client's town before I share financial details.",
  "evidence": [],
  "draft": null,
  "clarification_options": [
    { "client_id": "C001", "name": "Ravi Kumar", "town": "Medchal", "label": "Ravi Kumar – Medchal" },
    { "client_id": "C002", "name": "Ravi Kumar", "town": "Warangal", "label": "Ravi Kumar – Warangal" }
  ],
  "selected_client_id": null,
  "fallback_used": false,
  "reduced_functionality": false,
  "callback_preview": null
}
```

M2 should let the agent click an option and resend `/api/ask` with `"selected_client_id": "C001"` (or `"C002"`).

**Draft Response (Review-Only, Never Auto-Sent)**
```json
{
  "decision": "draft",
  "reply": "Draft message prepared in te for your review. It has not been sent.",
  "evidence": ["SIP001.amount_inr", "SIP001.next_due"],
  "draft": {
    "client_id": "C001",
    "client_name": "Ravi Kumar",
    "language": "te",
    "message": "...",
    "auto_sent": false,
    "requires_review": true
  },
  "clarification_options": [],
  "selected_client_id": "C001",
  "fallback_used": true,
  "reduced_functionality": true,
  "callback_preview": null
}
```

---

## 5. Create Callback Task — `POST /api/tasks`

Requires explicit `confirmed: true` before saving to SQLite. Uses `agent_id + request_id` as an idempotency key.

**Request**
```json
{
  "client_id": "C003",
  "due": "2027-01-09",
  "note": "Call Fatima about her renewal",
  "confirmed": true,
  "request_id": "demo-ag1-c003-001"
}
```

**When `confirmed: false` (`200 OK`, NOT saved)**
```json
{
  "status": "confirmation_required",
  "saved": false,
  "duplicate_prevented": false,
  "message": "Callback task preview generated. Explicit confirmation is required before saving.",
  "task": null,
  "preview": {
    "client_id": "C003",
    "client_name": "Fatima",
    "due": "2027-01-09",
    "note": "Call Fatima about her renewal",
    "request_id": "demo-ag1-c003-001",
    "confirmed": false
  }
}
```

**When `confirmed: true` (`200 OK`, saved & committed)**
```json
{
  "status": "scheduled",
  "saved": true,
  "duplicate_prevented": false,
  "message": "Callback task scheduled and saved.",
  "task": {
    "task_id": "TSK-1A2B3C4D",
    "client_id": "C003",
    "client_name": "Fatima",
    "due": "2027-01-09",
    "note": "Call Fatima about her renewal",
    "status": "pending",
    "request_id": "demo-ag1-c003-001",
    "created_at": "2026-12-16T07:30:00+00:00"
  },
  "preview": null
}
```

---

## 6. Retrieve Callback Tasks — `GET /api/tasks`

Optional query param: `?status=pending` or `?status=completed`.

**Response (`200 OK`)**
```json
{
  "agent_id": "AG1",
  "count": 1,
  "tasks": [
    {
      "task_id": "TSK-1A2B3C4D",
      "client_id": "C003",
      "client_name": "Fatima",
      "due": "2027-01-09",
      "note": "Call Fatima about her renewal",
      "status": "pending",
      "request_id": "demo-ag1-c003-001",
      "created_at": "2026-12-16T07:30:00+00:00"
    }
  ]
}
```

---

## 7. Additional Implemented Endpoints

See [../docs/API_CONTRACTS.md](../docs/API_CONTRACTS.md) for full request/response schemas for:
- `GET /api/ready`
- `POST /api/clients` and `PUT /api/clients/{client_id}` (with `messaging_consent` and `403` agent assignment guard)
- `GET /api/sip` and `GET /api/insurance`
- `POST /api/messages/draft` (consent-checked, safety-checked, `auto_sent: false`)
- `PATCH /api/tasks/{task_id}` (task completion/update)
- `GET /api/history` (structured audit logs: `actor`, `operation`, `decision`, `reason_code`, `timestamp`)
- `POST /api/voice/transcribe` (Sarvam Saaras v4 `codemix` audio proxy; `multipart/form-data`; `review_required: true`; fails closed `403 voice_consent_required` until M4 supports `voice_recording_consent` & `third_party_asr_consent`)

Standard error response format across all endpoints: `{"detail": "...", "code": "..."}` (including `503 database_integration_error` if M4 contract validation fails).

