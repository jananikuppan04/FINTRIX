# M2 Integration Guide (`frontend/` ↔ M3 Backend)

## Integration Status
- **M3 API Surface:** Implemented and verified (50+ automated API & contract tests passing on `feature/api`).
- **M2 (`frontend/`):** Pending — `frontend/` currently contains only `.gitkeep`.

## Setup & CORS
- Start M3 backend locally from repository root:
  ```bash
  backend/.venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
  ```
- Base URL: `http://127.0.0.1:8000/api` (OpenAPI docs: `http://127.0.0.1:8000/docs`)
- Default allowed dev origins in `backend/.env.example`: `http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:3000`.
- Standard error format across all endpoints: `{"detail": "...", "code": "..."}`.

## Recommended Frontend Flow

1. **Login (`POST /api/login`)**:
   - Send `{"username": "ag1", "password": "..."}`.
   - Store `access_token` in memory/session and attach `Authorization: Bearer <access_token>` to all subsequent API calls.
   - Display `agent.name` and `agent.agent_id` from the login response; never attempt to pass `agent_id` as an authority parameter.
2. **Dashboard & Client Directory**:
   - Fetch `GET /api/clients`, `GET /api/sip`, `GET /api/insurance`, `GET /api/tasks`, and `GET /api/history`.
   - Use `POST /api/clients` and `PUT /api/clients/{client_id}` for client creation/updates.
3. **AI Assistant (`POST /api/ask`)**:
   - Send `{"text": "...", "language": "en"|"te"|"hi"|"ta"|"ur", "selected_client_id": null}`.
   - Branch UI strictly on `response.decision`:
     - `"answer"`: Show `reply` and `evidence` badges.
     - `"clarify"`: Render `clarification_options` buttons (`label`) and resend `/api/ask` with `selected_client_id`.
     - `"refuse"`: Display safety refusal alert (`draft` is always `null`).
     - `"unavailable"`: Inform agent the record is unavailable.
     - `"draft"`: Render `draft.message` in an editable review card (`draft.auto_sent` is always `false`).
     - `"confirm"`: Render `callback_preview` confirmation modal; only call `POST /api/tasks` with `confirmed: true` after the user clicks Confirm.
   - If `fallback_used === true`, show a non-blocking "Verified Offline/Fallback Mode" indicator.
4. **Callbacks (`POST /api/tasks`, `PATCH /api/tasks/{task_id}`)**:
   - Generate a unique `request_id` per user action (e.g., `ui-${agentId}-${clientId}-${uuid}`). Retrying the same request safely prevents duplicate rows (`duplicate_prevented: true`).
   - Mark tasks completed via `PATCH /api/tasks/{task_id}` with `{"status": "completed"}`.
