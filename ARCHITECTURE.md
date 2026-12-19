# FINTRIX · Architecture

[README](README.md) · [Scope and demo data](PROJECT.md#hyderabad-demo-script)

**Design decision** — One React client and one FastAPI service. AI and database modules run inside the Python service. Only the service calls Gemini. This keeps local setup small for the five-person team.

## 1. Components

```mermaid
flowchart TD
    A["React + Vite · M2"] <-->|"Editable text and playback"| B["Browser speech · M5"]
    A -->|"Question and session"| C["FastAPI · M3"]
    C --> D{"Authenticated?"}
    D -->|No| E["Reject request"]
    D -->|Yes| F["Intent parser · M1"]
    F <-->|"Structured intent"| G["Gemini API"]
    F --> H["Scoped lookup · M3"]
    H <--> I[("SQLite · M4")]
    H --> J["Evidence and safety rules · M1"]
    J -->|"Allowed facts only"| K["Draft or format answer"]
    K <-->|"Draft wording"| G
    K --> L["Validate output"]
    J -->|"Missing, ambiguous or unsafe"| M["Explain or clarify"]
    M --> N["FastAPI response"]
    L --> N
    N --> A
```

| Boundary | Responsibility |
|---|---|
| Browser | React, Tailwind CSS and Web Speech API. The agent can edit the transcript before submitting. |
| Server | FastAPI validates request fields, authenticates the agent and enforces ownership before returning client information. |
| AI module | Python calls Gemini for intent and wording. An allowlist maps intents to supported operations. |
| Data module | SQLite holds synthetic records. Parameterised queries return only authorised matches. |
| Fallback | Typed input, visible text and deterministic templates. Clearly label reduced functionality. |

## 2. What happens when two names match?

```mermaid
sequenceDiagram
    participant UI as M2 Web app
    participant API as M3 FastAPI
    participant AI as M1 AI module
    participant DB as M4 SQLite
    UI->>API: Ask for Ravi Kumar's SIP
    API->>AI: Parse the question
    AI-->>API: SIP lookup for Ravi Kumar
    API->>DB: Find clients assigned to AG1
    DB-->>API: C001 and C002
    API-->>UI: Choose Medchal or Warangal
    UI->>API: Repeat question with Medchal
    API->>DB: Recheck AG1 and retrieve SIP001
    DB-->>API: INR 5000 due 2027-01-10
    API->>AI: Format selected facts and validate
    AI-->>API: Answer with source fields
    API-->>UI: Display answer and offer playback
```

M2 preserves the original question during clarification. A town selection expands the request to “Ravi Kumar Medchal SIP”. Clear previous results whenever the client changes.

## 3. Shared contracts

| Owner | Interface | Contract |
|---|---|---|
| M5 → M2 | `listen(language)` | Resolve with a transcript. On failure, keep typing available. |
| M2 → M5 | `speak(text, language)` | Return whether playback was possible. Keep the answer visible. |
| M3 → M1 | `parse(text, language)` | Intent, client name, town and optional draft language |
| M3 → M4 | `find_clients(agent_id, name, town)` | Zero, one or several scoped matches |
| M3 → M1 | `respond(intent, matches, language)` | Decision, reply, supporting fields and optional draft |

### Proposed HTTP routes

| Method | Path | Behaviour |
|---|---|---|
| GET | `/api/health` | Check service availability |
| POST | `/api/login` | Establish an authenticated agent session |
| GET | `/api/clients` | List assigned clients |
| POST | `/api/ask` | Look up a record, clarify, refuse or prepare a draft |
| POST | `/api/tasks` | Save a confirmed callback after checking ownership |
| GET | `/api/tasks` | List the current agent’s tasks |

### Sample exchange

**Request** · `POST /api/ask`

```json
{
  "text": "Ravi Kumar Medchal SIP",
  "language": "en"
}
```

**Response** · The UI displays the amount and date alongside the evidence.

```json
{
  "decision": "answer",
  "reply": "Ravi Kumar’s monthly SIP is ₹5,000. The next instalment is due on 10 January 2027.",
  "evidence": ["SIP001.amount_inr", "SIP001.next_due"],
  "draft": null
}
```

The browser requests a reply language using `en`, `te` or `hi`. A separate draft language can be specified in the question. The server derives agent identity from the authenticated session.

| Decision | UI behaviour |
|---|---|
| `answer` | Show verified facts and evidence |
| `clarify` | Show only authorised choices and withhold financial details |
| `unavailable` | State what cannot be verified without revealing other agents’ records |
| `refuse` | Explain the problem. Do not create or overwrite a draft. |
| `draft` | Show editable text for review. No message delivery. |
| `confirm` | Preview the proposed callback. Wait for an explicit action. |

**Confirmed callback** · `POST /api/tasks`

```json
{
  "client_id": "C003",
  "due": "2027-01-09",
  "note": "Call Fatima about her renewal",
  "confirmed": true,
  "request_id": "demo-ag1-c003-001"
}
```

M3 rechecks ownership and confirmation. M4 enforces a unique pair of agent ID and request ID so a retry returns the existing task. Show “Scheduled” only after the database commit succeeds.

## 4. Data relationships

```mermaid
erDiagram
    AGENT ||--o{ CLIENT : manages
    CLIENT ||--o{ SIP : holds
    CLIENT ||--o{ POLICY : holds
    CLIENT ||--o{ TASK : has
    CLIENT ||--o{ INTERACTION : records
    AGENT ||--o{ AUDIT_EVENT : generates
```

| Table | Essential fields |
|---|---|
| Agent | ID, name, preferred language |
| Client | ID, agent ID, name, town, preferred language, risk preference, contact consent |
| SIP | ID, client ID, amount_inr, next_due, status |
| Policy | ID, client ID, premium_inr, renewal_date, status |
| Task | ID, agent ID, client ID, request ID, due date, note, status |
| Interaction | ID, client ID, timestamp, summary |
| Audit event | ID, agent ID, timestamp, operation, decision, reason code |

Store dates as ISO dates and demo amounts as whole rupees. Missing amounts stay null. A name is a search field, never the record identifier.

## 5. Safety and failure handling

| Condition | Required behaviour |
|---|---|
| Agent is signed out | Reject before model or database work |
| No authorised match | Use the same unavailable response for absent and inaccessible clients |
| Two matches | Ask for a distinguishing detail before showing values |
| Guarantee without evidence | Refuse the claim even when embedded inside a message request |
| High-risk promotion conflicts with recorded needs | Explain the conflict and decline the request |
| Product selection requested | Decline personalised recommendations in this prototype |
| Generated amount or date differs from source | Discard the generated output and use verified facts |
| Gemini quota exhausted | Use a labelled template for recognised lookups or report unavailability |
| Microphone denied or regional voice absent | Preserve text entry and visible replies |

## 6. Integration order

1. **M4 + M3** verify that AG1 can retrieve C001, C002 and C003 only.
2. **M1 + M3** run the sample exchange, clarification and refusal cases.
3. **M2 + M3** connect the typed question and test the evidence display.
4. **M5 + M2** verify transcript editing and playback on the demo devices.
5. **All five** repeat the [demo checklist](PROJECT.md#demo-readiness-checklist).

Use a server-only `GEMINI_API_KEY` environment variable. Exclude local secrets and database files from Git. Avoid storing raw audio, access tokens or full prompts in audit logs. Use a trusted HTTPS origin for phone testing.
