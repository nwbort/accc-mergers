import { describe, expect, it } from 'vitest';
import m3 from '../../theme/m3-theme.json';
import { MERGER_STATUS } from '../mergerStatus';
import { DEEP_OUTCOME_CARD_STYLES, OUTCOME_CARD_STYLES, getOutcomeCardStyle } from '../outcomeCard';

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

// The M3 role a `bg-*` / `text-*` class names, read from the generated scheme.
const role = (cls, prefix) => {
  const name = cls.split(' ').find((c) => c.startsWith(prefix)).slice(prefix.length);
  return m3.colors[name];
};

const DEEP = Object.entries(DEEP_OUTCOME_CARD_STYLES).filter(
  ([, style]) => style !== OUTCOME_CARD_STYLES[MERGER_STATUS.UNDER_ASSESSMENT],
);

describe('deep outcome cards (the dashboard grids)', () => {
  it('fills every outcome but a live one', () => {
    expect(DEEP.map(([key]) => key).sort()).toEqual(
      Object.keys(OUTCOME_CARD_STYLES).filter((k) => k !== MERGER_STATUS.UNDER_ASSESSMENT).sort(),
    );
    expect(getOutcomeCardStyle(MERGER_STATUS.UNDER_ASSESSMENT, { deep: true }).tint).toBe('bg-white');
  });

  it.each(DEEP)('keeps the text on %s over 4.5:1 (WCAG 1.4.3)', (_, style) => {
    const fill = role(style.tint, 'bg-');
    expect(fill).toBeDefined();
    for (const key of ['word', 'name', 'meta']) {
      expect(contrast(role(style[key], 'text-'), fill)).toBeGreaterThanOrEqual(4.5);
    }
  });

  it.each(DEEP)('draws the glyph on %s in the card ink, the outcome inside it', (_, style) => {
    // The solid glyph would vanish into a card of its own colour.
    expect(role(style.glyph, 'bg-')).toBe(role(style.word, 'text-'));
    expect(role(style.glyph, 'text-')).toBe(role(style.tint, 'bg-'));
  });

  it('leaves the merger list on its tints', () => {
    expect(getOutcomeCardStyle(MERGER_STATUS.APPROVED).tint).toBe('bg-[#e6f2ee]');
  });
});
