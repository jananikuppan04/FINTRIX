# M4 Integration Guide (`database/` ↔ M3 Backend)

## Integration Boundary

M3 routes and services never import `sqlite3` directly. All persistence flows through `M4DatabaseProtocol` in [m4_db.py](file:///Users/aruns/Desktop/Nura/Projects/FINTRIX/backend/app/integrations/m4_db.py).
`load_m4_repository(settings)` automatically loads `database.get_repository(db_path)` (or module-level functions) and wraps it with `M4RepositoryAdapter`.

## Required M4 Repository Contract

All queries **must** be parameterized and filtered by `agent_id`.

| Method | Signature & Expected Behavior |
|---|---|
| `health_check()` | Returns `bool` (`SELECT 1`). |
| `get_agent_for_login(identifier)` | Match `username` (case-insensitive) or `agent_id`; return `AgentRecord` or dict with `agent_id, username, name, role, password_hash`. |
| `list_clients(agent_id)` | Return list of client dicts for `agent_id`. |
| `find_clients(agent_id, name=None, town=None)` | Case-insensitive `name` match (with escaped `LIKE` wildcards) and exact case-insensitive `town` match, scoped to `agent_id`. |
| `get_client_by_id(agent_id, client_id)` | Return client dict if owned by `agent_id`, else `None`. |
| `create_client(agent_id, name, town, risk_preference, preferred_language)` | Insert client under `agent_id` and return created client dict. |
| `update_client(agent_id, client_id, name=None, town=None, risk_preference=None, preferred_language=None)` | Update owned client and return updated dict, or `None` if unowned. |
| `get_sips(agent_id, client_id=None)` | Return SIP records for `agent_id` (optionally filtered by `client_id`). |
| `get_policies(agent_id, client_id=None)` | Return insurance policies for `agent_id` (optionally filtered by `client_id`). |
| `create_task(agent_id, client_id, due, note, request_id, idempotency_key)` | Transactionally insert task with `UNIQUE(idempotency_key)`. On replay with identical `(client_id, due, note)`, return `(task_dict, True)`. On conflicting payload for same `idempotency_key`, raise `IdempotencyConflictError`. |
| `list_tasks(agent_id, status=None)` | Return tasks for `agent_id`, optionally filtered by `status` (`pending`/`completed`). |
| `update_task(agent_id, task_id, status=None, note=None)` | Update owned task and return updated dict, or `None` if unowned. |
| `log_audit(agent_id, action, target_id, status, decision, reason_code)` | Persist audit log row (`actor`, `operation`, `decision`, `reason_code`, `timestamp`) for `agent_id` without secrets or raw prompts. |
| `list_audit_logs(agent_id, limit=50)` | Return recent audit rows for `agent_id` ordered newest first. |
| `get_client_consent(agent_id, client_id)` | Return `{"client_id", "messaging_consent", "channel"}` for owned client. |
| `set_client_consent(agent_id, client_id, messaging_consent, channel)` | Persist communication consent update for owned client. |

**Hydration Note:** If M4's `find_clients` or `get_client_by_id` returns client dicts without `sip_records`/`insurance_policies`, `M4RepositoryAdapter` automatically hydrates them by calling `get_sips` and `get_policies`.
