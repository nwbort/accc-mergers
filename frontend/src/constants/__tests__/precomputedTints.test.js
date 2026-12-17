// @vitest-environment node
import { describe, expect, it } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import m3 from '../../theme/m3-theme.json';

// The tonal tints (the merger cards, the detail page's live headers, the
// digest's sections, the callouts) are fixed colours mixed over white. They
// are written out as the mixed hex, with the recipe in a comment beside it,
// rather than as CSS color-mix(): a browser without color-mix() (Safari before
// 16.2, Chrome before 111) drops the whole declaration and draws no
// background at all. These guard both halves: no fixed colour goes back to
// color-mix(), and every written-out tint is what its comment says.
//
// A recipe may name the M3 role each colour came from ("approved #006c50 at
// 18% over white"; a hover state layer is "on-approved #ffffff at 8% over
// approved #006c50"), or a colour family or one of its shades ("phase-2
// #5d53a7", "phase-2-pale #e4dfff"), and a named role is held to the generated
// scheme, so regenerating the theme can't leave a tint mixed from the old
// colour.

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

function mix(hex, percent, over) {
  const share = percent / 100;
  return `#${[1, 3, 5]
    .map((i) => Math.round(parseInt(hex.slice(i, i + 2), 16) * share + parseInt(over.slice(i, i + 2), 16) * (1 - share)))
    .map((c) => c.toString(16).padStart(2, '0'))
    .join('')}`;
}

describe('precomputed tints', () => {
  it('mixes no fixed colour with color-mix(); only currentColor needs it', () => {
    // A theme() colour is as fixed as a hex one once Tailwind has built it.
    const offenders = files.flatMap(({ name, lines }) =>
      lines
        .map((line, i) => ({ line, at: `${name}:${i + 1}` }))
        .filter(({ line }) => /color-mix\(in_srgb,\s*(?!currentColor)/i.test(line))
        .map(({ at }) => at),
    );
    expect(offenders).toEqual([]);
  });

  const COLOUR = '(?:([a-z][a-z-]*) )?(#[0-9a-f]{6})';
  const RECIPE = new RegExp(`//\\s*${COLOUR} at (\\d+)% over (?:white|${COLOUR})`, 'i');

  const tints = files.flatMap(({ name, lines }) =>
    lines.flatMap((line, i) => {
      const recipe = RECIPE.exec(line);
      const written = /bg-\[(#[0-9a-f]{6})\]/i.exec(line);
      if (!recipe || !written) return [];
      const [, role, base, percent, overRole, over = '#ffffff'] = recipe;
      return [{
        at: `${name}:${i + 1}`,
        written: written[1].toLowerCase(),
        base: base.toLowerCase(),
        percent: Number(percent),
        over: over.toLowerCase(),
        roles: [[role, base], [overRole, over]].filter(([r]) => r),
      }];
    }),
  );

  it('finds the tints it checks', () => {
    expect(tints.length).toBeGreaterThan(15);
  });

  it.each(tints)('$at is $written, its recipe ($base at $percent% over $over)', ({ written, base, percent, over }) => {
    expect(written).toBe(mix(base, percent, over));
  });

  // A scheme role, or a family (its DEFAULT) or one of a family's shades.
  const themeColour = (role) => {
    if (m3.colors[role]) return m3.colors[role];
    if (m3.families[role]) return m3.families[role].DEFAULT;
    const shade = /^(.+)-(light|dark|pale)$/.exec(role);
    return shade ? m3.families[shade[1]]?.[shade[2]] : undefined;
  };

  it.each(tints.filter((t) => t.roles.length))('$at mixes the roles it names as the theme has them', ({ roles }) => {
    for (const [role, hex] of roles) {
      expect(themeColour(role), role).toBe(hex.toLowerCase());
    }
  });
});
