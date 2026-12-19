# FINTRIX – Database Module (M4)

## 1. Overview

The FINTRIX Database Module is responsible for storing, organizing, managing and retrieving financial customer information for the FINTRIX multilingual AI assistant.

The database is developed using **SQLite** and **Python**. It supports customer management, financial records, customer interactions, follow-ups, commitments, risk profiles, consent management, messages and audit logging.

### Objectives

- Maintain structured customer and agent information.
- Manage SIP and insurance policy records.
- Maintain payment and transaction history.
- Store customer interactions and follow-up activities.
- Maintain customer risk profiles and commitments.
- Manage customer communication consent.
- Maintain audit records for accountability.
- Enforce database relationships and data integrity.
- Provide a database structure ready for backend integration.

---

## 2. Technology Stack

| Component | Technology |
|---|---|
| Database | SQLite |
| Programming Language | Python |
| Query Language | SQL |
| Database Connectivity | Python sqlite3 |
| Data Generation | Python |
| Backend Integration | FastAPI (M3) |

---

## 3. Database Architecture Diagram

The following diagram represents the FINTRIX database architecture, including the 12 implemented tables and their major relationships.

![FINTRIX Database Architecture](diagrams/FINTRIX_Database_Architecture.webp)

### Diagram Explanation

- **AGENTS:** Stores financial agent information.
- **CLIENTS:** Stores customer information and assigned agent details.
- **SIP_RECORDS:** Maintains customer mutual fund SIP records.
- **INSURANCE_POLICIES:** Stores customer insurance policy information.
- **PAYMENTS:** Maintains payment transaction records.
- **INTERACTIONS:** Stores customer interaction history.
- **FOLLOWUPS:** Maintains customer follow-up activities.
- **COMMITMENTS:** Stores commitments associated with customers.
- **RISK_PROFILES:** Maintains customer risk-related information.
- **CONSENT:** Stores customer communication permissions.
- **MESSAGES:** Maintains customer-related message records.
- **AUDIT_LOGS:** Stores system activity and record-related audit information.

**Relationship overview:**

1. One agent can manage multiple clients.
2. A client can have multiple financial and operational records.
3. Payments can be associated with a customer's SIP record or insurance policy, subject to database constraints.
4. Customer-related records maintain their customer associations.
5. Audit logs identify the responsible agent and the affected record.

**Technical note:** This is a conceptual architecture diagram. The exact columns, foreign keys, composite ownership constraints and cardinalities are defined by `schema.sql`. In particular, `audit_logs.record_id` and `table_name` form a polymorphic reference, not a conventional foreign key to every target table.

---

## 4. Database Folder Structure

```text
database/
│
├── __init__.py
├── connection.py
├── schema.sql
├── seed.py
├── queries.py
├── final_database_check.py
│
├── test_database.py
├── test_ownership_constraint.py
├── test_payment_ownership.py
├── test_schema_ownership.py
├── test_schema_payment_ownership.py
├── test_audit_migration.py
│
├── migrate_ownership.py
├── migrate_payment_ownership.py
├── migrate_audit_logs.py
│
├── fintrix.db
│
├── backups/
│   ├── fintrix_backup_before_changes.db
│   ├── fintrix_backup_before_migration.db
│   ├── fintrix_backup_after_ownership.db
│   ├── fintrix_backup_before_audit_migration.db
│   └── schema_before_sync.sql
│
├── diagrams/
│   └── FINTRIX_Database_Architecture.webp
│
└── README.md
```

---

## 5. Explanation of Each File

### 5.1 Core Database Files

| File | Purpose | Why It Was Created |
|---|---|---|
| `__init__.py` | Initializes the database folder as a Python package. | Supports package-based imports. |
| `connection.py` | Creates SQLite connections and initializes the database. | Centralizes database connectivity and enables foreign-key enforcement. |
| `schema.sql` | Defines the 12 database tables, relationships, constraints and indexes. | Provides the database structure for fresh installations. |
| `seed.py` | Generates synthetic database records. | Provides consistent test data without using real customer information. |
| `queries.py` | Contains reusable database query functions. | Centralizes database operations for retrieving and managing records. |
| `final_database_check.py` | Performs final database verification. | Checks record counts, integrity, ownership consistency and audit references. |

### 5.2 Database Testing Files

| File | Purpose |
|---|---|
| `test_database.py` | Tests core database functionality, customer access, duplicate handling and dataset counts. |
| `test_ownership_constraint.py` | Tests agent-customer ownership restrictions. |
| `test_payment_ownership.py` | Tests payment ownership relationships. |
| `test_schema_ownership.py` | Tests ownership constraints for interactions, follow-ups, commitments and messages. |
| `test_schema_payment_ownership.py` | Tests SIP and insurance ownership restrictions in payment records. |
| `test_audit_migration.py` | Validates audit-log migration and record references. |

### 5.3 Database Migration Files

| File | Purpose |
|---|---|
| `migrate_ownership.py` | Implements stronger agent-customer ownership constraints. |
| `migrate_payment_ownership.py` | Implements payment-to-SIP and payment-to-policy ownership validation. |
| `migrate_audit_logs.py` | Updates audit records to reference actual database records. |

These migration scripts were created during database development to modify existing database structures while preserving records.

**Important:** They are historical migration utilities. A fresh database should use the latest `schema.sql`. Do not execute historical migrations automatically against an already initialized database.

### 5.4 Database and Backup Files

| File | Purpose |
|---|---|
| `fintrix.db` | Current populated SQLite database used for local development and verification. |
| `backups/fintrix_backup_before_changes.db` | Preserves the database before earlier structural changes. |
| `backups/fintrix_backup_before_migration.db` | Preserves the database before ownership migration work. |
| `backups/fintrix_backup_after_ownership.db` | Preserves the database after ownership-related changes. |
| `backups/fintrix_backup_before_audit_migration.db` | Preserves the database before audit-log migration. |
| `backups/schema_before_sync.sql` | Preserves the earlier schema before synchronization with the final schema. |

Backups are maintained for recovery and development history. They are not required for normal application execution.

---

## 6. Database Tables

The FINTRIX database contains 12 main tables.

| Table | Description |
|---|---|
| `agents` | Stores financial agent information. |
| `clients` | Stores customer details and assigned agent information. |
| `sip_records` | Stores mutual fund SIP information. |
| `insurance_policies` | Stores customer insurance policy details. |
| `payments` | Stores payment transaction history. |
| `interactions` | Stores customer interaction history. |
| `followups` | Stores scheduled customer follow-up activities. |
| `commitments` | Stores customer-related commitments. |
| `risk_profiles` | Stores customer risk-related information. |
| `consent` | Stores customer communication permissions and revocation information. |
| `messages` | Stores customer-related message records. |
| `audit_logs` | Stores activity and record-related audit information. |

---

## 7. Data Integrity and Ownership

The database implements several mechanisms to maintain data consistency.

### Foreign-Key Constraints

Maintains valid relationships between agents, customers and related financial records.

### Agent-Customer Ownership

Composite foreign-key constraints in selected tables ensure that the associated agent and customer belong together.

### Payment Ownership Validation

Payments cannot reference another customer's SIP record or insurance policy.

### Duplicate Customer Handling

Customers can share the same name while maintaining unique customer IDs. This avoids treating a name as a unique customer identifier.

### Missing Information

Optional customer fields can remain NULL when information is unavailable.

### Consent Management

Maintains communication permission status and revocation information.

### Audit Logging

Stores activity information, including the responsible agent, action, target table, record reference and timestamp.

---

## 8. Synthetic Dataset

The database was populated with deterministic synthetic development data.

| Record Type | Verified Count |
|---|---:|
| Agents | 3 |
| Clients | 100 |
| SIP Records | 50 |
| Insurance Policies | 50 |
| Payments | 50 |
| Interactions | 100 |
| Follow-ups | 30 |
| Commitments | 50 |
| Risk Profiles | 50 |
| Consent Records | 50 |
| Messages | 30 |
| Audit Logs | 50 |
| **Total** | **613** |

The dataset is intended for local development and testing. It does not represent real customer financial information.

---

## 9. Database Validation Results

The following checks were completed during local database development.

| Validation | Result |
|---|---|
| Main database unit tests | 8/8 passed |
| Schema ownership tests | 4/4 passed |
| Payment ownership tests | 2/2 passed |
| Audit migration verification | Passed |
| Expected table record counts | Passed |
| SQLite integrity check | `ok` |
| Foreign-key violations | 0 |
| Interaction ownership mismatches | 0 |
| Follow-up ownership mismatches | 0 |
| Commitment ownership mismatches | 0 |
| Message ownership mismatches | 0 |
| Payment-SIP ownership mismatches | 0 |
| Payment-policy ownership mismatches | 0 |
| Audit target-reference errors | 0 |

These results represent local database verification. Backend integration and full application testing remain separate activities.

---

## 10. Database Setup Instructions

### Prerequisites

- Python 3 installed.
- SQLite support through Python's built-in `sqlite3` module.

### Step 1: Navigate to the Project Root

```cmd
cd D:\Maddy\FINTRIX
```

### Step 2: Initialize the Database

```cmd
python -c "from database.connection import initialize_database; initialize_database()"
```

### Step 3: Generate Synthetic Data

```cmd
python -c "from database.seed import seed_database; seed_database()"
```

Run these instructions on a fresh database. The seed script is designed to be safe to rerun, but do not use it to restore or overwrite previously migrated audit records.

### Step 4: Run Main Database Tests

```cmd
python -m unittest database.test_database -v
```

### Step 5: Run Schema and Migration Tests

```cmd
cd database
python test_schema_ownership.py
python test_schema_payment_ownership.py
python test_audit_migration.py
```

### Step 6: Run Final Database Verification

From the project root:

```cmd
python database/final_database_check.py
```

**Note:** Do not run the setup instructions against the existing populated database just for testing. Use a separate temporary database for fresh initialization tests.

---

## 11. Backend Integration

The M4 database module is designed to be integrated with the M3 FastAPI backend.

### Integration Responsibilities

- M4 provides the database schema, connection module, queries, synthetic data generator and documentation.
- M3 handles backend API development and database integration.
- The backend should use the centralized database connection mechanism.
- Agent authorization must be enforced at the application/API layer in addition to database constraints.
- Backend queries must follow the actual table names, column names and relationships defined in `schema.sql`.

### Integration Flow

```mermaid
flowchart TD
    A[Frontend - M2] --> B[FastAPI Backend - M3]
    B --> C[Authentication and Authorization]
    C --> D[Database Query Layer]
    D --> E[Database Connection]
    E --> F[(FINTRIX SQLite Database - M4)]
    F --> B
    B --> A
    G[AI Engine - M1] <--> B
    H[Voice Module - M5] <--> B
```

Backend integration and end-to-end testing are pending until the team connects the modules.

---

## 12. Future Enhancements

- PostgreSQL migration for production deployment.
- Automated database backups.
- Query optimization and additional indexing.
- Transaction and concurrency testing.
- Expanded access auditing.
- FastAPI integration testing.
- Performance testing with larger datasets.

---

## 13. M4 Development Status

**Core Database Development: Completed**

The M4 module has completed its core database schema design, synthetic data generation, relationship implementation, ownership validation, query testing and local integrity verification.

**Pending:**
- Backend integration.
- Application-level authorization verification.
- End-to-end testing with the other FINTRIX modules.

---

## 14. Team Responsibilities

| Module | Responsibility |
|---|---|
| M1 – AI Engine | AI intelligence and financial safety |
| M2 – Frontend | User interface development |
| M3 – Backend | APIs and database integration |
| M4 – Database | Database design, data management and integrity |
| M5 – Voice AI | Voice processing and multilingual interaction |

---

**FINTRIX – Your Financial Office. Your Language. Every Action Accountable.**

Team CIPHERS | CMR HACKFEST 4.0