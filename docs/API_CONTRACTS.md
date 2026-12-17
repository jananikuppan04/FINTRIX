# FINTRIX M3 API Contracts

Base URL (local development): `http://127.0.0.1:8000/api`

## Authentication & Common Headers

- All endpoints except `GET /api/health`, `GET /api/ready`, and `POST /api/login` require:
  `Authorization: Bearer <access_token>`
- Requests with JSON bodies must include `Content-Type: application/json`.
- `agent_id` is **always** extracted from the verified JWT `sub` claim; any `agent_id` supplied in query parameters or request bodies is ignored.

## Standard Error Responses

```json
{"detail": "Authentication required.", "code": "unauthorized"}
```

| Status | `code` | Cause |
|---|---|---|
| `401` | `unauthorized` | Missing, invalid, or expired JWT; invalid login credentials |
| `403` | `forbidden` | Authenticated agent role not permitted |
| `404` | `not_found` | Resource missing or owned by another agent |
| `409` | `idempotency_conflict` | Same `request_id` reused with different `client_id`, `due`, or `note` |
| `413` | `payload_too_large` | Body exceeds `MAX_REQUEST_BYTES` (default 65,536 bytes) |
| `422` | `validation_error` | Pydantic or domain validation error |
| `429` | `rate_limit_exceeded` | Rate limit exceeded (includes `Retry-After` header) |
| `503` | `database_integration_error` | External M4 repository violated required contract or is incomplete |

---

## Endpoints

### 1. `GET /api/health` & `GET /api/ready`
- **Auth:** None
- **`GET /api/health` Response (`200`):**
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
- **`GET /api/ready` Response (`200`, or `503` if DB unavailable):**
```json
{"ready": true, "database": "connected", "environment": "development"}
```

### 2. `POST /api/login`
- **Auth:** None (rate-limited by client IP)
- **Request:** `{"username": "ag1", "password": "<password>"}` (or `"agent_id": "AG1"`)
- **Response (`200`):**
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

### 3. Client Endpoints (`/api/clients`)
- **`GET /api/clients`** — Returns `{"agent_id": "AG1", "count": 3, "clients": [...]}`
- **`GET /api/clients/{client_id}`** — Returns `ClientSummary` or `404`.
- **`POST /api/clients`** (`201 Created`)
  - Request: `{"name": "Suresh Reddy", "town": "Karimnagar", "risk_preference": "moderate", "preferred_language": "te", "messaging_consent": true}` (supplying a mismatched `agent_id` returns `403`)
  - Response (`201`): `ClientSummary`
- **`PUT /api/clients/{client_id}`** (`200 OK`)
  - Request: `{"town": "Nizamabad", "risk_preference": "low", "messaging_consent": false}` (at least one field required; supplying a mismatched `agent_id` returns `403`)
  - Response (`200`): Updated `ClientSummary`

### 4. `GET /api/sip` & `GET /api/insurance`
- Optional query: `?client_id=C001` (`404` if owned by another agent)
- **`GET /api/sip` Response (`200`):** `{"agent_id": "AG1", "count": 2, "sip_records": [...]}`
- **`GET /api/insurance` Response (`200`):** `{"agent_id": "AG1", "count": 1, "insurance_policies": [...]}`

### 5. `POST /api/ask`
- **Auth:** Bearer JWT + role check + per-agent rate limit
- **Request:**
```json
{
  "text": "Ravi Kumar Medchal SIP",
  "language": "en",
  "selected_client_id": null,
  "draft_language": null
}
```
- **Response (`200`):** `decision` is one of `"answer"`, `"clarify"`, `"unavailable"`, `"refuse"`, `"draft"`, `"confirm"`.
```json
{
  "decision": "answer",
  "reply": "Ravi Kumar's monthly SIP is ₹5,000. The next instalment is due on 10 January 2027.",
  "evidence": ["SIP001.amount_inr", "SIP001.next_due"],
  "draft": null,
  "clarification_options": [],
  "selected_client_id": "C001",
  "fallback_used": true,
  "reduced_functionality": true,
  "callback_preview": null
}
```

### 6. `POST /api/messages/draft`
- **Request:** `{"client_id": "C001", "language": "te", "topic": "sip", "custom_note": null}`
- **Response (`200`):**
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
  "fallback_used": true,
  "reduced_functionality": true
}
```

### 7. Callback Tasks (`/api/tasks`)
- **`POST /api/tasks`**
  - Request: `{"client_id": "C003", "due": "2027-01-09", "note": "Call Fatima about her renewal", "confirmed": true, "request_id": "demo-ag1-c003-001"}`
  - Unconfirmed (`confirmed: false`): returns `200` with `status: "confirmation_required"`, `saved: false`, `preview: {...}` (not persisted).
  - Confirmed (`confirmed: true`): commits with `idempotency_key = f"{agent_id}:{request_id}"`; returns `status: "scheduled"`, `saved: true`, `duplicate_prevented: false|true`. Reusing `request_id` with different payload returns `409`. Past `due` date returns `422`.
- **`GET /api/tasks`** — Optional `?status=pending|completed`. Returns `{"agent_id": "AG1", "count": ..., "tasks": [...]}`.
- **`PATCH /api/tasks/{task_id}`** — Request: `{"status": "completed", "note": "..."}`. Returns updated `TaskItem` or `404`.

### 8. `GET /api/history`
- Optional `?limit=50` (`1 <= limit <= 200`).
- Returns `{"agent_id": "AG1", "count": ..., "history": [...]}` scoped strictly to `AG1`. Each item includes `audit_id`, `agent_id`, `actor`, `action`, `operation`, `target_id`, `status`, `decision`, `reason_code`, `created_at`, and `timestamp` (never passwords, JWTs, API keys, or full sensitive prompts).
