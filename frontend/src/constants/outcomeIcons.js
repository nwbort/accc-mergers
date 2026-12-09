/**
 * Determination outcome -> the glyph that stands for it.
 *
 * Shared by the detail page's outcome heading and StatusBadge so the same
 * result never gets a tick in one place and a cross in another. It also means
 * an outcome is carried by shape as well as by colour, which is what keeps the
 * badges off colour-alone (WCAG 1.4.1) once they are scanned in a list.
 *
 * Only decided outcomes appear here. A matter still under assessment has no
 * result to symbolise, and a made-up glyph for it would read as one.
 */

import { BlockIcon, CheckIcon, CloseIcon, PauseIcon, ScheduleIcon } from '../icons';
import { MERGER_STATUS } from './mergerStatus';

export const OUTCOME_ICONS = {
  [MERGER_STATUS.APPROVED]: CheckIcon,
  [MERGER_STATUS.NOT_OPPOSED]: CheckIcon,
  [MERGER_STATUS.NOT_APPROVED]: CloseIcon,
  [MERGER_STATUS.DECLINED]: CloseIcon,
  [MERGER_STATUS.ASSESSMENT_CEASED]: BlockIcon,
};

// Symbols for the live states OUTCOME_ICONS deliberately leaves without one,
// used only where there is no text beside the colour to fall back on:
// StatusBadge's `glyph` form and the merger list's StatusGlyph. A Phase 2
// referral is still under assessment, so it shares the clock; its amber fill
// is what tells the two apart.
export const LIVE_GLYPHS = {
  [MERGER_STATUS.UNDER_ASSESSMENT]: ScheduleIcon,
  [MERGER_STATUS.ASSESSMENT_SUSPENDED]: PauseIcon,
  [MERGER_STATUS.REFERRED_TO_PHASE_2]: ScheduleIcon,
};
