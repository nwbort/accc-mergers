/**
 * Card colour helpers shared by the merger card grids: the ring a not-yet-seen
 * card wears, and the outcomes' solid fills for the Phase 2 split bar. The
 * cards' own tints are constants/outcomeCard.js. Full class strings are
 * required so Tailwind's scanner keeps them at build time.
 */

import { MERGER_STATUS } from './mergerStatus';

// Ring applied to cards for items the visitor hasn't seen yet (those that
// also show a "New" badge), so recent arrivals stand out from the grid. The
// `new-item` blue, the NewBadge's own fill, so the two read as one signal. A ring (rather than a border) avoids shifting the card's layout. No
// ring offset: the
// grid's gap is 8px, so an offset ring (2px + 2px gap) on two neighbouring new
// cards met its neighbour's and read as one doubled line between them.
export const NEW_ITEM_BORDER = 'ring-2 ring-new-item';

// The frame on a Tribunal decision's card in the dashboard's recent
// determinations: rare, and a bigger deal than the ACCC's own decisions around
// it. A thick border in the appeal's indigo, with a white line inside it, since
// the indigo and the outcome fills are too close in tone to part by themselves.
// Drawn inside the card (a border and an inset outline), which leaves the ring
// free for NEW_ITEM_BORDER and the focus ring. The padding is a grid card's
// less the border, so the text lines up with its neighbours'.
export const TRIBUNAL_DECISION_FRAME =
  'border-4 border-appeal px-3 py-2.5 outline outline-2 -outline-offset-[6px] outline-white';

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
// beside it while still reading as a clearance: the approval palette's own
// light tone (`cleared-light`, tone 80, where the approval fill is tone 40).
// A neighbouring tone is not a distinction anyone reads, and the pale
// container reads as a colour of its own rather than as a green.
export const OUTCOME_FILLS = {
  [MERGER_STATUS.APPROVED]: 'bg-approved',
  [MERGER_STATUS.APPROVED_WITH_CONDITIONS]: 'bg-cleared-light',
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
