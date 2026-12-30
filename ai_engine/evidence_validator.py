"""Evidence Capsule validation and conflict resolution for FINTRIX AI Engine.

Validates authorised client records supplied by M3/M4, distinguishes
multiple records belonging to one client from multiple distinct clients,
preserves zero-value amounts accurately, formats Evidence Capsule references,
and rejects generated text that alters or invents financial facts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Any, Mapping, Optional, Sequence


class EvidenceStatus(str, Enum):
    """Validation and conflict resolution outcomes."""

    OK = "ok"
    NO_MATCH = "no_match"
    AMBIGUOUS_CLIENTS = "ambiguous_clients"
    MISSING_EVIDENCE = "missing_evidence"
    CONFLICTING_EVIDENCE = "conflicting_evidence"


@dataclass(frozen=True)
class NormalizedSIP:
    """Validated SIP record fields."""

    record_id: str
    amount_inr: Optional[int | float]
    next_due: Optional[str]
    status: Optional[str] = None


@dataclass(frozen=True)
class NormalizedPolicy:
    """Validated insurance policy record fields."""

    record_id: str
    premium_inr: Optional[int | float]
    renewal_date: Optional[str]
    status: Optional[str] = None


@dataclass(frozen=True)
class NormalizedTask:
    """Validated follow-up/task record fields."""

    record_id: str
    due_date: Optional[str]
    note: Optional[str] = None
    status: Optional[str] = None


@dataclass(frozen=True)
class NormalizedClient:
    """Normalized authorised client payload with associated records."""

    client_id: str
    name: str
    town: Optional[str]
    agent_id: Optional[str] = None
    preferred_language: Optional[str] = None
    risk_preference: Optional[str] = None
    contact_consent: Optional[bool] = None
    sips: tuple[NormalizedSIP, ...] = ()
    policies: tuple[NormalizedPolicy, ...] = ()
    tasks: tuple[NormalizedTask, ...] = ()


@dataclass(frozen=True)
class EvidenceValidationResult:
    """Result of conflict resolution and Evidence Capsule validation."""

    status: EvidenceStatus
    client: Optional[NormalizedClient] = None
    disambiguation_choices: tuple[dict[str, str], ...] = ()
    sips: tuple[NormalizedSIP, ...] = ()
    policies: tuple[NormalizedPolicy, ...] = ()
    tasks: tuple[NormalizedTask, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    missing_fields: tuple[str, ...] = ()
    conflict_reason: Optional[str] = None
    verified_numbers: frozenset[str] = field(default_factory=frozenset)
    verified_dates: frozenset[str] = field(default_factory=frozenset)


_ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_DMY_DATE_RE = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b")
_RUPEE_OR_PERCENT_RE = re.compile(
    r"(?:₹|INR|Rs\.?)\s*([0-9][0-9,]*(?:\.[0-9]+)?)"
    r"|([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:rupees|రూపాయలు|रुपये|ரூபாய்)"
    r"|(\d+(?:\.\d+)?)\s*%",
    re.IGNORECASE,
)
_WORDED_AMOUNT_OR_PERCENT_RE = re.compile(
    r"(?:"
    r"\b(?:hundred|thousand|lakh|lac|crore|percent|percentage)\b"
    r"|(?<![\u0900-\u097F\w])(?:सौ|हजार|हज़ार|हजारों|हज़ारों|लाख|लाखों|करोड़|करोड़ों|प्रतिशत)(?![\u0900-\u097F\w])"
    r"|(?<![\u0C00-\u0C7F\w])(?:వంద|వందల|వందలు|వేయి|వేల|వేలు|లక్ష|లక్షల|లక్షలు|కోటి|కోట్ల|కోట్లు|శాతం)(?![\u0C00-\u0C7F\w])"
    r"|(?<![\u0B80-\u0BFF\w])(?:நூறு|ஆயிரம்|லட்சம்|இலட்சம்|கோடி|சதவீதம்|சதவிகிதம்)(?![\u0B80-\u0BFF\w])"
    r")",
    re.IGNORECASE,
)
_STANDALONE_NUMBER_RE = re.compile(r"\b([0-9][0-9,]*(?:\.[0-9]+)?)\b")
_LOCALIZED_DATE_RE = re.compile(
    r"\b(\d{1,2})\s+([A-Za-z\u0B80-\u0BFF\u0C00-\u0C7F\u0900-\u097F]+)\s*,?\s*(\d{4})\b"
)
_MONTH_DAY_YEAR_RE = re.compile(
    r"\b([A-Za-z\u0B80-\u0BFF\u0C00-\u0C7F\u0900-\u097F]+)\s+(\d{1,2})\s*,?\s*(\d{4})\b"
)
_MONTH_LOOKUP: dict[str, int] = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6,
    "july": 7, "jul": 7, "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
    "జనవరి": 1, "ఫిబ్రవరి": 2, "మార్చి": 3, "ఏప్రిల్": 4, "మే": 5, "జూన్": 6,
    "జూలై": 7, "ఆగస్టు": 8, "సెప్టెంబర్": 9, "అక్టోబర్": 10, "నవంబర్": 11, "డిసెంబర్": 12,
    "जनवरी": 1, "फरवरी": 2, "मार्च": 3, "अप्रैल": 4, "मई": 5, "जून": 6,
    "जुलाई": 7, "अगस्त": 8, "सितंबर": 9, "अक्टूबर": 10, "नवंबर": 11, "दिसंबर": 12,
    "ஜனவரி": 1, "பிப்ரவரி": 2, "மார்ச்": 3, "ஏப்ரல்": 4, "மே": 5, "ஜூன்": 6,
    "ஜூலை": 7, "ஆகஸ்ட்": 8, "செப்டம்பர்": 9, "அக்டோபர்": 10, "நவம்பர்": 11, "டிசம்பர்": 12,
}
_INDIC_DIGIT_MAP = str.maketrans(
    "०१२३४५६७८९౦౧౨౩౪౫౬౭౮౯௦௧௨௩௪௫௬௭௮௯",
    "012345678901234567890123456789",
)


def _clean_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped else None
    return str(value).strip() or None


def _parse_amount(value: Any) -> tuple[bool, Optional[int | float]]:
    """Parse a financial amount without treating zero as missing.

    Returns ``(is_valid, parsed_value)``. ``(True, None)`` means absent;
    ``(False, None)`` means corrupted/negative/non-numeric.
    """
    if value is None:
        return True, None
    if isinstance(value, bool):
        return False, None
    if isinstance(value, (int, float)):
        if value < 0:
            return False, None
        return True, int(value) if isinstance(value, float) and value.is_integer() else value
    if isinstance(value, str):
        cleaned = value.strip().replace(",", "")
        if not cleaned:
            return True, None
        try:
            num = float(cleaned)
        except ValueError:
            return False, None
        if num < 0:
            return False, None
        return True, int(num) if num.is_integer() else num
    return False, None


def _parse_iso_date(value: Any) -> tuple[bool, Optional[str]]:
    """Validate an ISO YYYY-MM-DD date string."""
    if value is None:
        return True, None
    if isinstance(value, date):
        return True, value.isoformat()
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return True, None
        try:
            return True, date.fromisoformat(cleaned).isoformat()
        except ValueError:
            return False, None
    return False, None


def format_inr(amount: int | float) -> str:
    """Format an INR amount deterministically using Indian digit grouping."""
    if isinstance(amount, float) and not amount.is_integer():
        whole, frac = f"{amount:.2f}".split(".")
        formatted_whole = _format_indian_int(int(whole))
        return f"₹{formatted_whole}.{frac}"
    return f"₹{_format_indian_int(int(amount))}"


def _format_indian_int(value: int) -> str:
    s = str(value)
    if len(s) <= 3:
        return s
    last3 = s[-3:]
    rest = s[:-3]
    groups = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    return ",".join(reversed(groups)) + "," + last3


def _extract_sips_from_row(row: Mapping[str, Any], client_id: str) -> tuple[list[NormalizedSIP], Optional[str]]:
    """Extract SIP records from nested or flat client match row."""
    raw_sips = row.get("sips")
    if raw_sips is None:
        raw_sips = row.get("sip_records")

    records: list[NormalizedSIP] = []
    if isinstance(raw_sips, Sequence) and not isinstance(raw_sips, (str, bytes)):
        for idx, item in enumerate(raw_sips, start=1):
            if not isinstance(item, Mapping):
                continue
            rec_id = _clean_str(item.get("id") or item.get("sip_id")) or f"{client_id}.sip{idx}"
            raw_amt = item.get("amount_inr") if "amount_inr" in item else item.get("amount", item.get("sip"))
            ok_amt, amt = _parse_amount(raw_amt)
            if not ok_amt:
                return [], f"Invalid SIP amount in record {rec_id}."
            raw_due = item.get("next_due") if "next_due" in item else item.get("sip_due", item.get("due_date"))
            ok_due, due = _parse_iso_date(raw_due)
            if not ok_due:
                return [], f"Invalid SIP due date in record {rec_id}."
            status = _clean_str(item.get("status"))
            records.append(NormalizedSIP(record_id=rec_id, amount_inr=amt, next_due=due, status=status))
        return records, None

    # Support flat README-style SIP fields (e.g. {"id": "C001", "sip": 5000, "sip_due": "2027-01-10"})
    if any(k in row for k in ("sip", "sip_amount", "amount_inr", "sip_due")):
        raw_amt = row.get("amount_inr") if "amount_inr" in row else row.get("sip_amount", row.get("sip"))
        raw_due = row.get("next_due") if "next_due" in row else row.get("sip_due")
        if raw_amt is not None or raw_due is not None:
            rec_id = _clean_str(row.get("sip_id")) or f"{client_id}.sip"
            ok_amt, amt = _parse_amount(raw_amt)
            if not ok_amt:
                return [], f"Invalid SIP amount in record {rec_id}."
            ok_due, due = _parse_iso_date(raw_due)
            if not ok_due:
                return [], f"Invalid SIP due date in record {rec_id}."
            records.append(
                NormalizedSIP(
                    record_id=rec_id,
                    amount_inr=amt,
                    next_due=due,
                    status=_clean_str(row.get("sip_status")),
                )
            )
    return records, None


def _extract_policies_from_row(
    row: Mapping[str, Any], client_id: str
) -> tuple[list[NormalizedPolicy], Optional[str]]:
    """Extract insurance policy records from nested or flat client match row."""
    raw_policies = row.get("policies")
    if raw_policies is None:
        raw_policies = row.get("insurance_policies")

    records: list[NormalizedPolicy] = []
    if isinstance(raw_policies, Sequence) and not isinstance(raw_policies, (str, bytes)):
        for idx, item in enumerate(raw_policies, start=1):
            if not isinstance(item, Mapping):
                continue
            rec_id = _clean_str(item.get("id") or item.get("policy_id")) or f"{client_id}.policy{idx}"
            raw_prem = (
                item.get("premium_inr")
                if "premium_inr" in item
                else item.get("premium", item.get("amount_inr"))
            )
            ok_prem, prem = _parse_amount(raw_prem)
            if not ok_prem:
                return [], f"Invalid policy premium in record {rec_id}."
            raw_ren = (
                item.get("renewal_date")
                if "renewal_date" in item
                else item.get("due_date", item.get("policy_due"))
            )
            ok_ren, ren = _parse_iso_date(raw_ren)
            if not ok_ren:
                return [], f"Invalid policy renewal date in record {rec_id}."
            status = _clean_str(item.get("status"))
            records.append(
                NormalizedPolicy(
                    record_id=rec_id,
                    premium_inr=prem,
                    renewal_date=ren,
                    status=status,
                )
            )
        return records, None

    if any(k in row for k in ("premium_inr", "premium", "renewal_date", "policy_id")):
        raw_prem = row.get("premium_inr") if "premium_inr" in row else row.get("premium")
        raw_ren = row.get("renewal_date")
        if raw_prem is not None or raw_ren is not None:
            rec_id = _clean_str(row.get("policy_id")) or f"{client_id}.policy"
            ok_prem, prem = _parse_amount(raw_prem)
            if not ok_prem:
                return [], f"Invalid policy premium in record {rec_id}."
            ok_ren, ren = _parse_iso_date(raw_ren)
            if not ok_ren:
                return [], f"Invalid policy renewal date in record {rec_id}."
            records.append(
                NormalizedPolicy(
                    record_id=rec_id,
                    premium_inr=prem,
                    renewal_date=ren,
                    status=_clean_str(row.get("policy_status")),
                )
            )
    return records, None


def _extract_tasks_from_row(row: Mapping[str, Any], client_id: str) -> tuple[list[NormalizedTask], Optional[str]]:
    raw_tasks = row.get("tasks")
    if raw_tasks is None:
        raw_tasks = row.get("followups")
    records: list[NormalizedTask] = []
    if isinstance(raw_tasks, Sequence) and not isinstance(raw_tasks, (str, bytes)):
        for idx, item in enumerate(raw_tasks, start=1):
            if not isinstance(item, Mapping):
                continue
            rec_id = _clean_str(item.get("id") or item.get("task_id")) or f"{client_id}.task{idx}"
            ok_due, due = _parse_iso_date(item.get("due_date") or item.get("due"))
            if not ok_due:
                return [], f"Invalid task due date in record {rec_id}."
            records.append(
                NormalizedTask(
                    record_id=rec_id,
                    due_date=due,
                    note=_clean_str(item.get("note")),
                    status=_clean_str(item.get("status")),
                )
            )
    return records, None


def _merge_records_by_client(
    matches: Sequence[Mapping[str, Any]],
) -> tuple[list[NormalizedClient], Optional[str]]:
    """Group match rows by ``client_id`` so one client's rows merge cleanly."""
    grouped: dict[str, dict[str, Any]] = {}
    order: list[str] = []

    for idx, row in enumerate(matches):
        client_id = _clean_str(row.get("id") or row.get("client_id")) or f"__row_{idx}"
        name = _clean_str(row.get("name") or row.get("client_name"))
        if not name:
            return [], "Client record is missing required name field."
        town = _clean_str(row.get("town"))
        agent_id = _clean_str(row.get("agent_id"))
        pref_lang = _clean_str(row.get("preferred_language"))
        risk = _clean_str(row.get("risk_preference") or row.get("risk"))
        consent_raw = row.get("contact_consent")
        consent = consent_raw if isinstance(consent_raw, bool) else None

        sips, sip_err = _extract_sips_from_row(row, client_id)
        if sip_err:
            return [], sip_err
        policies, pol_err = _extract_policies_from_row(row, client_id)
        if pol_err:
            return [], pol_err
        tasks, task_err = _extract_tasks_from_row(row, client_id)
        if task_err:
            return [], task_err

        if client_id not in grouped:
            order.append(client_id)
            grouped[client_id] = {
                "client_id": client_id,
                "name": name,
                "town": town,
                "agent_id": agent_id,
                "preferred_language": pref_lang,
                "risk_preference": risk,
                "contact_consent": consent,
                "sips": {},
                "policies": {},
                "tasks": {},
            }
        else:
            existing = grouped[client_id]
            if existing["name"] != name or (
                existing["town"] and town and existing["town"].lower() != town.lower()
            ):
                return [], f"Conflicting profile fields for client {client_id}."

        bucket = grouped[client_id]
        for sip in sips:
            if sip.record_id in bucket["sips"] and bucket["sips"][sip.record_id] != sip:
                return [], f"Conflicting SIP values for record {sip.record_id}."
            bucket["sips"][sip.record_id] = sip
        for pol in policies:
            if pol.record_id in bucket["policies"] and bucket["policies"][pol.record_id] != pol:
                return [], f"Conflicting policy values for record {pol.record_id}."
            bucket["policies"][pol.record_id] = pol
        for task in tasks:
            bucket["tasks"][task.record_id] = task

    clients = [
        NormalizedClient(
            client_id=grouped[cid]["client_id"],
            name=grouped[cid]["name"],
            town=grouped[cid]["town"],
            agent_id=grouped[cid]["agent_id"],
            preferred_language=grouped[cid]["preferred_language"],
            risk_preference=grouped[cid]["risk_preference"],
            contact_consent=grouped[cid]["contact_consent"],
            sips=tuple(grouped[cid]["sips"].values()),
            policies=tuple(grouped[cid]["policies"].values()),
            tasks=tuple(grouped[cid]["tasks"].values()),
        )
        for cid in order
    ]
    return clients, None


def _collect_verified_tokens(
    sips: Sequence[NormalizedSIP],
    policies: Sequence[NormalizedPolicy],
    tasks: Sequence[NormalizedTask],
) -> tuple[frozenset[str], frozenset[str]]:
    numbers: set[str] = set()
    dates: set[str] = set()

    for sip in sips:
        if sip.amount_inr is not None:
            numbers.add(_normalize_decimal_str(sip.amount_inr))
        if sip.next_due is not None:
            dates.add(sip.next_due)
    for pol in policies:
        if pol.premium_inr is not None:
            numbers.add(_normalize_decimal_str(pol.premium_inr))
        if pol.renewal_date is not None:
            dates.add(pol.renewal_date)
    for task in tasks:
        if task.due_date is not None:
            dates.add(task.due_date)

    return frozenset(numbers), frozenset(dates)


def validate_and_resolve_evidence(
    intent_name: str,
    matches: Sequence[Mapping[str, Any]],
    *,
    requested_town: Optional[str] = None,
) -> EvidenceValidationResult:
    """Resolve client ambiguity and validate Evidence Capsule fields."""
    if not matches:
        return EvidenceValidationResult(status=EvidenceStatus.NO_MATCH)

    clients, merge_err = _merge_records_by_client(matches)
    if merge_err:
        return EvidenceValidationResult(
            status=EvidenceStatus.CONFLICTING_EVIDENCE,
            conflict_reason=merge_err,
        )

    if not clients:
        return EvidenceValidationResult(status=EvidenceStatus.NO_MATCH)

    # Exact case-insensitive town disambiguation (never fuzzy matching).
    if len(clients) > 1 and requested_town:
        town_norm = requested_town.strip().lower()
        town_filtered = [
            c for c in clients if c.town and c.town.strip().lower() == town_norm
        ]
        if town_filtered:
            clients = town_filtered

    if len(clients) > 1:
        choices = tuple(
            {
                "client_id": c.client_id,
                "name": c.name,
                "town": c.town or "",
            }
            for c in clients
        )
        return EvidenceValidationResult(
            status=EvidenceStatus.AMBIGUOUS_CLIENTS,
            disambiguation_choices=choices,
        )

    client = clients[0]

    if intent_name == "get_sip_details":
        if not client.sips:
            return EvidenceValidationResult(
                status=EvidenceStatus.MISSING_EVIDENCE,
                client=client,
                missing_fields=("sip_records",),
            )
        evidence_refs: list[str] = []
        missing: list[str] = []
        valid_sips: list[NormalizedSIP] = []
        for sip in client.sips:
            if sip.amount_inr is None and sip.next_due is None:
                missing.append(f"{sip.record_id}.amount_inr")
                continue
            valid_sips.append(sip)
            if sip.amount_inr is not None:
                evidence_refs.append(f"{sip.record_id}.amount_inr")
            else:
                missing.append(f"{sip.record_id}.amount_inr")
            if sip.next_due is not None:
                evidence_refs.append(f"{sip.record_id}.next_due")
            if sip.status is not None:
                evidence_refs.append(f"{sip.record_id}.status")
        if not valid_sips:
            return EvidenceValidationResult(
                status=EvidenceStatus.MISSING_EVIDENCE,
                client=client,
                missing_fields=tuple(missing) or ("sip_records",),
            )
        nums, dts = _collect_verified_tokens(valid_sips, (), ())
        return EvidenceValidationResult(
            status=EvidenceStatus.OK,
            client=client,
            sips=tuple(valid_sips),
            evidence_refs=tuple(evidence_refs),
            missing_fields=tuple(missing),
            verified_numbers=nums,
            verified_dates=dts,
        )

    if intent_name == "get_policy_details":
        if not client.policies:
            return EvidenceValidationResult(
                status=EvidenceStatus.MISSING_EVIDENCE,
                client=client,
                missing_fields=("policies",),
            )
        evidence_refs = []
        missing = []
        valid_policies: list[NormalizedPolicy] = []
        for pol in client.policies:
            if pol.premium_inr is None and pol.renewal_date is None:
                missing.append(f"{pol.record_id}.premium_inr")
                continue
            valid_policies.append(pol)
            if pol.premium_inr is not None:
                evidence_refs.append(f"{pol.record_id}.premium_inr")
            else:
                missing.append(f"{pol.record_id}.premium_inr")
            if pol.renewal_date is not None:
                evidence_refs.append(f"{pol.record_id}.renewal_date")
            if pol.status is not None:
                evidence_refs.append(f"{pol.record_id}.status")
        if not valid_policies:
            return EvidenceValidationResult(
                status=EvidenceStatus.MISSING_EVIDENCE,
                client=client,
                missing_fields=tuple(missing) or ("policies",),
            )
        nums, dts = _collect_verified_tokens((), valid_policies, ())
        return EvidenceValidationResult(
            status=EvidenceStatus.OK,
            client=client,
            policies=tuple(valid_policies),
            evidence_refs=tuple(evidence_refs),
            missing_fields=tuple(missing),
            verified_numbers=nums,
            verified_dates=dts,
        )

    # get_client_summary, draft_message, create_followup, unknown
    evidence_refs = [f"{client.client_id}.name"]
    if client.town:
        evidence_refs.append(f"{client.client_id}.town")
    for sip in client.sips:
        if sip.amount_inr is not None:
            evidence_refs.append(f"{sip.record_id}.amount_inr")
        if sip.next_due is not None:
            evidence_refs.append(f"{sip.record_id}.next_due")
    for pol in client.policies:
        if pol.premium_inr is not None:
            evidence_refs.append(f"{pol.record_id}.premium_inr")
        if pol.renewal_date is not None:
            evidence_refs.append(f"{pol.record_id}.renewal_date")

    nums, dts = _collect_verified_tokens(client.sips, client.policies, client.tasks)
    return EvidenceValidationResult(
        status=EvidenceStatus.OK,
        client=client,
        sips=client.sips,
        policies=client.policies,
        tasks=client.tasks,
        evidence_refs=tuple(evidence_refs),
        verified_numbers=nums,
        verified_dates=dts,
    )


def _normalize_decimal_str(value: int | float | str) -> str:
    """Normalize numeric amounts canonically without rounding or truncating paise."""
    try:
        dec = Decimal(str(value).replace(",", "").strip())
    except InvalidOperation:
        return str(value)
    if dec == 0:
        return "0"
    normalized = format(dec.normalize(), "f")
    if "." in normalized:
        normalized = normalized.rstrip("0").rstrip(".")
    return normalized


def verify_response_against_evidence(
    text: str,
    evidence_result: EvidenceValidationResult,
) -> bool:
    """Verify generated text introduces no unverified amounts, words, numbers, or dates."""
    if not text or not text.strip():
        return False

    normalized_text = text.translate(_INDIC_DIGIT_MAP)

    if _WORDED_AMOUNT_OR_PERCENT_RE.search(normalized_text):
        return False

    for match in _RUPEE_OR_PERCENT_RE.finditer(normalized_text):
        rupee_prefix, rupee_suffix, pct_raw = match.groups()
        if pct_raw is not None:
            return False
        rupee_raw = rupee_prefix if rupee_prefix is not None else rupee_suffix
        if rupee_raw is not None:
            normalized = _normalize_decimal_str(rupee_raw)
            if normalized not in evidence_result.verified_numbers:
                return False

    for iso_match in _ISO_DATE_RE.finditer(normalized_text):
        if iso_match.group(1) not in evidence_result.verified_dates:
            return False

    for dmy_match in _DMY_DATE_RE.finditer(normalized_text):
        first_s, second_s, year_s = dmy_match.groups()
        candidates = set()
        for d_val, m_val in ((int(first_s), int(second_s)), (int(second_s), int(first_s))):
            try:
                candidates.add(date(int(year_s), m_val, d_val).isoformat())
            except ValueError:
                pass
        if not (candidates & evidence_result.verified_dates):
            return False

    for loc_match in _LOCALIZED_DATE_RE.finditer(normalized_text):
        day_str, month_word, year_str = loc_match.groups()
        month_num = _MONTH_LOOKUP.get(month_word.lower())
        if month_num is None:
            continue
        try:
            iso_candidate = date(int(year_str), month_num, int(day_str)).isoformat()
        except ValueError:
            return False
        if iso_candidate not in evidence_result.verified_dates:
            return False

    for mdy_match in _MONTH_DAY_YEAR_RE.finditer(normalized_text):
        month_word, day_str, year_str = mdy_match.groups()
        month_num = _MONTH_LOOKUP.get(month_word.lower())
        if month_num is None:
            continue
        try:
            iso_candidate = date(int(year_str), month_num, int(day_str)).isoformat()
        except ValueError:
            return False
        if iso_candidate not in evidence_result.verified_dates:
            return False

    verified_years = {d[:4] for d in evidence_result.verified_dates}
    for num_match in _STANDALONE_NUMBER_RE.finditer(normalized_text):
        raw_num = _normalize_decimal_str(num_match.group(1))
        try:
            numeric_val = float(raw_num)
        except ValueError:
            continue
        if numeric_val >= 100 and raw_num not in evidence_result.verified_numbers and raw_num not in verified_years:
            return False

    return True
