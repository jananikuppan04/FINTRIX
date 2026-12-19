"""Tests composite payment ownership constraints in schema.sql using an isolated in-memory DB."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def test_schema_payment_ownership_constraints() -> None:
    """Payments table rejects SIP or policy references belonging to another client."""
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")

    try:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))

        conn.executemany(
            "INSERT INTO agents(agent_id, agent_name) VALUES (?, ?)",
            [("AG1", "Agent One"), ("AG2", "Agent Two")],
        )
        conn.executemany(
            "INSERT INTO clients(client_id, agent_id, client_name) VALUES (?, ?, ?)",
            [("C1", "AG1", "Customer One"), ("C2", "AG2", "Customer Two")],
        )
        conn.execute("INSERT INTO sip_records(sip_id, client_id) VALUES ('SIP1', 'C2')")
        conn.execute("INSERT INTO insurance_policies(policy_id, client_id) VALUES ('POL1', 'C2')")

        for query in (
            "INSERT INTO payments (payment_id, client_id, sip_id, amount_paise) VALUES ('PAY1', 'C1', 'SIP1', 100000)",
            "INSERT INTO payments (payment_id, client_id, policy_id, amount_paise) VALUES ('PAY2', 'C1', 'POL1', 100000)",
        ):
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(query)
    finally:
        conn.close()


if __name__ == "__main__":
    test_schema_payment_ownership_constraints()
    print("ALL SCHEMA PAYMENT OWNERSHIP TESTS PASSED")
