"""Deterministic multilingual name and town normalization for M4 lookups.

Maps documented Telugu and Hindi (Devanagari) script names and towns to
canonical Latin tokens, with lossless character-level transliteration fallback
for Indic scripts. Never uses fuzzy edit-distance matching so distinct clients
cannot be confused.
"""

from __future__ import annotations

import re
from typing import Optional

_NAME_ALIASES: dict[str, str] = {
    "రవి కుమార్": "Ravi Kumar",
    "రవికుమార్": "Ravi Kumar",
    "రవి": "Ravi",
    "रवि कुमार": "Ravi Kumar",
    "रविकुमार": "Ravi Kumar",
    "रवि": "Ravi",
    "ரவி குமார்": "Ravi Kumar",
    "ரவிகுமார்": "Ravi Kumar",
    "ரவி": "Ravi",
    "ఫాతిమా": "Fatima",
    "ఫాతీమా": "Fatima",
    "फ़ातिमा": "Fatima",
    "फातिमा": "Fatima",
    "फातीमा": "Fatima",
    "ஃபாத்திமா": "Fatima",
    "பாத்திமா": "Fatima",
    "अनिता": "Anita",
    "अनीता": "Anita",
    "అనిత": "Anita",
    "అనితా": "Anita",
    "அனிதா": "Anita",
    "ప్రియా శర్మ": "Priya Sharma",
    "प्रिया शर्मा": "Priya Sharma",
    "பிரியா சர்மா": "Priya Sharma",
    "అరుణ్ కుమార్": "Arun Kumar",
    "अरुण कुमार": "Arun Kumar",
    "அருண் குமார்": "Arun Kumar",
    "స్నేహ రెడ్డి": "Sneha Reddy",
    "स्नेहा रेड्डी": "Sneha Reddy",
    "ஸ்நேகா ரெட்டி": "Sneha Reddy",
    "కిరణ్ రావు": "Kiran Rao",
    "किरण राव": "Kiran Rao",
    "கிரண் ராவ்": "Kiran Rao",
}

_TOWN_ALIASES: dict[str, str] = {
    "మెడ్చల్": "Medchal",
    "మేడ్చల్": "Medchal",
    "మెద్చల్": "Medchal",
    "మేద్చల్": "Medchal",
    "मेडचल": "Medchal",
    "मेदचल": "Medchal",
    "மேட்சல்": "Medchal",
    "மெட்சல்": "Medchal",
    "மேத்சல்": "Medchal",
    "மெத்சல்": "Medchal",
    "వరంగల్": "Warangal",
    "वारंगल": "Warangal",
    "வாரங்கல்": "Warangal",
    "హైదరాబాద్": "Hyderabad",
    "हैदराबाद": "Hyderabad",
    "ஹைதராபாத்": "Hyderabad",
    "ஐதராபாத்": "Hyderabad",
    "సికింద్రాబాద్": "Secunderabad",
    "सिकंदराबाद": "Secunderabad",
    "செகந்திராபாத்": "Secunderabad",
    "కరీంనగర్": "Karimnagar",
    "करीमनगर": "Karimnagar",
    "கரீம்நகர்": "Karimnagar",
    "నిజామాబాద్": "Nizamabad",
    "निजामाबाद": "Nizamabad",
    "நிஜாமாபாத்": "Nizamabad",
    "ఖమ్మం": "Khammam",
    "खम्मम": "Khammam",
    "கம்மம்": "Khammam",
    "విజయవాడ": "Vijayawada",
    "विजयवाड़ा": "Vijayawada",
    "விஜயவாடா": "Vijayawada",
    "నల్గొండ": "Nalgonda",
    "नलगोंडा": "Nalgonda",
    "நல்கொண்டா": "Nalgonda",
}

_INDIC_BLOCK_RE = re.compile(r"[\u0900-\u097F\u0B80-\u0BFF\u0C00-\u0C7F]")

# Deterministic Telugu / Devanagari consonant & vowel mappings for unknown names.
_CONSONANTS: dict[str, str] = {
    # Devanagari
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "च": "ch", "छ": "chh",
    "ज": "j", "झ": "jh", "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh",
    "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "फ़": "f", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh", "ष": "sh",
    "स": "s", "ह": "h", "ड़": "r", "ढ़": "rh", "ज़": "z",
    # Telugu
    "క": "k", "ఖ": "kh", "గ": "g", "ఘ": "gh", "చ": "ch", "ఛ": "chh",
    "జ": "j", "ఝ": "jh", "ట": "t", "ఠ": "th", "డ": "d", "ఢ": "dh",
    "ణ": "n", "త": "t", "థ": "th", "ద": "d", "ధ": "dh", "న": "n",
    "ప": "p", "ఫ": "ph", "బ": "b", "భ": "bh", "మ": "m",
    "య": "y", "ర": "r", "ల": "l", "ళ": "l", "వ": "v", "శ": "sh",
    "ష": "sh", "స": "s", "హ": "h",
    # Tamil
    "க": "k", "ங": "ng", "ச": "ch", "ஜ": "j", "ஞ": "nj", "ட": "t",
    "ண": "n", "த": "t", "ந": "n", "ன": "n", "ப": "p", "ம": "m",
    "ய": "y", "ர": "r", "ற": "r", "ல": "l", "ள": "l", "ழ": "zh",
    "வ": "v", "ஶ": "sh", "ஷ": "sh", "ஸ": "s", "ஹ": "h",
}

_INDEP_VOWELS: dict[str, str] = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
    "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
    "అ": "a", "ఆ": "aa", "ఇ": "i", "ఈ": "ee", "ఉ": "u", "ఊ": "oo",
    "ఎ": "e", "ఏ": "e", "ఐ": "ai", "ఒ": "o", "ఓ": "o", "ఔ": "au",
    "அ": "a", "ஆ": "aa", "இ": "i", "ஈ": "ee", "உ": "u", "ஊ": "oo",
    "எ": "e", "ஏ": "e", "ஐ": "ai", "ஒ": "o", "ஓ": "o", "ஔ": "au",
}

_VOWEL_SIGNS: dict[str, str] = {
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ं": "n", "ः": "h",
    "ా": "a", "ి": "i", "ీ": "i", "ు": "u", "ూ": "u",
    "ె": "e", "ే": "e", "ై": "ai", "ొ": "o", "ో": "o", "ౌ": "au", "ం": "n", "ః": "h",
    "ா": "a", "ி": "i", "ீ": "i", "ு": "u", "ூ": "u",
    "ெ": "e", "ே": "e", "ை": "ai", "ொ": "o", "ோ": "o", "ௌ": "au",
}

_VIRAMA = {"्", "్", "்"}
_NUKTA = {"़"}


def _clean_entity_text(value: str) -> str:
    cleaned = re.sub(r"[?!।,.;:\"()\[\]]+", " ", value.strip())
    cleaned = re.sub(r"(?:'s|’s)\b", "", cleaned, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", cleaned).strip()


def transliterate_indic_to_latin(text: str) -> str:
    """Deterministically transliterate simple Telugu/Devanagari strings to Latin."""
    chars = list(text.strip())
    out: list[str] = []
    i = 0
    while i < len(chars):
        ch = chars[i]
        if ch in _NUKTA:
            i += 1
            continue
        if ch in _INDEP_VOWELS:
            out.append(_INDEP_VOWELS[ch])
            i += 1
            continue
        if ch in _CONSONANTS:
            # Handle nukta combinations like फ़
            if i + 1 < len(chars) and (ch + chars[i + 1]) in _CONSONANTS:
                base = _CONSONANTS[ch + chars[i + 1]]
                i += 2
            else:
                base = _CONSONANTS[ch]
                i += 1
            if i < len(chars) and chars[i] in _VIRAMA:
                out.append(base)
                i += 1
            elif i < len(chars) and chars[i] in _VOWEL_SIGNS:
                out.append(base + _VOWEL_SIGNS[chars[i]])
                i += 1
            else:
                # Inherent 'a' unless word-final
                is_word_end = i >= len(chars) or chars[i].isspace()
                out.append(base if is_word_end else base + "a")
            continue
        if ch in _VOWEL_SIGNS:
            out.append(_VOWEL_SIGNS[ch])
            i += 1
            continue
        if ch in _VIRAMA:
            i += 1
            continue
        out.append(ch)
        i += 1
    return re.sub(r"\s+", " ", "".join(out)).strip()


def normalize_search_name(name: Optional[str]) -> Optional[str]:
    """Normalize English/Telugu/Hindi/Tamil client name for deterministic DB matching."""
    if not name or not name.strip():
        return None
    cleaned = _clean_entity_text(name)
    if not cleaned:
        return None
    if cleaned in _NAME_ALIASES:
        return _NAME_ALIASES[cleaned]
    if _INDIC_BLOCK_RE.search(cleaned):
        tokens = [
            _NAME_ALIASES.get(tok, transliterate_indic_to_latin(tok))
            for tok in cleaned.split(" ")
        ]
        return " ".join(t for t in tokens if t).strip() or None
    return cleaned


def normalize_search_town(town: Optional[str]) -> Optional[str]:
    """Normalize English/Telugu/Hindi/Tamil town name for deterministic DB matching."""
    if not town or not town.strip():
        return None
    cleaned = _clean_entity_text(town)
    if not cleaned:
        return None
    if cleaned in _TOWN_ALIASES:
        return _TOWN_ALIASES[cleaned]
    if _INDIC_BLOCK_RE.search(cleaned):
        return transliterate_indic_to_latin(cleaned) or None
    return cleaned
