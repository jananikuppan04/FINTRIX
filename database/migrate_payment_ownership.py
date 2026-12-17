
"""Enforce payment-to-customer ownership using composite foreign keys."""

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "fintrix.db"


def migrate():
    conn = sqlite3.connect(DB_PATH)

    try:
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("BEGIN IMMEDIATE")

        # Ensure the referenced column pairs are unique.
        conn.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            idx_sip_records_sip_client_unique
            ON sip_records(sip_id, client_id)
        """)

        conn.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            idx_insurance_policies_policy_client_unique
            ON insurance_policies(policy_id, client_id)
        """)

        # Rebuild payments with ownership-enforcing foreign keys.
        conn.execute("""
            CREATE TABLE payments_new (
                payment_id TEXT PRIMARY KEY,
                client_id TEXT NOT NULL,
                sip_id TEXT,
                policy_id TEXT,
                amount_paise INTEGER
                    CHECK (amount_paise IS NULL OR amount_paise >= 0),
                payment_date TEXT,
                payment_status TEXT NOT NULL DEFAULT 'PENDING'
                    CHECK (
                        payment_status IN (
                            'PAID', 'PENDING', 'FAILED', 'REFUNDED'
                        )
                    ),
                transaction_reference TEXT UNIQUE,
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%SZ','now')),

                CHECK (
                    (sip_id IS NOT NULL AND policy_id IS NULL) OR
                    (sip_id IS NULL AND policy_id IS NOT NULL) OR
                    (sip_id IS NULL AND policy_id IS NULL)
                ),

                FOREIGN KEY (client_id)
                    REFERENCES clients(client_id),

                FOREIGN KEY (sip_id, client_id)
                    REFERENCES sip_records(sip_id, client_id),

                FOREIGN KEY (policy_id, client_id)
                    REFERENCES insurance_policies(policy_id, client_id)
            )
        """)

        # Preserve all existing payment records.
        conn.execute("""
            INSERT INTO payments_new (
                payment_id, client_id, sip_id, policy_id,
                amount_paise, payment_date, payment_status,
                transaction_reference, created_at
            )
            SELECT
                payment_id, client_id, sip_id, policy_id,
                amount_paise, payment_date, payment_status,
                transaction_reference, created_at
            FROM payments
        """)

        conn.execute("DROP TABLE payments")
        conn.execute("ALTER TABLE payments_new RENAME TO payments")

        # Validate all foreign-key relationships before committing.
        violations = conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if violations:
            raise RuntimeError(
                f"Foreign-key violations detected: {violations}"
            )

        conn.commit()
        print("PAYMENT OWNERSHIP MIGRATION SUCCESSFUL")
        print("Payment records preserved:",
              conn.execute("SELECT COUNT(*) FROM payments").fetchone()[0])
        print("Foreign-key violations: 0")

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.close()


if __name__ == "__main__":
    migrate()
