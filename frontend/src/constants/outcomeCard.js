/**
 * Outcome -> how a merger list card wears it, after the Android app's
 * MergerCard (ui/Common.kt):
 *
 * - `glyph`: the solid fill and ink of the outcome's shape at the head of the
 *   card (StatusGlyph). The same M3 colour roles as SOLID_STATUS_COLORS,
 *   built from the app's statusColors (src/theme/m3.js).
 * - `word`: the outcome in words beside the glyph, in its container ink
 *   (tone 30), so the status reads without looking at the shape. Over 7:1 on
 *   every tint below.
 * - `tint`: the card itself, in three steps by how much the outcome has to
 *   say. A live matter is white: nothing is decided yet. An approval, nine in
 *   ten of the register, is a light green (10%), enough to say "cleared"
 *   without turning a page of them into a wall of green. The rare outcomes a
 *   reader scans a list for (refused, ceased, suspended, referred) are the
 *   strongest, at 18% (35% for the pale amber; the suspension's container
 *   role, since 18% of its tone-40 brown is the refusal's pink). gray-600
 *   meta text clears 6:1 and the amber-800 "Overdue" 5.3:1 on the deepest.
 *
 * The first cut tinted every card at 18%, the live one in the brand green,
 * and an approved card and a live one came out all but the same colour.
 *
 * `name` and `meta` are the matter's name and its meta line, which on every
 * tint here are the page's ordinary dark text.
 *
 * The dashboard's grids (MergerGridCard) take the deep register instead
 * (DEEP_OUTCOME_CARD_STYLES below): a handful of cards, not a page of them,
 * so they can say the outcome as loudly as the detail page's header does.
 *
 * Full class strings are required so Tailwind's scanner keeps them at build
 * time.
 */
import { MERGER_STATUS } from './mergerStatus';
import { resolveStatusDisplay } from '../utils/statusDisplay';

const ON_TINT = {
  name: 'text-gray-900 group-hover:text-primary',
  meta: 'text-gray-600',
};

const EMERALD = {
  ...ON_TINT,
  glyph: 'bg-approved text-on-approved',
  word: 'text-on-approved-container',
  tint: 'bg-[#e6f2ee]',  // approved #047857 at 10% over white
};
const RED = {
  ...ON_TINT,
  glyph: 'bg-refused text-on-refused',
  word: 'text-on-refused-container',
  tint: 'bg-[#efdbda]',  // refused #a73830 at 18% over white
};

export const OUTCOME_CARD_STYLES = {
  [MERGER_STATUS.APPROVED]: EMERALD,
  [MERGER_STATUS.NOT_OPPOSED]: EMERALD,
  [MERGER_STATUS.NOT_APPROVED]: RED,
  [MERGER_STATUS.DECLINED]: RED,
  [MERGER_STATUS.REFERRED_TO_PHASE_2]: {
    ...ON_TINT,
    glyph: 'bg-referral-fixed-dim text-on-referral-fixed',
    word: 'text-on-referral-container',
    tint: 'bg-[#fde8b2]',  // referral-fixed-dim #f9bd22 at 35% over white
  },
  [MERGER_STATUS.UNDER_ASSESSMENT]: {
    ...ON_TINT,
    glyph: 'bg-primary text-on-primary',
    word: 'text-primary',
    tint: 'bg-white',
  },
  [MERGER_STATUS.ASSESSMENT_SUSPENDED]: {
    ...ON_TINT,
    glyph: 'bg-suspended text-on-suspended',
    word: 'text-on-suspended-container',
    tint: 'bg-suspended-container',
  },
  [MERGER_STATUS.ASSESSMENT_CEASED]: {
    ...ON_TINT,
    glyph: 'bg-ceased text-on-ceased',
    word: 'text-on-ceased-container',
    tint: 'bg-[#e7ddf1]',  // ceased #7a42b2 at 18% over white
  },
};

export const DEFAULT_OUTCOME_CARD_STYLE = {
  ...ON_TINT,
  glyph: 'bg-gray-600 text-white',
  word: 'text-gray-900',
  tint: 'bg-white',
};

/**
 * The deep register, for the dashboard's card grids: every card that is
 * tinted above is filled with its outcome's own colour role instead, the
 * fill the detail page's header gives a decided matter
 * (constants/outcomeHeader.js), so a matter is the same colour on its card
 * and its page. The card's own text turns to the role's `on-*` ink (white
 * clears 5.5:1 on approved and 6.5:1 on refused, ceased and suspended, at
 * full opacity, since a faded white drops under 4.5:1 on the green), and the glyph flips with it: the shape in that ink with the
 * outcome's colour inside, as the solid fill would vanish into the card. The
 * referral's yellow is too light for white, so it keeps its dark on-fixed ink
 * (10:1) and its glyph is that ink with the yellow inside. The flag badges keep their
 * own solid colours, which carry their own ink. A live matter stays white:
 * nothing is decided, and a recently-notified grid is all of them.
 *
 * The name's hover is an underline here, not the brand green, which would
 * sink into every fill.
 */
const DEEP_EMERALD = {
  glyph: 'bg-on-approved text-approved',
  word: 'text-on-approved',
  tint: 'bg-approved',
  name: 'text-on-approved group-hover:underline',
  meta: 'text-on-approved',
};
const DEEP_RED = {
  glyph: 'bg-on-refused text-refused',
  word: 'text-on-refused',
  tint: 'bg-refused',
  name: 'text-on-refused group-hover:underline',
  meta: 'text-on-refused',
};

export const DEEP_OUTCOME_CARD_STYLES = {
  ...OUTCOME_CARD_STYLES,
  [MERGER_STATUS.APPROVED]: DEEP_EMERALD,
  [MERGER_STATUS.NOT_OPPOSED]: DEEP_EMERALD,
  [MERGER_STATUS.NOT_APPROVED]: DEEP_RED,
  [MERGER_STATUS.DECLINED]: DEEP_RED,
  [MERGER_STATUS.REFERRED_TO_PHASE_2]: {
    glyph: 'bg-on-referral-fixed text-referral-fixed-dim',
    word: 'text-on-referral-fixed',
    tint: 'bg-referral-fixed-dim',
    name: 'text-on-referral-fixed group-hover:underline',
    meta: 'text-on-referral-fixed',
  },
  [MERGER_STATUS.ASSESSMENT_SUSPENDED]: {
    glyph: 'bg-on-suspended text-suspended',
    word: 'text-on-suspended',
    tint: 'bg-suspended',
    name: 'text-on-suspended group-hover:underline',
    meta: 'text-on-suspended',
  },
  [MERGER_STATUS.ASSESSMENT_CEASED]: {
    glyph: 'bg-on-ceased text-ceased',
    word: 'text-on-ceased',
    tint: 'bg-ceased',
    name: 'text-on-ceased group-hover:underline',
    meta: 'text-on-ceased',
  },
};

/** `deep`: the dashboard grids' register (DEEP_OUTCOME_CARD_STYLES). */
export function getOutcomeCardStyle(styleKey, { deep: isDeep = false } = {}) {
  const styles = isDeep ? DEEP_OUTCOME_CARD_STYLES : OUTCOME_CARD_STYLES;
  return styles[styleKey] || DEFAULT_OUTCOME_CARD_STYLE;
}

/** A matter's card style, given what StatusBadge would be given. */
export function getOutcomeCardStyleFor(statusInput, options) {
  return getOutcomeCardStyle(resolveStatusDisplay(statusInput).styleKey, options);
}

/** The outcome word's colour for a matter, given what StatusBadge would be given. */
export function getOutcomeCardWord(statusInput, options) {
  return getOutcomeCardStyleFor(statusInput, options).word;
}

/** The card tint for a matter, given what StatusBadge would be given. */
export function getOutcomeCardTint(statusInput, options) {
  return getOutcomeCardStyleFor(statusInput, options).tint;
}
