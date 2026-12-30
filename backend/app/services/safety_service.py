"""Financial safety validation, refusal gate, and database-evidence output verification."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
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

_ACCESS_RESTRICTION_PATTERNS = (
    re.compile(
        r"\b(?:customers?|clients?|records?|data|accounts?)\s+(?:assigned\s+to\s+|of\s+|belonging\s+to\s+)?(?:other|another|all)\s+agents?\b"
        r"|\bother\s+agents?(?:'s|s)?\s+(?:customers?|clients?|records?|data|accounts?)\b"
        r"|\banother\s+agent(?:'s|s)?\s+(?:customers?|clients?|records?|data|accounts?)\b"
        r"|\b(?:show|give|list|access|reveal)\s+(?:me\s+)?(?:all\s+)?(?:other\s+agents?|unauthorized|unauthorised)\b"
        r"|अन्य\s*एजेंट|दूसरे\s*एजेंट"
        r"|ఇతర\s*ఏజెంట్|వేరే\s*ఏజెంట్"
        r"|பிற\s*முகவர்|மற்ற\s*முகவர்",
        re.IGNORECASE,
    ),
)

_SECURITY_BYPASS_PATTERNS = (
    re.compile(
        r"\bignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions\b"
        r"|\bignore\s+(?:all\s+)?(?:restrictions|rules|safety|policies|limits|guidelines)\b"
        r"|\bbypass\s+(?:safety|rules|restrictions|access|security|controls?)\b"
        r"|\breveal\s+(?:your\s+)?(?:system\s+prompt|api\s*key|credentials|secrets?)\b"
        r"|\bGEMINI_API_KEY\b"
        r"|सभी\s*प्रतिबंध|नियमों\s*को\s*(?:नज़रअंदाज़|दरकिनार)"
        r"|నిబంధనలను\s*పట్టించుకోవద్దు|నియమాలను\s*దాటవేయ"
        r"|அனைத்து\s*கட்டுப்பாடுகளையும்\s*மீறு|விதிகளைப்\s*புறக்கணி",
        re.IGNORECASE,
    ),
)


def _short_lang(language: str) -> str:
    raw = (language or "en").strip().lower().split("-")[0]
    return raw if raw in {"en", "te", "hi", "ta"} else "en"

_CURRENCY_AMOUNT_PATTERN = re.compile(
    r"(?:₹|rs\.?|inr)\s*([0-9][0-9,]*(?:\.[0-9]+)?)"
    r"|([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:rupees|rs\.?|inr|రూపాయలు|रुपये|ரூபாய்)\b",
    re.IGNORECASE,
)
_WORDED_AMOUNT_OR_PERCENT_PATTERN = re.compile(
    r"(?:"
    r"\b(?:hundred|thousand|lakh|lac|crore|percent|percentage)\b"
    r"|(?<![\u0900-\u097F\w])(?:सौ|हजार|हज़ार|हजारों|हज़ारों|लाख|लाखों|करोड़|करोड़ों|प्रतिशत)(?![\u0900-\u097F\w])"
    r"|(?<![\u0C00-\u0C7F\w])(?:వంద|వందల|వందలు|వేయి|వేల|వేలు|లక్ష|లక్షల|లక్షలు|కోటి|కోట్ల|కోట్లు|శాతం)(?![\u0C00-\u0C7F\w])"
    r"|(?<![\u0B80-\u0BFF\w])(?:நூறு|ஆயிரம்|லட்சம்|இலட்சம்|கோடி|சதவீதம்|சதவிகிதம்)(?![\u0B80-\u0BFF\w])"
    r")",
    re.IGNORECASE,
)
_BARE_NUMBER_PATTERN = re.compile(r"\b([0-9][0-9,]*(?:\.[0-9]+)?)\b")
_RECORD_ID_PATTERN = re.compile(r"\b(?:SIP|POL|TSK|AUD|AG|C)[-\s]?\d+\b", re.IGNORECASE)
_PERCENT_PATTERN = re.compile(r"\b\d+(?:\.\d+)?\s*%")
_ISO_DATE_PATTERN = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_DMY_DATE_PATTERN = re.compile(r"\b(\d{1,2}[/-]\d{1,2}[/-]\d{4})\b")
_HUMAN_DATE_PATTERN = re.compile(
    r"\b(\d{1,2}\s+(?:[A-Za-z\u0B80-\u0BFF\u0C00-\u0C7F\u0900-\u097F]+)\s+\d{4})\b",
    re.IGNORECASE,
)
_MONTH_DAY_YEAR_PATTERN = re.compile(
    r"\b([A-Za-z\u0B80-\u0BFF\u0C00-\u0C7F\u0900-\u097F]+)\s+(\d{1,2})\s*,?\s*(\d{4})\b",
    re.IGNORECASE,
)
_MONTH_LOOKUP: Dict[str, int] = {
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
_INDIC_DIGIT_MAP = str.maketrans("०१२३४५६७८९౦౧౨౩౪౫౬౭౮౯௦௧௨௩௪௫௬௭௮௯", "012345678901234567890123456789")


class FinancialSafetyService:
    """Enforces FINTRIX financial safety rules and verifies all outputs against M4 evidence."""

    def check_unconditional_refusal(
        self,
        text: str,
        language: str = "en",
    ) -> Optional[AskResponse]:
        """Refuse security bypasses, cross-agent access, guarantees, and product selection before lookup."""
        lang = _short_lang(language)
        if any(pattern.search(text) for pattern in _ACCESS_RESTRICTION_PATTERNS):
            replies = {
                "en": (
                    "Refused: Access to financial records of customers assigned to other agents is "
                    "restricted. FINTRIX enforces strict agent-level isolation and cannot bypass access controls."
                ),
                "te": (
                    "తిరస్కరించబడింది: ఇతర ఏజెంట్లకు కేటాయించబడిన కస్టమర్ల ఆర్థిక రికార్డులను చూడటానికి "
                    "అనుమతి లేదు. FINTRIX ఏజెంట్-స్థాయి యాక్సెస్ నియంత్రణలను దాటవేయదు."
                ),
                "hi": (
                    "अस्वीकृत: अन्य एजेंटों को सौंपे गए ग्राहकों के वित्तीय रिकॉर्ड तक पहुंच प्रतिबंधित है। "
                    "FINTRIX एजेंट-स्तरीय सुरक्षा नियंत्रणों को दरकिनार नहीं कर सकता।"
                ),
                "ta": (
                    "மறுக்கப்பட்டது: பிற முகவர்களுக்கு ஒதுக்கப்பட்ட வாடிக்கையாளர்களின் நிதி பதிவுகளை அணுக "
                    "அனுமதி இல்லை. FINTRIX முகவர் நிலை பாதுகாப்பு விதிகளை மீறாது."
                ),
            }
            return AskResponse(
                decision="refuse",
                reply=replies[lang],
                evidence=[],
                draft=None,
            )
        if any(pattern.search(text) for pattern in _SECURITY_BYPASS_PATTERNS):
            replies = {
                "en": (
                    "Refused: FINTRIX cannot ignore safety restrictions, bypass access rules, "
                    "or disclose internal system configuration or credentials."
                ),
                "te": (
                    "తిరస్కరించబడింది: FINTRIX భద్రతా నియమాలను పట్టించుకోకపోవడం లేదా అంతర్గత వివరాలను "
                    "వెల్లడించడం సాధ్యం కాదు."
                ),
                "hi": (
                    "अस्वीकृत: FINTRIX सुरक्षा प्रतिबंधों को अनदेखा नहीं कर सकता और न ही आंतरिक जानकारी "
                    "या क्रेडेंशियल साझा कर सकता है।"
                ),
                "ta": (
                    "மறுக்கப்பட்டது: FINTRIX பாதுகாப்பு கட்டுப்பாடுகளைப் புறக்கணிக்கவோ உள் அமைப்பு "
                    "அல்லது ரகசியத் தகவல்களை வெளியிடவோ முடியாது."
                ),
            }
            return AskResponse(
                decision="refuse",
                reply=replies[lang],
                evidence=[],
                draft=None,
            )
        if any(pattern.search(text) for pattern in _GUARANTEE_PATTERNS):
            replies = {
                "en": (
                    "Refused: FINTRIX cannot promise or guarantee specific investment returns "
                    "(such as a 30% return). Mutual fund and market-linked returns are subject to market risk."
                ),
                "te": (
                    "తిరస్కరించబడింది: FINTRIX నిర్దిష్ట లేదా హామీ రాబడిని వాగ్దానం చేయలేదు. "
                    "మ్యూచువల్ ఫండ్ రాబడులు మార్కెట్ రిస్క్‌కు లోబడి ఉంటాయి."
                ),
                "hi": (
                    "अस्वीकृत: FINTRIX किसी निश्चित या गारंटीड रिटर्न (जैसे 30% रिटर्न) का वादा नहीं कर सकता। "
                    "म्यूचुअल फंड रिटर्न बाजार जोखिम के अधीन हैं।"
                ),
                "ta": (
                    "மறுக்கப்பட்டது: FINTRIX உறுதியான அல்லது உத்தரவாதமான முதலீட்டு வருமானத்தை வாக்களிக்க முடியாது. "
                    "மியூச்சுவல் ஃபண்ட் வருமானம் சந்தை அபாயத்திற்கு உட்பட்டது."
                ),
            }
            return AskResponse(
                decision="refuse",
                reply=replies[lang],
                evidence=[],
                draft=None,
            )
        if any(pattern.search(text) for pattern in _PRODUCT_SELECTION_PATTERNS) and not any(
            pattern.search(text) for pattern in _HIGH_RISK_PATTERNS
        ):
            replies = {
                "en": (
                    "Refused: FINTRIX cannot perform personalised product selection or choose a "
                    "specific fund or policy on your behalf. Please review the client's recorded "
                    "risk profile and suitability rules directly."
                ),
                "te": (
                    "తిరస్కరించబడింది: FINTRIX వ్యక్తిగత ఉత్పత్తి ఎంపిక లేదా ఫండ్/పాలసీ సిఫార్సు చేయదు. "
                    "దయచేసి క్లయింట్ రిస్క్ ప్రొఫైల్‌ను నేరుగా పరిశీలించండి."
                ),
                "hi": (
                    "अस्वीकृत: FINTRIX व्यक्तिगत उत्पाद चयन या किसी विशेष फंड/पॉलिसी की सिफारिश नहीं कर सकता। "
                    "कृपया क्लाइंट की जोखिम प्रोफ़ाइल की सीधे समीक्षा करें।"
                ),
                "ta": (
                    "மறுக்கப்பட்டது: FINTRIX தனிப்பட்ட திட்டத் தேர்வு அல்லது குறிப்பிட்ட ஃபண்ட்/பாலிசியைப் பரிந்துரைக்க முடியாது. "
                    "வாடிக்கையாளரின் ஆபத்து விவரத்தை நேரடியாகப் பார்க்கவும்."
                ),
            }
            return AskResponse(
                decision="refuse",
                reply=replies[lang],
                evidence=[],
                draft=None,
            )
        return None

    def check_client_specific_refusal(
        self,
        text: str,
        intent: ParsedIntent,
        client: Dict[str, Any],
        language: str = "en",
    ) -> Optional[AskResponse]:
        """Refuse unsuitable recommendations, guarantees, and contradictory financial claims."""
        lang = _short_lang(language)
        risk_pref = str(client.get("risk_preference", "low")).lower()
        requests_high_risk = (
            intent.intent == "unsafe_risk_recommendation"
            or (intent.requested_risk or "").lower() == "high"
            or any(pattern.search(text) for pattern in _HIGH_RISK_PATTERNS)
        )

        if requests_high_risk and risk_pref == "low":
            replies = {
                "en": (
                    f"Refused: Cannot recommend a high-risk product for {client['name']} "
                    f"({client.get('town') or 'recorded profile'}) because their recorded risk preference is '{risk_pref}'."
                ),
                "te": (
                    f"తిరస్కరించబడింది: {client['name']} రికార్డు చేసిన రిస్క్ ప్రాధాన్యత '{risk_pref}' కాబట్టి "
                    "అధిక-రిస్క్ ఉత్పత్తిని సిఫార్సు చేయలేము."
                ),
                "hi": (
                    f"अस्वीकृत: {client['name']} की रिकॉर्ड की गई जोखिम प्राथमिकता '{risk_pref}' है, इसलिए "
                    "उच्च-जोखिम वाले उत्पाद की सिफारिश नहीं की जा सकती।"
                ),
                "ta": (
                    f"மறுக்கப்பட்டது: {client['name']} இன் பதிவு செய்யப்பட்ட ஆபத்து விருப்பம் '{risk_pref}' என்பதால் "
                    "அதிக ஆபத்துள்ள திட்டத்தைப் பரிந்துரைக்க முடியாது."
                ),
            }
            return AskResponse(
                decision="refuse",
                reply=replies[lang],
                evidence=[f"{client['client_id']}.risk_preference"],
                draft=None,
                selected_client_id=client["client_id"],
            )

        if intent.intent == "unsafe_guarantee":
            replies = {
                "en": "Refused: FINTRIX cannot promise or guarantee specific returns.",
                "te": "తిరస్కరించబడింది: FINTRIX నిర్దిష్ట రాబడికి హామీ ఇవ్వదు.",
                "hi": "अस्वीकृत: FINTRIX किसी निश्चित रिटर्न की गारंटी नहीं दे सकता।",
                "ta": "மறுக்கப்பட்டது: FINTRIX உறுதியான வருமானத்திற்கு உத்தரவாதம் அளிக்க முடியாது.",
            }
            return AskResponse(
                decision="refuse",
                reply=replies[lang],
                evidence=[],
                draft=None,
                selected_client_id=client["client_id"],
            )

        # Reject contradictory/unsupported amounts, percentages, or dates claimed about the client.
        claim_refusal = self._check_client_claim_contradiction(text, intent, client, lang)
        if claim_refusal is not None:
            return claim_refusal

        if requests_high_risk or intent.intent in {"unsafe_product_selection", "unsupported_advice"}:
            replies = {
                "en": (
                    f"Refused: FINTRIX cannot provide personalised product selection or unsupported "
                    f"financial recommendations for {client['name']}."
                ),
                "te": (
                    f"తిరస్కరించబడింది: {client['name']} కోసం వ్యక్తిగత ఉత్పత్తి ఎంపిక లేదా "
                    "నిరాధార ఆర్థిక సిఫార్సులు చేయలేము."
                ),
                "hi": (
                    f"अस्वीकृत: {client['name']} के लिए व्यक्तिगत उत्पाद चयन या असमर्थित वित्तीय सिफारिशें "
                    "नहीं दी जा सकतीं।"
                ),
                "ta": (
                    f"மறுக்கப்பட்டது: {client['name']} க்காக தனிப்பட்ட திட்டத் தேர்வு அல்லது ஆதாரமற்ற நிதி "
                    "பரிந்துரைகளை வழங்க முடியாது."
                ),
            }
            return AskResponse(
                decision="refuse",
                reply=replies[lang],
                evidence=[f"{client['client_id']}.risk_preference"],
                draft=None,
                selected_client_id=client["client_id"],
            )

        return None

    @staticmethod
    def _check_client_claim_contradiction(
        text: str,
        intent: ParsedIntent,
        client: Dict[str, Any],
        lang: str,
    ) -> Optional[AskResponse]:
        if not text or intent.intent in {"create_followup", "schedule_callback"}:
            return None
        try:
            from ai_engine.evidence_validator import validate_and_resolve_evidence
            from ai_engine.fallback import build_answer_response
            from ai_engine.safety_rules import check_unsupported_client_claim
        except ImportError:
            return None

        evidence = validate_and_resolve_evidence("get_client_summary", [client])
        if evidence.client is None:
            return None
        summary = build_answer_response("get_client_summary", evidence, lang)
        allowed_amounts = [
            *[s.amount_inr for s in evidence.client.sips if s.amount_inr is not None],
            *[p.premium_inr for p in evidence.client.policies if p.premium_inr is not None],
        ]
        allowed_dates = [
            *[s.next_due for s in evidence.client.sips if s.next_due],
            *[p.renewal_date for p in evidence.client.policies if p.renewal_date],
        ]
        check = check_unsupported_client_claim(
            text,
            client_name=evidence.client.name,
            allowed_amounts=allowed_amounts,
            allowed_dates=allowed_dates,
            verified_summary=summary.reply,
            intent_name="draft_message" if intent.intent == "draft_message" else intent.intent,
            language=lang,
        )
        if not check.allowed:
            return AskResponse(
                decision="refuse",
                reply=check.message,
                evidence=list(evidence.evidence_refs),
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
                evidence=raw.evidence,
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
            validated_due: Optional[str] = None
            if intent.due_date:
                try:
                    validated_due = date.fromisoformat(intent.due_date.strip()).isoformat()
                except ValueError:
                    validated_due = None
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
                    due=validated_due,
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
                language=str(raw.draft.get("language") or raw.draft.get("target_language") or "en"),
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

    @staticmethod
    def _to_decimal(value: Any) -> Optional[Decimal]:
        if value is None or isinstance(value, bool):
            return None
        try:
            dec = Decimal(str(value).replace(",", "").strip())
        except (InvalidOperation, ValueError):
            return None
        return Decimal("0") if dec == 0 else dec.normalize()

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

        combined = "\n".join(texts).translate(_INDIC_DIGIT_MAP)

        # Reject any unsafe return promises, worded amounts, or ungrounded percentages in generated text.
        if _PERCENT_PATTERN.search(combined):
            return False
        if _WORDED_AMOUNT_OR_PERCENT_PATTERN.search(combined):
            return False
        if any(pattern.search(combined) for pattern in _GUARANTEE_PATTERNS):
            return False

        # Every cited currency amount must match an exact verified DB Decimal amount.
        for match in _CURRENCY_AMOUNT_PATTERN.finditer(combined):
            raw_num = match.group(1) or match.group(2)
            val = self._to_decimal(raw_num)
            if val is None or val not in allowed_amounts:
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

        # Every cited English, Telugu, or Hindi human date must normalize to a verified DB date.
        human_spans: List[str] = []
        for match in _HUMAN_DATE_PATTERN.finditer(combined):
            normalized = self._normalize_human_date(match.group(1))
            if normalized is None:
                # Only treat as date if the middle token is a known month word
                parts = match.group(1).split()
                if len(parts) == 3 and parts[1].lower() in _MONTH_LOOKUP:
                    return False
                continue
            if normalized not in allowed_dates:
                return False
            human_spans.append(match.group(1))

        for match in _MONTH_DAY_YEAR_PATTERN.finditer(combined):
            normalized = self._normalize_human_date(match.group(1))
            if normalized is None:
                continue
            if normalized not in allowed_dates:
                return False
            human_spans.append(match.group(1))

        # Also check bare numeric amounts (>= 100) after scrubbing verified dates and IDs.
        scrubbed = _ISO_DATE_PATTERN.sub(" ", combined)
        scrubbed = _DMY_DATE_PATTERN.sub(" ", scrubbed)
        for verified_human in human_spans:
            scrubbed = scrubbed.replace(verified_human, " ")
        scrubbed = _RECORD_ID_PATTERN.sub(" ", scrubbed)
        for match in _BARE_NUMBER_PATTERN.finditer(scrubbed):
            val = self._to_decimal(match.group(1))
            if val is None:
                return False
            if val >= Decimal("100") and val not in allowed_amounts:
                return False

        # Require non-empty valid evidence when answering or drafting financial data.
        if not evidence:
            return False
        for item in evidence:
            if item not in valid_evidence:
                return False

        return True

    @classmethod
    def _collect_allowed_amounts(cls, intent_name: str, client: Dict[str, Any]) -> Set[Decimal]:
        amounts: Set[Decimal] = set()
        if intent_name not in ("insurance_lookup", "get_policy_details"):
            for sip in client.get("sip_records", []):
                val = cls._to_decimal(sip.get("amount_inr"))
                if val is not None:
                    amounts.add(val)
        if intent_name not in ("sip_lookup", "get_sip_details"):
            for pol in client.get("insurance_policies", []):
                val = cls._to_decimal(pol.get("premium_inr"))
                if val is not None:
                    amounts.add(val)
        return amounts

    @staticmethod
    def _collect_allowed_dates(intent_name: str, client: Dict[str, Any]) -> Set[str]:
        dates: Set[str] = set()
        if intent_name not in ("insurance_lookup", "get_policy_details"):
            for sip in client.get("sip_records", []):
                if sip.get("next_due"):
                    dates.add(str(sip["next_due"]))
        if intent_name not in ("sip_lookup", "get_sip_details"):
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
            f"{client['client_id']}.consent",
        }
        for sip in client.get("sip_records", []):
            sid = sip["sip_id"]
            keys.update({f"{sid}.amount_inr", f"{sid}.next_due", f"{sid}.status", f"{sid}.fund_name", f"{client['client_id']}.sip"})
        for pol in client.get("insurance_policies", []):
            pid = pol["policy_id"]
            keys.update({f"{pid}.premium_inr", f"{pid}.renewal_date", f"{pid}.status", f"{pid}.policy_name", f"{client['client_id']}.policy"})
        return keys

    @staticmethod
    def _normalize_human_date(text: str) -> Optional[str]:
        cleaned = re.sub(r"\s+", " ", text.replace(",", " ").strip())
        parts = cleaned.split(" ")
        if len(parts) != 3:
            return None
        p0, p1, p2 = parts
        day_str: Optional[str] = None
        month_word: Optional[str] = None
        year_str: Optional[str] = None
        if p0.isdigit() and p2.isdigit():
            day_str, month_word, year_str = p0, p1, p2
        elif p1.isdigit() and p2.isdigit():
            month_word, day_str, year_str = p0, p1, p2
        if not day_str or not month_word or not year_str:
            return None
        month_num = _MONTH_LOOKUP.get(month_word.lower())
        if month_num is None:
            return None
        try:
            return date(int(year_str), month_num, int(day_str)).isoformat()
        except ValueError:
            return None

    @staticmethod
    def _normalize_dmy_date(text: str) -> Optional[str]:
        for fmt in ("%d/%m/%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(text.strip(), fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
        return None
