# M2 Integration Guide (`frontend/` ↔ M3 Backend)

## Setup & CORS
- Default allowed dev origins in `backend/.env.example`: `http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:3000`.
- All API endpoints are prefixed with `/api`.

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
