/**
 * Card colour helpers shared by the merger card grids: the ring a not-yet-seen
 * card wears, and the outcomes' solid fills for the Phase 2 split bar. The
 * cards' own tints are constants/outcomeCard.js. Full class strings are
 * required so Tailwind's scanner keeps them at build time.
 */

import { MERGER_STATUS } from './mergerStatus';

// Ring applied to cards for items the visitor hasn't seen yet (those that
// also show a "New" badge), so recent arrivals stand out from the grid. The
// scheme's tertiary container, M3's colour for an accent that sets something
// apart. A ring (rather than a border) avoids shifting the card's layout. No
// ring offset: the
// grid's gap is 8px, so an offset ring (2px + 2px gap) on two neighbouring new
// cards met its neighbour's and read as one doubled line between them.
export const NEW_ITEM_BORDER = 'ring-2 ring-tertiary-container';

// The outcomes' solid fills, for surfaces that colour something smaller than
// a card by outcome: the Phase 2 tracker's outcome split bar and its legend
// dots. The same M3 roles as the completed matters' glyphs below them, so a
// result reads as the same green, red or purple in both.
//
// "Approved with conditions" is the one entry with no card of its own — it is
// a display label, since the register publishes a conditional clearance as a
// plain "Approved" and the cards spell the difference out in words. The
// split gives it its own segment (at Phase 2 that distinction is the point),
// so it needs a green that is unmistakably not the outright-approval green
// beside it while still reading as a clearance: the accent green the site
// already marks approvals with elsewhere, two steps lighter than the card
// fill. A neighbouring shade (emerald-600) is not a distinction anyone reads,
// and a pale tint reads as a colour of its own rather than as a green.
export const OUTCOME_FILLS = {
  [MERGER_STATUS.APPROVED]: 'bg-approved',
  [MERGER_STATUS.APPROVED_WITH_CONDITIONS]: 'bg-emerald-500',
  [MERGER_STATUS.NOT_OPPOSED]: 'bg-approved',
  [MERGER_STATUS.NOT_APPROVED]: 'bg-refused',
  [MERGER_STATUS.DECLINED]: 'bg-refused',
  [MERGER_STATUS.REFERRED_TO_PHASE_2]: 'bg-referral-fixed-dim',
  [MERGER_STATUS.ASSESSMENT_CEASED]: 'bg-ceased',
};

export const DEFAULT_OUTCOME_FILL = 'bg-gray-600';

export function getOutcomeFill(determination) {
  return OUTCOME_FILLS[determination] || DEFAULT_OUTCOME_FILL;
}
