
import sqlite3

conn = sqlite3.connect(":memory:")
conn.execute("PRAGMA foreign_keys = ON")

try:
    # Create a fresh database using schema.sql
    with open("schema.sql", encoding="utf-8") as file:
        conn.executescript(file.read())

    # Create two agents and their customers
    conn.executemany(
        "INSERT INTO agents(agent_id, agent_name) VALUES (?, ?)",
        [
            ("AG1", "Agent One"),
            ("AG2", "Agent Two"),
        ],
    )

    conn.executemany(
        """
        INSERT INTO clients(client_id, agent_id, client_name)
        VALUES (?, ?, ?)
        """,
        [
            ("C1", "AG1", "Customer One"),
            ("C2", "AG2", "Customer Two"),
        ],
    )

    # Each test deliberately uses the wrong agent for C1.
    tests = [
        (
            "interactions",
            """
            INSERT INTO interactions
            (interaction_id, client_id, agent_id, interaction_type)
            VALUES ('I1', 'C1', 'AG2', 'CALL')
            """,
        ),
        (
            "followups",
            """
            INSERT INTO followups
            (followup_id, client_id, agent_id, request_id)
            VALUES ('F1', 'C1', 'AG2', 'R1')
            """,
        ),
        (
            "commitments",
            """
            INSERT INTO commitments
            (commitment_id, client_id, agent_id, description)
            VALUES ('CM1', 'C1', 'AG2', 'Test commitment')
            """,
        ),
        (
            "messages",
            """
            INSERT INTO messages
            (message_id, client_id, agent_id, message_content)
            VALUES ('M1', 'C1', 'AG2', 'Test message')
            """,
        ),
    ]

    print("OWNERSHIP CONSTRAINT TESTS")
    print("--------------------------")

    for table, query in tests:
        try:
            conn.execute(query)
            print(f"FAILED: {table} accepted incorrect ownership")
        except sqlite3.IntegrityError:
            print(f"PASSED: {table} rejected incorrect ownership")

finally:
    conn.close()
