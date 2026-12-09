// @vitest-environment node
import { describe, expect, it } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

// The tonal tints (the merger cards, the detail page's live headers, the
// digest's sections, the callouts) are fixed colours mixed over white. They
// are written out as the mixed hex, with the recipe in a comment beside it,
// rather than as CSS color-mix(): a browser without color-mix() (Safari before
// 16.2, Chrome before 111) drops the whole declaration and draws no
// background at all. These guard both halves: no fixed colour goes back to
// color-mix(), and every written-out tint is what its comment says.

const SRC = fileURLToPath(new URL('../../', import.meta.url));

function sourceFiles(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return entry.name === '__tests__' ? [] : sourceFiles(full);
    return /\.(jsx?|css)$/.test(entry.name) ? [full] : [];
  });
}

const files = sourceFiles(SRC).map((file) => ({
  name: path.relative(SRC, file),
  lines: fs.readFileSync(file, 'utf8').split('\n'),
}));

function overWhite(hex, percent) {
  const share = percent / 100;
  return `#${[1, 3, 5]
    .map((i) => Math.round(parseInt(hex.slice(i, i + 2), 16) * share + 255 * (1 - share)))
    .map((c) => c.toString(16).padStart(2, '0'))
    .join('')}`;
}

describe('precomputed tints', () => {
  it('mixes no fixed colour with color-mix(); only currentColor needs it', () => {
    const offenders = files.flatMap(({ name, lines }) =>
      lines
        .map((line, i) => ({ line, at: `${name}:${i + 1}` }))
        .filter(({ line }) => /color-mix\(in_srgb,\s*#/i.test(line))
        .map(({ at }) => at),
    );
    expect(offenders).toEqual([]);
  });

  const tints = files.flatMap(({ name, lines }) =>
    lines.flatMap((line, i) => {
      const recipe = /\/\/\s*(#[0-9a-f]{6}) at (\d+)% over white/i.exec(line);
      const written = /bg-\[(#[0-9a-f]{6})\]/i.exec(line);
      return recipe && written
        ? [[`${name}:${i + 1}`, written[1].toLowerCase(), recipe[1], Number(recipe[2])]]
        : [];
    }),
  );

  it('finds the tints it checks', () => {
    expect(tints.length).toBeGreaterThan(15);
  });

  it.each(tints)('%s is %s, its recipe (%s at %d%%) over white', (_at, written, base, percent) => {
    expect(written).toBe(overWhite(base, percent));
  });
});
