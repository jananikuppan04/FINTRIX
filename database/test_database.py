"""Run with: python -m unittest database.test_database"""
import tempfile
import unittest
from pathlib import Path
from .connection import initialize_database, get_connection
from .seed import seed_database
from .queries import get_client_sip, get_client, create_followup

class FintrixDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_fintrix.db"
        seed_database(self.db_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_required_sip_record(self):
        row = get_client_sip("C001", "AG1", self.db_path)
        self.assertIsNotNone(row)
        self.assertEqual(row["sip_id"], "SIP001")
        self.assertEqual(row["sip_amount_paise"], 500000)
        self.assertEqual(row["due_date"], "2027-01-10")
        self.assertEqual(row["source_id"], "SIP001")

    def test_duplicate_names_are_allowed(self):
        conn = get_connection(self.db_path)
        try:
            rows = conn.execute(
                "SELECT client_id FROM clients WHERE client_name = ? ORDER BY client_id",
                ("Ravi Kumar",)
            ).fetchall()
            self.assertEqual([r["client_id"] for r in rows], ["C001", "C002"])
        finally:
            conn.close()

    def test_agent_cannot_read_other_agents_client(self):
        self.assertIsNone(get_client("C004", "AG1", self.db_path))
        self.assertIsNone(get_client_sip("C004", "AG1", self.db_path))

    def test_agent_can_read_own_client(self):
        self.assertIsNotNone(get_client("C001", "AG1", self.db_path))

    def test_duplicate_callback_is_rejected(self):
        create_followup("F001", "C001", "AG1", "REQ-TEST-UNIQUE",
                        "Call customer", "2027-01-05", self.db_path)
        with self.assertRaises(Exception):
            create_followup("F002", "C001", "AG1", "REQ-TEST-UNIQUE",
                            "Duplicate call", "2027-01-06", self.db_path)

    def test_agent_cannot_create_followup_for_other_agent_client(self):
        with self.assertRaises(PermissionError):
            create_followup("F003", "C004", "AG1", "REQ-003",
                            "Unauthorised", "2027-01-06", self.db_path)

    def test_target_dataset_counts(self):
        conn = get_connection(self.db_path)
        try:
            expected = {
                "agents": 3, "clients": 100, "sip_records": 50,
                "insurance_policies": 50, "interactions": 100, "followups": 30,
                "commitments": 50, "risk_profiles": 50, "consent": 50,
                "audit_logs": 50,
            }
            for table, count in expected.items():
                actual = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                self.assertEqual(actual, count, table)
            missing = conn.execute(
                "SELECT COUNT(*) FROM clients WHERE client_id BETWEEN 'C091' AND 'C100' AND email IS NULL"
            ).fetchone()[0]
            self.assertEqual(missing, 10)
            duplicate_groups = conn.execute(
                "SELECT COUNT(*) FROM (SELECT client_name FROM clients GROUP BY client_name HAVING COUNT(*) > 1)"
            ).fetchone()[0]
            self.assertEqual(duplicate_groups, 5)
        finally:
            conn.close()

    def test_missing_values_remain_null(self):
        conn = get_connection(self.db_path)
        try:
            sip2 = conn.execute(
                "SELECT sip_amount_paise, due_date FROM sip_records WHERE sip_id = 'SIP002'"
            ).fetchone()
            self.assertEqual(sip2["sip_amount_paise"], 300000)
            self.assertEqual(sip2["due_date"], "2027-01-12")

            pol3 = conn.execute(
                "SELECT client_id, premium_amount_paise, renewal_date FROM insurance_policies WHERE policy_id = 'POL003'"
            ).fetchone()
            self.assertEqual(pol3["client_id"], "C003")
            self.assertEqual(pol3["premium_amount_paise"], 1200000)
            self.assertEqual(pol3["renewal_date"], "2027-01-15")

            fatima_sips = conn.execute(
                "SELECT COUNT(*) FROM sip_records WHERE client_id = 'C003'"
            ).fetchone()[0]
            self.assertEqual(fatima_sips, 0)

            sip50 = conn.execute(
                "SELECT due_date FROM sip_records WHERE sip_id = 'SIP050'"
            ).fetchone()
            self.assertIsNone(sip50["due_date"])

            pol1 = conn.execute(
                "SELECT renewal_date FROM insurance_policies WHERE policy_id = 'POL001'"
            ).fetchone()
            self.assertIsNone(pol1["renewal_date"])
        finally:
            conn.close()

if __name__ == "__main__":
    unittest.main()
