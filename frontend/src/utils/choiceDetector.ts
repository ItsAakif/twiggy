// Conservative detector for agent choice questions. It runs on the final
// message.end text only and returns the option strings when the text is
// confidently a choice question, otherwise an empty array so the UI falls back
// to plain typing. English ("X or Y", "A, B or C") and common Hinglish ("ya",
// "ya phir") constructions are recognized. Anything ambiguous, prose-like or
// unsure returns no options: a false negative only costs a typed reply, while a
// false positive would put wrong chips under ordinary prose.

const MAX_LENGTH = 300;
const MAX_OPTIONS = 5;
const MAX_OPTION_LENGTH = 60;
const MAX_OPTION_WORDS = 8;

// Lead-in phrases stripped from the first option, matched case-insensitively at
// the start of the segment. Sorted longest first so "pick one" wins over "pick".
const PHRASES = [
  'what would you like',
  'what do you want',
  'would you like',
  'would you prefer',
  'do you want',
  'do you prefer',
  'shall i get',
  'should i get',
  'can i get',
  'could i get',
  'may i get',
  'shall i order',
  'should i order',
  'can i order',
  'could i order',
  'pick one',
  'choose one',
  'which one',
  'let me know',
  'tell me',
  'kya loge',
  'kya chahiye',
  'kya lenge',
  'i recommend',
  'i suggest',
  'either',
  'pick',
  'choose',
  'batao',
  'bolo',
  'bataye',
].sort((a, b) => b.length - a.length);

// Words that mark a segment as pure lead-in (a question frame carrying no
// option of its own), matched at the start with a word boundary.
const LEAD_IN_WORDS = [
  'what',
  'which',
  'who',
  'whom',
  'whose',
  'when',
  'where',
  'why',
  'how',
  'would',
  'could',
  'should',
  'shall',
  'do',
  'does',
  'did',
  'can',
  'may',
  'might',
  'must',
  'is',
  'are',
  'am',
  'was',
  'were',
  'will',
  'pick',
  'choose',
  'tell',
  'say',
  'let',
  'please',
  'kindly',
  'kya',
  'batao',
  'bolo',
  'bataye',
  'ya',
  'hi',
  'hello',
  'hey',
  'so',
  'well',
  'ok',
  'okay',
  'sure',
  'yes',
  'no',
  'thanks',
  'i',
  'we',
  'you',
  'he',
  'she',
  'they',
  'it',
  'this',
  'that',
  'these',
  'those',
  'there',
  'here',
];

const HINGLISH_DELIMITER = /\s+ya(?:\s+phir)?\s+/i;
const ENGLISH_DELIMITER = /\s+or\s+/i;
const WORD_CHAR = /[a-z0-9_]/;

function startsWithWord(text: string, word: string): boolean {
  const lower = text.toLowerCase();
  if (!lower.startsWith(word)) {
    return false;
  }
  if (lower.length === word.length) {
    return true;
  }
  return !WORD_CHAR.test(lower[word.length]);
}

// Last occurrence of a standalone word, so "from" inside "fromage" never cuts.
function lastIndexOfWord(text: string, word: string): number {
  const lower = text.toLowerCase();
  let index = lower.lastIndexOf(word);
  while (index !== -1) {
    const before = index === 0 ? ' ' : lower[index - 1];
    const afterIndex = index + word.length;
    const after = afterIndex >= lower.length ? ' ' : lower[afterIndex];
    if (!WORD_CHAR.test(before) && !WORD_CHAR.test(after)) {
      return index;
    }
    index = lower.lastIndexOf(word, index - 1);
  }
  return -1;
}

// Extracts the option hidden in the first segment, which may carry the question
// frame ("Would you like to order from X", "Pick one: X", "Kya loge"). Returns
// null when the segment is pure lead-in and contributes no option.
function extractFirstOption(segment: string): string | null {
  let rest = segment.trim();
  if (!rest) {
    return null;
  }
  const colon = rest.lastIndexOf(':');
  if (colon !== -1) {
    rest = rest.slice(colon + 1).trim();
  }
  for (const phrase of PHRASES) {
    if (startsWithWord(rest, phrase)) {
      rest = rest.slice(phrase.length).trim();
      break;
    }
  }
  const fromIndex = lastIndexOfWord(rest, 'from');
  const betweenIndex = lastIndexOfWord(rest, 'between');
  const cut = Math.max(fromIndex, betweenIndex);
  if (cut !== -1) {
    const word = cut === fromIndex ? 'from' : 'between';
    rest = rest.slice(cut + word.length).trim();
  }
  rest = rest.replace(/^(?:some|any)\s+/i, '').trim();
  if (!rest) {
    return null;
  }
  if (LEAD_IN_WORDS.some((word) => startsWithWord(rest, word))) {
    return null;
  }
  return rest;
}

function cleanOption(raw: string): string {
  return raw.replace(/[\s,.;:!?]+$/, '').trim();
}

// A label that opens with a lead-in word or an infinitive frame ("should I
// add ...", "to add ...") is a question fragment, not an option. This is
// checked inside isValidOption so every candidate is screened, not only the
// first extracted one. The infinitive marker is deliberately not part of
// LEAD_IN_WORDS: extractFirstOption treats a lead-in start as a pure frame
// and skips the segment, which would let the remaining fragments through as
// options; here the clause poisons the whole parse instead.
function opensWithClauseFrame(option: string): boolean {
  if (startsWithWord(option, 'to')) {
    return true;
  }
  return LEAD_IN_WORDS.some((word) => startsWithWord(option, word));
}

// One invalid option poisons the whole parse: a half-right chip row is worse
// than no chips, because the labels are sent back to the agent verbatim.
function isValidOption(option: string): boolean {
  if (option.length === 0 || option.length > MAX_OPTION_LENGTH) {
    return false;
  }
  if (!/[a-z0-9]/i.test(option)) {
    return false;
  }
  if (/^\d+$/.test(option)) {
    return false;
  }
  if (/[,?!;:<>\n\r]/.test(option)) {
    return false;
  }
  if (opensWithClauseFrame(option)) {
    return false;
  }
  return option.split(/\s+/).length <= MAX_OPTION_WORDS;
}

export function detectChoiceOptions(text: string): string[] {
  const trimmed = text.trim();
  if (!trimmed || trimmed.length > MAX_LENGTH) {
    return [];
  }
  if (!trimmed.endsWith('?')) {
    return [];
  }
  const body = trimmed.slice(0, -1).trim();
  if (!body) {
    return [];
  }
  const hasHinglish = HINGLISH_DELIMITER.test(body);
  const hasEnglish = ENGLISH_DELIMITER.test(body);
  // Both delimiters at once means mixed-language prose, not a clean choice.
  if (hasHinglish === hasEnglish) {
    return [];
  }
  const parts = body.split(hasHinglish ? HINGLISH_DELIMITER : ENGLISH_DELIMITER);
  if (parts.length < 2 || parts.length > MAX_OPTIONS) {
    return [];
  }
  const options: string[] = [];
  const segments = parts[0].split(',');
  const first = extractFirstOption(segments[0]);
  if (first !== null) {
    const option = cleanOption(first);
    if (!isValidOption(option)) {
      return [];
    }
    options.push(option);
  }
  for (const segment of segments.slice(1)) {
    const option = cleanOption(segment);
    if (!isValidOption(option)) {
      return [];
    }
    options.push(option);
  }
  for (const part of parts.slice(1)) {
    const option = cleanOption(part);
    if (!isValidOption(option)) {
      return [];
    }
    options.push(option);
  }
  if (options.length < 2 || options.length > MAX_OPTIONS) {
    return [];
  }
  return options;
}
