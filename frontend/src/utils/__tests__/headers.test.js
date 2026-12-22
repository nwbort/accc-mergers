/* global process */
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

// Pages answers a URL with no file of its own with index.html (200), and a
// _headers rule applies to whatever it serves at a matching path. So a long
// Cache-Control on the build directory caches that HTML under a chunk's URL
// whenever a chunk is asked for before its deploy has reached an edge, or
// after a rollback, and no reload gets past it (16 Dec 2026). See _headers.

// Vitest runs with the frontend project dir as cwd.
const frontendRoot = process.cwd();
const read = (p) => readFileSync(resolve(frontendRoot, p), 'utf8');

const assetsDir = read('vite.config.js').match(/assetsDir:\s*'([^']+)'/)?.[1] ?? 'assets';

// A rule is a path line followed by its indented headers.
function headerRules() {
  return read('public/_headers')
    .split('\n')
    .filter((line) => line.trim() && !line.trim().startsWith('#'))
    .join('\n')
    .split(/\n(?=\S)/)
    .map((rule) => {
      const [path, ...headers] = rule.split('\n');
      return { path: path.trim(), headers: headers.map((h) => h.trim()) };
    });
}

// Pages' path syntax: `*` matches anything, `:name` one segment.
function matches(pattern, path) {
  const source = pattern
    .split(/(\*|:[A-Za-z]\w*)/)
    .map((part) => {
      if (part === '*') return '.*';
      if (part.startsWith(':')) return '[^/]+';
      return part.replace(/[.+?^${}()|[\]\\]/g, '\\$&');
    })
    .join('');
  return new RegExp(`^${source}$`).test(path);
}

describe('_headers', () => {
  it('puts the build output somewhere other than the directory cached as HTML until 2028', () => {
    expect(assetsDir).not.toBe('assets');
  });

  it('gives no long-lived Cache-Control to a path a missing chunk would be asked at', () => {
    const chunk = `/${assetsDir}/Dashboard-AbCd1234.js`;
    const covering = headerRules().filter((rule) => matches(rule.path, chunk));
    expect(covering.length).toBeGreaterThan(0); // the site-wide /* rule, at least
    for (const { path, headers } of covering) {
      for (const header of headers.filter((h) => /^cache-control:/i.test(h))) {
        expect(header, path).not.toMatch(/immutable/i);
        const maxAge = Number(header.match(/max-age=(\d+)/i)?.[1] ?? 0);
        expect(maxAge, path).toBe(0);
      }
    }
  });

  // Immutable, under a name with no hash: new bytes at the same URL would never
  // reach a returning visitor. To change the font, give it a new file name,
  // then update the rule and this pin.
  it('caches the font for good, and only at the exact path of the file it was written for', () => {
    const immutable = headerRules().filter(({ headers }) => headers.some((h) => /immutable/i.test(h)));
    expect(immutable.map(({ path }) => path)).toEqual(['/fonts/inter-latin.woff2']);
    const font = readFileSync(resolve(frontendRoot, 'public/fonts/inter-latin.woff2'));
    expect(createHash('sha256').update(font).digest('hex')).toBe(
      '3100e775e8616cd2611beecfa23a4263d7037586789b43f035236a2e6fbd4c62',
    );
  });

  it('would have caught the rule that broke the redesign deploy', () => {
    expect(matches('/assets/*', '/assets/Dashboard-AbCd1234.js')).toBe(true);
    expect(matches('/:dir/*', `/${assetsDir}/x.js`)).toBe(true);
    expect(matches('/sw.js', `/${assetsDir}/x.js`)).toBe(false);
  });
});
