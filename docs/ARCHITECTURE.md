# FINTRIX M3 Backend Architecture

## System Topology

```text
Browser (M2 React + Vite Frontend & M5 Web Speech API)
        |
        | HTTPS / JSON + Bearer JWT
        v
FastAPI Server (M3 — backend/app/)
  ├── Middleware & Security
  │     ├── RequestSizeLimitMiddleware (413 on oversized bodies)
  │     ├── CORSMiddleware (ALLOWED_ORIGINS)
  │     ├── SlidingWindowRateLimiter (/api/login, /api/ask)
  │     └── JWT Bearer Auth & Role Check (401 / 403)
  │
  ├── Routes (backend/app/api/routes/)
  │     ├── health.py    -> GET /api/health, GET /api/ready
  │     ├── auth.py      -> POST /api/login
  │     ├── clients.py   -> GET/POST /api/clients, GET/PUT /api/clients/{client_id}
  │     ├── ask.py       -> POST /api/ask
  │     ├── sip.py       -> GET /api/sip
  │     ├── insurance.py -> GET /api/insurance
  │     ├── tasks.py     -> POST/GET /api/tasks, PATCH /api/tasks/{task_id}
  │     ├── messages.py  -> POST /api/messages/draft
  │     └── history.py   -> GET /api/history
  │
  ├── Services (backend/app/services/)
  │     ├── AuthService
  │     ├── ClientService
  │     ├── AskService
  │     ├── FinancialSafetyService
  │     ├── TaskService
  │     ├── MessageDraftService
  │     └── HistoryService
  │
  └── Integration Boundaries (backend/app/integrations/)
        ├── M1AIEngineProtocol / M1ModuleAdapter  --> M1 ai_engine/ (currently test double)
        └── M4DatabaseProtocol / M4RepositoryAdapter --> M4 database/ (currently SQLite double)
```

## Concurrency & Execution Model

- Route handlers in `backend/app/api/routes/` are synchronous (`def`) functions, so FastAPI automatically dispatches them onto AnyIO's worker threadpool. Blocking SQLite calls and synchronous `httpx.Client` Gemini calls never stall the ASGI event loop.
- `SlidingWindowRateLimiter` uses `threading.Lock` around `collections.deque` buckets for thread-safe rate limiting across worker threads.

## Module Ownership Boundaries

| Module | Owner | Location | Status on `feature/api` |
|---|---|---|---|
| M1 AI Engine | AI Engineer | `ai_engine/` | Empty (`.gitkeep`); M3 uses `TemporaryM1AIEngine` & `M1ModuleAdapter` |
| M2 Frontend | Frontend Dev | `frontend/` | Empty (`.gitkeep`); HTTP contracts ready |
| M3 Backend | Backend Dev | `backend/` | **Complete & independently tested (40 tests)** |
| M4 Database | Database Dev | `database/` | Empty (`.gitkeep`); M3 uses `TemporaryM4SQLiteRepository` & `M4RepositoryAdapter` |
| M5 Voice AI | Voice Dev | `voice/` | Empty (`.gitkeep`); transcript passes via M2 -> `/api/ask` |
