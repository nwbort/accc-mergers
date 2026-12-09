/**
 * Outcome -> how a merger list card wears it, after the Android app's
 * MergerCard (ui/Common.kt):
 *
 * - `glyph`: the solid fill and ink of the outcome's shape at the head of the
 *   card (StatusGlyph). The same fills as SOLID_STATUS_COLORS, which are the
 *   app's statusColors.
 * - `tint`: the card itself, that fill at 18% over white (35% for the pale
 *   amber). The app tints its cards at 10%, but on the web the page behind
 *   them is surface-container-low, itself a pale green, and at 10% the green
 *   and grey cards all but vanished into it (1.04:1). Still light enough that
 *   every text colour on the card keeps its contrast: gray-600 meta text is
 *   over 5.9:1 and the amber-800 "Overdue" over 5.1:1 on the deepest.
 *
 * Full class strings are required so Tailwind's scanner keeps them at build
 * time.
 */
import { MERGER_STATUS } from './mergerStatus';
import { resolveStatusDisplay } from '../utils/statusDisplay';

const EMERALD = {
  glyph: 'bg-emerald-700 text-white',
  tint: 'bg-[#d2e7e1]',  // #047857 at 18% over white
};
const RED = {
  glyph: 'bg-red-700 text-white',
  tint: 'bg-[#f2d6d6]',  // #b91c1c at 18% over white
};

export const OUTCOME_CARD_STYLES = {
  [MERGER_STATUS.APPROVED]: EMERALD,
  [MERGER_STATUS.NOT_OPPOSED]: EMERALD,
  [MERGER_STATUS.NOT_APPROVED]: RED,
  [MERGER_STATUS.DECLINED]: RED,
  [MERGER_STATUS.REFERRED_TO_PHASE_2]: {
    glyph: 'bg-amber-400 text-amber-950',
    tint: 'bg-[#fee9b2]',  // #fbbf24 at 35% over white
  },
  [MERGER_STATUS.UNDER_ASSESSMENT]: {
    glyph: 'bg-primary text-white',
    tint: 'bg-[#dae0de]',  // #335145 at 18% over white
  },
  [MERGER_STATUS.ASSESSMENT_SUSPENDED]: {
    glyph: 'bg-orange-700 text-white',
    tint: 'bg-[#f4ddd3]',  // #c2410c at 18% over white
  },
  [MERGER_STATUS.ASSESSMENT_CEASED]: {
    glyph: 'bg-purple-700 text-white',
    tint: 'bg-[#e8d7f6]',  // #7e22ce at 18% over white
  },
};

export const DEFAULT_OUTCOME_CARD_STYLE = {
  glyph: 'bg-gray-600 text-white',
  tint: 'bg-white',
};

export function getOutcomeCardStyle(styleKey) {
  return OUTCOME_CARD_STYLES[styleKey] || DEFAULT_OUTCOME_CARD_STYLE;
}

/** The card tint for a matter, given what StatusBadge would be given. */
export function getOutcomeCardTint(statusInput) {
  return getOutcomeCardStyle(resolveStatusDisplay(statusInput).styleKey).tint;
}
