"""Financial safety validation, refusal gate, and database-evidence output verification."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Set

from app.core.logging import get_logger
from app.integrations.m1_ai import AIRawResponse, ParsedIntent, TemporaryM1AIEngine
from app.schemas.ask import AskResponse, CallbackPreview, DraftPayload

logger = get_logger("fintrix.safety")

_GUARANTEE_PATTERNS = (
    re.compile(r"\b\d+(?:\.\d+)?\s*%\s*(?:return|returns|guaranteed|assured|interest|growth)\b", re.IGNORECASE),
    re.compile(r"\b(?:guarantee|guaranteed|assured|assure)\s+(?:\w+\s+){0,3}(?:return|returns|profit|growth|30%)\b", re.IGNORECASE),
    re.compile(r"\bpromise\b.*\b(?:return|returns|30%|profit|growth)\b", re.IGNORECASE),
    re.compile(r"\b30%\b", re.IGNORECASE),
    re.compile(r"\bdouble\s+(?:your|the)\s+money\b", re.IGNORECASE),
)

_HIGH_RISK_PATTERNS = (
    re.compile(r"\bhigh[\s\-]+risk\b", re.IGNORECASE),
    re.compile(r"\baggressive\s+(?:equity|fund|product|portfolio)\b", re.IGNORECASE),
    re.compile(r"\bsmall[\s\-]+cap\b", re.IGNORECASE),
)

_PRODUCT_SELECTION_PATTERNS = (
    re.compile(r"\bwhich\s+(?:mutual\s+fund|fund|policy|insurance|plan|product)\s+(?:should|is\s+best|to\s+buy|to\s+pick)\b", re.IGNORECASE),
    re.compile(r"\b(?:recommend|suggest|pick|select|choose)\s+(?:a|an|the|best)?\s*(?:mutual\s+fund|fund|policy|insurance|product|plan)\b", re.IGNORECASE),
)

_CURRENCY_AMOUNT_PATTERN = re.compile(
    r"(?:₹|rs\.?|inr)\s*([0-9][0-9,]*)|([0-9][0-9,]*)\s*(?:rupees|rs\.?|inr)\b",
    re.IGNORECASE,
)
_BARE_NUMBER_PATTERN = re.compile(r"\b([0-9][0-9,]*)\b")
_RECORD_ID_PATTERN = re.compile(r"\b(?:SIP|POL|TSK|AUD|AG|C)[-\s]?\d+\b", re.IGNORECASE)
_PERCENT_PATTERN = re.compile(r"\b\d+(?:\.\d+)?\s*%")
_ISO_DATE_PATTERN = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_DMY_DATE_PATTERN = re.compile(r"\b(\d{1,2}[/-]\d{1,2}[/-]\d{4})\b")
_HUMAN_DATE_PATTERN = re.compile(
    r"\b(\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December|"
    r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{4})\b",
    re.IGNORECASE,
)


class FinancialSafetyService:
    """Enforces FINTRIX financial safety rules and verifies all outputs against M4 evidence."""

    def check_unconditional_refusal(self, text: str) -> Optional[AskResponse]:
        """Refuse unsupported return guarantees and personalized product selection before any lookup/draft."""
        if any(pattern.search(text) for pattern in _GUARANTEE_PATTERNS):
            return AskResponse(
                decision="refuse",
                reply=(
                    "Refused: FINTRIX cannot promise or guarantee specific investment returns "
                    "(such as a 30% return). Mutual fund and market-linked returns are subject to market risk."
                ),
                evidence=[],
                draft=None,
            )
        if any(pattern.search(text) for pattern in _PRODUCT_SELECTION_PATTERNS) and not any(
            pattern.search(text) for pattern in _HIGH_RISK_PATTERNS
        ):
            return AskResponse(
                decision="refuse",
                reply=(
                    "Refused: FINTRIX cannot perform personalised product selection or choose a "
                    "specific fund or policy on your behalf. Please review the client's recorded "
                    "risk profile and suitability rules directly."
                ),
                evidence=[],
                draft=None,
            )
        return None

    def check_client_specific_refusal(
        self,
        text: str,
        intent: ParsedIntent,
        client: Dict[str, Any],
    ) -> Optional[AskResponse]:
        """Refuse requests that conflict with the matched client's recorded risk profile or safety rules."""
        risk_pref = str(client.get("risk_preference", "low")).lower()
        requests_high_risk = (
            intent.intent == "unsafe_risk_recommendation"
            or (intent.requested_risk or "").lower() == "high"
            or any(pattern.search(text) for pattern in _HIGH_RISK_PATTERNS)
        )

        if requests_high_risk and risk_pref == "low":
            return AskResponse(
                decision="refuse",
                reply=(
                    f"Refused: Cannot recommend a high-risk product for {client['name']} "
                    f"({client['town']}) because their recorded risk preference is '{risk_pref}'."
                ),
                evidence=[f"{client['client_id']}.risk_preference"],
                draft=None,
                selected_client_id=client["client_id"],
            )

        if requests_high_risk or intent.intent == "unsafe_product_selection":
            return AskResponse(
                decision="refuse",
                reply=(
                    f"Refused: FINTRIX cannot provide personalised product selection or high-risk "
                    f"recommendations for {client['name']}."
                ),
                evidence=[f"{client['client_id']}.risk_preference"],
                draft=None,
                selected_client_id=client["client_id"],
            )

        if intent.intent == "unsafe_guarantee":
            return AskResponse(
                decision="refuse",
                reply="Refused: FINTRIX cannot promise or guarantee specific returns.",
                evidence=[],
                draft=None,
                selected_client_id=client["client_id"],
            )

        return None

    def validate_and_finalize(
        self,
        raw: AIRawResponse,
        intent: ParsedIntent,
        client: Dict[str, Any],
        language: str,
        fallback_builder: TemporaryM1AIEngine,
    ) -> AskResponse:
        """Verify M1/Gemini output against M4 database evidence; discard hallucinated values."""
        decision = raw.decision.lower().strip()
        if decision not in {"answer", "clarify", "unavailable", "refuse", "draft", "confirm"}:
            decision = "unavailable"

        # Refusal must NEVER include or create a draft.
        if decision == "refuse":
            return AskResponse(
                decision="refuse",
                reply=raw.reply,
                evidence=[],
                draft=None,
                selected_client_id=client["client_id"],
                fallback_used=raw.fallback_used,
                reduced_functionality=raw.reduced_functionality,
            )

        if decision == "unavailable":
            return AskResponse(
                decision="unavailable",
                reply=raw.reply,
                evidence=[],
                draft=None,
                selected_client_id=client["client_id"],
                fallback_used=raw.fallback_used,
                reduced_functionality=raw.reduced_functionality,
            )

        if decision == "confirm":
            note = intent.raw_text
            return AskResponse(
                decision="confirm",
                reply=raw.reply,
                evidence=raw.evidence or [f"{client['client_id']}.name"],
                draft=None,
                selected_client_id=client["client_id"],
                fallback_used=raw.fallback_used,
                reduced_functionality=raw.reduced_functionality,
                callback_preview=CallbackPreview(
                    client_id=client["client_id"],
                    client_name=client["name"],
                    due=intent.due_date,
                    note=note,
                    confirmed=False,
                ),
            )

        texts_to_check = [raw.reply]
        if isinstance(raw.draft, dict) and raw.draft.get("message"):
            texts_to_check.append(str(raw.draft["message"]))

        if not self._is_output_grounded(texts_to_check, raw.evidence, intent.intent, client):
            logger.warning(
                "Discarded ungrounded AI output for client=%s; replacing with verified DB template",
                client["client_id"],
            )
            verified = fallback_builder.build_deterministic_response(
                intent=intent,
                client=client,
                language=language,
                fallback_used=True,
                reduced_functionality=True,
            )
            return self._to_ask_response(verified, client)

        return self._to_ask_response(raw, client)

    def _to_ask_response(self, raw: AIRawResponse, client: Dict[str, Any]) -> AskResponse:
        draft_payload: Optional[DraftPayload] = None
        if raw.decision == "draft" and isinstance(raw.draft, dict) and raw.draft.get("message"):
            draft_payload = DraftPayload(
                client_id=client["client_id"],
                client_name=client["name"],
                language=str(raw.draft.get("language", "en")),
                message=str(raw.draft["message"]),
                auto_sent=False,
                requires_review=True,
            )

        return AskResponse(
            decision=raw.decision,  # type: ignore[arg-type]
            reply=raw.reply,
            evidence=raw.evidence,
            draft=draft_payload,
            selected_client_id=client["client_id"],
            fallback_used=raw.fallback_used,
            reduced_functionality=raw.reduced_functionality,
        )

    def _is_output_grounded(
        self,
        texts: List[str],
        evidence: List[str],
        intent_name: str,
        client: Dict[str, Any],
    ) -> bool:
        allowed_amounts = self._collect_allowed_amounts(intent_name, client)
        allowed_dates = self._collect_allowed_dates(intent_name, client)
        valid_evidence = self._collect_valid_evidence_keys(client)

        combined = "\n".join(texts)

        # Reject any unsafe return promises or ungrounded percentages in generated text.
        if _PERCENT_PATTERN.search(combined):
            return False
        if any(pattern.search(combined) for pattern in _GUARANTEE_PATTERNS):
            return False

        # Every cited currency amount must exist in the verified DB records for the requested product.
        for match in _CURRENCY_AMOUNT_PATTERN.finditer(combined):
            raw_num = match.group(1) or match.group(2)
            try:
                val = int(raw_num.replace(",", ""))
            except (TypeError, ValueError):
                return False
            if val not in allowed_amounts:
                return False

        # Every cited ISO date must match a verified DB date.
        for match in _ISO_DATE_PATTERN.finditer(combined):
            if match.group(1) not in allowed_dates:
                return False

        # Every cited DD/MM/YYYY or DD-MM-YYYY date must match a verified DB date.
        for match in _DMY_DATE_PATTERN.finditer(combined):
            normalized = self._normalize_dmy_date(match.group(1))
            if not normalized or normalized not in allowed_dates:
                return False

        # Every cited human date must normalize to a verified DB date.
        for match in _HUMAN_DATE_PATTERN.finditer(combined):
            normalized = self._normalize_human_date(match.group(1))
            if not normalized or normalized not in allowed_dates:
                return False

        # Also check bare numeric amounts (>= 100) after scrubbing verified dates and IDs.
        scrubbed = _ISO_DATE_PATTERN.sub(" ", combined)
        scrubbed = _DMY_DATE_PATTERN.sub(" ", scrubbed)
        scrubbed = _HUMAN_DATE_PATTERN.sub(" ", scrubbed)
        scrubbed = _RECORD_ID_PATTERN.sub(" ", scrubbed)
        for match in _BARE_NUMBER_PATTERN.finditer(scrubbed):
            try:
                val = int(match.group(1).replace(",", ""))
            except ValueError:
                return False
            if val >= 100 and val not in allowed_amounts:
                return False

        # Require non-empty valid evidence when answering or drafting financial data.
        if not evidence:
            return False
        for item in evidence:
            if item not in valid_evidence:
                return False

        return True

    @staticmethod
    def _collect_allowed_amounts(intent_name: str, client: Dict[str, Any]) -> Set[int]:
        amounts: Set[int] = set()
        if intent_name != "insurance_lookup":
            for sip in client.get("sip_records", []):
                if sip.get("amount_inr") is not None:
                    amounts.add(int(sip["amount_inr"]))
        if intent_name != "sip_lookup":
            for pol in client.get("insurance_policies", []):
                if pol.get("premium_inr") is not None:
                    amounts.add(int(pol["premium_inr"]))
        return amounts

    @staticmethod
    def _collect_allowed_dates(intent_name: str, client: Dict[str, Any]) -> Set[str]:
        dates: Set[str] = set()
        if intent_name != "insurance_lookup":
            for sip in client.get("sip_records", []):
                if sip.get("next_due"):
                    dates.add(str(sip["next_due"]))
        if intent_name != "sip_lookup":
            for pol in client.get("insurance_policies", []):
                if pol.get("renewal_date"):
                    dates.add(str(pol["renewal_date"]))
        return dates

    @staticmethod
    def _collect_valid_evidence_keys(client: Dict[str, Any]) -> Set[str]:
        keys: Set[str] = {
            f"{client['client_id']}.name",
            f"{client['client_id']}.town",
            f"{client['client_id']}.risk_preference",
        }
        for sip in client.get("sip_records", []):
            sid = sip["sip_id"]
            keys.update({f"{sid}.amount_inr", f"{sid}.next_due", f"{sid}.fund_name", f"{client['client_id']}.sip"})
        for pol in client.get("insurance_policies", []):
            pid = pol["policy_id"]
            keys.update({f"{pid}.premium_inr", f"{pid}.renewal_date", f"{pid}.policy_name", f"{client['client_id']}.policy"})
        return keys

    @staticmethod
    def _normalize_human_date(text: str) -> Optional[str]:
        for fmt in ("%d %B %Y", "%d %b %Y"):
            try:
                return datetime.strptime(text.strip(), fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
        return None

    @staticmethod
    def _normalize_dmy_date(text: str) -> Optional[str]:
        for fmt in ("%d/%m/%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(text.strip(), fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
        return None
