
import sqlite3
from pathlib import Path

DB_DIR = Path(__file__).resolve().parent
DB_PATH = DB_DIR / "fintrix.db"
BACKUP_PATH = DB_DIR / "fintrix_backup_before_audit_migration.db"

TABLES = {
    "clients": ("client_id", "CREATE"),
    "sip_records": ("sip_id", "UPDATE"),
    "insurance_policies": ("policy_id", "VIEW"),
    "followups": ("followup_id", "FOLLOW_UP_CREATED"),
    "consent": ("consent_id", "CONSENT_RECORDED"),
}

conn = sqlite3.connect(DB_PATH)
conn.row_factory = sqlite3.Row
backup = sqlite3.connect(BACKUP_PATH)
backup.row_factory = sqlite3.Row

try:
    print("AUDIT MIGRATION INTEGRITY TEST")
    print("--------------------------------")

    audits = conn.execute(
        "SELECT * FROM audit_logs ORDER BY audit_id"
    ).fetchall()

    old_audits = backup.execute(
        "SELECT * FROM audit_logs ORDER BY audit_id"
    ).fetchall()

    print("Current audit records:", len(audits))
    print("Backup audit records:", len(old_audits))

    assert len(audits) == 50
    assert len(old_audits) == 50

    # Verify audit IDs, timestamps and details were preserved.
    preserved = all(
        (new["audit_id"], new["created_at"], new["details"])
        == (old["audit_id"], old["created_at"], old["details"])
        for new, old in zip(audits, old_audits)
    )

    print("IDs, timestamps and details preserved:", preserved)
    assert preserved

    total_valid = 0
    total_ownership_errors = 0

    for table, (pk, expected_action) in TABLES.items():
        rows = conn.execute(
            """
            SELECT audit_id, action, table_name, record_id,
                   client_id, agent_id
            FROM audit_logs
            WHERE table_name = ?
            ORDER BY audit_id
            """,
            (table,)
        ).fetchall()

        valid = 0
        ownership_errors = 0

        for row in rows:
            target = conn.execute(
                f"""
                SELECT client_id
                FROM {table}
                WHERE {pk} = ?
                """,
                (row["record_id"],)
            ).fetchone()

            if target is None:
                continue

            valid += 1

            client = conn.execute(
                """
                SELECT agent_id
                FROM clients
                WHERE client_id = ?
                """,
                (row["client_id"],)
            ).fetchone()

            if (
                target["client_id"] != row["client_id"]
                or client is None
                or client["agent_id"] != row["agent_id"]
                or row["action"] != expected_action
            ):
                ownership_errors += 1

        print(
            f"{table}: {valid}/{len(rows)} valid references; "
            f"{ownership_errors} errors"
        )

        total_valid += valid
        total_ownership_errors += ownership_errors

    fk_errors = conn.execute(
        "PRAGMA foreign_key_check"
    ).fetchall()

    print("--------------------------------")
    print("Valid target references:", total_valid, "/ 50")
    print("Ownership/action errors:", total_ownership_errors)
    print("Foreign-key violations:", len(fk_errors))

    assert total_valid == 50
    assert total_ownership_errors == 0
    assert len(fk_errors) == 0

    print("\nALL AUDIT MIGRATION TESTS PASSED")

finally:
    conn.close()
    backup.close()
