
import sqlite3

conn = sqlite3.connect(":memory:")
conn.execute("PRAGMA foreign_keys = ON")

try:
    with open("schema.sql", encoding="utf-8") as file:
        conn.executescript(file.read())

    # Create agents and customers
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

    # Create SIP and policy records belonging to C2
    conn.execute(
        """
        INSERT INTO sip_records(sip_id, client_id)
        VALUES ('SIP1', 'C2')
        """
    )

    conn.execute(
        """
        INSERT INTO insurance_policies(policy_id, client_id)
        VALUES ('POL1', 'C2')
        """
    )

    tests = [
        (
            "SIP ownership",
            """
            INSERT INTO payments
            (payment_id, client_id, sip_id, amount_paise)
            VALUES ('PAY1', 'C1', 'SIP1', 100000)
            """,
        ),
        (
            "Policy ownership",
            """
            INSERT INTO payments
            (payment_id, client_id, policy_id, amount_paise)
            VALUES ('PAY2', 'C1', 'POL1', 100000)
            """,
        ),
    ]

    print("PAYMENT OWNERSHIP TESTS")
    print("-----------------------")

    for name, query in tests:
        try:
            conn.execute(query)
            print(f"FAILED: {name} accepted incorrect ownership")
        except sqlite3.IntegrityError:
            print(f"PASSED: {name} rejected incorrect ownership")

finally:
    conn.close()
