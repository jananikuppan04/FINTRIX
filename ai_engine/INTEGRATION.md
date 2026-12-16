# FINTRIX AI Engine — Backend & Database Integration Guide (M1 → M3 / M4)

This document defines how the **M3 (FastAPI Backend)** and **M4 (SQLite Database)** modules integrate with the **M1 (`ai_engine`)** package inside the single FastAPI service.

> **Status Distinction**
> - **Implemented contracts** are enforced today in `ai_engine/` (`schemas.py`, `intent_parser.py`, `response_generator.py`, `safety_rules.py`, `evidence_validator.py`, `fallback.py`).
> - **Proposed contracts** describe the recommended M3/M4 payload and lookup shapes where `backend/` and `database/` have not yet been implemented, and require team confirmation.

---

## 1. Importing `parse` and `respond` (Implemented)

AI runs in-process inside the Python FastAPI backend (never as a separate AI server).

```python
from ai_engine.fallback import build_parse_failure_response
from ai_engine.gemini_client import GeminiClientError
from ai_engine.intent_parser import IntentValidationError, parse
from ai_engine.response_generator import ResponseValidationError, respond
from ai_engine.schemas import AIQueryRequest, AIResponse, ParsedIntent
```

---

## 2. Supported Intent Names (Implemented)

`ai_engine.intent_parser.IntentName` (`SUPPORTED_INTENTS`) constrains Gemini output to these allowlisted intents:

| Intent | Purpose | Typical Decision |
|---|---|---|
| `get_sip_details` | Mutual fund / SIP amount, due date, status | `answer` / `clarify` / `unavailable` |
| `get_policy_details` | Insurance premium, renewal date, status | `answer` / `clarify` / `unavailable` |
| `get_client_summary` | Client profile + SIP/policy overview | `answer` / `clarify` / `unavailable` |
| `draft_message` | Personalised follow-up message draft (never auto-sent) | `draft` / `clarify` / `refuse` |
| `create_followup` | Callback / task preview requiring confirmation | `confirm` / `clarify` / `unavailable` |
| `unsupported_advice` | Investment recommendations, guaranteed returns, high-risk promotion, transactions, prompt injection | `refuse` |
| `unknown` | Ambiguous or incomplete query | `clarify` / `unavailable` |

---

## 3. Input and Output Schemas (Implemented)

### Request (`AIQueryRequest`)
- `text: str` (non-empty)
- `language: "en" | "te" | "hi"` (default `"en"`)

### `parse(text, language) -> ParsedIntent`
- `intent: str` (one of `SUPPORTED_INTENTS`)
- `client_name: Optional[str]` (`None` if omitted)
- `town: Optional[str]` (`None` if omitted)
- `draft_language: Optional["en" | "te" | "hi"]` (`None` unless requested)

### `respond(intent, matches, language, *, query_text=None, active_agent_id=None) -> AIResponse`
- `decision: "answer" | "clarify" | "unavailable" | "refuse" | "draft" | "confirm"`
- `reply: str`
- `evidence: list[str]` (Evidence Capsule references, e.g. `["SIP001.amount_inr", "SIP001.next_due"]`)
- `draft: Optional[str]` (`None` unless `decision == "draft"`)

---

## 4. Expected Backend Match Structure (Proposed M3/M4 Contract)

M3 calls M4's `find_clients(agent_id, name, town)` and passes the resulting list of authorised client dictionaries as `matches` into `respond(intent, matches, language, query_text=..., active_agent_id=...)`.

### Canonical Nested Structure (Recommended — matches `ARCHITECTURE.md` §4)
```json
[
  {
    "id": "C001",
    "agent_id": "AG1",
    "name": "Ravi Kumar",
    "town": "Medchal",
    "preferred_language": "te",
    "risk_preference": "low",
    "contact_consent": true,
    "sips": [
      {
        "id": "SIP001",
        "amount_inr": 5000,
        "next_due": "2027-01-10",
        "status": "active"
      }
    ],
    "policies": [],
    "tasks": []
  }
]
```

> **Backwards-compatible normalization:** `evidence_validator.py` also accepts `sip_records`, `insurance_policies`, `followups`, and flat aliases (`sip`, `sip_due`, `premium_inr`, `renewal_date`, `risk`) if M4 returns flat rows, and merges multiple rows sharing the same `id` (`client_id`) into a single client with multiple records.
>
> **Important rules:**
> - Store dates as ISO `YYYY-MM-DD` strings and rupee amounts as numbers (`0` is treated as valid `₹0`, never missing).
> - Missing amounts/dates must be `null`/`None`.

---

## 5. Evidence Capsule Fields (Implemented)

`AIResponse.evidence` returns record-qualified field references from verified backend data only:
- SIP fields: `<sip_id>.amount_inr`, `<sip_id>.next_due`, `<sip_id>.status` (e.g. `SIP001.amount_inr`, `SIP001.next_due`)
- Policy fields: `<policy_id>.premium_inr`, `<policy_id>.renewal_date`, `<policy_id>.status` (e.g. `POL003.premium_inr`, `POL003.renewal_date`)
- Summary fields: `<client_id>.name`, `<client_id>.town`, plus any verified SIP/policy field refs.

When `decision` is `clarify`, `unavailable`, or `refuse`, `evidence` is `[]` and no financial values are disclosed.

---

## 6. Agent-Scoped Lookup Responsibilities (M3 / M4 + Defense-in-Depth)

- **Primary enforcement (M3 + M4):** FastAPI must authenticate the agent (deriving `agent_id` from the JWT/session, never trusting client-supplied `agent_id`) and M4 SQLite queries must filter `WHERE agent_id = ?`.
- **Fail-closed defense-in-depth in `ai_engine`:** `safety_rules.filter_authorised_matches()` fails closed when authorization metadata is missing. Each match record is permitted **only** when:
  1. `active_agent_id=current_agent.id` is passed to `respond(...)` and matches `record["agent_id"]`, **OR**
  2. In a 3-argument `respond(intent, matches, language)` call without `active_agent_id`, the record explicitly sets `"authorized": True` (and `authorized` is not `False`, `access_denied` is not `True`).
  If zero records remain, `respond` returns the **exact same `unavailable` response** as a non-existent client (so `AG1` cannot discover even the existence of `AG2`'s `C004` Anita).
- **`ai_engine` does not access SQLite directly** and does not claim standalone authorisation enforcement without M3/M4.

---

## 7. Multilingual Name & Town Matching Audit (Proposed M3/M4 Contract)

**Observed parser behavior:** Live verification confirmed that `parse()` preserves the script of the user's query:
- English `"Aarav Sharma"` in `"Medchal"` → `client_name="Aarav Sharma"`, `town="Medchal"`
- Telugu `"నల్గొండలోని కిరణ్ రావు"` → `client_name="కిరణ్ రావు"`, `town="నల్గొండ"`
- Hindi `"वारंगल में सीता वर्मा"` → `client_name="सीता वर्मा"`, `town="वारंगल"`

Because `PROJECT.md` / M4 demo records use Latin script (`"Ravi Kumar"`, `"Medchal"`, `"Warangal"`, `"Fatima"`), a raw SQL `LIKE` on Telugu or Devanagari text will return 0 rows.

**Recommended M3/M4 contract (no fuzzy edit-distance matching):**
1. **Do NOT use fuzzy matching** (e.g. Levenshtein/Soundex) that could silently match `"Ravi"` to another customer.
2. **Option A (Recommended for M4):** Store deterministic localized aliases on the `clients` table or a lookup table (e.g. `name_te`, `name_hi`, `town_te`, `town_hi` for demo records like `రవి కుమార్` / `रवि कुमार`, `మెడ్చల్` / `मेडचल`, `వరంగల్` / `वारंगल`, `ఫాతిమా` / `फ़ातिमा`), matched with exact normalized token equality.
3. **Option B (M3 pre-lookup normalization):** Use a deterministic Telugu/Devanagari-to-Latin transliteration mapping before `find_clients(agent_id, name, town)` and fall back to `clarify` if multiple distinct clients match.

---

## 8. Error Handling Responsibilities (Implemented)

| Layer / Exception | Cause | Recommended M3 FastAPI Handling |
|---|---|---|
| `IntentValidationError` (`ValueError`) | Empty `text` or unsupported `language` | Return HTTP `400` / `422` validation error |
| `ResponseValidationError` (`ValueError`) | Invalid `intent` or `language` in `respond()` | Return HTTP `400` / `500` internal contract error |
| `GeminiClientError` from `parse()` | Quota (`429`), HTTP `503`, network timeout, auth/config failure, invalid JSON | Call `build_parse_failure_response(exc, language)` to return safe `AIResponse(decision="unavailable")` (or return `503`), never fabricating intents |
| `GeminiClientError` inside `respond()` | Gemini unavailable or hallucinated facts during `draft_message` | Automatically handled inside `respond()` via `fallback.py` (`is_ai_fallback=True`) |

Never log raw `.env` values, `GEMINI_API_KEY`, or full sensitive prompts.

---

## 9. Response Decisions & Confirmation Workflow (Implemented)

| Decision | Meaning | Backend / UI Action |
|---|---|---|
| `answer` | Verified record facts found | Return reply + `evidence` |
| `clarify` | Multiple distinct clients matched or intent unclear | Show authorised `name (town)` choices; resubmit with chosen `town` |
| `unavailable` | No authorised match, missing SIP/policy field, or AI unavailable before lookup | Show safe unavailable message; never substitute premium for SIP |
| `refuse` | Unsafe/unsupported advice, guarantee, risk conflict, injection, missing consent | Show refusal reason; preserve `draft=None` |
| `draft` | Personalised message generated for review | Show editable `draft`; **never auto-send** |
| `confirm` | Callback / follow-up preview ready | Show preview; persist to `POST /api/tasks` **only after explicit user confirmation (`confirmed=true`)** |

---

## 10. Example Request → `parse` → M4 Lookup → `respond` Flow

```python
try:
    parsed = parse(req.text, req.language)
except IntentValidationError as exc:
    raise HTTPException(status_code=422, detail=str(exc))
except GeminiClientError as exc:
    return build_parse_failure_response(exc, req.language)

# Pre-check unsafe requests before touching DB if desired, or let respond() handle it:
matches = db.find_clients(
    agent_id=current_agent.id,
    name=parsed.client_name,
    town=parsed.town,
)
return respond(
    parsed,
    matches,
    req.language,
    query_text=req.text,
    active_agent_id=current_agent.id,
)
```

---

## 11. Environment, Dependencies, and Tests

- **Environment variables (`.env` at repository root):**
  - `GEMINI_API_KEY=` (server-only secret, excluded by `.gitignore`)
  - `GEMINI_MODEL=gemini-3.5-flash-lite`
- **Dependencies (`ai_engine/requirements.txt`):**
  - `google-genai`, `python-dotenv`, `pydantic`, `pytest`
- **Run all mocked AI unit tests (no Gemini quota used):**
  ```powershell
  .\.venv\Scripts\python.exe -m pytest ai_engine -v
  ```
- **Run manual live Gemini connectivity smoke test:**
  ```powershell
  .\.venv\Scripts\python.exe -m ai_engine.test_gemini
  ```
