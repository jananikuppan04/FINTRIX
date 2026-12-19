
"""Test payment ownership for SIP and insurance policies."""

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "fintrix.db"


def test_invalid_payment(conn, payment_id, wrong_owner, product_id, column):
    try:
        conn.execute("BEGIN")

        query = f"""
            INSERT INTO payments (
                payment_id, client_id, {column},
                amount_paise, payment_status
            )
            VALUES (?, ?, ?, ?, ?)
        """

        conn.execute(query, (
            payment_id, wrong_owner, product_id, 10000, "PENDING"
        ))

        raise AssertionError(
            f"FAILED: Incorrect {column} ownership was accepted."
        )

    except sqlite3.IntegrityError:
        print(f"PASSED: Incorrect {column} ownership rejected.")

    finally:
        conn.rollback()


def test_payment_ownership():
    conn = sqlite3.connect(DB_PATH)

    try:
        conn.execute("PRAGMA foreign_keys = ON")

        # Test incorrect SIP ownership.
        sip_rows = conn.execute("""
            SELECT sip_id, client_id
            FROM sip_records
            ORDER BY sip_id
            LIMIT 2
        """).fetchall()

        if len(sip_rows) < 2 or sip_rows[0][1] == sip_rows[1][1]:
            raise RuntimeError("Two SIP records with different owners required.")

        test_invalid_payment(
            conn, "TEST_INVALID_SIP",
            sip_rows[1][1], sip_rows[0][0], "sip_id"
        )

        # Test incorrect insurance policy ownership.
        policy_rows = conn.execute("""
            SELECT policy_id, client_id
            FROM insurance_policies
            ORDER BY policy_id
            LIMIT 2
        """).fetchall()

        if len(policy_rows) < 2 or policy_rows[0][1] == policy_rows[1][1]:
            raise RuntimeError(
                "Two policies with different owners required."
            )

        test_invalid_payment(
            conn, "TEST_INVALID_POLICY",
            policy_rows[1][1], policy_rows[0][0], "policy_id"
        )

        # Confirm neither test record was retained.
        for payment_id in ("TEST_INVALID_SIP", "TEST_INVALID_POLICY"):
            count = conn.execute(
                "SELECT COUNT(*) FROM payments WHERE payment_id = ?",
                (payment_id,)
            ).fetchone()[0]

            if count != 0:
                raise AssertionError(f"Test record retained: {payment_id}")

        print("PASSED: No test records were retained.")

    finally:
        conn.close()


if __name__ == "__main__":
    test_payment_ownership()
