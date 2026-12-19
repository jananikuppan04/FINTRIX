"""SQLite connection, schema initialization, and non-destructive migrations."""
from pathlib import Path
import sqlite3

PACKAGE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = PACKAGE_DIR / "fintrix.db"
SCHEMA_PATH = PACKAGE_DIR / "schema.sql"


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row[1] for row in rows}


def ensure_integration_columns(conn: sqlite3.Connection) -> None:
    """Safely add integration columns to existing FINTRIX SQLite databases."""
    agent_cols = _table_columns(conn, "agents")
    if "username" not in agent_cols:
        conn.execute("ALTER TABLE agents ADD COLUMN username TEXT")
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_agents_username_unique ON agents(username)"
        )
    if "role" not in agent_cols:
        conn.execute("ALTER TABLE agents ADD COLUMN role TEXT NOT NULL DEFAULT 'distributor'")

    followup_cols = _table_columns(conn, "followups")
    if "idempotency_key" not in followup_cols:
        conn.execute("ALTER TABLE followups ADD COLUMN idempotency_key TEXT")
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_followups_idempotency_unique ON followups(idempotency_key)"
        )

    consent_cols = _table_columns(conn, "consent")
    if "agent_id" not in consent_cols:
        conn.execute("ALTER TABLE consent ADD COLUMN agent_id TEXT")
    if "channel" not in consent_cols:
        conn.execute("ALTER TABLE consent ADD COLUMN channel TEXT")
    if "voice_recording_consent" not in consent_cols:
        conn.execute(
            "ALTER TABLE consent ADD COLUMN voice_recording_consent INTEGER NOT NULL DEFAULT 0"
        )
    if "third_party_asr_consent" not in consent_cols:
        conn.execute(
            "ALTER TABLE consent ADD COLUMN third_party_asr_consent INTEGER NOT NULL DEFAULT 0"
        )
    if "updated_at" not in consent_cols:
        conn.execute("ALTER TABLE consent ADD COLUMN updated_at TEXT")

    audit_cols = _table_columns(conn, "audit_logs")
    if "status" not in audit_cols:
        conn.execute("ALTER TABLE audit_logs ADD COLUMN status TEXT NOT NULL DEFAULT 'ok'")
    if "decision" not in audit_cols:
        conn.execute("ALTER TABLE audit_logs ADD COLUMN decision TEXT NOT NULL DEFAULT 'allow'")
    if "reason_code" not in audit_cols:
        conn.execute("ALTER TABLE audit_logs ADD COLUMN reason_code TEXT NOT NULL DEFAULT 'ok'")


def get_connection(db_path=None):
    """Return a SQLite connection with foreign-key checks enabled."""
    path = Path(db_path) if db_path else DEFAULT_DB_PATH
    if str(db_path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(db_path if db_path == ":memory:" else path),
        timeout=30.0,
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def initialize_database(db_path=None):
    """Create all FINTRIX tables and indexes if they do not exist, and apply safe column migrations."""
    conn = get_connection(db_path)
    try:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        ensure_integration_columns(conn)
        conn.commit()
    finally:
        conn.close()
