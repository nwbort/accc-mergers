/**
 * Canonical ACCC merger status, determination, and phase labels.
 *
 * These strings mirror the values published by the ACCC public register and
 * must match what appears in the generated JSON data pipeline output
 * (see scripts/constants/merger_status.py for the Python counterpart).
 * Renaming any value here would invalidate data in public/data/*.json.
 *
 * Source of truth:
 *   https://www.accc.gov.au/public-registers/mergers-registers
 */

// Values that appear in merger.status and merger.accc_determination.
export const MERGER_STATUS = {
  // merger.status
  UNDER_ASSESSMENT: 'Under assessment',
  ASSESSMENT_SUSPENDED: 'Assessment suspended',
  ASSESSMENT_COMPLETED: 'Assessment completed',
  ASSESSMENT_CEASED: 'Assessment ceased',

  // merger.accc_determination
  APPROVED: 'Approved',
  NOT_APPROVED: 'Not approved',
  DECLINED: 'Declined',
  NOT_OPPOSED: 'Not opposed',
  REFERRED_TO_PHASE_2: 'Referred to phase 2',

  // Display label rather than a register value — the ACCC records a
  // conditional clearance as a plain "Approved" with merger.has_conditions set
  // alongside. Charts that need the two to read as separate outcomes get this
  // label from the data pipeline (see scripts/constants/merger_status.py).
  APPROVED_WITH_CONDITIONS: 'Approved with conditions',
};

// Substrings of the values that appear in merger.stage (the register's full
// labels are "Phase 1 - initial assessment", "Phase 2 - detailed assessment",
// "Public benefit phase" and "Waiver application"), and the values of
// event.phase. Test a stage for the public benefit phase with
// isPublicBenefitStage rather than a bare includes(): its label isn't
// capitalised the way the other three are.
export const PHASES = {
  PHASE_1: 'Phase 1',
  PHASE_2: 'Phase 2',
  PUBLIC_BENEFITS: 'Public benefit',
  WAIVER: 'Waiver',
};

// The public benefit phase follows a Phase 2 determination that refused the
// acquisition or cleared it on conditions, if the parties apply within 21
// days. It runs 50 business days: the ACCC's public benefit assessment by day
// 20, the parties' responses (or a remedy offer) by day 35.
export function isPublicBenefitStage(stage) {
  return Boolean(stage) && stage.toLowerCase().includes(PHASES.PUBLIC_BENEFITS.toLowerCase());
}

// Abbreviated labels for the compact card header used by the dashboard's
// recent-determination cards and the Phase 2 completed-matters cards.
export const DETERMINATION_LABELS = {
  [MERGER_STATUS.ASSESSMENT_CEASED]: 'Ceased',
};

// True when a card entry records a clearance granted subject to conditions.
// The register publishes those as a plain "Approved" with has_conditions set
// alongside, so the card grids spell the difference out rather than letting a
// conditional clearance read as an unconditional one. The determination check
// keeps a stale flag from surfacing on any other outcome (mirrors StatusBadge).
export function isConditionalApproval(item) {
  return Boolean(item?.has_conditions) && item?.determination === MERGER_STATUS.APPROVED;
}

// True when a card entry's determination was decided in Phase 2 rather than
// Phase 1 or a waiver application. Excludes the Phase 2 referral event
// itself (determination_type "phase_transition"), whose label already reads
// "Referred to phase 2" — a Phase 2 chip beside it would be redundant.
export function isPhase2Determination(item) {
  return (
    Boolean(item?.stage) &&
    item.stage.includes(PHASES.PHASE_2) &&
    item?.determination_type !== 'phase_transition'
  );
}

// Fixed order for the Phase 2 outcome breakdowns, running cleared -> blocked,
// so a chart or bar doesn't reshuffle as determinations land. "Assessment
// ceased" sits last because it isn't a determination at all - it's a Phase 2
// review the parties withdrew from. Shared by the dashboard doughnut and the
// Phase 2 tracker's summary cards; both append any outcome not listed here
// rather than dropping it.
export const PHASE_2_OUTCOME_ORDER = [
  MERGER_STATUS.APPROVED,
  MERGER_STATUS.APPROVED_WITH_CONDITIONS,
  MERGER_STATUS.NOT_OPPOSED,
  MERGER_STATUS.NOT_APPROVED,
  MERGER_STATUS.DECLINED,
  MERGER_STATUS.ASSESSMENT_CEASED,
];

// Fallback Tailwind classes for StatusBadge when no specific status matches.
export const DEFAULT_STATUS_STYLE = 'bg-gray-100 text-gray-700 border-transparent';

// StatusBadge: status/determination → Tailwind classes. Tonal chips, as
// M3's: each outcome's container role with its on-container ink (src/theme/
// m3.js), with no outline (the border is transparent so a badge keeps its
// footprint beside a solid one). Container and ink are tones 90 and 30 of one
// palette, so every pair clears 4.5:1.
// Determinations take precedence over statuses in StatusBadge (see component).
export const STATUS_COLORS = {
  [MERGER_STATUS.APPROVED]: 'bg-approved-container text-on-approved-container border-transparent',
  [MERGER_STATUS.NOT_OPPOSED]: 'bg-approved-container text-on-approved-container border-transparent',
  [MERGER_STATUS.DECLINED]: 'bg-refused-container text-on-refused-container border-transparent',
  [MERGER_STATUS.NOT_APPROVED]: 'bg-refused-container text-on-refused-container border-transparent',
  [MERGER_STATUS.REFERRED_TO_PHASE_2]: 'bg-referral-container text-on-referral-container border-transparent',
  [MERGER_STATUS.UNDER_ASSESSMENT]: 'bg-primary-container text-on-primary-container border-transparent',
  [MERGER_STATUS.ASSESSMENT_SUSPENDED]: 'bg-suspended-container text-on-suspended-container border-transparent',
  [MERGER_STATUS.ASSESSMENT_COMPLETED]: DEFAULT_STATUS_STYLE,
  [MERGER_STATUS.ASSESSMENT_CEASED]: 'bg-ceased-container text-on-ceased-container border-transparent',
};

// StatusBadge: status/determination → the solid treatment.
//
// The tints above are pitched so a list of them reads as one calm surface.
// That is right for a page of mostly-similar outcomes and wrong wherever the
// result is the thing the reader came for, so the badge has a second, louder
// form that fills instead of tinting: the merger list wears it above every
// card's title, and the tinted form keeps it for the few outcomes below.
//
// These are the same fills the detail page paints its header with
// (constants/outcomeHeader.js) and the dashboard uses for its card grids
// (constants/cardStyles.js), so a result reads as the same colour everywhere.
// Each is an outcome's colour role with its on-colour ink (tone 40 and white),
// which clears 4.5:1 (WCAG 1.4.3), except the referral's yellow, which wears
// M3's fixed-dim tone with its dark ink for the same reason cardStyles gives
// it dark text. The border is set to the fill so a badge keeps its footprint
// in either form.
export const SOLID_STATUS_COLORS = {
  [MERGER_STATUS.APPROVED]: 'bg-approved text-on-approved border-approved',
  [MERGER_STATUS.NOT_OPPOSED]: 'bg-approved text-on-approved border-approved',
  [MERGER_STATUS.NOT_APPROVED]: 'bg-refused text-on-refused border-refused',
  [MERGER_STATUS.DECLINED]: 'bg-refused text-on-refused border-refused',
  [MERGER_STATUS.REFERRED_TO_PHASE_2]: 'bg-referral-fixed-dim text-on-referral-fixed border-referral-fixed-dim',
  [MERGER_STATUS.UNDER_ASSESSMENT]: 'bg-primary text-on-primary border-primary',
  [MERGER_STATUS.ASSESSMENT_SUSPENDED]: 'bg-suspended text-on-suspended border-suspended',
  [MERGER_STATUS.ASSESSMENT_COMPLETED]: 'bg-gray-600 text-white border-gray-600',
  [MERGER_STATUS.ASSESSMENT_CEASED]: 'bg-ceased text-on-ceased border-ceased',
};

export const DEFAULT_SOLID_STATUS_STYLE = 'bg-gray-600 text-white border-gray-600';

// Shape/typography shared by every badge's solid form — StatusBadge and
// AppealBadge both use it (AppealBadge sits directly beside StatusBadge on
// the merger list, e.g. "NOT APPROVED · UNDER APPEAL") so a solid badge
// can't drift into a different size or weight in just one of them. Colour is
// each badge's own concern and stays out of this constant.
export const SOLID_BADGE_SHAPE_CLASSES = 'px-2.5 py-1 rounded-full text-xs font-semibold leading-none';

// Shape of every badge's `glyph` form: the solid colours squeezed into a
// symbol-only square, for the merger table at phone width where the worded
// chips don't fit. 24px, so it also clears WCAG 2.5.8's target size should a
// glyph ever become interactive. Shared for the same reason as the shape above.
export const GLYPH_BADGE_SHAPE_CLASSES = 'w-6 h-6 rounded-full justify-center text-xs font-bold leading-none';

// Shape/typography of the flag badges' tinted form (Waiver, Refiled, Under
// appeal, judicial review, materially incomplete): the same 8px-cornered
// tonal chip StatusBadge's tint uses.
export const TINT_BADGE_SHAPE_CLASSES = 'px-2.5 py-1 rounded-lg text-xs font-medium leading-none';

// The outcomes that take the solid treatment even on the tinted badge. A
// refused or ceased matter is the one a reader is scanning a mixed list for,
// so it gets the contrast; the clearances that make up nine in ten matters on
// the register stay tinted and stay quiet.
export const EMPHATIC_OUTCOMES = [
  MERGER_STATUS.NOT_APPROVED,
  MERGER_STATUS.DECLINED,
  MERGER_STATUS.ASSESSMENT_CEASED,
];

// Digest.jsx color keys — correspond to the Tailwind color names declared in
// tailwind.config.js (see the `new-merger`, `cleared`, `declined`, `phase-1`,
// `phase-2` extensions under theme.extend.colors).
export const DIGEST_COLOR_KEYS = {
  NEW_MERGER: 'new-merger',
  CLEARED: 'cleared',
  DECLINED: 'declined',
  CEASED: 'ceased',
  TRIBUNAL_APPEAL: 'tribunal-appeal',
  PHASE_2_REFERRAL: 'phase-2-referral',
  PHASE_1: 'phase-1',
  PHASE_2: 'phase-2',
};

// Digest.jsx: color key → grouped Tailwind classes used across section headers,
// summary cards, and table rows. `tint` is the section's flat tone (its fill at
// 16% over white, as the merger cards tint theirs at 18%), worn by its heading
// band and its summary card. Full class names are required so Tailwind's
// scanner can detect them at build time (dynamic interpolation gets purged).
//
// `text` is the link colour inside the tables, so it uses each family's `dark`
// shade — the DEFAULT fills are chosen to work as bars and dots and several of
// them (cleared, phase-1, declined, phase-2-referral) sit under 4.5:1 as small
// text on white. `hoverText` adds an underline rather than another colour step:
// it keeps a hover cue now that resting and hover share a shade, and means the
// links aren't distinguished from the surrounding cell text by colour alone
// (WCAG 1.4.1).
export const DIGEST_COLOR_CLASSES = {
  [DIGEST_COLOR_KEYS.NEW_MERGER]: {
    borderLeft: 'border-l-new-merger',
    borderLight: 'border-new-merger-light/20',
    tint: 'bg-[#e5dfe4]',  // #5B3758 at 16% over white
    text: 'text-new-merger-dark',
    hoverText: 'hover:underline',
    cardBorder: 'border-new-merger-light/30',
    groupHoverText: 'group-hover:text-new-merger-dark',
    labelText: 'text-new-merger-dark',
  },
  [DIGEST_COLOR_KEYS.CLEARED]: {
    borderLeft: 'border-l-cleared',
    borderLight: 'border-cleared-light/20',
    tint: 'bg-[#d9f4eb]',  // #10b981 at 16% over white
    text: 'text-cleared-dark',
    hoverText: 'hover:underline',
    cardBorder: 'border-cleared-light/30',
    groupHoverText: 'group-hover:text-cleared-dark',
    labelText: 'text-cleared-dark',
  },
  [DIGEST_COLOR_KEYS.DECLINED]: {
    borderLeft: 'border-l-declined',
    borderLight: 'border-declined-light/20',
    tint: 'bg-[#fdedee]',  // #f49097 at 16% over white
    text: 'text-declined-dark',
    hoverText: 'hover:underline',
    cardBorder: 'border-declined-light/30',
    groupHoverText: 'group-hover:text-declined-dark',
    labelText: 'text-declined-dark',
  },
  [DIGEST_COLOR_KEYS.CEASED]: {
    borderLeft: 'border-l-ceased',
    borderLight: 'border-ceased-light/20',
    tint: 'bg-[#eedefc]',  // #9333ea at 16% over white
    text: 'text-ceased-dark',
    hoverText: 'hover:underline',
    cardBorder: 'border-ceased-light/30',
    groupHoverText: 'group-hover:text-ceased-dark',
    labelText: 'text-ceased-dark',
  },
  [DIGEST_COLOR_KEYS.TRIBUNAL_APPEAL]: {
    borderLeft: 'border-l-tribunal-appeal',
    borderLight: 'border-tribunal-appeal-light/20',
    tint: 'bg-[#dce6fc]',  // #2563eb at 16% over white
    text: 'text-tribunal-appeal-dark',
    hoverText: 'hover:underline',
    cardBorder: 'border-tribunal-appeal-light/30',
    groupHoverText: 'group-hover:text-tribunal-appeal-dark',
    labelText: 'text-tribunal-appeal-dark',
  },
  [DIGEST_COLOR_KEYS.PHASE_2_REFERRAL]: {
    borderLeft: 'border-l-phase-2-referral',
    borderLight: 'border-phase-2-referral-light/20',
    tint: 'bg-[#f9e9d7]',  // #d97706 at 16% over white
    text: 'text-phase-2-referral-dark',
    hoverText: 'hover:underline',
    cardBorder: 'border-phase-2-referral-light/30',
    groupHoverText: 'group-hover:text-phase-2-referral-dark',
    // A step darker than the family's own dark: that clears 4.5:1 on white
    // but only 4.2:1 on the section's amber tint, where this label sits.
    labelText: 'text-amber-800',
  },
  [DIGEST_COLOR_KEYS.PHASE_1]: {
    borderLeft: 'border-l-phase-1',
    borderLight: 'border-phase-1-light/20',
    tint: 'bg-[#f4eee5]',  // #B8935C at 16% over white
    text: 'text-phase-1-dark',
    hoverText: 'hover:underline',
    cardBorder: 'border-phase-1-light/30',
    groupHoverText: 'group-hover:text-phase-1-dark',
    labelText: 'text-phase-1-dark',
  },
  [DIGEST_COLOR_KEYS.PHASE_2]: {
    borderLeft: 'border-l-phase-2',
    borderLight: 'border-phase-2-light/20',
    tint: 'bg-[#e3e2ef]',  // #52489c at 16% over white
    text: 'text-phase-2-dark',
    hoverText: 'hover:underline',
    cardBorder: 'border-phase-2-light/30',
    groupHoverText: 'group-hover:text-phase-2-dark',
    labelText: 'text-phase-2-dark',
  },
};
