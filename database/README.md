# FINTRIX — M4 Database Module

SQLite module with a deterministic synthetic dataset for local development and testing. All people, contact details, providers, and financial records are fictional.

## Dataset targets

| Record type | Total rows |
|---|---:|
| Agents | 3 |
| Customers | 100 |
| SIP records | 50 |
| Insurance policies | 50 |
| Interaction records | 100 |
| Follow-up tasks | 30 |
| Commitments | 50 |
| Risk profiles | 50 |
| Consent records | 50 |
| Audit logs | 50 |
| Duplicate-name cases | 5 repeated-name groups (including Ravi Kumar) |
| Missing-information cases | 10 customer profiles (C091–C100) |

Duplicate-name cases are within the 100 customers, not extra rows. Missing-information cases are also within the 100 customers. C091–C100 intentionally have incomplete profile fields; SQL NULL represents unknown information.

## Contents
- `schema.sql`: 12 tables, relationships, checks, unique constraints and indexes.
- `connection.py`: SQLite connection setup and schema initialization.
- `seed.py`: inserts the dataset above; safe to run repeatedly.
- `payments` and `messages` tables are present in the schema but are not seeded in this dataset.
- `queries.py`: reusable parameterized and agent-scoped query functions.
- `test_database.py`: tests for milestone data, access isolation, duplicate names and callback uniqueness.
- `fintrix.db`: generated local SQLite database. Do not commit this file.

## Requirements and setup

Python 3.9+; no third-party packages required. Run from this folder (or its parent, with the package available on the Python path):

```bash
python -m database.seed
python -m unittest database.test_database -v
```

The seed operation uses `INSERT OR IGNORE` and stable IDs. For a completely fresh rebuild, delete `database/fintrix.db` first, then run the seed command again.

## Money and dates

Amounts are stored as integer paise to avoid floating-point rounding. Divide by 100 for rupees. Dates use `YYYY-MM-DD`. Unknown data is stored as SQL `NULL`, not fabricated or replaced with zero.

## Security and integration

The `agent_id` used for scoped queries must come from the authenticated backend session, not an untrusted client-supplied value. SQLite does not provide built-in row-level security; application queries must enforce ownership for every read and write.

The project brief has also referenced a compact seven-table architecture. This module currently follows the broader 12-table documentation (`sip_records`, `insurance_policies`, `followups`, `audit_logs`, etc.). Confirm table names with the backend developer before integration.

## Git safety

Do not commit `fintrix.db`, credentials, or real customer data. Recommended `.gitignore` entries:

```gitignore
*.db
*.sqlite
*.sqlite3
.env
__pycache__/
*.py[cod]
```
