"""Multilingual explicit date extraction for FINTRIX callback commitments.

Extracts ISO ``YYYY-MM-DD`` dates from English, Telugu, Hindi, and Tamil text
(including ``Month DD, YYYY``, ``DD Month YYYY``, ``YYYY Month DD``,
``DD/MM/YYYY``, ``DD-MM-YYYY``, ``YYYY-MM-DD``, and Indic digits), while
distinguishing an explicit callback date from a mentioned policy renewal or
SIP due date when multiple dates appear in one request.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Optional

_INDIC_DIGIT_MAP = str.maketrans(
    "०१२३४५६७८९౦౧౨౩౪౫౬౭౮౯௦௧௨௩௪௫௬௭௮௯",
    "012345678901234567890123456789",
)

_MONTH_LOOKUP: dict[str, int] = {
    # English
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6,
    "july": 7, "jul": 7, "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
    # Telugu
    "జనవరి": 1, "ఫిబ్రవరి": 2, "మార్చి": 3, "ఏప్రిల్": 4, "మే": 5, "జూన్": 6,
    "జూలై": 7, "ఆగస్టు": 8, "సెప్టెంబర్": 9, "సెప్టెంబరు": 9, "అక్టోబర్": 10,
    "అక్టోబరు": 10, "నవంబర్": 11, "నవంబరు": 11, "డిసెంబర్": 12, "డిసెంబరు": 12,
    # Hindi
    "जनवरी": 1, "फरवरी": 2, "मार्च": 3, "अप्रैल": 4, "मई": 5, "जून": 6,
    "जुलाई": 7, "अगस्त": 8, "सितंबर": 9, "सितम्बर": 9, "अक्टूबर": 10,
    "अक्तूबर": 10, "नवंबर": 11, "नवम्बर": 11, "दिसंबर": 12, "दिसम्बर": 12,
    # Tamil
    "ஜனவரி": 1, "பிப்ரவரி": 2, "மார்ச்": 3, "ஏப்ரல்": 4, "மே": 5, "ஜூன்": 6,
    "ஜூலை": 7, "ஆகஸ்ட்": 8, "செப்டம்பர்": 9, "அக்டோபர்": 10, "நவம்பர்": 11, "டிசம்பர்": 12,
}

_SCRIPT_WORD = r"[A-Za-z\u0900-\u097F\u0B80-\u0BFF\u0C00-\u0C7F]+"

_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)")
_DMY_DATE_RE = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})(?!\d)")
_MONTH_DAY_YEAR_RE = re.compile(
    rf"(?<![A-Za-z\u0900-\u097F\u0B80-\u0BFF\u0C00-\u0C7F])({_SCRIPT_WORD})\s+(\d{{1,2}})(?:st|nd|rd|th)?\s*,?\s*(\d{{4}})(?!\d)",
    re.IGNORECASE,
)
_DAY_MONTH_YEAR_RE = re.compile(
    rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_SCRIPT_WORD})\s*,?\s*(\d{{4}})(?!\d)",
    re.IGNORECASE,
)
_YEAR_MONTH_DAY_RE = re.compile(
    rf"\b(\d{{4}})\s+({_SCRIPT_WORD})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?!\d)",
    re.IGNORECASE,
)

_CALLBACK_CONTEXT_RE = re.compile(
    r"(?:"
    r"\b(?:remind|call|callback|call\s*back|follow[- ]?up|schedule)\b"
    r"|గుర్తు|కాల్|ఫాలో"
    r"|याद|कॉल|फॉलो"
    r"|நினைவூட்ட|அழை|கால்பேக்|பின்தொடர்"
    r")",
    re.IGNORECASE,
)

_RENEWAL_CONTEXT_RE = re.compile(
    r"(?:"
    r"\b(?:renew|renewal|expiry|expires|maturity|instalment|installment)\b"
    r"|పునరుద్ధరణ|గడువు"
    r"|नवीनीकरण|रिन्यू"
    r"|புதுப்பித்தல்"
    r")",
    re.IGNORECASE,
)


def _safe_iso_date(year_s: str, month_num: int, day_s: str) -> Optional[str]:
    try:
        return date(int(year_s), month_num, int(day_s)).isoformat()
    except ValueError:
        return None


def extract_all_explicit_dates(text: Optional[str]) -> list[tuple[int, str]]:
    """Return ``(start_offset, iso_date)`` pairs for all explicit dates in ``text``."""
    if not text or not isinstance(text, str):
        return []
    normalized = text.translate(_INDIC_DIGIT_MAP)
    candidates: list[tuple[int, str]] = []

    for match in _ISO_DATE_RE.finditer(normalized):
        iso = _safe_iso_date(match.group(1), int(match.group(2)), match.group(3))
        if iso:
            candidates.append((match.start(), iso))

    for match in _DMY_DATE_RE.finditer(normalized):
        d_s, m_s, y_s = match.groups()
        iso = _safe_iso_date(y_s, int(m_s), d_s)
        if iso:
            candidates.append((match.start(), iso))

    for match in _MONTH_DAY_YEAR_RE.finditer(normalized):
        month_word, day_s, year_s = match.groups()
        month_num = _MONTH_LOOKUP.get(month_word.lower())
        if month_num:
            iso = _safe_iso_date(year_s, month_num, day_s)
            if iso:
                candidates.append((match.start(), iso))

    for match in _DAY_MONTH_YEAR_RE.finditer(normalized):
        day_s, month_word, year_s = match.groups()
        month_num = _MONTH_LOOKUP.get(month_word.lower())
        if month_num:
            iso = _safe_iso_date(year_s, month_num, day_s)
            if iso:
                candidates.append((match.start(), iso))

    for match in _YEAR_MONTH_DAY_RE.finditer(normalized):
        year_s, month_word, day_s = match.groups()
        month_num = _MONTH_LOOKUP.get(month_word.lower())
        if month_num:
            iso = _safe_iso_date(year_s, month_num, day_s)
            if iso:
                candidates.append((match.start(), iso))

    # Deduplicate overlapping spans preserving earliest occurrence order.
    candidates.sort(key=lambda item: item[0])
    seen_dates: set[str] = set()
    unique: list[tuple[int, str]] = []
    for pos, iso in candidates:
        if iso not in seen_dates:
            seen_dates.add(iso)
            unique.append((pos, iso))
    return unique


def extract_callback_due_date(text: Optional[str]) -> Optional[str]:
    """Extract the most likely explicit callback date from a multilingual prompt."""
    if not text or not isinstance(text, str):
        return None
    normalized = text.translate(_INDIC_DIGIT_MAP)
    dates = extract_all_explicit_dates(normalized)
    if not dates:
        return None
    if len(dates) == 1:
        pos, iso = dates[0]
        # Even with one date, ensure it isn't exclusively tied to a renewal date unless
        # callback verbs precede it.
        window = normalized[max(0, pos - 40):pos]
        if _RENEWAL_CONTEXT_RE.search(window) and not _CALLBACK_CONTEXT_RE.search(window):
            return None
        return iso

    best_iso: Optional[str] = None
    best_score = -999
    for pos, iso in dates:
        window = normalized[max(0, pos - 45):pos]
        score = 0
        if _CALLBACK_CONTEXT_RE.search(window):
            score += 2
        if _RENEWAL_CONTEXT_RE.search(window):
            score -= 3
        if score > best_score:
            best_score = score
            best_iso = iso
    return best_iso
