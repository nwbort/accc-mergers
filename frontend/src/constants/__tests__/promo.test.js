import { describe, expect, it } from 'vitest';
import {
  ANDROID_TESTERS_PROMO,
  ANDROID_TESTER_MESSAGE,
  AUSTRALIA_MERGED_PROMO,
  DASHBOARD_PROMOS,
  DIGEST_PROMOS,
  MERGED_DIGEST_PROMO_UNTIL,
} from '../promo';

describe('the digest page\'s Australia Merged banner', () => {
  const [promo] = DIGEST_PROMOS;

  it("is the dashboard's banner, dismissed separately from the dashboard's", () => {
    expect(promo.to).toBe(AUSTRALIA_MERGED_PROMO.to);
    expect(promo.component).toBe(AUSTRALIA_MERGED_PROMO.component);
    expect(promo.campaign).not.toBe(AUSTRALIA_MERGED_PROMO.campaign);
    expect(DASHBOARD_PROMOS).toContain(AUSTRALIA_MERGED_PROMO);
  });

  it('runs to the end of Friday 8 January, Sydney time, and not a moment after', () => {
    expect(MERGED_DIGEST_PROMO_UNTIL.toISOString()).toBe('2027-01-08T13:00:00.000Z');
    expect(promo.resolve(new Date('2026-12-07T09:00:00+11:00'))).not.toBeNull();
    expect(promo.resolve(new Date('2027-01-08T23:59:00+11:00'))).not.toBeNull();
    expect(promo.resolve(new Date('2027-01-09T00:00:00+11:00'))).toBeNull();
  });
});

describe("the dashboard's Android tester banner", () => {
  it('runs under the Australia Merged banner', () => {
    expect(DASHBOARD_PROMOS.indexOf(ANDROID_TESTERS_PROMO))
      .toBe(DASHBOARD_PROMOS.indexOf(AUSTRALIA_MERGED_PROMO) + 1);
  });

  it('opens the feedback form with the request written and the email required', () => {
    const url = new URL(ANDROID_TESTERS_PROMO.to, 'https://mergers.fyi');
    expect(url.pathname).toBe('/feedback');
    expect(url.searchParams.get('message')).toBe(ANDROID_TESTER_MESSAGE);
    expect(url.searchParams.get('email')).toBe('required');
  });
});
