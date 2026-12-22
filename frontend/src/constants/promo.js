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

import { AndroidIcon, GavelIcon, LiveTvIcon, SwapHorizIcon } from '../icons';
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

// The Tribunal's listing in Coles – Kalgoorlie (ACT 1 of 2026, MN-01068) on
// Tuesday 22 December 2026 at 2:15 pm AEDT, after the hearing of 9-19
// November. Links to the Federal Court's livestream of it. The listing
// doesn't say what it is for, so the banner only asks whether it's the decision.
export const KALGOORLIE_SITTING_START = new Date('2026-12-22T14:15:00+11:00');
// Gone by the end of the afternoon: a sitting to hand down a decision is
// short, and a banner for a livestream that has ended is a dead link.
export const KALGOORLIE_SITTING_PROMO_UNTIL = new Date('2026-12-22T17:00:00+11:00');

const sydneyDay = (date) =>
  new Intl.DateTimeFormat('en-CA', { timeZone: 'Australia/Sydney' }).format(date);

export const KALGOORLIE_TRIBUNAL_PROMO = {
  campaign: 'kalgoorlie-tribunal-2026-12-22',
  href: 'https://www.youtube.com/watch?v=fq1Fv49Muaw',
  icon: LiveTvIcon,
  title: 'Coles – Kalgoorlie is back before the Tribunal',
  description:
    'Decision time? Hearing on Tuesday 22 December at 2:15 pm AEDT. Watch the livestream',
  resolve: (now) => {
    if (now >= KALGOORLIE_SITTING_PROMO_UNTIL) return null;
    if (now >= KALGOORLIE_SITTING_START) {
      return {
        title: 'Live now: Coles – Kalgoorlie before the Tribunal',
        description: 'Decision time? Hearing under way since 2:15 pm AEDT. Watch the livestream',
      };
    }
    if (sydneyDay(now) === sydneyDay(KALGOORLIE_SITTING_START)) {
      return {
        description:
          'Decision time? Hearing today at 2:15 pm AEDT. Watch the livestream',
      };
    }
    return {};
  },
};

// The banner that replaces the livestream once the Tribunal has decided Coles –
// Kalgoorlie, one per outcome, written ahead so the day's change is a swap in
// DASHBOARD_PROMOS (`KALGOORLIE_DECISION_PROMOS.affirmed`) alongside the
// outcome in data/processed/tribunal_appeals.json. The wording matches the
// Bluesky and LinkedIn posts (post_bluesky.TRIBUNAL_*). It runs through the
// holidays, as the digest page's Australia Merged banner does.
export const KALGOORLIE_DECISION_PROMO_UNTIL = new Date('2027-01-09T00:00:00+11:00');

const kalgoorlieDecision = (outcome, title, description) => ({
  campaign: `kalgoorlie-tribunal-decision-${outcome}`,
  to: '/mergers/MN-01068',
  icon: GavelIcon,
  title,
  description,
  resolve: (now) => (now < KALGOORLIE_DECISION_PROMO_UNTIL ? {} : null),
});

export const KALGOORLIE_DECISION_PROMOS = {
  affirmed: kalgoorlieDecision(
    'affirmed',
    'Competition Tribunal affirms ACCC decision not to clear Coles – Kalgoorlie',
    'The refusal stands. Read the Tribunal\'s decision and the whole timeline',
  ),
  set_aside: kalgoorlieDecision(
    'set-aside',
    'Competition Tribunal sets aside ACCC decision and clears Coles – Kalgoorlie',
    'Cleared on review. Read the Tribunal\'s decision and the whole timeline',
  ),
  varied: kalgoorlieDecision(
    'varied',
    'Competition Tribunal varies ACCC determination on Coles – Kalgoorlie',
    'Read the Tribunal\'s decision and the whole timeline',
  ),
};

// REFILED_WAIVERS_PROMO, AUSTRALIA_MERGED_PROMO and ANDROID_TESTERS_PROMO are
// kept for reuse (Australia Merged above the Android testers, when both run).
export const DASHBOARD_PROMOS = [KALGOORLIE_DECISION_PROMOS.set_aside];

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
