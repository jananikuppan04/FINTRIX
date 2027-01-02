"""Structured payment commitments and human-confirmed proof."""

from contextlib import closing
from datetime import date, datetime, timezone
import uuid


class PaymentCommitmentError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _calendar_date(value):
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError
        return parsed
    except (ValueError, TypeError):
        raise PaymentCommitmentError("invalid", "Invalid calendar date.")


_SELECT = """
SELECT c.commitment_id, c.client_id, c.agent_id,
       c.description, c.due_date, c.status, c.created_at,
       cl.client_name, cl.location AS town,
       d.sip_id, d.policy_id, d.amount_paise,
       d.confirmed_on, d.request_id,
       d.proof_payment_id, d.proof_confirmed_at
FROM commitments c
JOIN payment_commitment_details d
  ON d.commitment_id = c.commitment_id
 AND d.client_id = c.client_id
 AND d.agent_id = c.agent_id
JOIN clients cl
  ON cl.client_id = c.client_id AND cl.agent_id = c.agent_id
"""


class PaymentCommitmentMixin:
    """Extend M4 without changing existing repository methods."""

    def _commitment_row(self, conn, agent_id, commitment_id):
        row = conn.execute(
            _SELECT + " WHERE c.agent_id = ? AND c.commitment_id = ?",
            (agent_id, commitment_id),
        ).fetchone()
        if row is None:
            raise PaymentCommitmentError("not_found", "Commitment not found.")
        return row

    def _eligible_payments(self, conn, row, today):
        records = conn.execute(
            """
            SELECT p.payment_id, p.amount_paise,
                   p.payment_date, p.payment_status
            FROM payments p
            WHERE p.client_id = ?
              AND p.sip_id IS ?
              AND p.policy_id IS ?
              AND p.amount_paise = ?
              AND p.payment_status = 'PAID'
              AND p.payment_date >= ?
              AND p.payment_date <= ?
              AND NOT EXISTS (
                  SELECT 1
                  FROM payment_commitment_details d
                  WHERE d.proof_payment_id = p.payment_id
                    AND d.commitment_id <> ?
              )
            ORDER BY p.payment_date, p.payment_id
            """,
            (
                row["client_id"], row["sip_id"], row["policy_id"],
                row["amount_paise"], row["confirmed_on"],
                today, row["commitment_id"],
            ),
        ).fetchall()

        eligible = []
        for payment in records:
            try:
                _calendar_date(payment["payment_date"])
            except PaymentCommitmentError:
                continue
            eligible.append(dict(payment))
        return eligible

    def _render_commitment(self, conn, row, today):
        result = dict(row)
        candidates = self._eligible_payments(conn, row, today)

        proof = next(
            (
                item for item in candidates
                if item["payment_id"] == row["proof_payment_id"]
            ),
            None,
        )

        if row["status"] == "CANCELLED":
            state = "cancelled"
        elif row["proof_payment_id"] or row["status"] == "COMPLETED":
            state = (
                "verified"
                if proof and row["status"] == "COMPLETED"
                else "proof_invalidated"
            )
        elif candidates:
            state = "candidate_found"
        elif _calendar_date(row["due_date"]) < _calendar_date(today):
            state = "overdue_review"
        else:
            state = "awaiting_evidence"

        result.update(
            product_type="sip" if row["sip_id"] else "insurance",
            product_id=row["sip_id"] or row["policy_id"],
            verification_state=state,
            is_overdue=(
                _calendar_date(row["due_date"]) < _calendar_date(today)
                and state not in ("verified", "cancelled")
            ),
            payment_candidates=(
                candidates if row["status"] == "OPEN"
                and not row["proof_payment_id"] else []
            ),
            proof=proof if state == "verified" else None,
            paid_on_time=(
                _calendar_date(proof["payment_date"]) <=
                _calendar_date(row["due_date"])
                if state == "verified" else None
            ),
        )

        return result

    def list_payment_commitments(self, agent_id, today):
        _calendar_date(today)

        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN")
            rows = conn.execute(
                _SELECT + " WHERE c.agent_id = ? ORDER BY c.due_date, c.commitment_id",
                (agent_id,),
            ).fetchall()
            return [
                self._render_commitment(conn, row, today)
                for row in rows
            ]

    def create_payment_commitment(
        self, agent_id, client_id, product_type, product_id,
        amount_paise, due_date, request_id, today, confirmed,
    ):
        if confirmed is not True:
            raise PaymentCommitmentError("invalid", "Explicit confirmation required.")

        if product_type not in ("sip", "insurance"):
            raise PaymentCommitmentError("invalid", "Unsupported product type.")

        if type(amount_paise) is not int or not 0 < amount_paise <= 100_000_000_000:
            raise PaymentCommitmentError("invalid", "Invalid promised amount.")

        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 128:
            raise PaymentCommitmentError("invalid", "Invalid request ID.")

        _calendar_date(today)
        _calendar_date(due_date)

        sip_id = product_id if product_type == "sip" else None
        policy_id = product_id if product_type == "insurance" else None

        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")

            existing = conn.execute(
                _SELECT + " WHERE c.agent_id = ? AND d.request_id = ?",
                (agent_id, request_id),
            ).fetchone()

            if existing is not None:
                if (
                    existing["client_id"], existing["sip_id"],
                    existing["policy_id"], existing["amount_paise"],
                    existing["due_date"]
                ) != (client_id, sip_id, policy_id, amount_paise, due_date):
                    raise PaymentCommitmentError("conflict", "Request ID already used.")

                return {
                    "commitment": self._render_commitment(conn, existing, today),
                    "duplicate_prevented": True,
                }

            if _calendar_date(due_date) < _calendar_date(today):
                raise PaymentCommitmentError("invalid", "Due date cannot be in the past.")

            if product_type == "sip":
                sql = """
                    SELECT s.sip_amount_paise AS amount_paise, s.status
                    FROM sip_records s
                    JOIN clients c ON c.client_id = s.client_id
                    WHERE s.sip_id = ? AND s.client_id = ? AND c.agent_id = ?
                """
            else:
                sql = """
                    SELECT p.premium_amount_paise AS amount_paise, p.status
                    FROM insurance_policies p
                    JOIN clients c ON c.client_id = p.client_id
                    WHERE p.policy_id = ? AND p.client_id = ? AND c.agent_id = ?
                """

            product = conn.execute(
                sql, (product_id, client_id, agent_id)
            ).fetchone()

            if product is None:
                raise PaymentCommitmentError("not_found", "Financial record not found.")

            if product["status"] != "ACTIVE" or product["amount_paise"] != amount_paise:
                raise PaymentCommitmentError(
                    "invalid", "Commitment must match an active product and its exact recorded amount."
                )

            commitment_id = "COM-P-" + uuid.uuid4().hex

            conn.execute(
                """
                INSERT INTO commitments
                (commitment_id, client_id, agent_id, description, due_date, status)
                VALUES (?, ?, ?, ?, ?, 'OPEN')
                """,
                (
                    commitment_id, client_id, agent_id,
                    f"Confirmed {product_type} payment commitment.",
                    due_date,
                ),
            )

            conn.execute(
                """
                INSERT INTO payment_commitment_details
                (commitment_id, client_id, agent_id, sip_id, policy_id,
                 amount_paise, confirmed_on, request_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    commitment_id, client_id, agent_id, sip_id,
                    policy_id, amount_paise, today, request_id,
                ),
            )

            row = self._commitment_row(conn, agent_id, commitment_id)

            return {
                "commitment": self._render_commitment(conn, row, today),
                "duplicate_prevented": False,
            }

    def confirm_payment_proof(
        self, agent_id, commitment_id, payment_id, today, confirmed,
    ):
        if confirmed is not True:
            raise PaymentCommitmentError("invalid", "Explicit proof confirmation required.")

        _calendar_date(today)

        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._commitment_row(conn, agent_id, commitment_id)

            if row["proof_payment_id"]:
                rendered = self._render_commitment(conn, row, today)
                if (
                    row["proof_payment_id"] == payment_id
                    and rendered["verification_state"] == "verified"
                ):
                    return {"commitment": rendered, "duplicate_prevented": True}

                raise PaymentCommitmentError("conflict", "A proof is already linked.")

            if row["status"] != "OPEN":
                raise PaymentCommitmentError("conflict", "Commitment is not open.")

            candidates = self._eligible_payments(conn, row, today)

            if not any(p["payment_id"] == payment_id for p in candidates):
                raise PaymentCommitmentError(
                    "conflict", "No eligible matching payment evidence."
                )

            conn.execute(
                """
                UPDATE payment_commitment_details
                SET proof_payment_id = ?, proof_confirmed_at = ?
                WHERE commitment_id = ? AND agent_id = ?
                """,
                (
                    payment_id, datetime.now(timezone.utc).isoformat(),
                    commitment_id, agent_id,
                ),
            )

            conn.execute(
                """
                UPDATE commitments SET status = 'COMPLETED'
                WHERE commitment_id = ? AND agent_id = ?
                """,
                (commitment_id, agent_id),
            )

            row = self._commitment_row(conn, agent_id, commitment_id)
            return {
                "commitment": self._render_commitment(conn, row, today),
                "duplicate_prevented": False,
            }
