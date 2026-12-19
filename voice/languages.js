/**
 * FINTRIX M5 — Language Mapping & Normalization
 *
 * Maps short ISO codes (used by M2/M3) to BCP-47 speech tags (used by Web Speech API).
 * Only the four tested/target languages are enabled: English, Telugu, Hindi, Tamil.
 */

export const SUPPORTED_LANGUAGES = Object.freeze({
  en: Object.freeze({
    shortCode: 'en',
    bcp47: 'en-IN',
    label: 'English (India)',
    nativeLabel: 'English',
    samplePrompt: "What is Ravi Kumar's SIP amount in Medchal?",
  }),
  te: Object.freeze({
    shortCode: 'te',
    bcp47: 'te-IN',
    label: 'Telugu (India)',
    nativeLabel: 'తెలుగు',
    samplePrompt: 'రవి కుమార్ గారి SIP వివరాలు చెప్పండి.',
  }),
  hi: Object.freeze({
    shortCode: 'hi',
    bcp47: 'hi-IN',
    label: 'Hindi (India)',
    nativeLabel: 'हिन्दी',
    samplePrompt: 'फ़ातिमा की पॉलिसी कब रिन्यू होगी?',
  }),
  ta: Object.freeze({
    shortCode: 'ta',
    bcp47: 'ta-IN',
    label: 'Tamil (India)',
    nativeLabel: 'தமிழ்',
    samplePrompt: 'ரவி குமாரின் SIP விவரங்கள் என்ன?',
  }),
});

const ALIAS_TO_SHORT_CODE = Object.freeze({
  en: 'en',
  'en-in': 'en',
  te: 'te',
  'te-in': 'te',
  hi: 'hi',
  'hi-in': 'hi',
  ta: 'ta',
  'ta-in': 'ta',
});

/**
 * Resolve a language code ('en', 'te', 'hi', 'ta' or 'en-IN', etc.)
 * to its metadata object, or return null if unsupported.
 *
 * @param {string} language
 * @returns {Readonly<{shortCode: string, bcp47: string, label: string, nativeLabel: string, samplePrompt: string}> | null}
 */
export function resolveLanguageConfig(language) {
  if (typeof language !== 'string') {
    return null;
  }
  const normalized = language.trim().toLowerCase().replace(/_/g, '-');
  const shortCode = ALIAS_TO_SHORT_CODE[normalized];
  return shortCode ? SUPPORTED_LANGUAGES[shortCode] : null;
}

/**
 * Map a language input ('en', 'te', 'hi', 'ta', or BCP-47 variant) to BCP-47 ('en-IN', 'te-IN', 'hi-IN', 'ta-IN').
 * Returns null when the language is not in the supported M5 set.
 *
 * @param {string} language
 * @returns {string | null}
 */
export function normalizeLanguageTag(language) {
  const config = resolveLanguageConfig(language);
  return config ? config.bcp47 : null;
}

/**
 * Map a language input to the M3/M1 short code ('en', 'te', 'hi', 'ta').
 *
 * @param {string} language
 * @returns {string | null}
 */
export function toShortLanguageCode(language) {
  const config = resolveLanguageConfig(language);
  return config ? config.shortCode : null;
}
