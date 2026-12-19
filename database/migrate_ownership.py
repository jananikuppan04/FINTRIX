
"""Safely enforce customer-agent ownership using composite foreign keys."""

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "fintrix.db"

TABLES = {
    "interactions": {
        "columns": """
            interaction_id, client_id, agent_id, interaction_type,
            interaction_summary, interaction_date, language, created_at
        """,
        "definition": """
            interaction_id TEXT PRIMARY KEY,
            client_id TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            interaction_type TEXT NOT NULL
                CHECK (interaction_type IN ('CALL','CHAT','MEETING','EMAIL','OTHER')),
            interaction_summary TEXT,
            interaction_date TEXT,
            language TEXT,
            created_at TEXT NOT NULL DEFAULT
                (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
            FOREIGN KEY (client_id, agent_id)
                REFERENCES clients(client_id, agent_id)
        """,
    },
    "followups": {
        "columns": """
            followup_id, client_id, agent_id, request_id,
            task_description, scheduled_date, status, created_at
        """,
        "definition": """
            followup_id TEXT PRIMARY KEY,
            client_id TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            request_id TEXT NOT NULL,
            task_description TEXT,
            scheduled_date TEXT,
            status TEXT NOT NULL DEFAULT 'PENDING'
                CHECK (status IN ('PENDING','COMPLETED','CANCELLED')),
            created_at TEXT NOT NULL DEFAULT
                (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
            UNIQUE (agent_id, request_id),
            FOREIGN KEY (client_id, agent_id)
                REFERENCES clients(client_id, agent_id)
        """,
    },
    "commitments": {
        "columns": """
            commitment_id, client_id, agent_id, description,
            due_date, status, created_at
        """,
        "definition": """
            commitment_id TEXT PRIMARY KEY,
            client_id TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            description TEXT NOT NULL,
            due_date TEXT,
            status TEXT NOT NULL DEFAULT 'OPEN'
                CHECK (status IN ('OPEN','COMPLETED','CANCELLED')),
            created_at TEXT NOT NULL DEFAULT
                (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
            FOREIGN KEY (client_id, agent_id)
                REFERENCES clients(client_id, agent_id)
        """,
    },
    "messages": {
        "columns": """
            message_id, client_id, agent_id, message_content,
            language, message_type, approval_status, created_at
        """,
        "definition": """
            message_id TEXT PRIMARY KEY,
            client_id TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            message_content TEXT NOT NULL,
            language TEXT,
            message_type TEXT,
            approval_status TEXT NOT NULL DEFAULT 'DRAFT'
                CHECK (approval_status IN ('DRAFT','APPROVED','REJECTED','SENT')),
            created_at TEXT NOT NULL DEFAULT
                (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
            FOREIGN KEY (client_id, agent_id)
                REFERENCES clients(client_id, agent_id)
        """,
    },
}

INDEXES = [
    "CREATE INDEX idx_interactions_client_date "
    "ON interactions(client_id, interaction_date)",
    "CREATE INDEX idx_followups_agent_date "
    "ON followups(agent_id, scheduled_date)",
]


def migrate():
    conn = sqlite3.connect(DB_PATH)

    try:
        # Required before starting the migration transaction.
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("BEGIN IMMEDIATE")

        for table, config in TABLES.items():
            temporary_table = f"{table}_new"

            conn.execute(
                f"CREATE TABLE {temporary_table} ({config['definition']})"
            )

            columns = config["columns"]

            conn.execute(
                f"INSERT INTO {temporary_table} ({columns}) "
                f"SELECT {columns} FROM {table}"
            )

            conn.execute(f"DROP TABLE {table}")
            conn.execute(
                f"ALTER TABLE {temporary_table} RENAME TO {table}"
            )

        # Restore indexes that belonged to rebuilt tables.
        for index_sql in INDEXES:
            conn.execute(index_sql)

        # Validate every foreign key before committing.
        violations = conn.execute("PRAGMA foreign_key_check").fetchall()

        if violations:
            raise RuntimeError(
                f"Foreign-key violations found: {violations}"
            )

        conn.commit()
        conn.execute("PRAGMA foreign_keys = ON")

        print("OWNERSHIP MIGRATION SUCCESSFUL")

        for table in TABLES:
            count = conn.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]
            print(f"{table}: {count} records preserved")

        print("Foreign-key violations: 0")

    except Exception:
        conn.rollback()
        print("MIGRATION FAILED. Changes rolled back.")
        raise

    finally:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.close()


if __name__ == "__main__":
    migrate()
