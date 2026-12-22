import { describe, expect, it } from 'vitest';
import {
  ANDROID_TESTERS_PROMO,
  ANDROID_TESTER_MESSAGE,
  AUSTRALIA_MERGED_PROMO,
  DASHBOARD_PROMOS,
  KALGOORLIE_DECISION_PROMOS,
  KALGOORLIE_TRIBUNAL_PROMO,
  MERGED_DIGEST_PROMO,
  MERGED_DIGEST_PROMO_UNTIL,
} from '../promo';

describe('the digest page\'s Australia Merged banner', () => {
  const promo = MERGED_DIGEST_PROMO;

  it("is the dashboard's banner, dismissed separately from the dashboard's", () => {
    expect(promo.to).toBe(AUSTRALIA_MERGED_PROMO.to);
    expect(promo.component).toBe(AUSTRALIA_MERGED_PROMO.component);
    expect(promo.campaign).not.toBe(AUSTRALIA_MERGED_PROMO.campaign);
  });

  it('runs to the end of Friday 8 January, Sydney time, and not a moment after', () => {
    expect(MERGED_DIGEST_PROMO_UNTIL.toISOString()).toBe('2027-01-08T13:00:00.000Z');
    expect(promo.resolve(new Date('2026-12-07T09:00:00+11:00'))).not.toBeNull();
    expect(promo.resolve(new Date('2027-01-08T23:59:00+11:00'))).not.toBeNull();
    expect(promo.resolve(new Date('2027-01-09T00:00:00+11:00'))).toBeNull();
  });
});

describe("the dashboard's Android tester banner", () => {
  it('opens the feedback form with the request written and the email required', () => {
    const url = new URL(ANDROID_TESTERS_PROMO.to, 'https://mergers.fyi');
    expect(url.pathname).toBe('/feedback');
    expect(url.searchParams.get('message')).toBe(ANDROID_TESTER_MESSAGE);
    expect(url.searchParams.get('email')).toBe('required');
  });
});

describe("the dashboard's Coles – Kalgoorlie Tribunal banner", () => {
  const promo = KALGOORLIE_TRIBUNAL_PROMO;
  const at = (iso) => promo.resolve(new Date(iso));

  it('has given way to the decision on the dashboard, and links out to the livestream', () => {
    expect(DASHBOARD_PROMOS).not.toContain(promo);
    expect(DASHBOARD_PROMOS).toContain(KALGOORLIE_DECISION_PROMOS.affirmed);
    expect(new URL(promo.href).hostname).toBe('www.youtube.com');
    expect(promo.to).toBeUndefined();
  });

  it('names the day until it comes, then says today', () => {
    expect(at('2026-12-21T20:00:00+11:00')).toEqual({});
    expect(at('2026-12-22T00:00:00+11:00').description).toBe('Decision time? Hearing today at 2:15 pm AEDT. Watch the livestream');
    expect(at('2026-12-22T14:14:00+11:00').description).toMatch(/today/);
  });

  it('reads as live from 2:15 pm, Sydney time, and is gone at 5 pm', () => {
    expect(at('2026-12-22T14:15:00+11:00').title).toMatch(/^Live now/);
    expect(at('2026-12-22T16:59:00+11:00').title).toMatch(/^Live now/);
    expect(at('2026-12-22T17:00:00+11:00')).toBeNull();
    expect(at('2026-12-23T09:00:00+11:00')).toBeNull();
  });
});

describe("the Coles – Kalgoorlie decision banners, written ahead", () => {
  it('has one per outcome, each linking to the matter and dismissed on its own', () => {
    const promos = Object.values(KALGOORLIE_DECISION_PROMOS);
    expect(Object.keys(KALGOORLIE_DECISION_PROMOS).sort()).toEqual(['affirmed', 'set_aside', 'varied']);
    expect(new Set(promos.map((p) => p.campaign)).size).toBe(promos.length);
    for (const promo of promos) {
      expect(promo.to).toBe('/mergers/MN-01068');
      expect(promo.title).toMatch(/^Competition Tribunal .*Coles – Kalgoorlie$/);
    }
  });

  it('runs through the holidays, to the end of Friday 8 January', () => {
    const { affirmed } = KALGOORLIE_DECISION_PROMOS;
    expect(affirmed.resolve(new Date('2026-12-22T15:00:00+11:00'))).toEqual({});
    expect(affirmed.resolve(new Date('2027-01-08T23:59:00+11:00'))).toEqual({});
    expect(affirmed.resolve(new Date('2027-01-09T00:00:00+11:00'))).toBeNull();
  });
});
