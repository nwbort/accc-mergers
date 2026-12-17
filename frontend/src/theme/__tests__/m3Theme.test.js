// @vitest-environment node
import { describe, it, expect } from 'vitest';
import fs from 'node:fs';
import process from 'node:process';
import { fileURLToPath } from 'node:url';
import { buildTheme } from '../m3';

const JSON_PATH = fileURLToPath(new URL('../m3-theme.json', import.meta.url));

// `npm run theme` sets this to rewrite the JSON from buildTheme().
if (process.env.UPDATE_M3_THEME) {
  fs.writeFileSync(JSON_PATH, `${JSON.stringify(buildTheme(), null, 2)}\n`);
}

const theme = JSON.parse(fs.readFileSync(JSON_PATH, 'utf8'));

function luminance(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

describe('m3-theme.json', () => {
  it('is what material-color-utilities builds (run `npm run theme`)', () => {
    expect(theme).toEqual(buildTheme());
  });

  it('keeps the brand green as primary', () => {
    expect(theme.colors.primary).toBe('#335145');
  });
});

describe('scheme contrast (WCAG 2.2 AA)', () => {
  const c = theme.colors;
  const surfaces = [
    'surface',
    'surface-container-lowest',
    'surface-container-low',
    'surface-container',
    'surface-container-high',
  ];

  it.each([
    ['on-primary', 'primary'],
    ['on-primary-container', 'primary-container'],
    ['on-secondary-container', 'secondary-container'],
    ['on-tertiary-container', 'tertiary-container'],
    ['on-error-container', 'error-container'],
  ])('%s text on %s clears 4.5:1', (fg, bg) => {
    expect(contrast(c[fg], c[bg])).toBeGreaterThanOrEqual(4.5);
  });

  it.each(surfaces)('muted text (gray-500), primary and on-surface-variant clear 4.5:1 on %s', (bg) => {
    expect(contrast(theme.gray[500], c[bg])).toBeGreaterThanOrEqual(4.5);
    expect(contrast(c.primary, c[bg])).toBeGreaterThanOrEqual(4.5);
    expect(contrast(c['on-surface-variant'], c[bg])).toBeGreaterThanOrEqual(4.5);
  });

  // A filled field's active indicator (TEXT_FIELD, the merger list's filter
  // selects) sits between the field's fill and the surface it is on, so it
  // has to clear the fill's hover tone and a set filter's tone as well.
  it.each([...surfaces, 'surface-container-highest', 'secondary-container'])(
    'a field outline clears 3:1 on %s (WCAG 1.4.11)',
    (bg) => {
      expect(contrast(c.outline, c[bg])).toBeGreaterThanOrEqual(3);
    },
  );

  it('keeps gray-600 and darker as body text on the darkest container', () => {
    for (const step of [600, 700, 800, 900]) {
      expect(contrast(theme.gray[step], c['surface-container-highest'])).toBeGreaterThanOrEqual(4.5);
    }
  });
});

describe('custom colour contrast (WCAG 2.2 AA)', () => {
  const c = theme.colors;
  const mix = (hex, share) => {
    // `hex` at `share` over white, as the cards' precomputed tints are mixed.
    const channel = (i) => Math.round(parseInt(hex.slice(i, i + 2), 16) * share + 255 * (1 - share));
    return `#${[1, 3, 5].map((i) => channel(i).toString(16).padStart(2, '0')).join('')}`;
  };
  const hover = (fill, ink) => {
    // M3's hover state layer: the ink at 8% over the fill.
    const channel = (i) => Math.round(parseInt(ink.slice(i, i + 2), 16) * 0.08 + parseInt(fill.slice(i, i + 2), 16) * 0.92);
    return `#${[1, 3, 5].map((i) => channel(i).toString(16).padStart(2, '0')).join('')}`;
  };
  const outcomes = ['approved', 'refused', 'ceased', 'suspended', 'referral', 'appeal', 'refiled', 'new-item'];
  const categories = ['blue', 'sky', 'teal', 'emerald', 'amber', 'orange', 'rose', 'purple'];

  it.each(outcomes)('%s: the on-colour and container ink clear 4.5:1, hovered or not', (name) => {
    expect(contrast(c[`on-${name}`], c[name])).toBeGreaterThanOrEqual(4.5);
    expect(contrast(c[`on-${name}`], hover(c[name], c[`on-${name}`]))).toBeGreaterThanOrEqual(4.5);
    expect(contrast(c[`on-${name}-container`], c[`${name}-container`])).toBeGreaterThanOrEqual(4.5);
  });

  it.each(['referral', 'waiver'])('the %s yellow carries its dark ink, hovered or not', (name) => {
    const [fill, ink] = [c[`${name}-fixed-dim`], c[`on-${name}-fixed`]];
    expect(contrast(ink, fill)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(ink, hover(fill, ink))).toBeGreaterThanOrEqual(4.5);
  });

  it('the waiver container carries its ink', () => {
    expect(contrast(c['on-waiver-container'], c['waiver-container'])).toBeGreaterThanOrEqual(4.5);
  });

  it.each(categories)('%s: the event tile ink clears 4.5:1 on its tile, on white and on the hover layer', (name) => {
    const ink = c[`on-${name}-container`];
    expect(contrast(ink, c[`${name}-container`])).toBeGreaterThanOrEqual(4.5);
    expect(contrast(ink, '#ffffff')).toBeGreaterThanOrEqual(4.5);
    expect(contrast(ink, hover('#ffffff', ink))).toBeGreaterThanOrEqual(4.5);
  });

  // The list cards' tints (constants/outcomeCard.js): an approval at 10%, the
  // rare outcomes at 18%, a suspension on its container.
  const cardTints = {
    approved: () => mix(c.approved, 0.1),
    refused: () => mix(c.refused, 0.18),
    ceased: () => mix(c.ceased, 0.18),
    suspended: () => c['suspended-container'],
  };
  it.each(Object.keys(cardTints))(
    "gray-600 meta text and the outcome's word clear 4.5:1 on a %s list card",
    (name) => {
      const tint = cardTints[name]();
      expect(contrast(theme.gray[600], tint)).toBeGreaterThanOrEqual(4.5);
      expect(contrast(c[`on-${name}-container`], tint)).toBeGreaterThanOrEqual(4.5);
    },
  );

  it('the error role clears 4.5:1 as text on white', () => {
    expect(contrast(c.error, '#ffffff')).toBeGreaterThanOrEqual(4.5);
  });
});

describe('colour families (WCAG 2.2 AA)', () => {
  const f = theme.families;

  it.each(Object.keys(f))('%s: text on `dark` clears 4.5:1 on white and on `pale`', (name) => {
    expect(contrast(f[name].dark, '#ffffff')).toBeGreaterThanOrEqual(4.5);
    expect(contrast(f[name].dark, f[name].pale)).toBeGreaterThanOrEqual(4.5);
  });

  it.each(['cleared', 'declined', 'ceased'])('%s is its outcome palette', (name) => {
    const outcome = { cleared: 'approved', declined: 'refused', ceased: 'ceased' }[name];
    expect(f[name].DEFAULT).toBe(theme.colors[outcome]);
    expect(f[name].pale).toBe(theme.colors[`${outcome}-container`]);
    expect(f[name].dark).toBe(theme.colors[`on-${outcome}-container`]);
  });
});
