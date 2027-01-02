"""Agent-scoped Promise-to-Proof service."""

from datetime import date

from pydantic import ValidationError

from app.core.exceptions import (
    FintrixError,
    M4IntegrationError,
    ResourceNotFoundError,
    ValidationDomainError,
)
from app.schemas.commitment import (
    CommitmentItem,
    CommitmentListResponse,
    CommitmentMutationResponse,
)
from app.services.action_safety import ActionSafetyEnvelope


class CommitmentService:
    def __init__(self, db):
        self.db = db
        self.envelope = ActionSafetyEnvelope(db)

    def _call(self, method, **kwargs):
        operation = getattr(self.db, method, None)
        if not callable(operation):
            raise M4IntegrationError("Commitment capability unavailable.")

        try:
            return operation(**kwargs)
        except FintrixError:
            raise
        except Exception as exc:
            code = getattr(exc, "code", None)

            if code == "not_found":
                raise ResourceNotFoundError("Commitment or financial record not found.")
            if code == "invalid":
                raise ValidationDomainError(
                    "Invalid commitment, amount, date or confirmation."
                )
            if code == "conflict":
                raise FintrixError(
                    "Commitment conflict or ineligible payment evidence.",
                    status_code=409,
                    code="commitment_conflict",
                )
            raise M4IntegrationError("Commitment repository operation failed.")

    def _item(self, raw, agent_id, today):
        try:
            item = CommitmentItem.model_validate(raw)
        except ValidationError:
            raise M4IntegrationError("Malformed commitment response.")

        if item.agent_id != agent_id:
            raise M4IntegrationError("Commitment ownership mismatch.")

        for payment in item.payment_candidates:
            if (
                payment.amount_paise != item.amount_paise
                or not item.confirmed_on <= payment.payment_date <= today
            ):
                raise M4IntegrationError("Invalid payment candidate.")

        if item.verification_state == "verified":
            proof = item.proof
            if (
                proof is None
                or item.status != "COMPLETED"
                or proof.payment_id != item.proof_payment_id
                or proof.amount_paise != item.amount_paise
                or not item.confirmed_on <= proof.payment_date <= today
                or item.paid_on_time != (proof.payment_date <= item.due_date)
            ):
                raise M4IntegrationError("Invalid verified payment evidence.")
        elif item.proof is not None or item.paid_on_time is not None:
            raise M4IntegrationError("Unverified commitment contains verified proof.")

        return item

    def _list_items(self, agent_id, today):
        rows = self._call(
            "list_payment_commitments",
            agent_id=agent_id,
            today=today.isoformat(),
        )

        if not isinstance(rows, list):
            raise M4IntegrationError("Malformed commitment list.")

        owned = {
            row["client_id"] for row in self.db.list_clients(agent_id=agent_id)
        }

        items = [self._item(row, agent_id, today) for row in rows]

        if any(item.client_id not in owned for item in items):
            raise M4IntegrationError("Commitment client ownership mismatch.")

        return items

    def _mutation(self, raw, agent_id, today):
        if not isinstance(raw, dict) or type(raw.get("duplicate_prevented")) is not bool:
            raise M4IntegrationError("Malformed commitment mutation response.")

        return CommitmentMutationResponse(
            commitment=self._item(raw.get("commitment"), agent_id, today),
            duplicate_prevented=raw["duplicate_prevented"],
        )

    def _audit(self, agent_id, operation, target_id=None, error=None):
        self.envelope.record_audit(
            agent_id=agent_id,
            operation=operation,
            target_id=target_id,
            status="denied" if error else "ok",
            decision="deny" if error else "allow",
            reason_code=error.code if error else "commitment_operation_allowed",
        )

    def list_commitments(self, agent_id):
        today = date.today()
        items = self._list_items(agent_id, today)
        self._audit(agent_id, "list_commitments")
        return CommitmentListResponse(
            agent_id=agent_id,
            as_of=today,
            count=len(items),
            commitments=items,
        )

    def create_commitment(self, agent_id, payload):
        today = date.today()

        try:
            if payload.confirmed is not True:
                raise ValidationDomainError("Explicit commitment confirmation required.")

            self.envelope.verify_client_ownership(
                agent_id=agent_id,
                client_id=payload.client_id,
                operation="create_commitment",
            )

            raw = self._call(
                "create_payment_commitment",
                agent_id=agent_id,
                client_id=payload.client_id,
                product_type=payload.product_type,
                product_id=payload.product_id,
                amount_paise=payload.amount_paise,
                due_date=payload.due_date.isoformat(),
                request_id=payload.request_id,
                today=today.isoformat(),
                confirmed=True,
            )

            result = self._mutation(raw, agent_id, today)

            if (
                result.commitment.client_id != payload.client_id
                or result.commitment.product_id != payload.product_id
                or result.commitment.product_type != payload.product_type
                or result.commitment.amount_paise != payload.amount_paise
                or result.commitment.due_date != payload.due_date
            ):
                raise M4IntegrationError("Commitment response differs from confirmed request.")

        except FintrixError as exc:
            self._audit(agent_id, "create_commitment", error=exc)
            raise

        self._audit(
            agent_id, "create_commitment",
            target_id=result.commitment.commitment_id,
        )
        return result

    def verify_payment(self, agent_id, commitment_id, payload):
        today = date.today()

        try:
            if payload.confirmed is not True:
                raise ValidationDomainError("Explicit payment proof confirmation required.")

            existing = next(
                (
                    item for item in self._list_items(agent_id, today)
                    if item.commitment_id == commitment_id
                ),
                None,
            )

            if existing is None:
                raise ResourceNotFoundError("Commitment not found.")

            self.envelope.verify_client_ownership(
                agent_id=agent_id,
                client_id=existing.client_id,
                operation="verify_commitment_payment",
            )

            raw = self._call(
                "confirm_payment_proof",
                agent_id=agent_id,
                commitment_id=commitment_id,
                payment_id=payload.payment_id,
                today=today.isoformat(),
                confirmed=True,
            )
            result = self._mutation(raw, agent_id, today)
            item = result.commitment

            if (
                item.commitment_id != commitment_id
                or item.client_id != existing.client_id
                or item.product_id != existing.product_id
                or item.product_type != existing.product_type
                or item.amount_paise != existing.amount_paise
                or item.verification_state != "verified"
                or item.proof_payment_id != payload.payment_id
            ):
                raise M4IntegrationError("Payment verification response mismatch.")

        except FintrixError as exc:
            self._audit(agent_id, "verify_commitment_payment", error=exc)
            raise

        self._audit(
            agent_id, "verify_commitment_payment",
            target_id=commitment_id,
        )
        return result
