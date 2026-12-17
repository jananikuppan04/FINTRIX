
"""Test whether SQLite rejects incorrect customer-agent ownership."""

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "fintrix.db"

conn = sqlite3.connect(DB_PATH)

try:
    conn.execute("PRAGMA foreign_keys = ON")

    client = conn.execute(
        "SELECT client_id, agent_id FROM clients LIMIT 1"
    ).fetchone()

    if client is None:
        raise RuntimeError("No customers found in database.")

    wrong_agent = conn.execute(
        "SELECT agent_id FROM agents WHERE agent_id != ? LIMIT 1",
        (client[1],)
    ).fetchone()

    if wrong_agent is None:
        raise RuntimeError("No second agent available for testing.")

    conn.execute("SAVEPOINT ownership_test")

    try:
        conn.execute(
            """
            INSERT INTO interactions
            (interaction_id, client_id, agent_id, interaction_type)
            VALUES (?, ?, ?, ?)
            """,
            ("TEST_OWNERSHIP", client[0], wrong_agent[0], "CALL")
        )

        print("FAILED: Incorrect ownership was accepted.")

    except sqlite3.IntegrityError as error:
        print("PASSED: Incorrect ownership rejected by SQLite.")
        print("Reason:", error)

    finally:
        conn.execute("ROLLBACK TO ownership_test")
        conn.execute("RELEASE ownership_test")

finally:
    conn.close()
