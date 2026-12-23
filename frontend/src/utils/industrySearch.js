import { divisionForCode } from './industryDivision';
import { tokenize } from './searchIndex';

const LEVELS = ['division', 'subdivision', 'group', 'class'];
const breadth = (industry) => LEVELS.indexOf(industry.level ?? 'class');

// Shorter than this, a word is still being typed and starts half the names.
const MIN_TOKEN = 3;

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
  const byCode = new Map();
  for (const i of data?.industries || []) byCode.set(i.code, i);
  for (const b of data?.broader || []) byCode.set(b.code, b);

  const tokens = tokenize(query || '');
  if (!tokens.length) {
    const chosen = division && byCode.get(division);
    return chosen ? [chosen] : [];
  }

  let matches;
  if (tokens.length === 1 && /^\d{2,4}$/.test(tokens[0])) {
    matches = (i) => i.code.startsWith(tokens[0]);
  } else if (tokens.some((t) => t.length >= MIN_TOKEN)) {
    matches = (i) => {
      // Punctuation other than a space counts as a break: "(except Internet".
      const name = ` ${i.name.toLowerCase().replace(/[(),/-]/g, ' ')}`;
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
