"""Action Safety Envelope: centralized permission, ownership, consent, approval, and audit gate."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional

from app.core.exceptions import AuthorizationError, ResourceNotFoundError, VoiceConsentError
from app.integrations.m4_db import M4DatabaseProtocol


@dataclass(frozen=True)
class EnvelopeCheckResult:
    """Structured decision returned by ActionSafetyEnvelope checks."""

    allowed: bool
    decision: str
    reason_code: str
    message: str


class ActionSafetyEnvelope:
    """Validates permissions, ownership, communication consent, human approval, and audit logging."""

    def __init__(self, db: M4DatabaseProtocol) -> None:
        self._db = db

    def verify_agent_assignment(
        self,
        authenticated_agent_id: str,
        requested_agent_id: Optional[str],
        operation: str,
        target_id: Optional[str] = None,
    ) -> None:
        """Block any attempt by a caller to assign or modify records under another agent_id."""
        if requested_agent_id and requested_agent_id.strip().upper() != authenticated_agent_id.upper():
            self.record_audit(
                agent_id=authenticated_agent_id,
                operation=operation,
                target_id=target_id,
                status="denied",
                decision="deny",
                reason_code="unauthorized_agent_assignment",
            )
            raise AuthorizationError("Cannot assign or modify records for another agent.")

    def verify_client_ownership(
        self,
        agent_id: str,
        client_id: str,
        operation: str,
    ) -> Dict[str, Any]:
        """Ensure client exists and belongs strictly to the authenticated agent."""
        client = self._db.get_client_by_id(agent_id=agent_id, client_id=client_id)
        if not client:
            self.record_audit(
                agent_id=agent_id,
                operation=operation,
                target_id=None,
                status="denied",
                decision="deny",
                reason_code="client_not_owned_or_missing",
            )
            raise ResourceNotFoundError("Client record was not found.")
        return client

    def check_communication_consent(
        self,
        agent_id: str,
        client_id: str,
        operation: str = "message_draft",
    ) -> EnvelopeCheckResult:
        """Verify client communication consent before preparing any client outreach draft."""
        consent = self._db.get_client_consent(agent_id=agent_id, client_id=client_id)
        if not consent.get("messaging_consent", False):
            self.record_audit(
                agent_id=agent_id,
                operation=operation,
                target_id=client_id,
                status="refused",
                decision="refuse",
                reason_code="consent_denied",
            )
            return EnvelopeCheckResult(
                allowed=False,
                decision="refuse",
                reason_code="consent_denied",
                message=(
                    f"Refused: Client {client_id} has not granted communication consent for message drafting."
                ),
            )
        return EnvelopeCheckResult(
            allowed=True,
            decision="allow",
            reason_code="consent_granted",
            message="Communication consent verified.",
        )

    def check_voice_and_asr_consent(
        self,
        agent_id: str,
        client_id: Optional[str],
        operation: str = "voice_transcribe",
    ) -> EnvelopeCheckResult:
        """Strictly verify server-side voice recording and third-party ASR consent; fail closed if M4 lacks it."""
        if not client_id:
            # Current M4DatabaseProtocol lacks an agent/workspace voice-ASR consent lookup method.
            self.record_audit(
                agent_id=agent_id,
                operation=operation,
                target_id=None,
                status="refused",
                decision="refuse",
                reason_code="m4_voice_consent_unsupported",
            )
            raise VoiceConsentError(
                "Server-side voice recording and third-party ASR consent cannot be verified without a client_id under the current M4 contract.",
                code="voice_consent_required",
            )

        client = self.verify_client_ownership(
            agent_id=agent_id,
            client_id=client_id,
            operation=operation,
        )
        consent = self._db.get_client_consent(agent_id=agent_id, client_id=client["client_id"])

        # Never treat messaging_consent as equivalent to voice recording or third-party ASR consent.
        has_voice_consent = consent.get("voice_recording_consent") is True
        has_asr_consent = consent.get("third_party_asr_consent") is True
        if not (has_voice_consent and has_asr_consent):
            self.record_audit(
                agent_id=agent_id,
                operation=operation,
                target_id=client["client_id"],
                status="refused",
                decision="refuse",
                reason_code="voice_asr_consent_missing_or_denied",
            )
            raise VoiceConsentError(
                "Voice recording and third-party speech-recognition consent are not verified in M4 for this client.",
                code="voice_consent_required",
            )

        return EnvelopeCheckResult(
            allowed=True,
            decision="allow",
            reason_code="voice_asr_consent_granted",
            message="Voice recording and third-party ASR consent verified.",
        )

    def check_human_approval(
        self,
        agent_id: str,
        client_id: str,
        confirmed: bool,
        operation: str = "create_task",
    ) -> EnvelopeCheckResult:
        """Require explicit human approval before committing side-effecting actions."""
        if not confirmed:
            self.record_audit(
                agent_id=agent_id,
                operation=f"{operation}_preview",
                target_id=client_id,
                status="confirmation_required",
                decision="confirm",
                reason_code="human_approval_required",
            )
            return EnvelopeCheckResult(
                allowed=False,
                decision="confirm",
                reason_code="human_approval_required",
                message="Callback task preview generated. Explicit confirmation is required before saving.",
            )
        return EnvelopeCheckResult(
            allowed=True,
            decision="allow",
            reason_code="human_approved",
            message="Explicit human approval verified.",
        )

    def record_audit(
        self,
        agent_id: str,
        operation: str,
        target_id: Optional[str],
        status: str,
        decision: str,
        reason_code: str,
    ) -> None:
        """Persist non-sensitive audit metadata (never secrets, JWTs, passwords, or raw prompts)."""
        self._db.log_audit(
            agent_id=agent_id,
            action=operation,
            target_id=target_id,
            status=status,
            decision=decision,
            reason_code=reason_code,
        )
