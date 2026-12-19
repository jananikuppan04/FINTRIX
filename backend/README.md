# FINTRIX M3 Backend (FastAPI)

The M3 Backend serves as the secure orchestration, authentication, validation, rate-limiting, and financial-safety layer for FINTRIX.

## Documentation Index
- Architecture: [../docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md)
- API Contracts: [../docs/API_CONTRACTS.md](../docs/API_CONTRACTS.md) (and [API_CONTRACT.md](./API_CONTRACT.md))
- Security Model: [../docs/SECURITY.md](../docs/SECURITY.md)
- M3 Completion Report: [../docs/M3_COMPLETION_REPORT.md](../docs/M3_COMPLETION_REPORT.md)
- Team Guides: [M1](../docs/M1_INTEGRATION_GUIDE.md) | [M2](../docs/M2_INTEGRATION_GUIDE.md) | [M4](../docs/M4_INTEGRATION_GUIDE.md) | [M5](../docs/M5_INTEGRATION_GUIDE.md)

## Implemented Endpoints

- `GET /api/health`, `GET /api/ready`
- `POST /api/login`
- `GET /api/clients`, `GET /api/clients/{client_id}`, `POST /api/clients`, `PUT /api/clients/{client_id}`
- `GET /api/sip`, `GET /api/insurance`
- `POST /api/ask`
- `POST /api/messages/draft`
- `POST /api/tasks`, `GET /api/tasks`, `PATCH /api/tasks/{task_id}`
- `GET /api/history`

## Local Setup & Execution

From the repository root (`FINTRIX/`):

```bash
python3 -m venv backend/.venv
source backend/.venv/bin/activate
pip install -r backend/requirements.txt
cp backend/.env.example backend/.env
backend/.venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

## Running Automated Tests

```bash
cd backend && .venv/bin/pytest -v
```

Tests run against temporary per-test SQLite databases (`tmp_path`) and deterministic/mocked M1 & Gemini responses—no real `GEMINI_API_KEY` is required.
