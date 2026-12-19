"""Test payment ownership for SIP and insurance policies using an isolated temp DB."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from database.connection import get_connection
from database.seed import seed_database


def _assert_invalid_payment(
    conn: sqlite3.Connection,
    payment_id: str,
    wrong_owner: str,
    product_id: str,
    column: str,
) -> None:
    try:
        conn.execute("BEGIN")
        query = f"""
            INSERT INTO payments (
                payment_id, client_id, {column},
                amount_paise, payment_status
            )
            VALUES (?, ?, ?, ?, ?)
        """
        conn.execute(query, (payment_id, wrong_owner, product_id, 10000, "PENDING"))
        raise AssertionError(f"FAILED: Incorrect {column} ownership was accepted.")
    except sqlite3.IntegrityError:
        pass
    finally:
        conn.rollback()


def test_payment_ownership(tmp_path: Path) -> None:
    """Payments table rejects SIP or policy IDs owned by another client."""
    db_path = tmp_path / "payment_ownership.db"
    seed_database(db_path)

    conn = get_connection(db_path)
    try:
        sip_rows = conn.execute(
            "SELECT sip_id, client_id FROM sip_records ORDER BY sip_id LIMIT 2"
        ).fetchall()
        assert len(sip_rows) >= 2 and sip_rows[0]["client_id"] != sip_rows[1]["client_id"]

        _assert_invalid_payment(
            conn,
            "TEST_INVALID_SIP",
            sip_rows[1]["client_id"],
            sip_rows[0]["sip_id"],
            "sip_id",
        )

        policy_rows = conn.execute(
            "SELECT policy_id, client_id FROM insurance_policies ORDER BY policy_id LIMIT 2"
        ).fetchall()
        assert len(policy_rows) >= 2 and policy_rows[0]["client_id"] != policy_rows[1]["client_id"]

        _assert_invalid_payment(
            conn,
            "TEST_INVALID_POLICY",
            policy_rows[1]["client_id"],
            policy_rows[0]["policy_id"],
            "policy_id",
        )

        for payment_id in ("TEST_INVALID_SIP", "TEST_INVALID_POLICY"):
            count = conn.execute(
                "SELECT COUNT(*) FROM payments WHERE payment_id = ?",
                (payment_id,),
            ).fetchone()[0]
            assert count == 0
    finally:
        conn.close()
