# M1 Integration Guide (`ai_engine/` ↔ M3 Backend)

## Integration Boundary

M3 interacts with M1 exclusively through `M1AIEngineProtocol` in [m1_ai.py](file:///Users/aruns/Desktop/Nura/Projects/FINTRIX/backend/app/integrations/m1_ai.py).
`load_m1_engine(settings)` automatically detects and wraps `ai_engine` with `M1ModuleAdapter` when `ai_engine.parse` and `ai_engine.respond` are present.

## Required M1 Functions & Contracts

### 1. `parse(text: str, language: str = "en") -> dict`
Expected return keys:
```json
{
  "intent": "sip_lookup",
  "client_name": "Ravi Kumar",
  "town": "Medchal",
  "draft_language": "en",
  "requested_risk": null,
  "due_date": null,
  "fallback_used": false
}
```
Supported `intent` values:
- `sip_lookup`, `insurance_lookup`, `draft_message`, `schedule_callback`, `general_lookup`
- `unsafe_guarantee`, `unsafe_risk_recommendation`, `unsafe_product_selection`

### 2. `respond(intent: dict, matches: list[dict], language: str = "en") -> dict`
- `matches` contains only agent-authorized client dicts hydrated by M4 (`client_id`, `name`, `town`, `risk_preference`, `preferred_language`, `sip_records`, `insurance_policies`).
- Expected return keys:
```json
{
  "decision": "answer",
  "reply": "Ravi Kumar's monthly SIP is ₹5,000. The next instalment is due on 10 January 2027.",
  "evidence": ["SIP001.amount_inr", "SIP001.next_due"],
  "draft": null,
  "fallback_used": false,
  "reduced_functionality": false
}
```
- When `decision == "draft"`, `draft` should be a dict with `message` (and optional `language`). M3 enforces `auto_sent = false` and `requires_review = true`.

## M3 Safety & Fallback Guarantees
- If M1 raises an exception, times out, or returns malformed data, `M1ModuleAdapter` falls back to `TemporaryM1AIEngine.build_deterministic_response()`.
- M3's `FinancialSafetyService` independently checks all replies/drafts against M4 DB records and discards hallucinated numbers, percentages, or dates.
- **Note for M1:** When generating localized (Telugu/Hindi/Tamil/Urdu) dates, keep ISO dates or numeric amounts verifiable so the safety gate can validate them reliably.
