import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

const read = (path) => readFileSync(resolve(import.meta.dirname, '../../../public', path), 'utf8');

const RULES = read('_redirects')
  .split('\n')
  .map((line) => line.trim())
  .filter((line) => line && !line.startsWith('#'))
  .map((line) => line.split(/\s+/));

describe('public/_redirects', () => {
  it('stays within what Cloudflare Pages will read', () => {
    // Pages drops the rest of the file past either limit, with nothing but a
    // line in the build log. An exact rule counts as one only above the first
    // rule with a splat or placeholder.
    const firstPattern = RULES.findIndex(([from]) => /\*|:[a-z]/i.test(from));
    expect(firstPattern).toBeLessThanOrEqual(2000);
    expect(RULES.length - firstPattern).toBeLessThanOrEqual(100);
  });

  it('has one rule per address', () => {
    const from = RULES.map(([source]) => source);
    expect(from.filter((source, i) => from.indexOf(source) !== i)).toEqual([]);
  });

  it('sends each retired party page to one that exists', () => {
    // Pages follows a redirect even where there is a page, so a rule for a
    // party still on the register would hide it.
    const live = new Set(JSON.parse(read('data/parties.json')).parties.map((party) => party.id));
    const rules = RULES.filter(([from]) => from.startsWith('/parties/'));
    const idIn = (path) => path.split('/')[2];
    expect(rules.length).toBeGreaterThan(0);
    expect(rules.filter(([from]) => live.has(idIn(from)))).toEqual([]);
    expect(rules.filter(([, to]) => !live.has(idIn(to)))).toEqual([]);
  });
});
