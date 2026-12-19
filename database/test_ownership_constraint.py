"""Test whether SQLite rejects incorrect customer-agent ownership using an isolated temp DB."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from database.connection import get_connection
from database.seed import seed_database


def test_sqlite_rejects_incorrect_customer_agent_ownership(tmp_path: Path) -> None:
    """Inserting an interaction with mismatched (client_id, agent_id) raises IntegrityError."""
    db_path = tmp_path / "ownership_test.db"
    seed_database(db_path)

    conn = get_connection(db_path)
    try:
        client = conn.execute("SELECT client_id, agent_id FROM clients LIMIT 1").fetchone()
        assert client is not None

        wrong_agent = conn.execute(
            "SELECT agent_id FROM agents WHERE agent_id != ? LIMIT 1",
            (client["agent_id"],),
        ).fetchone()
        assert wrong_agent is not None

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO interactions (interaction_id, client_id, agent_id, interaction_type)
                VALUES (?, ?, ?, ?)
                """,
                ("TEST_OWNERSHIP", client["client_id"], wrong_agent["agent_id"], "CALL"),
            )
    finally:
        conn.close()
