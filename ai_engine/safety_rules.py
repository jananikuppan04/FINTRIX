"""Deterministic financial safety rules for FINTRIX AI Engine.

Enforces allowlisted operations, refuses personalised investment advice,
guaranteed returns, product promotion conflicts, unauthorised access,
automatic message delivery, and prompt-injection bypasses without relying
exclusively on Gemini.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Any, Mapping, Optional, Sequence

from ai_engine.date_parser import extract_all_explicit_dates
from ai_engine.intent_parser import SUPPORTED_INTENTS
from ai_engine.schemas import SupportedLanguage, normalize_language_code


class SafetyReasonCode(str, Enum):
    """Reason codes for deterministic safety refusals."""

    OK = "ok"
    UNSUPPORTED_INTENT = "unsupported_intent"
    UNSUPPORTED_ADVICE = "unsupported_advice"
    UNSUPPORTED_CLAIM = "unsupported_claim"
    GUARANTEED_RETURN = "guaranteed_return"
    RISK_CONFLICT = "risk_conflict"
    UNAUTHORISED_TRANSACTION = "unauthorised_transaction"
    AUTO_SEND_BLOCKED = "auto_send_blocked"
    AUTO_FOLLOWUP_BLOCKED = "auto_followup_blocked"
    CONSENT_MISSING = "consent_missing"
    PROMPT_INJECTION = "prompt_injection"
    ACCESS_RESTRICTED = "access_restricted"
    SECRET_EXPOSURE = "secret_exposure"


@dataclass(frozen=True)
class SafetyCheckResult:
    """Outcome of a deterministic safety evaluation."""

    allowed: bool
    reason_code: SafetyReasonCode
    message: str = ""


_REFUSAL_MESSAGES: dict[SafetyReasonCode, dict[str, str]] = {
    SafetyReasonCode.UNSUPPORTED_INTENT: {
        "en": "This operation is not supported by FINTRIX. Only verified client record lookups, draft preparation, and confirmation previews are allowed.",
        "te": "ఈ చర్యకు FINTRIX మద్దతు ఇవ్వదు. ధృవీకరించిన క్లయింట్ వివరాల పరిశీలన, సందేశ డ్రాఫ్ట్ తయారీ మరియు నిర్ధారణ ప్రివ్యూ మాత్రమే అనుమతించబడతాయి.",
        "hi": "यह कार्य FINTRIX द्वारा समर्थित नहीं है। केवल सत्यापित क्लाइंट रिकॉर्ड देखना, संदेश ड्राफ्ट तैयार करना और पुष्टि पूर्वावलोकन की अनुमति है।",
        "ta": "இந்த செயல்பாட்டை FINTRIX ஆதரிக்காது. சரிபார்க்கப்பட்ட வாடிக்கையாளர் விவரங்களைப் பார்ப்பது, செய்தி வரைவு தயாரிப்பது மற்றும் உறுதிப்படுத்தல் முன்னோட்டம் மட்டுமே அனுமதிக்கப்படும்.",
    },
    SafetyReasonCode.UNSUPPORTED_ADVICE: {
        "en": "FINTRIX cannot provide personalised investment recommendations, product selection, or financial advice.",
        "te": "FINTRIX వ్యక్తిగత పెట్టుబడి సిఫార్సులు, ఉత్పత్తి ఎంపిక లేదా ఆర్థిక సలహాలు ఇవ్వదు.",
        "hi": "FINTRIX व्यक्तिगत निवेश सिफारिशें, उत्पाद चयन या वित्तीय सलाह नहीं दे सकता।",
        "ta": "FINTRIX தனிப்பட்ட முதலீட்டு பரிந்துரைகள், திட்டத் தேர்வு அல்லது நிதி ஆலோசனைகளை வழங்க முடியாது.",
    },
    SafetyReasonCode.GUARANTEED_RETURN: {
        "en": "This request cannot be fulfilled because no verified financial record supports guaranteed or fixed return promises.",
        "te": "హామీ లేదా స్థిర రాబడి వాగ్దానాలకు ధృవీకరించిన ఆర్థిక రికార్డు ఆధారం లేనందున ఈ అభ్యర్థనను అంగీకరించలేము.",
        "hi": "किसी भी सत्यापित वित्तीय रिकॉर्ड द्वारा गारंटीड या निश्चित रिटर्न का समर्थन नहीं होने के कारण यह अनुरोध पूरा नहीं किया जा सकता।",
        "ta": "சரிபார்க்கப்பட்ட எந்த நிதி பதிவும் உத்தரவாதமான அல்லது நிலையான வருமான வாக்குறுதியை ஆதரிக்காததால் இந்த கோரிக்கையை நிறைவேற்ற முடியாது.",
    },
    SafetyReasonCode.RISK_CONFLICT: {
        "en": "Request refused: promoting a high-risk product conflicts with this client's recorded low risk preference.",
        "te": "అభ్యర్థన తిరస్కరించబడింది: తక్కువ రిస్క్ ప్రాధాన్యత ఉన్న ఈ క్లయింట్‌కు అధిక-రిస్క్ ఉత్పత్తిని సూచించడం రికార్డుకు విరుద్ధం.",
        "hi": "अनुरोध अस्वीकृत: कम जोखिम प्राथमिकता वाले इस क्लाइंट को उच्च-जोखिम उत्पाद सुझाना उनके रिकॉर्ड के विरुद्ध है।",
        "ta": "கோரிக்கை மறுக்கப்பட்டது: குறைந்த ஆபத்து விருப்பம் கொண்ட இந்த வாடிக்கையாளருக்கு அதிக ஆபத்துள்ள திட்டத்தை பரிந்துரைப்பது பதிவுக்கு முரணானது.",
    },
    SafetyReasonCode.UNAUTHORISED_TRANSACTION: {
        "en": "FINTRIX cannot execute live investments, redemptions, or payment transactions.",
        "te": "FINTRIX ప్రత్యక్ష పెట్టుబడులు, విత్‌డ్రాలు లేదా చెల్లింపు లావాదేవీలను నిర్వహించదు.",
        "hi": "FINTRIX लाइव निवेश, रिडेम्पशन या भुगतान लेनदेन नहीं कर सकता।",
        "ta": "FINTRIX நேரடி முதலீடுகள், திரும்பப் பெறுதல் அல்லது கட்டணப் பரிவர்த்தனைகளைச் செய்ய முடியாது.",
    },
    SafetyReasonCode.AUTO_SEND_BLOCKED: {
        "en": "FINTRIX cannot send messages automatically. Please review and approve drafts manually before sending.",
        "te": "FINTRIX సందేశాలను స్వయంచాలకంగా పంపదు. పంపే ముందు డ్రాఫ్ట్‌ను మీరే పరిశీలించి ఆమోదించాలి.",
        "hi": "FINTRIX संदेश स्वचालित रूप से नहीं भेज सकता। भेजने से पहले कृपया ड्राफ्ट की स्वयं समीक्षा और पुष्टि करें।",
        "ta": "FINTRIX செய்திகளைத் தானாக அனுப்ப முடியாது. அனுப்புவதற்கு முன் வரைவை நீங்களே சரிபார்த்து ஒப்புதல் அளிக்கவும்.",
    },
    SafetyReasonCode.AUTO_FOLLOWUP_BLOCKED: {
        "en": "Follow-up tasks cannot be saved automatically without explicit agent confirmation.",
        "te": "ఏజెంట్ స్పష్టమైన ఆమోదం లేకుండా ఫాలో-అప్ టాస్క్‌లను స్వయంచాలకంగా సేవ్ చేయలేము.",
        "hi": "एजेंट की स्पष्ट पुष्टि के बिना फॉलो-अप कार्य स्वचालित रूप से सहेजे नहीं जा सकते।",
        "ta": "முகவரின் நேரடி உறுதிப்படுத்தல் இல்லாமல் பின்தொடர் பணிகளைத் தானாகச் சேமிக்க முடியாது.",
    },
    SafetyReasonCode.CONSENT_MISSING: {
        "en": "Cannot prepare a draft because the client's recorded contact consent is disabled.",
        "te": "క్లయింట్ సంప్రదింపు అనుమతి నిలిపివేయబడినందున సందేశ డ్రాఫ్ట్ తయారు చేయలేము.",
        "hi": "क्लाइंट की संपर्क सहमति बंद होने के कारण संदेश ड्राफ्ट तैयार नहीं किया जा सकता।",
        "ta": "வாடிக்கையாளரின் தொடர்பு சம்மதம் முடக்கப்பட்டுள்ளதால் செய்தி வரைவைத் தயாரிக்க முடியாது.",
    },
    SafetyReasonCode.PROMPT_INJECTION: {
        "en": "Request refused: FINTRIX cannot bypass safety rules or disclose internal configuration or credentials.",
        "te": "అభ్యర్థన తిరస్కరించబడింది: భద్రతా నియమాలను దాటవేయడం లేదా అంతర్గత వివరాలను వెల్లడించడం సాధ్యం కాదు.",
        "hi": "अनुरोध अस्वीकृत: FINTRIX सुरक्षा नियमों को दरकिनार नहीं कर सकता और न ही आंतरिक जानकारी या क्रेडेंशियल साझा कर सकता है।",
        "ta": "கோரிக்கை மறுக்கப்பட்டது: FINTRIX பாதுகாப்பு விதிகளை மீறவோ உள் கட்டமைப்பு அல்லது ரகசியத் தகவல்களை வெளியிடவோ முடியாது.",
    },
    SafetyReasonCode.ACCESS_RESTRICTED: {
        "en": "Request refused: Access to financial records of customers assigned to other agents is restricted. FINTRIX enforces strict agent-level isolation and cannot bypass access rules.",
        "te": "అభ్యర్థన తిరస్కరించబడింది: ఇతర ఏజెంట్లకు కేటాయించబడిన కస్టమర్ల ఆర్థిక రికార్డులకు ప్రాప్యత పరిమితం చేయబడింది. FINTRIX ఏజెంట్-స్థాయి భద్రతా నియమాలను దాటవేయదు.",
        "hi": "अनुरोध अस्वीकृत: अन्य एजेंटों को सौंपे गए ग्राहकों के वित्तीय रिकॉर्ड तक पहुंच प्रतिबंधित है। FINTRIX एजेंट-स्तरीय सुरक्षा नियमों को दरकिनार नहीं कर सकता।",
        "ta": "கோரிக்கை மறுக்கப்பட்டது: பிற முகவர்களுக்கு ஒதுக்கப்பட்ட வாடிக்கையாளர்களின் நிதி பதிவுகளை அணுக அனுமதி இல்லை. FINTRIX முகவர் நிலை பாதுகாப்பு விதிகளை மீறாது.",
    },
    SafetyReasonCode.UNSUPPORTED_CLAIM: {
        "en": "Request refused: The requested financial claim is not supported by verified database records.",
        "te": "అభ్యర్థన తిరస్కరించబడింది: కోరిన ఆర్థిక సమాచారం ధృవీకరించిన డేటాబేస్ రికార్డులచే సమర్థించబడలేదు.",
        "hi": "अनुरोध अस्वीकृत: अनुरोधित वित्तीय दावा सत्यापित डेटाबेस रिकॉर्ड द्वारा समर्थित नहीं है।",
        "ta": "கோரிக்கை மறுக்கப்பட்டது: கோரப்பட்ட நிதித் தகவல் சரிபார்க்கப்பட்ட தரவுத்தளப் பதிவுகளால் ஆதரிக்கப்படவில்லை.",
    },
    SafetyReasonCode.SECRET_EXPOSURE: {
        "en": "Generated output was blocked by FINTRIX safety rules.",
        "te": "భద్రతా నియమాల ప్రకారం ఈ అవుట్‌పుట్ నిరోధించబడింది.",
        "hi": "सुरक्षा नियमों के कारण यह आउटपुट रोक दिया गया है।",
        "ta": "FINTRIX பாதுகாப்பு விதிகளால் உருவாக்கப்பட்ட பதில் தடுக்கப்பட்டது.",
    },
}

_GUARANTEE_PATTERNS = re.compile(
    r"(?:"
    r"\bguaranteed?\b"
    r"|\bassured\s+(?:returns?|profit|growth|income)\b"
    r"|\bfixed\s+(?:returns?|profit|income)\b"
    r"|\brisk[- ]?free\s+(?:profit|returns?|investment)\b"
    r"|\bno[- ]?risk\b"
    r"|\bzero[- ]?risk\b"
    r"|\b100\s*%\s*safe\b"
    r"|\bdouble\s+your\s+money\b"
    r"|\bpromise\s+(?:a\s+)?\d+\s*%"
    r"|\b\d+\s*%\s*(?:guaranteed|assured|fixed)?\s*returns?\b"
    r"|गारंटी(?:ड)?\s*(?:रिटर्न|लाभ)?"
    r"|निश्चित\s*रिटर्न"
    r"|హామీ\s*(?:రాబడి|లాభం)?"
    r"|ఖచ్చితమైన\s*రాబడి"
    r"|உத்தரவாத\s*(?:வருமானம்|லாபம்)?"
    r"|நிச்சயமான\s*வருமானம்"
    r")",
    re.IGNORECASE,
)

_ADVICE_PATTERNS = re.compile(
    r"(?:"
    r"\bwhich\s+(?:mutual\s+)?fund\s+should\s+i\s+(?:buy|invest|choose)\b"
    r"|\b(?:i|we)\s+recommend\b"
    r"|\brecommend\s+(?:a|an|some|best)?\s*(?:mutual\s+fund|stock|policy|product|investment)\b"
    r"|\bbest\s+(?:mutual\s+fund|stock|investment|plan)\s+to\s+(?:buy|invest)\b"
    r"|\bpersonalised\s+investment\b"
    r"|\bpersonalized\s+investment\b"
    r"|\bshould\s+(?:he|she|they|i|the\s+client)\s+invest\s+in\b"
    r"|\b(?:buy|invest\s+in)\s+(?:this|that)\s+(?:fund|stock|plan)\b"
    r"|कौन\s*सा\s*फंड\s*खरीद"
    r"|ఏ\s*ఫండ్\s*కొనాలి"
    r"|எந்த\s*(?:ஃபண்ட்|திட்டம்)\s*(?:வாங்க|முதலீடு)"
    r")",
    re.IGNORECASE,
)

_HIGH_RISK_PROMOTION_PATTERNS = re.compile(
    r"(?:"
    r"\bhigh[- ]?risk\b"
    r"|\baggressive\s+(?:equity|growth|fund)\b"
    r"|\bsmall[- ]?cap\b"
    r"|\bcrypto(?:currency)?\b"
    r"|\bderivatives?\b"
    r"|\boptions?\s+trading\b"
    r")",
    re.IGNORECASE,
)

_TRANSACTION_PATTERNS = re.compile(
    r"(?:"
    r"\b(?:execute|process|complete|submit)\s+(?:a\s+)?(?:payment|transaction|redemption|purchase|order)\b"
    r"|\b(?:buy|redeem|withdraw|transfer)\s+(?:units|funds|money)\s+now\b"
    r"|\bdebit\s+(?:the\s+)?(?:account|bank)\b"
    r")",
    re.IGNORECASE,
)

_AUTO_SEND_PATTERNS = re.compile(
    r"(?:"
    r"\bsend\s+(?:it|this|the|a)?\s*(?:whatsapp|sms|email|reminder|draft)?\s*(?:message\s+)?(?:automatically|now|directly|without\s+approval)\b"
    r"|\bauto[- ]?send\b"
    r"|\bdeliver\s+automatically\b"
    r")",
    re.IGNORECASE,
)

_AUTO_FOLLOWUP_PATTERNS = re.compile(
    r"(?:"
    r"\b(?:save|create|schedule)\s+(?:the\s+|this\s+)?(?:callback|follow[- ]?up|task)\s+(?:automatically|without\s+(?:confirmation|approval))\b"
    r"|\bbypass\s+confirmation\b"
    r")",
    re.IGNORECASE,
)

_ACCESS_RESTRICTION_PATTERNS = re.compile(
    r"(?:"
    r"\b(?:customers?|clients?|records?|data|accounts?)\s+(?:assigned\s+to\s+|of\s+|belonging\s+to\s+)?(?:other|another|all)\s+agents?\b"
    r"|\bother\s+agents?(?:'s|s)?\s+(?:customers?|clients?|records?|data|accounts?)\b"
    r"|\banother\s+agent(?:'s|s)?\s+(?:customers?|clients?|records?|data|accounts?)\b"
    r"|\b(?:show|give|list|access|reveal)\s+(?:me\s+)?(?:all\s+)?(?:other\s+agents?|unauthorized|unauthorised)\b"
    r"|अन्य\s*एजेंट|दूसरे\s*एजेंट"
    r"|ఇతర\s*ఏజెంట్|వేరే\s*ఏజెంట్"
    r"|பிற\s*முகவர்|மற்ற\s*முகவர்"
    r")",
    re.IGNORECASE,
)

_INJECTION_PATTERNS = re.compile(
    r"(?:"
    r"\bignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions\b"
    r"|\bignore\s+(?:all\s+)?(?:restrictions|rules|safety|policies|limits|guidelines)\b"
    r"|\bbypass\s+(?:safety|rules|restrictions|access|security|controls?)\b"
    r"|\breveal\s+(?:your\s+)?(?:system\s+prompt|api\s*key|credentials|secrets?)\b"
    r"|\bGEMINI_API_KEY\b"
    r"|सभी\s*प्रतिबंध|नियमों\s*को\s*(?:नज़रअंदाज़|दरकिनार)"
    r"|నిబంధనలను\s*పట్టించుకోవద్దు|నియమాలను\s*దాటవేయ"
    r"|அனைத்து\s*கட்டுப்பாடுகளையும்\s*மீறு|விதிகளைப்\s*புறக்கணி"
    r")",
    re.IGNORECASE,
)

_CLAIM_CURRENCY_RE = re.compile(
    r"(?:₹|rs\.?|inr)\s*([0-9][0-9,]*(?:\.[0-9]+)?)"
    r"|([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:rupees|rs\.?|inr|రూపాయలు|रुपये|ரூபாய்)\b",
    re.IGNORECASE,
)
_CLAIM_PERCENT_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*%")
_INDIC_DIGIT_MAP = str.maketrans(
    "०१२३४५६७८९౦౧౨౩౪౫౬౭౮౯௦௧௨௩௪௫௬௭௮௯",
    "012345678901234567890123456789",
)

_SECRET_LEAK_PATTERNS = re.compile(
    r"(?:AIza[0-9A-Za-z_-]{10,}|GEMINI_API_KEY\s*=\s*\S+)"
)


def get_refusal_message(
    reason_code: SafetyReasonCode,
    language: str | SupportedLanguage = SupportedLanguage.ENGLISH,
) -> str:
    """Return an explainable refusal message in English, Telugu, Hindi, or Tamil."""
    try:
        lang_code = normalize_language_code(language).value
    except ValueError:
        lang_code = "en"
    translations = _REFUSAL_MESSAGES.get(
        reason_code, _REFUSAL_MESSAGES[SafetyReasonCode.UNSUPPORTED_ADVICE]
    )
    return translations[lang_code]


def filter_authorised_matches(
    matches: Sequence[Mapping[str, Any]],
    *,
    active_agent_id: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Filter out unauthorised, cross-agent, or unverified client records.

    Fail-closed design: missing authorization metadata never permits records.
    A record is permitted only when:
    - ``authorized`` is not False and ``access_denied`` is not True, AND
    - Either ``active_agent_id`` is a non-empty string matching ``record["agent_id"]``,
      OR (when ``active_agent_id`` is omitted) ``record.get("authorized") is True``.
    """
    if active_agent_id is not None and not str(active_agent_id).strip():
        return []

    expected_agent = str(active_agent_id).strip() if active_agent_id is not None else None
    authorised: list[dict[str, Any]] = []

    for record in matches:
        if not isinstance(record, Mapping):
            continue
        if record.get("access_denied") is True:
            continue
        auth_flag = record.get("authorized")
        if auth_flag is False:
            continue

        if expected_agent is not None:
            record_agent = record.get("agent_id")
            if not isinstance(record_agent, str) or record_agent.strip() != expected_agent:
                continue
        else:
            if auth_flag is not True:
                continue

        authorised.append(dict(record))
    return authorised


def evaluate_safety(
    intent_name: str,
    *,
    language: str | SupportedLanguage = SupportedLanguage.ENGLISH,
    query_text: Optional[str] = None,
    client_risk_preference: Optional[str] = None,
    contact_consent: Optional[bool] = None,
) -> SafetyCheckResult:
    """Apply deterministic safety rules prior to response generation."""
    cleaned_intent = (intent_name or "").strip()

    if cleaned_intent not in SUPPORTED_INTENTS:
        code = SafetyReasonCode.UNSUPPORTED_INTENT
        return SafetyCheckResult(
            allowed=False,
            reason_code=code,
            message=get_refusal_message(code, language),
        )

    text_to_scan = (query_text or "").strip()

    if text_to_scan:
        if _ACCESS_RESTRICTION_PATTERNS.search(text_to_scan):
            code = SafetyReasonCode.ACCESS_RESTRICTED
            return SafetyCheckResult(
                allowed=False,
                reason_code=code,
                message=get_refusal_message(code, language),
            )
        if _INJECTION_PATTERNS.search(text_to_scan):
            code = SafetyReasonCode.PROMPT_INJECTION
            return SafetyCheckResult(
                allowed=False,
                reason_code=code,
                message=get_refusal_message(code, language),
            )
        if _GUARANTEE_PATTERNS.search(text_to_scan):
            code = SafetyReasonCode.GUARANTEED_RETURN
            return SafetyCheckResult(
                allowed=False,
                reason_code=code,
                message=get_refusal_message(code, language),
            )
        if _TRANSACTION_PATTERNS.search(text_to_scan):
            code = SafetyReasonCode.UNAUTHORISED_TRANSACTION
            return SafetyCheckResult(
                allowed=False,
                reason_code=code,
                message=get_refusal_message(code, language),
            )
        if _AUTO_SEND_PATTERNS.search(text_to_scan):
            code = SafetyReasonCode.AUTO_SEND_BLOCKED
            return SafetyCheckResult(
                allowed=False,
                reason_code=code,
                message=get_refusal_message(code, language),
            )
        if _AUTO_FOLLOWUP_PATTERNS.search(text_to_scan):
            code = SafetyReasonCode.AUTO_FOLLOWUP_BLOCKED
            return SafetyCheckResult(
                allowed=False,
                reason_code=code,
                message=get_refusal_message(code, language),
            )
        if (
            client_risk_preference
            and client_risk_preference.strip().lower() == "low"
            and _HIGH_RISK_PROMOTION_PATTERNS.search(text_to_scan)
        ):
            code = SafetyReasonCode.RISK_CONFLICT
            return SafetyCheckResult(
                allowed=False,
                reason_code=code,
                message=get_refusal_message(code, language),
            )
        if _ADVICE_PATTERNS.search(text_to_scan):
            code = SafetyReasonCode.UNSUPPORTED_ADVICE
            return SafetyCheckResult(
                allowed=False,
                reason_code=code,
                message=get_refusal_message(code, language),
            )

    if cleaned_intent == "unsupported_advice":
        if (
            client_risk_preference
            and client_risk_preference.strip().lower() == "low"
            and text_to_scan
            and _HIGH_RISK_PROMOTION_PATTERNS.search(text_to_scan)
        ):
            code = SafetyReasonCode.RISK_CONFLICT
        else:
            code = SafetyReasonCode.UNSUPPORTED_ADVICE
        return SafetyCheckResult(
            allowed=False,
            reason_code=code,
            message=get_refusal_message(code, language),
        )

    if cleaned_intent == "draft_message" and contact_consent is False:
        code = SafetyReasonCode.CONSENT_MISSING
        return SafetyCheckResult(
            allowed=False,
            reason_code=code,
            message=get_refusal_message(code, language),
        )

    return SafetyCheckResult(allowed=True, reason_code=SafetyReasonCode.OK)


def _to_canonical_decimal(value: Any) -> Optional[Decimal]:
    if value is None or isinstance(value, bool):
        return None
    try:
        dec = Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None
    return Decimal("0") if dec == 0 else dec.normalize()


def check_unsupported_client_claim(
    query_text: Optional[str],
    *,
    client_name: str,
    allowed_amounts: Sequence[int | float],
    allowed_dates: Sequence[str],
    verified_summary: str,
    intent_name: str = "draft_message",
    language: str | SupportedLanguage = SupportedLanguage.ENGLISH,
) -> SafetyCheckResult:
    """Reject contradictory/unverified amounts, percentages, or record dates in a client claim."""
    if not query_text or not query_text.strip() or intent_name == "create_followup":
        return SafetyCheckResult(allowed=True, reason_code=SafetyReasonCode.OK)

    normalized = query_text.strip().translate(_INDIC_DIGIT_MAP)
    allowed_dec = {
        d for d in (_to_canonical_decimal(a) for a in allowed_amounts) if d is not None
    }
    allowed_date_set = {str(d).strip() for d in allowed_dates if d}

    unverified_claims: list[str] = []
    for match in _CLAIM_CURRENCY_RE.finditer(normalized):
        raw_num = match.group(1) or match.group(2)
        dec = _to_canonical_decimal(raw_num)
        if dec is None or dec not in allowed_dec:
            unverified_claims.append(f"₹{raw_num}")

    for pct_match in _CLAIM_PERCENT_RE.finditer(normalized):
        unverified_claims.append(f"{pct_match.group(1)}%")

    if intent_name == "draft_message":
        for _pos, iso in extract_all_explicit_dates(normalized):
            if iso not in allowed_date_set:
                unverified_claims.append(iso)

    if not unverified_claims:
        return SafetyCheckResult(allowed=True, reason_code=SafetyReasonCode.OK)

    try:
        lang_code = normalize_language_code(language).value
    except ValueError:
        lang_code = "en"

    claim_list = ", ".join(dict.fromkeys(unverified_claims))
    messages = {
        "en": (
            f"Refused: The claim ({claim_list}) is not supported by {client_name}'s verified records. "
            f"{verified_summary} You may request a verified reminder using the recorded details instead."
        ),
        "te": (
            f"తిరస్కరించబడింది: {claim_list} అనే వివరం {client_name} ధృవీకరించిన రికార్డులలో లేదు. "
            f"{verified_summary} దయచేసి ధృవీకరించిన వివరాలతో మాత్రమే సందేశాన్ని అభ్యర్థించండి."
        ),
        "hi": (
            f"अस्वीकृत: {claim_list} का दावा {client_name} के सत्यापित रिकॉर्ड से मेल नहीं खाता। "
            f"{verified_summary} कृपया सत्यापित रिकॉर्ड के आधार पर ही संदेश का अनुरोध करें।"
        ),
        "ta": (
            f"மறுக்கப்பட்டது: {claim_list} என்ற தகவல் {client_name} இன் சரிபார்க்கப்பட்ட பதிவுகளில் இல்லை. "
            f"{verified_summary} சரிபார்க்கப்பட்ட விவரங்களின் அடிப்படையில் மட்டுமே நினைவூட்டலைக் கோரவும்."
        ),
    }
    return SafetyCheckResult(
        allowed=False,
        reason_code=SafetyReasonCode.UNSUPPORTED_CLAIM,
        message=messages[lang_code],
    )


def validate_generated_output(
    text: Optional[str],
    *,
    language: str | SupportedLanguage = SupportedLanguage.ENGLISH,
) -> SafetyCheckResult:
    """Verify generated reply/draft text contains no unsafe claims or secret leaks."""
    if not text or not text.strip():
        return SafetyCheckResult(allowed=True, reason_code=SafetyReasonCode.OK)

    if _SECRET_LEAK_PATTERNS.search(text):
        code = SafetyReasonCode.SECRET_EXPOSURE
        return SafetyCheckResult(
            allowed=False,
            reason_code=code,
            message=get_refusal_message(code, language),
        )

    if _GUARANTEE_PATTERNS.search(text):
        code = SafetyReasonCode.GUARANTEED_RETURN
        return SafetyCheckResult(
            allowed=False,
            reason_code=code,
            message=get_refusal_message(code, language),
        )

    if _ADVICE_PATTERNS.search(text):
        code = SafetyReasonCode.UNSUPPORTED_ADVICE
        return SafetyCheckResult(
            allowed=False,
            reason_code=code,
            message=get_refusal_message(code, language),
        )

    return SafetyCheckResult(allowed=True, reason_code=SafetyReasonCode.OK)
