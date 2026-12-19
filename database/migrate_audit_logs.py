
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "fintrix.db"

# Each audit action is associated with its intended target table.
ACTION_BY_TABLE = {
    "clients": "CREATE",
    "sip_records": "UPDATE",
    "insurance_policies": "VIEW",
    "followups": "FOLLOW_UP_CREATED",
    "consent": "CONSENT_RECORDED",
}


def get_primary_key(conn, table_name):
    columns = conn.execute(
        f"PRAGMA table_info({table_name})"
    ).fetchall()

    primary_keys = [col[1] for col in columns if col[5] > 0]

    if len(primary_keys) != 1:
        raise ValueError(
            f"{table_name}: expected one primary key, found {primary_keys}"
        )

    return primary_keys[0]


def migrate():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    try:
        conn.execute("BEGIN IMMEDIATE")

        audit_rows = conn.execute(
            "SELECT audit_id, table_name FROM audit_logs ORDER BY audit_id"
        ).fetchall()

        if len(audit_rows) != 50:
            raise ValueError(
                f"Expected 50 audit records, found {len(audit_rows)}"
            )

        for table_name, action in ACTION_BY_TABLE.items():

            # Find the 10 existing audit entries for this target table.
            matching_audits = [
                row for row in audit_rows
                if row["table_name"] == table_name
            ]

            if len(matching_audits) != 10:
                raise ValueError(
                    f"{table_name}: expected 10 audit entries, "
                    f"found {len(matching_audits)}"
                )

            primary_key = get_primary_key(conn, table_name)

            # Select 10 real records from the target table.
            target_rows = conn.execute(
                f"""
                SELECT {primary_key}, client_id
                FROM {table_name}
                ORDER BY {primary_key}
                LIMIT 10
                """
            ).fetchall()

            if len(target_rows) != 10:
                raise ValueError(
                    f"{table_name}: expected 10 target records, "
                    f"found {len(target_rows)}"
                )

            for audit, target in zip(matching_audits, target_rows):
                record_id = target[primary_key]
                client_id = target["client_id"]

                # Obtain the agent actually assigned to this customer.
                client = conn.execute(
                    """
                    SELECT agent_id
                    FROM clients
                    WHERE client_id = ?
                    """,
                    (client_id,)
                ).fetchone()

                if client is None:
                    raise ValueError(
                        f"Customer {client_id} does not exist"
                    )

                agent_id = client["agent_id"]

                conn.execute(
                    """
                    UPDATE audit_logs
                    SET agent_id = ?,
                        client_id = ?,
                        action = ?,
                        table_name = ?,
                        record_id = ?
                    WHERE audit_id = ?
                    """,
                    (
                        agent_id,
                        client_id,
                        action,
                        table_name,
                        str(record_id),
                        audit["audit_id"]
                    )
                )

        # Verify foreign-key integrity before committing.
        violations = conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if violations:
            raise ValueError(
                f"Foreign-key violations found: {violations}"
            )

        # Verify action distribution.
        action_counts = dict(conn.execute(
            """
            SELECT action, COUNT(*)
            FROM audit_logs
            GROUP BY action
            """
        ).fetchall())

        expected_actions = {
            action: 10 for action in ACTION_BY_TABLE.values()
        }

        if action_counts != expected_actions:
            raise ValueError(
                f"Unexpected action distribution: {action_counts}"
            )

        # Verify target-table distribution.
        table_counts = dict(conn.execute(
            """
            SELECT table_name, COUNT(*)
            FROM audit_logs
            GROUP BY table_name
            """
        ).fetchall())

        expected_tables = {
            table: 10 for table in ACTION_BY_TABLE
        }

        if table_counts != expected_tables:
            raise ValueError(
                f"Unexpected table distribution: {table_counts}"
            )

        conn.commit()

        print("AUDIT LOG MIGRATION SUCCESSFUL")
        print("--------------------------------")
        print("Audit records preserved:", len(audit_rows))
        print("Actual target references assigned: 50")
        print("Action distribution:", action_counts)
        print("Target table distribution:", table_counts)
        print("Foreign-key violations:", len(violations))

    except Exception:
        conn.rollback()
        print("MIGRATION FAILED — all changes rolled back.")
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
