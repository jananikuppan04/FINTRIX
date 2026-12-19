"""Verify audit_logs integrity and foreign-key ownership using an isolated temp DB."""

from __future__ import annotations

from pathlib import Path

from database.connection import get_connection
from database.seed import seed_database

TABLES = {
    "clients": ("client_id", "CREATE"),
    "sip_records": ("sip_id", "UPDATE"),
    "insurance_policies": ("policy_id", "VIEW"),
    "followups": ("followup_id", "FOLLOW_UP_CREATED"),
    "consent": ("consent_id", "CONSENT_RECORDED"),
}


def test_audit_log_references_and_ownership_integrity(tmp_path: Path) -> None:
    """All seeded audit log entries reference valid records owned by the logged agent."""
    db_path = tmp_path / "audit_integrity.db"
    seed_database(db_path)

    conn = get_connection(db_path)
    try:
        audits = conn.execute("SELECT * FROM audit_logs ORDER BY audit_id").fetchall()
        assert len(audits) == 50

        total_valid = 0
        for table, (pk, expected_action) in TABLES.items():
            rows = conn.execute(
                """
                SELECT audit_id, action, table_name, record_id, client_id, agent_id
                FROM audit_logs
                WHERE table_name = ?
                ORDER BY audit_id
                """,
                (table,),
            ).fetchall()
            assert len(rows) == 10

            for row in rows:
                target = conn.execute(
                    f"SELECT client_id FROM {table} WHERE {pk} = ?",
                    (row["record_id"],),
                ).fetchone()
                assert target is not None
                assert target["client_id"] == row["client_id"]

                client = conn.execute(
                    "SELECT agent_id FROM clients WHERE client_id = ?",
                    (row["client_id"],),
                ).fetchone()
                assert client is not None
                assert client["agent_id"] == row["agent_id"]
                assert row["action"] == expected_action
                total_valid += 1

        assert total_valid == 50
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        conn.close()
