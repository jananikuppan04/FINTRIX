
"""Create a deterministic, fully synthetic FINTRIX local test dataset.

Target totals: 3 agents, 100 customers, 50 SIPs, 50 policies,
100 interactions, 30 follow-ups, and 50 each of commitments,
risk profiles, consent records, audit logs and payments.
Also generates 30 synthetic messages.

Re-running this script is safe.
"""
import hashlib
import os
import secrets
from datetime import date, timedelta
from .connection import get_connection, initialize_database


def _hash_password(password: str, salt: str | None = None) -> str:
    """Hash a password with PBKDF2-HMAC-SHA256 compatible with backend auth."""
    effective_salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        effective_salt.encode("utf-8"),
        120_000,
    )
    return f"pbkdf2_sha256$120000${effective_salt}${digest.hex()}"


def get_client_agent_id(conn, client_id):
    """Return the actual assigned agent for a customer."""
    client = conn.execute(
        "SELECT agent_id FROM clients WHERE client_id = ?",
        (client_id,)
    ).fetchone()

    if client is None:
        raise ValueError(f"Customer {client_id} does not exist.")

    return client["agent_id"]


def is_production_env(app_env: str | None = None) -> bool:
    """Return True when APP_ENV is set to production."""
    raw = app_env if app_env is not None else os.getenv("APP_ENV", "")
    return str(raw).strip().lower() == "production"


def seed_database(db_path=None, *, app_env: str | None = None):
    if is_production_env(app_env):
        raise RuntimeError("Demo database seeding is disabled when APP_ENV=production.")
    initialize_database(db_path)
    conn = get_connection(db_path)

    try:
        conn.execute("BEGIN")

        # --------------------------------------------------
        # 1. AGENTS
        # --------------------------------------------------

        agents = [
            (
                "AG1",
                "ag1",
                "Arun Sharma",
                "distributor",
                "ag1@example.test",
                None,
                _hash_password(os.getenv("DEMO_AG1_PASSWORD", "fintrix-ag1-demo")),
                "ACTIVE",
            ),
            (
                "AG2",
                "ag2",
                "Priya Nair",
                "distributor",
                "ag2@example.test",
                None,
                _hash_password(os.getenv("DEMO_AG2_PASSWORD", "fintrix-ag2-demo")),
                "ACTIVE",
            ),
            (
                "AG3",
                "ag3",
                "Vikram Rao",
                "distributor",
                "ag3@example.test",
                None,
                _hash_password(os.getenv("DEMO_AG3_PASSWORD", "fintrix-ag3-demo")),
                "ACTIVE",
            ),
        ]

        conn.executemany(
            """INSERT OR IGNORE INTO agents
               (agent_id, username, agent_name, role, email, phone, password_hash, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            agents
        )
        for aid, uname, _aname, arole, _em, _ph, pw_hash, _st in agents:
            conn.execute(
                """UPDATE agents
                   SET username = COALESCE(username, ?),
                       role = COALESCE(role, ?),
                       password_hash = COALESCE(password_hash, ?)
                   WHERE agent_id = ?""",
                (uname, arole, pw_hash, aid),
            )

        # --------------------------------------------------
        # 2. CLIENTS
        # --------------------------------------------------

        # Preserve the four original milestone clients and ownership.
        clients = [
            ("C001", "AG1", "Ravi Kumar", "9000000001", "ravi.medchal@example.test", "Medchal", "Telugu", "1990-04-12"),
            ("C002", "AG1", "Ravi Kumar", "9000000002", "ravi.warangal@example.test", "Warangal", "Telugu", "1988-09-21"),
            ("C003", "AG1", "Fatima", "9000000003", "fatima@example.test", "Medchal", "Urdu", "1992-02-18"),
            ("C004", "AG2", "Anita", "9000000004", "anita@example.test", "Hyderabad", "Telugu", "1994-07-05"),
        ]

        duplicate_pairs = {
            5: "Priya Sharma", 6: "Priya Sharma",
            7: "Arun Kumar", 8: "Arun Kumar",
            9: "Sneha Reddy", 10: "Sneha Reddy",
            11: "Kiran Rao", 12: "Kiran Rao",
        }

        first_names = ["Aarav", "Meera", "Vikram", "Divya", "Rahul", "Kavya", "Nikhil", "Pooja", "Sanjay", "Ishita"]
        last_names = ["Reddy", "Shah", "Iyer", "Patel", "Rao", "Nair", "Gupta", "Menon", "Das", "Verma"]

        cities = [
            "Hyderabad", "Medchal", "Warangal", "Secunderabad",
            "Karimnagar", "Nizamabad", "Khammam", "Vijayawada"
        ]

        languages = ["Telugu", "English", "Hindi", "Tamil"]

        for n in range(5, 101):
            cid = f"C{n:03d}"
            agent_id = "AG1" if n <= 34 else ("AG2" if n <= 67 else "AG3")
            name = duplicate_pairs.get(n, f"Customer {n:03d}")

            # Ten intentionally incomplete customer profiles: C091-C100.
            if n >= 91:
                phone = None if n % 2 else f"900000{n:04d}"
                email = None
                location = None if n % 3 == 0 else cities[n % len(cities)]
                language = None
                dob = None
            else:
                phone = f"900000{n:04d}"
                email = f"customer{n:03d}@example.test"
                location = cities[n % len(cities)]
                language = languages[n % len(languages)]
                dob = f"{1975 + n % 25:04d}-{1 + n % 12:02d}-{1 + n % 27:02d}"

            clients.append(
                (cid, agent_id, name, phone, email, location, language, dob)
            )

        conn.executemany(
            """INSERT OR IGNORE INTO clients
               (client_id, agent_id, client_name, phone, email, location,
                preferred_language, date_of_birth)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            clients
        )

        # --------------------------------------------------
        # 3. SIP RECORDS
        # --------------------------------------------------

        # 50 SIP records total. C001 and C002 match official PROJECT.md demo values;
        # C003 (Fatima) intentionally has NO SIP records; SIP050 retains NULL due_date.
        conn.execute(
            """INSERT OR IGNORE INTO sip_records
               (sip_id, client_id, fund_name, sip_amount_paise,
                frequency, start_date, due_date, status, source_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                "SIP001", "C001", "Demo Growth Fund", 500000,
                "MONTHLY", "2026-01-10", "2027-01-10",
                "ACTIVE", "SIP001"
            )
        )

        conn.execute(
            """INSERT OR IGNORE INTO sip_records
               (sip_id, client_id, fund_name, sip_amount_paise,
                frequency, start_date, due_date, status, source_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                "SIP002", "C002", "Demo Balanced Fund", 300000,
                "MONTHLY", "2026-01-12", "2027-01-12",
                "ACTIVE", "SIP002"
            )
        )

        for n in range(3, 51):
            target_client = "C051" if n == 3 else f"C{n:03d}"
            amount = (1000 + (n * 275) % 9000) * 100
            start = date(2025, 1, 1) + timedelta(days=n * 11)
            due = None if n == 50 else (date(2027, 1, 1) + timedelta(days=n % 28)).isoformat()

            conn.execute(
                """INSERT OR IGNORE INTO sip_records
                   (sip_id, client_id, fund_name, sip_amount_paise,
                    frequency, start_date, due_date, status, source_id)
                   VALUES (?, ?, ?, ?, 'MONTHLY', ?, ?, 'ACTIVE', ?)""",
                (
                    f"SIP{n:03d}", target_client,
                    f"Demo Fund {(n % 5) + 1}", amount,
                    start.isoformat(), due,
                    f"SRC-SIP-{n:03d}"
                )
            )

        # --------------------------------------------------
        # 4. INSURANCE POLICIES
        # --------------------------------------------------

        # Official C003 (Fatima) demo policy: POL003, ₹12,000, renewal 2027-01-15.
        # POL001 on C051 intentionally retains NULL renewal_date for missing-field tests.
        conn.execute(
            """INSERT OR IGNORE INTO insurance_policies
               (policy_id, client_id, policy_number, provider_name,
                policy_type, premium_amount_paise, premium_frequency,
                start_date, renewal_date, status, source_id)
               VALUES (?, ?, ?, ?, ?, ?, 'YEARLY', ?, NULL, 'ACTIVE', ?)""",
            ("POL001", "C051", "DEMO-POL-00001", "Demo Life Assurance", "LIFE", 900000, "2025-01-15", "POL001")
        )

        conn.execute(
            """INSERT OR IGNORE INTO insurance_policies
               (policy_id, client_id, policy_number, provider_name,
                policy_type, premium_amount_paise, premium_frequency,
                start_date, renewal_date, status, source_id)
               VALUES (?, ?, ?, ?, ?, ?, 'YEARLY', ?, ?, 'ACTIVE', ?)""",
            ("POL003", "C003", "DEMO-POL-00003", "Demo Life Assurance", "LIFE", 1200000, "2026-01-15", "2027-01-15", "POL003")
        )

        providers = [
            "Demo Life Assurance",
            "Sample Secure Health",
            "Example General Insurance"
        ]

        policy_types = ["LIFE", "HEALTH", "TERM"]

        for n in range(2, 51):
            if n == 3:
                continue
            target_client = "C052" if n == 50 else ("C004" if n == 2 else f"C{n:03d}")
            start = date(2024, 1, 1) + timedelta(days=n * 13)
            renewal = "2027-02-01" if n == 2 else (start + timedelta(days=365)).isoformat()
            premium = 1800000 if n == 2 else (5000 + n * 125) * 100

            conn.execute(
                """INSERT OR IGNORE INTO insurance_policies
                   (policy_id, client_id, policy_number, provider_name,
                    policy_type, premium_amount_paise, premium_frequency,
                    start_date, renewal_date, status, source_id)
                   VALUES (?, ?, ?, ?, ?, ?, 'YEARLY', ?, ?, 'ACTIVE', ?)""",
                (
                    f"POL{n:03d}", target_client,
                    f"DEMO-POL-{n:05d}", providers[n % 3],
                    policy_types[n % 3],
                    premium,
                    start.isoformat(), renewal,
                    f"SRC-POL-{n:03d}"
                )
            )

        # --------------------------------------------------
        # 5. INTERACTIONS
        # --------------------------------------------------

        interaction_types = ["CALL", "CHAT", "MEETING", "EMAIL", "OTHER"]

        summaries = [
            "Discussed investment goals and product suitability.",
            "Customer requested a callback about the premium due date.",
            "Reviewed account details and updated contact preferences.",
            "Explained SIP contribution options and payment schedule.",
            "Followed up on documents required for policy servicing.",
        ]

        for n in range(1, 101):
            client_no = (n % 100) + 1
            client_id = f"C{client_no:03d}"

            # Always retrieve the actual customer owner.
            agent_id = get_client_agent_id(conn, client_id)

            day = date(2026, 1, 1) + timedelta(days=n * 2)

            conn.execute(
                """INSERT OR IGNORE INTO interactions
                   (interaction_id, client_id, agent_id,
                    interaction_type, interaction_summary,
                    interaction_date, language)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    f"INT{n:03d}", client_id, agent_id,
                    interaction_types[n % 5],
                    summaries[n % 5],
                    day.isoformat(),
                    languages[n % 4]
                )
            )

        # --------------------------------------------------
        # 6. FOLLOW-UPS
        # --------------------------------------------------

        for n in range(1, 31):
            client_no = n
            client_id = f"C{client_no:03d}"

            agent_id = get_client_agent_id(conn, client_id)

            scheduled = date(2027, 1, 1) + timedelta(days=n)
            status = "COMPLETED" if n % 5 == 0 else "PENDING"

            conn.execute(
                """INSERT OR IGNORE INTO followups
                   (followup_id, client_id, agent_id, request_id,
                    task_description, scheduled_date, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    f"FUP{n:03d}", client_id, agent_id,
                    f"REQ-{n:03d}",
                    "Customer follow-up on investment or policy query.",
                    scheduled.isoformat(), status
                )
            )

        # --------------------------------------------------
        # 7. COMMITMENTS
        # --------------------------------------------------

        commitment_descriptions = [
            "Customer will review the proposed SIP contribution.",
            "Customer will submit the pending policy document.",
            "Customer will confirm the preferred payment date.",
            "Agent will share the product information sheet.",
            "Customer will update the nominee information.",
        ]

        for n in range(1, 51):
            client_no = n
            client_id = f"C{client_no:03d}"

            agent_id = get_client_agent_id(conn, client_id)

            due = date(2027, 2, 1) + timedelta(days=n)
            status = "COMPLETED" if n % 6 == 0 else "OPEN"

            conn.execute(
                """INSERT OR IGNORE INTO commitments
                   (commitment_id, client_id, agent_id,
                    description, due_date, status)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    f"COM{n:03d}", client_id, agent_id,
                    commitment_descriptions[n % len(commitment_descriptions)],
                    due.isoformat(), status
                )
            )

        # --------------------------------------------------
        # 8. RISK PROFILES
        # --------------------------------------------------

        # One risk profile for each of 50 clients.
        risk_categories = ["LOW", "MODERATE", "HIGH"]
        horizons = ["SHORT_TERM", "MEDIUM_TERM", "LONG_TERM"]

        for n in range(1, 51):
            if n in (1, 3, 4):
                risk_cat = "LOW"
            elif n == 2:
                risk_cat = "MODERATE"
            else:
                risk_cat = risk_categories[n % 3]

            conn.execute(
                """INSERT OR IGNORE INTO risk_profiles
                   (risk_profile_id, client_id, risk_category,
                    investment_horizon, risk_notes, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    f"RISK{n:03d}", f"C{n:03d}",
                    risk_cat,
                    horizons[n % 3],
                    "Synthetic demonstration risk assessment; validate with customer suitability data.",
                    (date(2026, 12, 1) + timedelta(days=n)).isoformat()
                )
            )

        # --------------------------------------------------
        # 9. CONSENT RECORDS
        # --------------------------------------------------

        consent_types = ["SMS", "WHATSAPP", "EMAIL", "CALL", "OTHER"]

        seeded_c002 = False
        for n in range(1, 51):
            client_id = f"C{n:03d}"
            agent_id = get_client_agent_id(conn, client_id)
            granted = 0 if n % 4 == 0 else 1
            recorded = (date(2026, 10, 1) + timedelta(days=n)).isoformat()
            revoked = recorded if granted == 0 and n % 8 == 0 else None
            ctype = "WHATSAPP" if n <= 4 else consent_types[n % len(consent_types)]

            cur = conn.execute(
                """INSERT OR IGNORE INTO consent
                   (consent_id, client_id, agent_id, consent_type, channel,
                    is_granted, voice_recording_consent, third_party_asr_consent,
                    recorded_at, updated_at, source, revoked_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    f"CONS{n:03d}", client_id, agent_id,
                    ctype, ctype.lower(),
                    granted, 0, 0, recorded, recorded, "DEMO_SEED", revoked
                )
            )
            if client_id == "C002" and cur.rowcount == 1:
                seeded_c002 = True

        # --------------------------------------------------
        # 10. AUDIT LOGS
        # --------------------------------------------------

        # Each event points to a real record in its target table.
        audit_targets = [
            ("clients", "client_id", "CREATE"),
            ("sip_records", "sip_id", "UPDATE"),
            ("insurance_policies", "policy_id", "VIEW"),
            ("followups", "followup_id", "FOLLOW_UP_CREATED"),
            ("consent", "consent_id", "CONSENT_RECORDED"),
        ]

        audit_number = 1

        for table_name, primary_key, action in audit_targets:
            # These table and column names come only from the fixed list above.
            records = conn.execute(
                f"""SELECT {primary_key}, client_id
                    FROM {table_name}
                    ORDER BY {primary_key}
                    LIMIT 10"""
            ).fetchall()

            if len(records) != 10:
                raise ValueError(
                    f"Expected 10 records in {table_name}, found {len(records)}."
                )

            for record in records:
                record_id = record[0]
                client_id = record[1]
                agent_id = get_client_agent_id(conn, client_id)

                created = (
                    date(2026, 11, 1) + timedelta(days=audit_number)
                ).isoformat() + "T10:00:00Z"

                conn.execute(
                    """INSERT OR IGNORE INTO audit_logs
                       (audit_id, agent_id, client_id, action,
                        table_name, record_id, status, decision, reason_code,
                        details, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, 'ok', 'allow', 'demo_seed', ?, ?)""",
                    (
                        f"AUD{audit_number:03d}",
                        agent_id,
                        client_id,
                        action,
                        table_name,
                        record_id,
                        "Synthetic audit event for local workflow testing; no real customer action occurred.",
                        created
                    )
                )

                audit_number += 1

        # --------------------------------------------------
        # 11. PAYMENTS
        # --------------------------------------------------

        # 50 synthetic payment records: 25 SIP and 25 insurance payments.
        payment_statuses = [
            "PAID", "PAID", "PAID", "PENDING", "FAILED", "REFUNDED"
        ]

        for n in range(1, 51):
            payment_id = f"PAY{n:03d}"

            if n <= 25:
                sip_id = f"SIP{n:03d}"
                policy_id = None

                product = conn.execute(
                    """SELECT client_id, sip_amount_paise
                       FROM sip_records WHERE sip_id = ?""",
                    (sip_id,)
                ).fetchone()

                if product is None:
                    raise ValueError(f"SIP record {sip_id} does not exist.")

                client_id = product["client_id"]
                amount = product["sip_amount_paise"]

            else:
                policy_no = n - 25
                sip_id = None
                policy_id = f"POL{policy_no:03d}"

                product = conn.execute(
                    """SELECT client_id, premium_amount_paise
                       FROM insurance_policies WHERE policy_id = ?""",
                    (policy_id,)
                ).fetchone()

                if product is None:
                    raise ValueError(f"Insurance policy {policy_id} does not exist.")

                client_id = product["client_id"]
                amount = product["premium_amount_paise"]

            status = payment_statuses[(n - 1) % len(payment_statuses)]
            payment_date = (
                date(2026, 10, 1) + timedelta(days=n)
            ).isoformat()

            conn.execute(
                """INSERT OR IGNORE INTO payments
                   (payment_id, client_id, sip_id, policy_id,
                    amount_paise, payment_date, payment_status,
                    transaction_reference)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    payment_id, client_id, sip_id, policy_id,
                    amount, payment_date, status,
                    f"DEMO-TXN-{n:03d}"
                )
            )

        # --------------------------------------------------
        # 12. MESSAGES
        # --------------------------------------------------

        message_templates = [
            ("Your SIP contribution details are ready for review.", "English", "SIP_UPDATE"),
            ("Your insurance policy renewal information is available.", "English", "POLICY_REMINDER"),
            ("Please contact your relationship manager for assistance.", "English", "FOLLOW_UP"),
            ("Your investment account details have been updated.", "English", "ACCOUNT_UPDATE"),
            ("Thank you for connecting with our support team.", "English", "CUSTOMER_SUPPORT"),
        ]

        message_statuses = (
            ["DRAFT"] * 10
            + ["APPROVED"] * 10
            + ["REJECTED"] * 5
            + ["SENT"] * 5
        )

        for n in range(1, 31):
            client_no = n
            client_id = f"C{client_no:03d}"

            agent_id = get_client_agent_id(conn, client_id)

            content, language, message_type = message_templates[(n - 1) % len(message_templates)]

            conn.execute(
                """INSERT OR IGNORE INTO messages
                   (message_id, client_id, agent_id, message_content,
                    language, message_type, approval_status)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    f"MSG{n:03d}",
                    client_id,
                    agent_id,
                    content,
                    language,
                    message_type,
                    message_statuses[n - 1]
                )
            )

        # Commit all generated records.
        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    if seeded_c002:
        from .repository import SQLiteM4Repository
        SQLiteM4Repository(db_path, seed_if_needed=False).set_voice_asr_consent(
            "AG1",
            "C002",
            voice_recording_consent=True,
            third_party_asr_consent=True,
            source="DEMO_SEED_VOICE",
        )


if __name__ == "__main__":
    seed_database()
    print("FINTRIX synthetic test database seeded successfully.")
