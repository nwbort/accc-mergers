/**
 * The promo banners the dashboard runs, in priority order.
 *
 * Everything that makes a campaign a campaign lives here; PromoStack stacks
 * every one the reader hasn't dismissed, top to bottom in this order, and the
 * rest move up when they dismiss one. Empty the list to run none.
 *
 * `campaign` keys the localStorage dismissal. To point a banner at something
 * new, give it a new id, so it comes back for everyone who dismissed the old
 * one; reusing an id keeps it hidden from them.
 *
 * A campaign links either inside the site (`to`) or out of it (`href`, opened
 * in a new tab). One whose wording changes with the clock carries
 * `resolve(now)`, returning the props to show at `now` (merged over the
 * campaign's own) or null to hide it; PromoStack re-reads it every minute.
 *
 * A campaign that wants a look of its own names a `component` taking the same
 * props as PromoCard (plus whatever else it carries); otherwise it is drawn
 * as a PromoCard.
 */

import { AndroidIcon, SwapHorizIcon } from '../icons';
import AustraliaMergedPromo from '../components/AustraliaMergedPromo';

// Waivers the ACCC declined that came back as formal notifications. Links to
// the /refiled-notifications page (nav label "Refiled waivers").
export const REFILED_WAIVERS_PROMO = {
  campaign: 'refiled-waivers',
  to: '/refiled-notifications',
  icon: SwapHorizIcon,
  title: 'Declined waiver? Often not the end of the road',
  description: 'See which waivers were re-filed as notifications, and how they fared',
};

// Australia Merged, the year in review. Seasonal, so it is a banner rather
// than a navbar link (see navPages.js), and drawn as the deck's own cover
// rather than as an ordinary banner.
export const AUSTRALIA_MERGED_PROMO = {
  campaign: 'australia-merged-2026',
  to: '/merged',
  component: AustraliaMergedPromo,
  eyebrow: '2026 year in review',
  title: 'Australia Merged',
  description: 'Year one of mandatory review. How well do you know what happened?',
  cta: 'Play the year in review',
};

// What the Android tester banner writes into the feedback form, which it opens
// with the email required: a sign-up is no use without a way to reply.
export const ANDROID_TESTER_MESSAGE =
  "I'd like to test the mergers.fyi Android app. Let me know how I can sign up!";

// A call for testers of the Android app. Shown to everyone, not sniffed from
// the user agent: the homepage is prerendered, and the pitch already says who
// it is for.
export const ANDROID_TESTERS_PROMO = {
  campaign: 'android-testers',
  to: `/feedback?message=${encodeURIComponent(ANDROID_TESTER_MESSAGE)}&email=required`,
  icon: AndroidIcon,
  title: 'Android user? Help test our new app',
  description: 'Follow mergers and get notified on your phone. Tell us you\'re keen and we\'ll add you to the test',
};

// None currently run. REFILED_WAIVERS_PROMO, AUSTRALIA_MERGED_PROMO and
// ANDROID_TESTERS_PROMO are kept for reuse (Australia Merged above the Android
// testers, when both run).
export const DASHBOARD_PROMOS = [];

// When the digest page stops carrying the Australia Merged banner: once Friday
// 8 January is over, Sydney time, so it sees out the holidays. The dashboard
// keeps it for as long as it stays in DASHBOARD_PROMOS.
export const MERGED_DIGEST_PROMO_UNTIL = new Date('2027-01-09T00:00:00+11:00');

// The digest page's Australia Merged banner: the dashboard's under a campaign
// id of its own, so each page is dismissed on its own (closing it on the
// dashboard leaves it on /digest). Kept for reuse but not currently run.
export const MERGED_DIGEST_PROMO = {
  ...AUSTRALIA_MERGED_PROMO,
  campaign: 'australia-merged-2026-digest',
  resolve: (now) => (now < MERGED_DIGEST_PROMO_UNTIL ? {} : null),
};

// The promo banners /digest runs, in priority order, as DASHBOARD_PROMOS.
// None currently run.
export const DIGEST_PROMOS = [];
