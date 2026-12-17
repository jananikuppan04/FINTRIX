# M4 Integration Guide (`database/` ↔ M3 Backend)

## Integration Status
- **M3 Adapter & Contract Validation:** Implemented and verified against a fake M4 repository (`FakeM4Repository`).
- **Actual M4 Integration (`database/`):** **Pending** — `database/` currently contains only `.gitkeep`.

## Integration Boundary

M3 routes and services never import `sqlite3` directly. All persistence flows through `M4DatabaseProtocol` in [m4_db.py](file:///Users/aruns/Desktop/Nura/Projects/FINTRIX/backend/app/integrations/m4_db.py).
`load_m4_repository(settings)` imports `database`, calls `database.get_repository(db_path)` (or loads module-level functions), validates that **all 16 required methods** exist, and wraps the repository in `M4RepositoryAdapter`.

### Fail-Closed & Startup Rules
- **Development / Test:** If `database/` is empty (`.gitkeep` only), `TemporaryM4SQLiteRepository` is used as an explicit test double (`integrations.m4_database = "temporary_m3_sqlite_double"`).
- **Production (`APP_ENV=production`):** Startup **fails closed** (`RuntimeError`) if `database` cannot be imported or is unimplemented. `TemporaryM4SQLiteRepository` is forbidden in production.
- **Incomplete Repositories:** Missing any of the 16 required methods raises `M4IntegrationError` (`503 database_integration_error`) immediately rather than failing lazily at runtime.
- **No Silent Fallbacks:** `health_check()` failures return `False` (`GET /api/ready` returns `503`); missing/malformed `get_client_consent()` or `set_client_consent()` raises `M4IntegrationError` (consent never defaults to `True`); `log_audit()` strictly requires all 6 arguments (`decision` and `reason_code` are never silently dropped).

## Required M4 Repository Contract (16 Methods)

All queries **must** be parameterized and filtered by `agent_id`.

| Method | Signature & Expected Behavior |
|---|---|
| `health_check()` | Returns strict `bool` (`SELECT 1`). |
| `get_agent_for_login(identifier)` | Match `username` (case-insensitive) or `agent_id`; return `AgentRecord` or dict with non-empty `agent_id, username, name, role, password_hash`. |
| `list_clients(agent_id)` | Return list of client dicts for `agent_id`. |
| `find_clients(agent_id, name=None, town=None)` | Case-insensitive `name` match (with escaped `LIKE` wildcards `\`, `%`, `_`) and exact case-insensitive `town` match, scoped to `agent_id`. |
| `get_client_by_id(agent_id, client_id)` | Return client dict if owned by `agent_id`, else `None`. |
| `create_client(agent_id, name, town, risk_preference, preferred_language)` | Insert client under `agent_id` and return created client dict. |
| `update_client(agent_id, client_id, name=None, town=None, risk_preference=None, preferred_language=None)` | Update owned client and return updated dict, or `None` if unowned. |
| `get_sips(agent_id, client_id=None)` | Return SIP records (`sip_id, client_id, fund_name, amount_inr, next_due, status`) for `agent_id` (optionally filtered by `client_id`). |
| `get_policies(agent_id, client_id=None)` | Return insurance policies (`policy_id, client_id, policy_name, premium_inr, renewal_date, status`) for `agent_id` (optionally filtered by `client_id`). |
| `create_task(agent_id, client_id, due, note, request_id, idempotency_key)` | Transactionally insert task with `UNIQUE(idempotency_key)`. On replay with identical `(client_id, due, note)`, return `(task_dict, True)`. On conflicting payload for same `idempotency_key`, raise `IdempotencyConflictError`. |
| `list_tasks(agent_id, status=None)` | Return tasks for `agent_id`, optionally filtered by `status` (`pending`/`completed`). |
| `update_task(agent_id, task_id, status=None, note=None)` | Update owned task and return updated dict, or `None` if unowned. |
| `log_audit(agent_id, action, target_id, status, decision, reason_code)` | Persist audit log row (`actor`, `operation`, `decision`, `reason_code`, `timestamp`) for `agent_id` without secrets or raw prompts. |
| `list_audit_logs(agent_id, limit=50)` | Return recent audit rows (each containing `audit_id, agent_id, action, status, decision, reason_code, created_at`) for `agent_id` ordered newest first. |
| `get_client_consent(agent_id, client_id)` | Return `{"client_id", "messaging_consent": bool, "channel"}` for owned client (must fail closed to `False` if unrecorded). **Future Voice Extension Required:** To enable `POST /api/voice/transcribe` for client-scoped audio, M4 must also store and return `voice_recording_consent: bool` and `third_party_asr_consent: bool` (never inferred from `messaging_consent`), plus an agent-level voice/ASR consent lookup when `client_id` is omitted. |
| `set_client_consent(agent_id, client_id, messaging_consent, channel)` | Persist communication consent update for owned client and return updated dict (or `None` if unowned). |

**Hydration Note:** If M4's `find_clients`, `list_clients`, or `get_client_by_id` returns client dicts with `sip_records=None` / `insurance_policies=None`, `M4RepositoryAdapter` hydrates them via `get_sips` and `get_policies` and validates every returned schema field.
