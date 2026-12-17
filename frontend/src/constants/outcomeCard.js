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
 * Full class strings are required so Tailwind's scanner keeps them at build
 * time.
 */
import { MERGER_STATUS } from './mergerStatus';
import { resolveStatusDisplay } from '../utils/statusDisplay';

const EMERALD = {
  glyph: 'bg-approved text-on-approved',
  word: 'text-on-approved-container',
  tint: 'bg-[#e6f2ee]',  // approved #047857 at 10% over white
};
const RED = {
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
    glyph: 'bg-referral-fixed-dim text-on-referral-fixed',
    word: 'text-on-referral-container',
    tint: 'bg-[#fde8b2]',  // referral-fixed-dim #f9bd22 at 35% over white
  },
  [MERGER_STATUS.UNDER_ASSESSMENT]: {
    glyph: 'bg-primary text-on-primary',
    word: 'text-primary',
    tint: 'bg-white',
  },
  [MERGER_STATUS.ASSESSMENT_SUSPENDED]: {
    glyph: 'bg-suspended text-on-suspended',
    word: 'text-on-suspended-container',
    tint: 'bg-suspended-container',
  },
  [MERGER_STATUS.ASSESSMENT_CEASED]: {
    glyph: 'bg-ceased text-on-ceased',
    word: 'text-on-ceased-container',
    tint: 'bg-[#e7ddf1]',  // ceased #7a42b2 at 18% over white
  },
};

export const DEFAULT_OUTCOME_CARD_STYLE = {
  glyph: 'bg-gray-600 text-white',
  word: 'text-gray-900',
  tint: 'bg-white',
};

export function getOutcomeCardStyle(styleKey) {
  return OUTCOME_CARD_STYLES[styleKey] || DEFAULT_OUTCOME_CARD_STYLE;
}

/** The outcome word's colour for a matter, given what StatusBadge would be given. */
export function getOutcomeCardWord(statusInput) {
  return getOutcomeCardStyle(resolveStatusDisplay(statusInput).styleKey).word;
}

/** The card tint for a matter, given what StatusBadge would be given. */
export function getOutcomeCardTint(statusInput) {
  return getOutcomeCardStyle(resolveStatusDisplay(statusInput).styleKey).tint;
}
