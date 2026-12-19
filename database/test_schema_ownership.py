"""Tests composite ownership constraints in schema.sql using an isolated in-memory DB."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def test_schema_ownership_constraints() -> None:
    """Interactions, followups, commitments, and messages reject wrong agent ownership."""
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

        queries = [
            "INSERT INTO interactions (interaction_id, client_id, agent_id, interaction_type) VALUES ('I1', 'C1', 'AG2', 'CALL')",
            "INSERT INTO followups (followup_id, client_id, agent_id, request_id) VALUES ('F1', 'C1', 'AG2', 'R1')",
            "INSERT INTO commitments (commitment_id, client_id, agent_id, description) VALUES ('CM1', 'C1', 'AG2', 'Test commitment')",
            "INSERT INTO messages (message_id, client_id, agent_id, message_content) VALUES ('M1', 'C1', 'AG2', 'Test message')",
        ]

        for query in queries:
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(query)
    finally:
        conn.close()


if __name__ == "__main__":
    test_schema_ownership_constraints()
    print("ALL SCHEMA OWNERSHIP CONSTRAINT TESTS PASSED")
