import { afterEach, describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { promoHideScript } from '../../../prerender.js';
import { PROMO_HIDE_STYLE_ID, promoDismissedKey } from '../../utils/promoDismissal';
import { render } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import PromoStack from '../../components/PromoStack';
import { ANDROID_TESTERS_PROMO, AUSTRALIA_MERGED_PROMO } from '../../constants/promo';

// The prerendered homepage's head script, run against a promo stack rendered
// as the build renders the dashboard's, as a browser would before first
// paint. Rendered once, up front and with nothing dismissed, as the build
// (which has no storage) does. A fixed pair rather than DASHBOARD_PROMOS, so
// the test still means something while the dashboard runs no banners.
const PROMOS = [AUSTRALIA_MERGED_PROMO, ANDROID_TESTERS_PROMO];
const built = renderToStaticMarkup(
  <MemoryRouter initialEntries={['/']}>
    <PromoStack promos={PROMOS} />
  </MemoryRouter>,
);
function load() {
  document.body.innerHTML = built;
  const campaigns = [...document.querySelectorAll('[data-promo-campaign]')].map((el) => el.dataset.promoCampaign);
  const script = promoHideScript(campaigns).replace(/^<script>|<\/script>$/g, '');
  new Function(script)();
  return campaigns;
}
const shown = (el) => getComputedStyle(el).display !== 'none';

describe('promoHideScript', () => {
  afterEach(() => {
    localStorage.clear();
    document.head.querySelectorAll('style').forEach((s) => s.remove());
    document.body.innerHTML = '';
  });

  it('shows every promo to a visitor who dismissed none', () => {
    const campaigns = load();
    expect(campaigns.length).toBeGreaterThan(0);
    for (const el of document.querySelectorAll('[data-promo-campaign], [data-promo-stack]')) {
      expect(shown(el)).toBe(true);
    }
  });

  it('hides a dismissed promo, and the stack once all are, before React mounts', () => {
    const campaigns = [...built.matchAll(/data-promo-campaign="([^"]+)"/g)].map((m) => m[1]);
    for (const c of campaigns) localStorage.setItem(promoDismissedKey(c), '1');
    load();
    for (const el of document.querySelectorAll('[data-promo-campaign]')) expect(shown(el)).toBe(false);
    expect(shown(document.querySelector('[data-promo-stack]'))).toBe(false);
  });

  // Left in place, a rule hiding the whole stack would also hide a campaign
  // that went live after the build, so PromoStack removes it once mounted.
  it('is lifted once PromoStack mounts and takes over', () => {
    const campaigns = [...built.matchAll(/data-promo-campaign="([^"]+)"/g)].map((m) => m[1]);
    for (const c of campaigns) localStorage.setItem(promoDismissedKey(c), '1');
    load();
    expect(document.getElementById(PROMO_HIDE_STYLE_ID)).toBeTruthy();
    render(
      <MemoryRouter>
        <PromoStack promos={PROMOS} />
      </MemoryRouter>,
    );
    expect(document.getElementById(PROMO_HIDE_STYLE_ID)).toBeNull();
  });

  it('writes nothing when the page was built without promos', () => {
    expect(promoHideScript([])).toBe('');
  });
});
