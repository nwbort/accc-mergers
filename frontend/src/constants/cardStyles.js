/**
 * Solid-colour card treatments keyed by determination or status, used by the
 * dashboard card grids (recent determinations + recently notified mergers).
 *
 * Each entry is an outcome's M3 colour role (src/theme/m3.js) with its
 * on-colour ink laid directly on top, echoing the Industries treemap cells.
 * `sub` is the secondary text and `chip` styles the inline badges so they sit
 * on the coloured surface. Most use white ink; the referral's yellow is M3's
 * fixed-dim tone and takes its dark ink. Hover is M3's state layer: the ink
 * at 8% over the fill, written out as the mixed hex with its recipe beside it
 * (see precomputedTints.test.js). Full class strings are required so
 * Tailwind's scanner keeps them at build time.
 *
 * Every layer here has to clear 4.5:1 against the block it sits on (WCAG
 * 1.4.3), hovered or not, which sets three constraints: the fill is deep
 * enough for white body text, `sub` is the full-opacity ink rather than a
 * faded one (an /80 tint blends back toward the fill and loses ~1.3:1), and
 * the chip darkens the fill instead of lightening it — a white/20 wash moves
 * the chip's background toward its own white text.
 */

import { MERGER_STATUS } from './mergerStatus';

const ON_DARK = { text: 'text-white', sub: 'text-white', chip: 'bg-black/20 text-white' };

export const CARD_STYLES = {
  // Determinations
  [MERGER_STATUS.APPROVED]: {
    bg: 'bg-approved hover:bg-[#14785e]',  // on-approved #ffffff at 8% over approved #006c50
    ...ON_DARK,
  },
  [MERGER_STATUS.DECLINED]: {
    bg: 'bg-refused hover:bg-[#ae4841]',  // on-refused #ffffff at 8% over refused #a73830
    ...ON_DARK,
  },
  [MERGER_STATUS.NOT_APPROVED]: {
    bg: 'bg-refused hover:bg-[#ae4841]',  // on-refused #ffffff at 8% over refused #a73830
    ...ON_DARK,
  },
  [MERGER_STATUS.REFERRED_TO_PHASE_2]: {
    bg: 'bg-referral-fixed-dim hover:bg-[#e8b01f]',  // on-referral-fixed #261a00 at 8% over referral-fixed-dim #f9bd22
    text: 'text-on-referral-fixed',
    sub: 'text-on-referral-fixed',
    chip: 'bg-black/10 text-on-referral-fixed',
  },
  [MERGER_STATUS.ASSESSMENT_CEASED]: {
    bg: 'bg-ceased hover:bg-[#8551b8]',  // on-ceased #ffffff at 8% over ceased #7a42b2
    ...ON_DARK,
  },

  // Statuses (recently notified mergers)
  [MERGER_STATUS.UNDER_ASSESSMENT]: {
    bg: 'bg-primary hover:bg-[#435f54]',  // on-primary #ffffff at 8% over primary #335145
    ...ON_DARK,
  },
  [MERGER_STATUS.ASSESSMENT_SUSPENDED]: {
    bg: 'bg-suspended hover:bg-[#ac4c27]',  // on-suspended #ffffff at 8% over suspended #a53c14
    ...ON_DARK,
  },
  [MERGER_STATUS.ASSESSMENT_COMPLETED]: { bg: 'bg-gray-600 hover:bg-gray-700', ...ON_DARK, sub: 'text-gray-100' },
};

export const DEFAULT_CARD_STYLE = { bg: 'bg-gray-600 hover:bg-gray-700', ...ON_DARK, sub: 'text-gray-100' };

// Ring applied to cards for items the visitor hasn't seen yet (those that
// also show a "New" badge), so recent arrivals stand out from the grid. The
// scheme's tertiary container, M3's colour for an accent that sets something
// apart, at the tone that shows against the deep card fills it outlines. A ring
// (rather than a border) avoids shifting the card's layout. Full class string
// required so Tailwind's scanner keeps it at build time. No ring offset: the
// grid's gap is 8px, so an offset ring (2px + 2px gap) on two neighbouring new
// cards met its neighbour's and read as one doubled line between them.
export const NEW_ITEM_BORDER = 'ring-2 ring-tertiary-container';

// The same fills, without the hover step, for surfaces that colour something
// smaller than a card by outcome: the Phase 2 tracker's outcome split bar and
// its legend dots. They sit on the same page as the cards above, so a result
// has to read as the same green, red or purple in both.
//
// "Approved with conditions" is the one entry with no card of its own — it is
// a display label, since the register publishes a conditional clearance as a
// plain "Approved" and the cards spell the difference out with a chip. The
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

// Determination takes precedence over status, mirroring StatusBadge.
export function getCardStyle({ determination, status } = {}) {
  return CARD_STYLES[determination] || CARD_STYLES[status] || DEFAULT_CARD_STYLE;
}
