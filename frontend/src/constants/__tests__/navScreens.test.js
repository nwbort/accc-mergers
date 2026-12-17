// @vitest-environment node
import { describe, expect, it } from 'vitest';
import resolveConfig from 'tailwindcss/resolveConfig';
import tailwindConfig from '../../../tailwind.config.js';
import { NAV_SCREENS } from '../navScreens';

// The prerendered navbar switches layout on Tailwind screens and the live one
// on matchMedia queries built from NAV_SCREENS: if the two drift, the bar
// changes when React mounts.
describe('NAV_SCREENS', () => {
  const { screens } = resolveConfig(tailwindConfig).theme;

  it('is what Tailwind switches the static navbar on', () => {
    expect(screens['nav-social']).toBe(NAV_SCREENS.social);
    expect(screens.md).toBe(NAV_SCREENS.condensed);
    expect(screens['nav-full']).toBe(NAV_SCREENS.full);
  });

  // min-width variants only cascade correctly when the screens are sorted.
  it('keeps the screens in width order', () => {
    const widths = Object.values(screens).map(parseFloat);
    expect(widths).toEqual([...widths].sort((a, b) => a - b));
  });

  it('opens up the layouts in order', () => {
    const { social, condensed, full } = NAV_SCREENS;
    expect(parseFloat(social)).toBeLessThan(parseFloat(condensed));
    expect(parseFloat(condensed)).toBeLessThan(parseFloat(full));
  });
});
