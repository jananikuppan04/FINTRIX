"""Deterministic template fallback responses for FINTRIX AI Engine.

Used when Gemini is unavailable (quota exhaustion, HTTP 503, network timeout,
auth/config error, or invalid/empty response) and for deterministic formatting
of critical financial facts so amounts, dates, and client IDs are never altered.
"""

from __future__ import annotations

from datetime import date
from typing import Optional

from ai_engine.evidence_validator import (
    EvidenceStatus,
    EvidenceValidationResult,
    NormalizedClient,
    format_inr,
)
from ai_engine.gemini_client import (
    GeminiAuthError,
    GeminiClientError,
    GeminiConfigError,
    GeminiModelUnavailableError,
    GeminiNetworkError,
    GeminiQuotaError,
)
from ai_engine.schemas import (
    AIResponse,
    ResponseDecision,
    SupportedLanguage,
    normalize_language_code,
)

_MONTHS = {
    "en": (
        "",
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ),
    "te": (
        "",
        "జనవరి",
        "ఫిబ్రవరి",
        "మార్చి",
        "ఏప్రిల్",
        "మే",
        "జూన్",
        "జూలై",
        "ఆగస్టు",
        "సెప్టెంబర్",
        "అక్టోబర్",
        "నవంబర్",
        "డిసెంబర్",
    ),
    "hi": (
        "",
        "जनवरी",
        "फरवरी",
        "मार्च",
        "अप्रैल",
        "मई",
        "जून",
        "जुलाई",
        "अगस्त",
        "सितंबर",
        "अक्टूबर",
        "नवंबर",
        "दिसंबर",
    ),
    "ta": (
        "",
        "ஜனவரி",
        "பிப்ரவரி",
        "மார்ச்",
        "ஏப்ரல்",
        "மே",
        "ஜூன்",
        "ஜூலை",
        "ஆகஸ்ட்",
        "செப்டம்பர்",
        "அக்டோபர்",
        "நவம்பர்",
        "டிசம்பர்",
    ),
}


def _lang_code(language: str | SupportedLanguage) -> str:
    try:
        return normalize_language_code(language).value
    except ValueError:
        return "en"


def format_date_localized(
    iso_date: str, language: str | SupportedLanguage = SupportedLanguage.ENGLISH
) -> str:
    """Format an ISO YYYY-MM-DD date string deterministically."""
    code = _lang_code(language)
    parsed = date.fromisoformat(iso_date)
    month_name = _MONTHS[code][parsed.month]
    return f"{parsed.day} {month_name} {parsed.year}"


def build_unavailable_response(
    evidence: EvidenceValidationResult,
    intent_name: str,
    language: str | SupportedLanguage = SupportedLanguage.ENGLISH,
) -> AIResponse:
    """Build a deterministic ``unavailable`` response without leaking data."""
    lang = _lang_code(language)

    if evidence.status == EvidenceStatus.NO_MATCH:
        messages = {
            "en": "No matching authorised client record was found. Please verify the client name or town.",
            "te": "సరిపోయే అనుమతించబడిన క్లయింట్ రికార్డు కనుగొనబడలేదు. దయచేసి క్లయింట్ పేరు లేదా ఊరును తనిఖీ చేయండి.",
            "hi": "कोई मिलान करने वाला अधिकृत क्लाइंट रिकॉर्ड नहीं मिला। कृपया क्लाइंट का नाम या शहर जांचें।",
            "ta": "பொருந்தும் அங்கீகரிக்கப்பட்ட வாடிக்கையாளர் பதிவு எதுவும் கிடைக்கவில்லை. தயவுசெய்து வாடிக்கையாளர் பெயர் அல்லது ஊரைச் சரிபார்க்கவும்.",
        }
        return AIResponse(
            decision=ResponseDecision.UNAVAILABLE,
            reply=messages[lang],
            evidence=[],
            draft=None,
        )

    if evidence.status == EvidenceStatus.CONFLICTING_EVIDENCE:
        messages = {
            "en": "The retrieved financial records contain conflicting or invalid details and cannot be verified safely.",
            "te": "లభించిన ఆర్థిక రికార్డులలో పరస్పర విరుద్ధమైన లేదా తప్పు వివరాలు ఉన్నందున వాటిని సురక్షితంగా ధృవీకరించలేము.",
            "hi": "प्राप्त वित्तीय रिकॉर्ड में विरोधाभासी या अमान्य विवरण हैं, इसलिए उन्हें सुरक्षित रूप से सत्यापित नहीं किया जा सकता।",
            "ta": "பெறப்பட்ட நிதி பதிவுகளில் முரண்பட்ட அல்லது தவறான விவரங்கள் உள்ளதால் அவற்றைப் பாதுகாப்பாகச் சரிபார்க்க முடியாது.",
        }
        return AIResponse(
            decision=ResponseDecision.UNAVAILABLE,
            reply=messages[lang],
            evidence=[],
            draft=None,
        )

    client_name = evidence.client.name if evidence.client else "the client"
    if intent_name == "get_sip_details":
        messages = {
            "en": f"No verified SIP record is available for {client_name}.",
            "te": f"{client_name} కోసం ధృవీకరించిన SIP రికార్డు అందుబాటులో లేదు.",
            "hi": f"{client_name} के लिए कोई सत्यापित SIP रिकॉर्ड उपलब्ध नहीं है।",
            "ta": f"{client_name} க்கான சரிபார்க்கப்பட்ட SIP பதிவு எதுவும் இல்லை.",
        }
    elif intent_name == "get_policy_details":
        messages = {
            "en": f"No verified insurance policy record is available for {client_name}.",
            "te": f"{client_name} కోసం ధృవీకరించిన బీమా పాలసీ రికార్డు అందుబాటులో లేదు.",
            "hi": f"{client_name} के लिए कोई सत्यापित बीमा पॉलिसी रिकॉर्ड उपलब्ध नहीं है।",
            "ta": f"{client_name} க்கான சரிபார்க்கப்பட்ட காப்பீட்டு பாலிசி பதிவு எதுவும் இல்லை.",
        }
    else:
        messages = {
            "en": f"Required financial information is not available for {client_name}.",
            "te": f"{client_name} కోసం అవసరమైన ఆర్థిక సమాచారం అందుబాటులో లేదు.",
            "hi": f"{client_name} के लिए आवश्यक वित्तीय जानकारी उपलब्ध नहीं है।",
            "ta": f"{client_name} க்கான தேவையான நிதி விவரங்கள் கிடைக்கவில்லை.",
        }
    return AIResponse(
        decision=ResponseDecision.UNAVAILABLE,
        reply=messages[lang],
        evidence=[],
        draft=None,
    )


def build_clarify_response(
    evidence: EvidenceValidationResult,
    language: str | SupportedLanguage = SupportedLanguage.ENGLISH,
    *,
    unknown_intent: bool = False,
) -> AIResponse:
    """Build a ``clarify`` response withholding financial figures."""
    lang = _lang_code(language)

    if unknown_intent:
        messages = {
            "en": "Please clarify your request. You can ask about a client's SIP, insurance policy, client summary, message draft, or callback preview.",
            "te": "దయచేసి మీ అభ్యర్థనను స్పష్టం చేయండి. మీరు క్లయింట్ SIP, బీమా పాలసీ, క్లయింట్ సారాంశం, సందేశ డ్రాఫ్ట్ లేదా కాల్‌బ్యాక్ ప్రివ్యూ గురించి అడగవచ్చు.",
            "hi": "कृपया अपना अनुरोध स्पष्ट करें। आप क्लाइंट की SIP, बीमा पॉलिसी, क्लाइंट सारांश, संदेश ड्राफ्ट या कॉलबैक पूर्वावलोकन के बारे में पूछ सकते हैं।",
            "ta": "தயவுசெய்து உங்கள் கோரிக்கையைத் தெளிவுபடுத்துங்கள். வாடிக்கையாளரின் SIP, காப்பீட்டு பாலிசி, வாடிக்கையாளர் சுருக்கம், செய்தி வரைவு அல்லது கால்பேக் முன்னோட்டம் பற்றி கேட்கலாம்.",
        }
        return AIResponse(
            decision=ResponseDecision.CLARIFY,
            reply=messages[lang],
            evidence=[],
            draft=None,
        )

    options = ", ".join(
        f"{c['name']} ({c['town']})" if c.get("town") else c["name"]
        for c in evidence.disambiguation_choices
    )
    messages = {
        "en": f"Multiple authorised clients matched: {options}. Please specify the town or client to continue.",
        "te": f"ఒకే పేరుతో పలువురు అనుమతించబడిన క్లయింట్లు ఉన్నారు: {options}. కొనసాగించడానికి దయచేసి ఊరు లేదా క్లయింట్‌ను ఎంచుకోండి.",
        "hi": f"एक से अधिक अधिकृत क्लाइंट मिले हैं: {options}। आगे बढ़ने के लिए कृपया शहर या क्लाइंट चुनें।",
        "ta": f"ஒரே பெயரில் பல அங்கீகரிக்கப்பட்ட வாடிக்கையாளர்கள் உள்ளனர்: {options}. தொடர தயவுசெய்து ஊர் அல்லது வாடிக்கையாளரைக் குறிப்பிடவும்.",
    }
    return AIResponse(
        decision=ResponseDecision.CLARIFY,
        reply=messages[lang],
        evidence=[],
        draft=None,
    )


def build_answer_response(
    intent_name: str,
    evidence: EvidenceValidationResult,
    language: str | SupportedLanguage = SupportedLanguage.ENGLISH,
) -> AIResponse:
    """Format a deterministic evidence-grounded ``answer`` response."""
    lang = _lang_code(language)
    client = evidence.client
    assert client is not None

    if intent_name == "get_sip_details":
        parts = []
        for sip in evidence.sips:
            amt_text = format_inr(sip.amount_inr) if sip.amount_inr is not None else None
            due_text = format_date_localized(sip.next_due, lang) if sip.next_due else None
            status_text = sip.status

            if lang == "te":
                seg = f"{client.name} SIP ({sip.record_id})"
                if amt_text is not None:
                    seg += f" మొత్తం {amt_text}"
                if due_text is not None:
                    seg += f", తదుపరి వాయిదా తేదీ {due_text}"
                if status_text:
                    seg += f", స్థితి: {status_text}"
                parts.append(seg + ".")
            elif lang == "hi":
                seg = f"{client.name} की SIP ({sip.record_id})"
                if amt_text is not None:
                    seg += f" राशि {amt_text}"
                if due_text is not None:
                    seg += f", अगली किस्त की तारीख {due_text}"
                if status_text:
                    seg += f", स्थिति: {status_text}"
                parts.append(seg + " है।")
            elif lang == "ta":
                seg = f"{client.name} SIP ({sip.record_id})"
                if amt_text is not None:
                    seg += f" தொகை {amt_text}"
                if due_text is not None:
                    seg += f", அடுத்த தவணை தேதி {due_text}"
                if status_text:
                    seg += f", நிலை: {status_text}"
                parts.append(seg + ".")
            else:
                if amt_text is not None and due_text is not None:
                    seg = f"{client.name}'s monthly SIP ({sip.record_id}) is {amt_text}. The next instalment is due on {due_text}."
                elif amt_text is not None:
                    seg = f"{client.name}'s SIP ({sip.record_id}) amount is {amt_text}."
                else:
                    seg = f"{client.name}'s SIP ({sip.record_id}) next instalment is due on {due_text}."
                if status_text:
                    seg += f" Status: {status_text}."
                parts.append(seg)
        return AIResponse(
            decision=ResponseDecision.ANSWER,
            reply=" ".join(parts),
            evidence=list(evidence.evidence_refs),
            draft=None,
        )

    if intent_name == "get_policy_details":
        parts = []
        for pol in evidence.policies:
            prem_text = format_inr(pol.premium_inr) if pol.premium_inr is not None else None
            ren_text = format_date_localized(pol.renewal_date, lang) if pol.renewal_date else None
            status_text = pol.status

            if lang == "te":
                seg = f"{client.name} బీమా పాలసీ ({pol.record_id})"
                if prem_text is not None:
                    seg += f" ప్రీమియం {prem_text}"
                if ren_text is not None:
                    seg += f", పునరుద్ధరణ తేదీ {ren_text}"
                if status_text:
                    seg += f", స్థితి: {status_text}"
                parts.append(seg + ".")
            elif lang == "hi":
                seg = f"{client.name} की बीमा पॉलिसी ({pol.record_id})"
                if prem_text is not None:
                    seg += f" प्रीमियम {prem_text}"
                if ren_text is not None:
                    seg += f", नवीनीकरण तिथि {ren_text}"
                if status_text:
                    seg += f", स्थिति: {status_text}"
                parts.append(seg + " है।")
            elif lang == "ta":
                seg = f"{client.name} காப்பீட்டு பாலிசி ({pol.record_id})"
                if prem_text is not None:
                    seg += f" பிரீமியம் {prem_text}"
                if ren_text is not None:
                    seg += f", புதுப்பித்தல் தேதி {ren_text}"
                if status_text:
                    seg += f", நிலை: {status_text}"
                parts.append(seg + ".")
            else:
                if prem_text is not None and ren_text is not None:
                    seg = f"{client.name}'s insurance policy ({pol.record_id}) has a premium of {prem_text} and renews on {ren_text}."
                elif prem_text is not None:
                    seg = f"{client.name}'s insurance policy ({pol.record_id}) premium is {prem_text}."
                else:
                    seg = f"{client.name}'s insurance policy ({pol.record_id}) renews on {ren_text}."
                if status_text:
                    seg += f" Status: {status_text}."
                parts.append(seg)
        return AIResponse(
            decision=ResponseDecision.ANSWER,
            reply=" ".join(parts),
            evidence=list(evidence.evidence_refs),
            draft=None,
        )

    # get_client_summary
    return _build_client_summary_answer(client, evidence, lang)


def _build_client_summary_answer(
    client: NormalizedClient,
    evidence: EvidenceValidationResult,
    lang: str,
) -> AIResponse:
    location = f" ({client.town})" if client.town else ""
    details: list[str] = []

    if lang == "te":
        header = f"{client.name}{location} రికార్డు సారాంశం:"
        for sip in client.sips:
            amt = format_inr(sip.amount_inr) if sip.amount_inr is not None else "అందుబాటులో లేదు"
            due = format_date_localized(sip.next_due, lang) if sip.next_due else "అందుబాటులో లేదు"
            details.append(f"SIP {sip.record_id}: {amt}, తదుపరి తేదీ {due}")
        for pol in client.policies:
            prem = format_inr(pol.premium_inr) if pol.premium_inr is not None else "అందుబాటులో లేదు"
            ren = format_date_localized(pol.renewal_date, lang) if pol.renewal_date else "అందుబాటులో లేదు"
            details.append(f"పాలసీ {pol.record_id}: {prem}, పునరుద్ధరణ తేదీ {ren}")
        if not details:
            details.append("యాక్టివ్ SIP లేదా పాలసీ రికార్డులు లేవు")
    elif lang == "hi":
        header = f"{client.name}{location} का रिकॉर्ड सारांश:"
        for sip in client.sips:
            amt = format_inr(sip.amount_inr) if sip.amount_inr is not None else "उपलब्ध नहीं"
            due = format_date_localized(sip.next_due, lang) if sip.next_due else "उपलब्ध नहीं"
            details.append(f"SIP {sip.record_id}: {amt}, अगली तारीख {due}")
        for pol in client.policies:
            prem = format_inr(pol.premium_inr) if pol.premium_inr is not None else "उपलब्ध नहीं"
            ren = format_date_localized(pol.renewal_date, lang) if pol.renewal_date else "उपलब्ध नहीं"
            details.append(f"पॉलिसी {pol.record_id}: {prem}, नवीनीकरण {ren}")
        if not details:
            details.append("कोई सक्रिय SIP या पॉलिसी रिकॉर्ड नहीं मिला")
    elif lang == "ta":
        header = f"{client.name}{location} பதிவு சுருக்கம்:"
        for sip in client.sips:
            amt = format_inr(sip.amount_inr) if sip.amount_inr is not None else "கிடைக்கவில்லை"
            due = format_date_localized(sip.next_due, lang) if sip.next_due else "கிடைக்கவில்லை"
            details.append(f"SIP {sip.record_id}: {amt}, அடுத்த தேதி {due}")
        for pol in client.policies:
            prem = format_inr(pol.premium_inr) if pol.premium_inr is not None else "கிடைக்கவில்லை"
            ren = format_date_localized(pol.renewal_date, lang) if pol.renewal_date else "கிடைக்கவில்லை"
            details.append(f"பாலிசி {pol.record_id}: {prem}, புதுப்பித்தல் தேதி {ren}")
        if not details:
            details.append("செயலில் உள்ள SIP அல்லது பாலிசி பதிவுகள் இல்லை")
    else:
        header = f"Summary for {client.name}{location}:"
        for sip in client.sips:
            amt = format_inr(sip.amount_inr) if sip.amount_inr is not None else "unavailable"
            due = format_date_localized(sip.next_due, lang) if sip.next_due else "unavailable"
            details.append(f"SIP {sip.record_id} ({amt}, due {due})")
        for pol in client.policies:
            prem = format_inr(pol.premium_inr) if pol.premium_inr is not None else "unavailable"
            ren = format_date_localized(pol.renewal_date, lang) if pol.renewal_date else "unavailable"
            details.append(f"Policy {pol.record_id} (premium {prem}, renewal {ren})")
        if not details:
            details.append("no active SIP or policy records found")

    return AIResponse(
        decision=ResponseDecision.ANSWER,
        reply=f"{header} {'; '.join(details)}.",
        evidence=list(evidence.evidence_refs),
        draft=None,
    )


def build_draft_response(
    evidence: EvidenceValidationResult,
    *,
    response_language: str | SupportedLanguage = SupportedLanguage.ENGLISH,
    draft_language: Optional[str | SupportedLanguage] = None,
    is_ai_fallback: bool = False,
) -> AIResponse:
    """Build a deterministic template ``draft`` response grounded in evidence."""
    resp_lang = _lang_code(response_language)
    d_lang = _lang_code(draft_language or response_language)
    client = evidence.client
    assert client is not None

    draft_text = _render_draft_template(client, d_lang)

    fallback_tag = {
        "en": " (Template fallback — AI service unavailable)",
        "te": " (టెంప్లేట్ ఫాల్‌బ్యాక్ — AI సేవ అందుబాటులో లేదు)",
        "hi": " (टेम्पलेट फ़ॉलबैक — AI सेवा उपलब्ध नहीं है)",
        "ta": " (டெம்ப்ளேட் பின்னணி — AI சேவை கிடைக்கவில்லை)",
    }[resp_lang] if is_ai_fallback else ""

    reply_templates = {
        "en": f"Prepared a draft message for {client.name} in {d_lang.upper()} for your review.{fallback_tag} Nothing has been sent.",
        "te": f"{client.name} కోసం {d_lang.upper()} భాషలో సందేశ డ్రాఫ్ట్ సిద్ధం చేయబడింది.{fallback_tag} ఇంకా ఏదీ పంపబడలేదు.",
        "hi": f"{client.name} के लिए {d_lang.upper()} भाषा में संदेश ड्राफ्ट तैयार किया गया है।{fallback_tag} अभी कुछ भी नहीं भेजा गया है।",
        "ta": f"{client.name} க்காக {d_lang.upper()} மொழியில் செய்தி வரைவு தயாரிக்கப்பட்டுள்ளது.{fallback_tag} இன்னும் எதுவும் அனுப்பப்படவில்லை.",
    }

    return AIResponse(
        decision=ResponseDecision.DRAFT,
        reply=reply_templates[resp_lang],
        evidence=list(evidence.evidence_refs),
        draft=draft_text,
    )


def _render_draft_template(client: NormalizedClient, draft_lang: str) -> str:
    """Render a deterministic follow-up draft grounded in the client's records."""
    if client.sips:
        sip = client.sips[0]
        amt = format_inr(sip.amount_inr) if sip.amount_inr is not None else None
        due = format_date_localized(sip.next_due, draft_lang) if sip.next_due else None
        if draft_lang == "te":
            if amt and due:
                return f"నమస్కారం {client.name} గారు, మీ తదుపరి {amt} SIP వాయిదా తేదీ {due}. ఏవైనా ప్రశ్నలు ఉంటే దయచేసి తెలియజేయండి."
            return f"నమస్కారం {client.name} గారు, మీ SIP ఖాతాకు సంబంధించి గుర్తు చేస్తున్నాము. ఏవైనా ప్రశ్నలు ఉంటే దయచేసి తెలియజేయండి."
        if draft_lang == "hi":
            if amt and due:
                return f"नमस्ते {client.name} जी, आपकी अगली {amt} की SIP किस्त {due} को देय है। किसी भी प्रश्न के लिए कृपया संपर्क करें।"
            return f"नमस्ते {client.name} जी, आपकी SIP के संबंध में यह अनुस्मारक है। किसी भी सहायता के लिए कृपया संपर्क करें।"
        if draft_lang == "ta":
            if amt and due:
                return f"வணக்கம் {client.name}, உங்கள் அடுத்த {amt} SIP தவணை தேதி {due}. ஏதேனும் கேள்விகள் இருந்தால் தயவுசெய்து தொடர்பு கொள்ளவும்."
            return f"வணக்கம் {client.name}, உங்கள் SIP கணக்கு குறித்த நினைவூட்டல் இது. உதவிக்கு தயவுசெய்து தொடர்பு கொள்ளவும்."
        if amt and due:
            return f"Hello {client.name}, this is a reminder that your next SIP instalment of {amt} is due on {due}. Please reach out if you have any questions."
        return f"Hello {client.name}, this is a follow-up reminder regarding your SIP record. Please let us know if you need any assistance."

    if client.policies:
        pol = client.policies[0]
        prem = format_inr(pol.premium_inr) if pol.premium_inr is not None else None
        ren = format_date_localized(pol.renewal_date, draft_lang) if pol.renewal_date else None
        if draft_lang == "te":
            if prem and ren:
                return f"నమస్కారం {client.name} గారు, మీ {prem} బీమా పాలసీ పునరుద్ధరణ తేదీ {ren}. ఏవైనా వివరాలు కావాలంటే దయచేసి సంప్రదించండి."
            return f"నమస్కారం {client.name} గారు, మీ బీమా పాలసీ పునరుద్ధరణ గురించి గుర్తు చేస్తున్నాము. దయచేసి సంప్రదించండి."
        if draft_lang == "hi":
            if prem and ren:
                return f"नमस्ते {client.name} जी, आपकी {prem} की बीमा पॉलिसी के नवीनीकरण की तिथि {ren} है। किसी भी सहायता के लिए कृपया संपर्क करें।"
            return f"नमस्ते {client.name} जी, आपकी बीमा पॉलिसी के नवीनीकरण के लिए यह अनुस्मारक है। कृपया संपर्क करें।"
        if draft_lang == "ta":
            if prem and ren:
                return f"வணக்கம் {client.name}, உங்கள் {prem} காப்பீட்டு பாலிசியின் புதுப்பித்தல் தேதி {ren}. உதவி தேவைப்பட்டால் தயவுசெய்து தொடர்பு கொள்ளவும்."
            return f"வணக்கம் {client.name}, உங்கள் காப்பீட்டு பாலிசி புதுப்பித்தல் குறித்த நினைவூட்டல் இது. தயவுசெய்து தொடர்பு கொள்ளவும்."
        if prem and ren:
            return f"Hello {client.name}, this is a reminder that your insurance policy premium of {prem} is due for renewal on {ren}. Please contact us if you need help."
        return f"Hello {client.name}, this is a reminder regarding your insurance policy renewal. Please contact us for any assistance."

    if draft_lang == "te":
        return f"నమస్కారం {client.name} గారు, మీ ఖాతాకు సంబంధించి చిన్న ఫాలో-అప్ సందేశం. మీకు ఏవైనా ప్రశ్నలు ఉంటే దయచేసి తెలియజేయండి."
    if draft_lang == "hi":
        return f"नमस्ते {client.name} जी, आपके खाते के संबंध में यह एक फॉलो-अप संदेश है। किसी भी प्रश्न के लिए कृपया संपर्क करें।"
    if draft_lang == "ta":
        return f"வணக்கம் {client.name}, உங்கள் நிதி பதிவுகள் குறித்த பின்தொடர் செய்தி இது. ஏதேனும் கேள்விகள் இருந்தால் தயவுசெய்து தெரியப்படுத்தவும்."
    return f"Hello {client.name}, this is a follow-up message regarding your financial records. Please let us know if you would like to schedule a call."


def build_confirm_response(
    evidence: EvidenceValidationResult,
    language: str | SupportedLanguage = SupportedLanguage.ENGLISH,
) -> AIResponse:
    """Build a ``confirm`` response previewing a follow-up callback without saving."""
    lang = _lang_code(language)
    client = evidence.client
    assert client is not None

    location = f" ({client.town})" if client.town else ""
    ref_date: Optional[str] = None
    if client.policies and client.policies[0].renewal_date:
        ref_date = format_date_localized(client.policies[0].renewal_date, lang)
    elif client.sips and client.sips[0].next_due:
        ref_date = format_date_localized(client.sips[0].next_due, lang)

    if lang == "te":
        date_note = f" (సంబంధిత గడువు తేదీ: {ref_date})" if ref_date else ""
        reply = f"ఫాలో-అప్ ప్రివ్యూ: {client.name}{location} కోసం కాల్‌బ్యాక్ రిమైండర్ సిద్ధంగా ఉంది{date_note}. సేవ్ చేయడానికి మీ నిర్ధారణ అవసరం."
    elif lang == "hi":
        date_note = f" (संबंधित देय तिथि: {ref_date})" if ref_date else ""
        reply = f"फॉलो-अप पूर्वावलोकन: {client.name}{location} के लिए कॉलबैक रिमाइंडर तैयार है{date_note}। इसे सहेजने के लिए आपकी पुष्टि आवश्यक है।"
    elif lang == "ta":
        date_note = f" (தொடர்புடைய தேதி: {ref_date})" if ref_date else ""
        reply = f"பின்தொடர் முன்னோட்டம்: {client.name}{location} க்கான கால்பேக் நினைவூட்டல் தயாராக உள்ளது{date_note}. சேமிக்க உங்கள் உறுதிப்படுத்தல் தேவை."
    else:
        date_note = f" (related due date: {ref_date})" if ref_date else ""
        reply = f"Follow-up preview for {client.name}{location}{date_note}. Please confirm explicitly before saving this callback task."

    return AIResponse(
        decision=ResponseDecision.CONFIRM,
        reply=reply,
        evidence=list(evidence.evidence_refs),
        draft=None,
    )


def build_parse_failure_response(
    error: GeminiClientError,
    language: str | SupportedLanguage = SupportedLanguage.ENGLISH,
) -> AIResponse:
    """Build a safe ``unavailable`` response when intent parsing fails due to AI failure."""
    lang = _lang_code(language)

    if isinstance(error, GeminiQuotaError):
        messages = {
            "en": "AI service quota is temporarily exhausted. Please try again later or select a client record directly.",
            "te": "AI సేవ కోటా తాత్కాలికంగా పూర్తయింది. దయచేసి తర్వాత మళ్లీ ప్రయత్నించండి లేదా నేరుగా క్లయింట్ రికార్డును ఎంచుకోండి.",
            "hi": "AI सेवा का कोटा अस्थायी रूप से समाप्त हो गया है। कृपया बाद में प्रयास करें या सीधे क्लाइंट रिकॉर्ड चुनें।",
            "ta": "AI சேவை வரம்பு தற்காலிகமாக முடிந்துவிட்டது. தயவுசெய்து பின்னர் முயற்சிக்கவும் அல்லது நேரடியாக வாடிக்கையாளர் பதிவைத் தேர்ந்தெடுக்கவும்.",
        }
    elif isinstance(error, (GeminiAuthError, GeminiConfigError, GeminiModelUnavailableError)):
        messages = {
            "en": "AI service is currently unavailable due to configuration or model availability. Please use direct record lookup.",
            "te": "కాన్ఫిగరేషన్ లేదా మోడల్ సమస్య వల్ల AI సేవ ప్రస్తుతం అందుబాటులో లేదు. దయచేసి నేరుగా రికార్డు పరిశీలన ఉపయోగించండి.",
            "hi": "कॉन्फ़िगरेशन या मॉडल उपलब्धता के कारण AI सेवा अभी उपलब्ध नहीं है। कृपया सीधे रिकॉर्ड खोज का उपयोग करें।",
            "ta": "கட்டமைப்பு அல்லது மாதிரி கிடைக்காமை காரணமாக AI சேவை தற்போது கிடைக்கவில்லை. நேரடி பதிவு தேடலைப் பயன்படுத்தவும்.",
        }
    elif isinstance(error, GeminiNetworkError):
        messages = {
            "en": "AI service is temporarily unreachable due to a network or service error. Please try again.",
            "te": "నెట్‌వర్క్ లేదా సర్వీస్ సమస్య వల్ల AI సేవ తాత్కాలికంగా అందుబాటులో లేదు. దయచేసి మళ్లీ ప్రయత్నించండి.",
            "hi": "नेटवर्क या सेवा त्रुटि के कारण AI सेवा अस्थायी रूप से अनुपलब्ध है। कृपया पुनः प्रयास करें।",
            "ta": "நெட்வொர்க் அல்லது சேவைப் பிழையால் AI சேவை தற்காலிகமாக அணுக முடியாமல் உள்ளது. தயவுசெய்து மீண்டும் முயற்சிக்கவும்.",
        }
    else:
        messages = {
            "en": "AI service could not process the request safely right now. Please try again.",
            "te": "AI సేవ ఈ అభ్యర్థనను ప్రస్తుతం సురక్షితంగా ప్రాసెస్ చేయలేకపోయింది. దయచేసి మళ్లీ ప్రయత్నించండి.",
            "hi": "AI सेवा अभी इस अनुरोध को सुरक्षित रूप से संसाधित नहीं कर सकी। कृपया पुनः प्रयास करें।",
            "ta": "AI சேவை இப்போது இந்த கோரிக்கையைப் பாதுகாப்பாகச் செயலாக்க முடியவில்லை. தயவுசெய்து மீண்டும் முயற்சிக்கவும்.",
        }

    return AIResponse(
        decision=ResponseDecision.UNAVAILABLE,
        reply=messages[lang],
        evidence=[],
        draft=None,
    )
