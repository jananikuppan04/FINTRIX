# FINTRIX M3 Security Architecture

## Authentication & Authorization
- **Password Hashing:** Salted PBKDF2-HMAC-SHA256 (`120,000` iterations, 16-byte random hex salt) verified in constant time via `hmac.compare_digest` (`backend/app/core/security.py`).
- **JWT Signing & Validation:** HS256 JWTs requiring `sub`, `exp`, and `iat` claims. Tokens with missing, invalid, or expired signatures fail closed with `401 Unauthorized`.
- **Role Enforcement:** `require_agent_roles("distributor", "supervisor", "admin")` rejects unauthorized roles with `403 Forbidden`.
- **Production Fail-Closed Startup:** `Settings.validate_startup()` raises `RuntimeError` in `APP_ENV=production` if `JWT_SECRET_KEY` is missing, placeholder, or `< 32` characters, if `APP_DEBUG=true`, or if `ALLOWED_ORIGINS` includes `*`.

## Data Isolation & SQL Protection
- **JWT-Derived Identity:** `agent_id` is extracted solely from the verified JWT `sub` claim (`get_current_agent`). Any `agent_id` passed by the client in headers, query strings, or JSON bodies is ignored.
- **Cross-Agent Privacy:** Requests targeting unowned clients (e.g., `AG1` requesting `C004` owned by `AG2`) return `404 Not Found` on REST endpoints and `decision: "unavailable"` on `/api/ask` without revealing whether the record exists.
- **SQL Parameterization & Wildcard Escaping:** All SQLite queries use `?` parameter binding. `find_clients` escapes `\`, `%`, and `_` via `escape_sql_like()` with `ESCAPE '\'`.

## Financial Safety & Abuse Controls
- **Refusal Gate:** Unsupported return promises (e.g., `30%`, `guaranteed return`), low-risk preference conflicts, and personalized product selection are refused (`decision: "refuse"`, `draft: null`) before any draft or answer is created.
- **Hallucination Guard:** `FinancialSafetyService._is_output_grounded()` validates cited amounts (`₹`/`Rs`/`INR`/rupees and bare numbers `>= 100`), percentages, ISO dates, `DD/MM/YYYY` dates, human English dates, and evidence keys against M4 records. Invalid AI output is discarded and replaced by deterministic DB-verified templates.
- **Rate Limiting & Payload Size Limits:** Sliding-window limits on `POST /api/login` (`10/min` per IP by default) and `POST /api/ask` + `POST /api/messages/draft` (`30/min` per agent by default), plus `413 Payload Too Large` above `MAX_REQUEST_BYTES` (64 KB default).
- **Secret Protection:** `GEMINI_API_KEY` is never exposed to clients or logged; `RedactingFilter` masks `AIza...` keys, `Bearer` tokens, and `password=`/`api_key=`/`token=` substrings in backend logs.
