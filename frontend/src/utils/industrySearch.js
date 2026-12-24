import { divisionForCode } from './industryDivision';
import { tokenize } from './searchIndex';

const LEVELS = ['division', 'subdivision', 'group', 'class'];
const breadth = (industry) => LEVELS.indexOf(industry.level ?? 'class');

// Shorter than this, a word is still being typed and starts half the names.
const MIN_TOKEN = 3;

// Punctuation other than a space counts as a word break on both sides
// ("Non-Residential" matches "non-residential", "(except Internet" matches "except").
const PUNCT_RE = /[(),/-]/g;

/**
 * The industries a merger-list search names, busiest first.
 *
 * Unlike the merger search, a word has to *start* a word of the industry's
 * name: "port" should find Port Operators, not every Transport and Support
 * Services, since these sit above the mergers the reader may well have been
 * after instead. A search that is just a number is read as an ANZSIC code.
 *
 * @param {Object} data - `industries.json`: the tagged industries, and the
 *   `broader` levels above them (counted over their whole subtree, so where a
 *   code is in both, the broader entry's count is the one its page shows)
 * @param {string} query - The search box's text
 * @param {string} [division] - Division letter to keep to; without a query,
 *   the division itself is the match
 */
export function matchIndustries(data, query, division = '') {
  const rawQuery = (query || '').trim();
  if (!rawQuery && !division) return [];

  const tokens = tokenize(rawQuery.replace(PUNCT_RE, ' '));
  const hasBroader = Array.isArray(data?.broader);
  const byCode = new Map();
  for (const i of data?.industries || []) {
    // When `broader` is present, it owns every non-class code that should
    // appear in search (with full subtree counts and redundant same-name
    // ancestors already removed). Skipping non-class entries here keeps a
    // suppressed ancestor that happened to be tagged directly (e.g.
    // subdivision 27 "Gas Supply" alongside class 2700) from leaking back in
    // with its direct-only count.
    if (hasBroader && i.code.length < 4) continue;
    byCode.set(i.code, i);
  }
  for (const b of data?.broader || []) byCode.set(b.code, b);

  if (!tokens.length) {
    const chosen = division && byCode.get(division);
    return chosen ? [chosen] : [];
  }

  let matches;
  if (tokens.length === 1 && /^\d{2,4}$/.test(tokens[0])) {
    matches = (i) => i.code.startsWith(tokens[0]);
  } else if (tokens.some((t) => t.length >= MIN_TOKEN)) {
    matches = (i) => {
      const name = ` ${i.name.toLowerCase().replace(PUNCT_RE, ' ')}`;
      return tokens.every((t) => name.includes(` ${t}`));
    };
  } else {
    return [];
  }

  return [...byCode.values()]
    .filter((i) => i.name && matches(i) && (!division || divisionForCode(i.code) === division))
    .sort((a, b) => b.merger_count - a.merger_count
      || breadth(a) - breadth(b)
      || a.name.localeCompare(b.name));
}
