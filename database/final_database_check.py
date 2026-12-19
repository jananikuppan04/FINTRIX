
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "fintrix.db"

EXPECTED_COUNTS = {
    "agents": 3,
    "clients": 100,
    "sip_records": 50,
    "insurance_policies": 50,
    "payments": 50,
    "interactions": 100,
    "followups": 30,
    "commitments": 50,
    "risk_profiles": 50,
    "consent": 50,
    "messages": 30,
    "audit_logs": 50,
}

conn = sqlite3.connect(DB_PATH)
conn.row_factory = sqlite3.Row

try:
    conn.execute("PRAGMA foreign_keys = ON")

    print("FINTRIX FINAL DATABASE VERIFICATION")
    print("-----------------------------------")

    failed = False

    # 1. Record counts
    for table, expected in EXPECTED_COUNTS.items():
        actual = conn.execute(
            f"SELECT COUNT(*) FROM {table}"
        ).fetchone()[0]

        status = "PASS" if actual == expected else "FAIL"
        print(f"{table}: {actual}/{expected} - {status}")

        if actual != expected:
            failed = True

    # 2. SQLite database integrity
    integrity = conn.execute(
        "PRAGMA integrity_check"
    ).fetchone()[0]

    print("\nSQLite integrity:", integrity)

    if integrity != "ok":
        failed = True

    # 3. Foreign-key integrity
    fk_errors = conn.execute(
        "PRAGMA foreign_key_check"
    ).fetchall()

    print("Foreign-key violations:", len(fk_errors))

    if fk_errors:
        failed = True

    # 4. Customer-agent ownership
    ownership_tables = [
        "interactions",
        "followups",
        "commitments",
        "messages",
    ]

    ownership_errors = 0

    for table in ownership_tables:
        count = conn.execute(
            f"""
            SELECT COUNT(*)
            FROM {table} t
            JOIN clients c ON c.client_id = t.client_id
            WHERE t.agent_id != c.agent_id
            """
        ).fetchone()[0]

        print(f"{table} ownership mismatches: {count}")
        ownership_errors += count

    # 5. Payment ownership
    sip_errors = conn.execute(
        """
        SELECT COUNT(*)
        FROM payments p
        JOIN sip_records s ON s.sip_id = p.sip_id
        WHERE p.sip_id IS NOT NULL
          AND p.client_id != s.client_id
        """
    ).fetchone()[0]

    policy_errors = conn.execute(
        """
        SELECT COUNT(*)
        FROM payments p
        JOIN insurance_policies i ON i.policy_id = p.policy_id
        WHERE p.policy_id IS NOT NULL
          AND p.client_id != i.client_id
        """
    ).fetchone()[0]

    print("Payment-SIP ownership mismatches:", sip_errors)
    print("Payment-policy ownership mismatches:", policy_errors)

    if ownership_errors or sip_errors or policy_errors:
        failed = True

    # 6. Audit action distribution
    audit_actions = dict(conn.execute(
        """
        SELECT action, COUNT(*)
        FROM audit_logs
        GROUP BY action
        """
    ).fetchall())

    print("\nAudit action distribution:")
    for action, count in sorted(audit_actions.items()):
        print(f"{action}: {count}")

    expected_actions = {
        "CREATE": 10,
        "UPDATE": 10,
        "VIEW": 10,
        "FOLLOW_UP_CREATED": 10,
        "CONSENT_RECORDED": 10,
    }

    if audit_actions != expected_actions:
        failed = True

    print("\n-----------------------------------")

    if failed:
        print("FINAL RESULT: CHECKS FAILED")
    else:
        print("FINAL RESULT: ALL CHECKS PASSED")

finally:
    conn.close()
