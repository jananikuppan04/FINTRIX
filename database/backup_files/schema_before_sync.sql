PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS agents (
    agent_id TEXT PRIMARY KEY,
    agent_name TEXT NOT NULL,
    email TEXT UNIQUE,
    phone TEXT,
    password_hash TEXT,
    status TEXT NOT NULL DEFAULT 'ACTIVE'
        CHECK (status IN ('ACTIVE', 'INACTIVE')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS clients (
    client_id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    client_name TEXT NOT NULL,
    phone TEXT,
    email TEXT,
    location TEXT,
    preferred_language TEXT,
    date_of_birth TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at TEXT,
    FOREIGN KEY (agent_id) REFERENCES agents(agent_id)
);

CREATE TABLE IF NOT EXISTS sip_records (
    sip_id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    fund_name TEXT,
    sip_amount_paise INTEGER CHECK (sip_amount_paise IS NULL OR sip_amount_paise >= 0),
    frequency TEXT CHECK (frequency IS NULL OR frequency IN ('MONTHLY','QUARTERLY','WEEKLY','OTHER')),
    start_date TEXT,
    due_date TEXT,
    status TEXT NOT NULL DEFAULT 'ACTIVE'
        CHECK (status IN ('ACTIVE','PAUSED','CANCELLED','MATURED')),
    source_id TEXT UNIQUE,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    FOREIGN KEY (client_id) REFERENCES clients(client_id)
);

CREATE TABLE IF NOT EXISTS insurance_policies (
    policy_id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    policy_number TEXT UNIQUE,
    provider_name TEXT,
    policy_type TEXT,
    premium_amount_paise INTEGER CHECK (premium_amount_paise IS NULL OR premium_amount_paise >= 0),
    premium_frequency TEXT,
    start_date TEXT,
    renewal_date TEXT,
    status TEXT NOT NULL DEFAULT 'ACTIVE'
        CHECK (status IN ('ACTIVE','EXPIRED','CANCELLED','PENDING')),
    source_id TEXT UNIQUE,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    FOREIGN KEY (client_id) REFERENCES clients(client_id)
);

CREATE TABLE IF NOT EXISTS payments (
    payment_id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    sip_id TEXT,
    policy_id TEXT,
    amount_paise INTEGER CHECK (amount_paise IS NULL OR amount_paise >= 0),
    payment_date TEXT,
    payment_status TEXT NOT NULL DEFAULT 'PENDING'
        CHECK (payment_status IN ('PAID','PENDING','FAILED','REFUNDED')),
    transaction_reference TEXT UNIQUE,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    CHECK (
        (sip_id IS NOT NULL AND policy_id IS NULL) OR
        (sip_id IS NULL AND policy_id IS NOT NULL) OR
        (sip_id IS NULL AND policy_id IS NULL)
    ),
    FOREIGN KEY (client_id) REFERENCES clients(client_id),
    FOREIGN KEY (sip_id) REFERENCES sip_records(sip_id),
    FOREIGN KEY (policy_id) REFERENCES insurance_policies(policy_id)
);

CREATE TABLE IF NOT EXISTS interactions (
    interaction_id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    interaction_type TEXT NOT NULL
        CHECK (interaction_type IN ('CALL','CHAT','MEETING','EMAIL','OTHER')),
    interaction_summary TEXT,
    interaction_date TEXT,
    language TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    FOREIGN KEY (client_id) REFERENCES clients(client_id),
    FOREIGN KEY (agent_id) REFERENCES agents(agent_id)
);

CREATE TABLE IF NOT EXISTS followups (
    followup_id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    task_description TEXT,
    scheduled_date TEXT,
    status TEXT NOT NULL DEFAULT 'PENDING'
        CHECK (status IN ('PENDING','COMPLETED','CANCELLED')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    UNIQUE (agent_id, request_id),
    FOREIGN KEY (client_id) REFERENCES clients(client_id),
    FOREIGN KEY (agent_id) REFERENCES agents(agent_id)
);

CREATE TABLE IF NOT EXISTS commitments (
    commitment_id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    description TEXT NOT NULL,
    due_date TEXT,
    status TEXT NOT NULL DEFAULT 'OPEN'
        CHECK (status IN ('OPEN','COMPLETED','CANCELLED')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    FOREIGN KEY (client_id) REFERENCES clients(client_id),
    FOREIGN KEY (agent_id) REFERENCES agents(agent_id)
);

CREATE TABLE IF NOT EXISTS risk_profiles (
    risk_profile_id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL UNIQUE,
    risk_category TEXT CHECK (risk_category IS NULL OR risk_category IN ('LOW','MODERATE','HIGH')),
    investment_horizon TEXT,
    risk_notes TEXT,
    updated_at TEXT,
    FOREIGN KEY (client_id) REFERENCES clients(client_id)
);

CREATE TABLE IF NOT EXISTS consent (
    consent_id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    consent_type TEXT NOT NULL
        CHECK (consent_type IN ('SMS','WHATSAPP','EMAIL','CALL','OTHER')),
    is_granted INTEGER NOT NULL CHECK (is_granted IN (0,1)),
    recorded_at TEXT NOT NULL,
    source TEXT,
    revoked_at TEXT,
    FOREIGN KEY (client_id) REFERENCES clients(client_id)
);

CREATE TABLE IF NOT EXISTS messages (
    message_id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    message_content TEXT NOT NULL,
    language TEXT,
    message_type TEXT,
    approval_status TEXT NOT NULL DEFAULT 'DRAFT'
        CHECK (approval_status IN ('DRAFT','APPROVED','REJECTED','SENT')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    FOREIGN KEY (client_id) REFERENCES clients(client_id),
    FOREIGN KEY (agent_id) REFERENCES agents(agent_id)
);

CREATE TABLE IF NOT EXISTS audit_logs (
    audit_id TEXT PRIMARY KEY,
    agent_id TEXT,
    client_id TEXT,
    action TEXT NOT NULL,
    table_name TEXT NOT NULL,
    record_id TEXT,
    details TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    FOREIGN KEY (agent_id) REFERENCES agents(agent_id),
    FOREIGN KEY (client_id) REFERENCES clients(client_id)
);

CREATE INDEX IF NOT EXISTS idx_clients_agent ON clients(agent_id);
CREATE INDEX IF NOT EXISTS idx_clients_name ON clients(client_name);
CREATE INDEX IF NOT EXISTS idx_sips_client ON sip_records(client_id);
CREATE INDEX IF NOT EXISTS idx_policies_client ON insurance_policies(client_id);
CREATE INDEX IF NOT EXISTS idx_followups_agent_date ON followups(agent_id, scheduled_date);
CREATE INDEX IF NOT EXISTS idx_interactions_client_date ON interactions(client_id, interaction_date);
