/**
 * FINTRIX M5 — Conservative Code-Switching Helper
 *
 * 1. Selects valid mixed-script recognizer hypotheses from Web Speech `maxAlternatives`
 *    when available (without inventing text).
 * 2. Provides opt-in, exact-match financial loanword suggestions for Tamil, Telugu,
 *    and Hindi mixed with English — never blindly transliterating and never modifying
 *    names, account numbers, amounts, dates, or financial IDs.
 */

const INDIC_SCRIPT_PATTERNS = Object.freeze({
  'ta-IN': /[\u0B80-\u0BFF]/,
  'te-IN': /[\u0C00-\u0C7F]/,
  'hi-IN': /[\u0900-\u097F]/,
});

const ASCII_WORD_PATTERN = /\b[A-Za-z]{2,}\b/;
const BOUNDARY_CHAR_PATTERN = /[\s.,!?;:()[\]{}"'“”‘’/\\|-]/;

/**
 * Exact-match, high-confidence financial/domain English loanwords written in
 * regional scripts. Intentionally excludes names, places, generic words, numbers,
 * dates, and financial identifiers to prevent false positives.
 */
const EXACT_FINANCIAL_TERM_MAPS = Object.freeze({
  'ta-IN': Object.freeze([
    ['மியூச்சுவல் ஃபண்ட்', 'mutual fund'],
    ['மியூச்சுவல் பண்ட்', 'mutual fund'],
    ['சேவிங்ஸ் அக்கவுண்ட்', 'savings account'],
    ['சேவிங்ஸ் அக்கவுன்ட்', 'savings account'],
    ['டிரான்சாக்ஷன்', 'transaction'],
    ['ட்ரான்சாக்ஷன்', 'transaction'],
    ['டிரான்ஸாக்ஷன்', 'transaction'],
    ['ஸ்டேட்மென்ட்', 'statement'],
    ['போர்ட்ஃபோலியோ', 'portfolio'],
    ['இன்சூரன்ஸ்', 'insurance'],
    ['பிரிமியம்', 'premium'],
    ['ப்ரீமியம்', 'premium'],
    ['அக்கவுண்ட்', 'account'],
    ['அக்கவுன்ட்', 'account'],
    ['கஸ்டமர்ஸ்', 'customers'],
    ['கஸ்டமர்', 'customer'],
    ['சேவிங்ஸ்', 'savings'],
    ['டீடெயில்ஸ்', 'details'],
    ['டீடைல்ஸ்', 'details'],
    ['பேலன்ஸ்', 'balance'],
    ['ரினியூவல்', 'renewal'],
    ['பாலிசி', 'policy'],
    ['எஸ்.ஐ.பி', 'SIP'],
    ['எஸ்ஐபி', 'SIP'],
    ['லோன்', 'loan'],
  ]),
  'te-IN': Object.freeze([
    ['మ్యూచువల్ ఫండ్', 'mutual fund'],
    ['సేవింగ్స్ అకౌంట్', 'savings account'],
    ['ట్రాన్సాక్షన్', 'transaction'],
    ['ట్రాన్జాక్షన్', 'transaction'],
    ['పోర్ట్‌ఫోలియో', 'portfolio'],
    ['పోర్ట్ఫోలియో', 'portfolio'],
    ['స్టేట్‌మెంట్', 'statement'],
    ['స్టేట్మెంట్', 'statement'],
    ['ఇన్సూరెన్స్', 'insurance'],
    ['ప్రీమియం', 'premium'],
    ['కస్టమర్', 'customer'],
    ['సేవింగ్స్', 'savings'],
    ['డీటెయిల్స్', 'details'],
    ['డెటైల్స్', 'details'],
    ['అకౌంట్', 'account'],
    ['బ్యాలెన్స్', 'balance'],
    ['రిన్యూవల్', 'renewal'],
    ['పాలసీ', 'policy'],
    ['ఎస్.ఐ.పి', 'SIP'],
    ['ఎస్ఐపి', 'SIP'],
    ['లోన్', 'loan'],
  ]),
  'hi-IN': Object.freeze([
    ['म्यूचुअल फंड', 'mutual fund'],
    ['सेविंग्स अकाउंट', 'savings account'],
    ['ट्रांज़ैक्शन', 'transaction'],
    ['ट्रांजैक्शन', 'transaction'],
    ['पोर्टफोलियो', 'portfolio'],
    ['स्टेटमेंट', 'statement'],
    ['इंश्योरेंस', 'insurance'],
    ['प्रीमियम', 'premium'],
    ['कस्टमर', 'customer'],
    ['सेविंग्स', 'savings'],
    ['डिटेल्स', 'details'],
    ['अकाउंट', 'account'],
    ['बैलेंस', 'balance'],
    ['रिन्यूअल', 'renewal'],
    ['पॉलिसी', 'policy'],
    ['एस.आई.पी', 'SIP'],
    ['एसआईपी', 'SIP'],
    ['लोन', 'loan'],
  ]),
});

/**
 * Return true when text contains both the target Indic script and at least one Latin word.
 *
 * @param {string} text
 * @param {string} languageTag
 * @returns {boolean}
 */
export function isMixedIndicAndEnglish(text, languageTag) {
  if (typeof text !== 'string' || !text.trim()) {
    return false;
  }
  const indicPattern = INDIC_SCRIPT_PATTERNS[languageTag];
  if (!indicPattern) {
    return false;
  }
  return indicPattern.test(text) && ASCII_WORD_PATTERN.test(text);
}

function extractNumericTokens(text) {
  return String(text || '').match(/\d+(?:[.,:/-]\d+)*/g) || [];
}

function hasSameNumericTokens(a, b) {
  const numsA = extractNumericTokens(a);
  const numsB = extractNumericTokens(b);
  if (numsA.length !== numsB.length) {
    return false;
  }
  return numsA.every((val, idx) => val === numsB[idx]);
}

function countNonWhitespaceChars(text) {
  return String(text || '').replace(/\s+/g, '').length;
}

/**
 * Inspect `SpeechRecognitionResult` alternatives (`maxAlternatives > 1`) and
 * prefer a valid mixed-script alternative when the primary guess (`result[0]`) is
 * not mixed-script, provided confidence and token integrity are preserved.
 *
 * @param {ArrayLike<{ transcript?: string, confidence?: number }>} result
 * @param {string} languageTag
 * @returns {{ transcript: string, rawTranscript: string, selectedIndex: number, alternativeSelected: boolean }}
 */
export function selectMixedScriptAlternative(result, languageTag) {
  const primaryText = typeof result?.[0]?.transcript === 'string' ? result[0].transcript.trim() : '';
  if (!result || typeof result.length !== 'number' || result.length <= 1 || !INDIC_SCRIPT_PATTERNS[languageTag]) {
    return {
      transcript: primaryText,
      rawTranscript: primaryText,
      selectedIndex: 0,
      alternativeSelected: false,
    };
  }

  if (!primaryText || isMixedIndicAndEnglish(primaryText, languageTag)) {
    return {
      transcript: primaryText,
      rawTranscript: primaryText,
      selectedIndex: 0,
      alternativeSelected: false,
    };
  }

  const primaryConfidence = typeof result[0]?.confidence === 'number' ? result[0].confidence : 0;
  const primaryCompactLen = countNonWhitespaceChars(primaryText);

  let bestIndex = 0;
  let bestText = primaryText;
  let bestScore = -1;

  for (let i = 1; i < result.length; i += 1) {
    const alt = result[i];
    const altText = typeof alt?.transcript === 'string' ? alt.transcript.trim() : '';
    if (!altText || !isMixedIndicAndEnglish(altText, languageTag)) {
      continue;
    }

    // Never accept an alternative that drops or alters numbers/dates/account digits.
    if (!hasSameNumericTokens(primaryText, altText)) {
      continue;
    }

    // Reject severely truncated hypotheses.
    const altCompactLen = countNonWhitespaceChars(altText);
    if (primaryCompactLen > 0 && altCompactLen < Math.floor(primaryCompactLen * 0.55)) {
      continue;
    }

    const altConfidence = typeof alt?.confidence === 'number' ? alt.confidence : 0;
    if (primaryConfidence > 0 && altConfidence > 0 && altConfidence < primaryConfidence - 0.15) {
      continue;
    }

    const latinMatches = altText.match(/[A-Za-z]{2,}/g) || [];
    const score = (altConfidence > 0 ? altConfidence * 100 : 50) + Math.min(latinMatches.length, 5);
    if (score > bestScore) {
      bestScore = score;
      bestIndex = i;
      bestText = altText;
    }
  }

  return {
    transcript: bestText,
    rawTranscript: primaryText,
    selectedIndex: bestIndex,
    alternativeSelected: bestIndex !== 0,
  };
}

function isBoundary(text, index) {
  if (index < 0 || index >= text.length) {
    return true;
  }
  return BOUNDARY_CHAR_PATTERN.test(text[index]);
}

/**
 * Produce conservative, exact-match financial loanword suggestions for a transcript.
 * Never mutates numbers, dates, account IDs, or unmapped words/names.
 *
 * @param {string} text
 * @param {string} languageTag
 * @returns {{
 *   rawTranscript: string,
 *   suggestedTranscript: string,
 *   suggestions: Array<{ from: string, to: string, index: number }>,
 *   hasChanges: boolean
 * }}
 */
export function suggestMixedScriptNormalization(text, languageTag) {
  const rawTranscript = typeof text === 'string' ? text : '';
  const termMap = EXACT_FINANCIAL_TERM_MAPS[languageTag];

  if (!rawTranscript.trim() || !termMap) {
    return {
      rawTranscript,
      suggestedTranscript: rawTranscript,
      suggestions: [],
      hasChanges: false,
    };
  }

  const replacements = [];
  const occupied = new Array(rawTranscript.length).fill(false);

  for (const [sourceTerm, targetTerm] of termMap) {
    let searchFrom = 0;
    while (searchFrom < rawTranscript.length) {
      const idx = rawTranscript.indexOf(sourceTerm, searchFrom);
      if (idx === -1) {
        break;
      }
      const end = idx + sourceTerm.length;
      searchFrom = end;

      if (!isBoundary(rawTranscript, idx - 1) || !isBoundary(rawTranscript, end)) {
        continue;
      }

      let overlaps = false;
      for (let pos = idx; pos < end; pos += 1) {
        if (occupied[pos]) {
          overlaps = true;
          break;
        }
      }
      if (overlaps) {
        continue;
      }

      for (let pos = idx; pos < end; pos += 1) {
        occupied[pos] = true;
      }
      replacements.push({ from: sourceTerm, to: targetTerm, index: idx, end });
    }
  }

  if (replacements.length === 0) {
    return {
      rawTranscript,
      suggestedTranscript: rawTranscript,
      suggestions: [],
      hasChanges: false,
    };
  }

  replacements.sort((a, b) => a.index - b.index);

  let output = '';
  let cursor = 0;
  for (const item of replacements) {
    output += rawTranscript.slice(cursor, item.index) + item.to;
    cursor = item.end;
  }
  output += rawTranscript.slice(cursor);

  return {
    rawTranscript,
    suggestedTranscript: output,
    suggestions: replacements.map(({ from, to, index }) => ({ from, to, index })),
    hasChanges: output !== rawTranscript,
  };
}
