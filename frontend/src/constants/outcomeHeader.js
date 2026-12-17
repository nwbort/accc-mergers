/**
 * Palette for the merger detail page's header card: the card's title block is
 * filled with the colour of whatever the matter is carrying — the outcome once
 * it is decided, the status it is sitting at until then — so where a matter
 * stands is the first thing the page says rather than something to hunt for in
 * a badge.
 *
 * There are two registers, and which one a matter gets says whether it is
 * finished:
 *
 *   - **Decided** matters take a deep fill with white text (ON_DARK). The
 *     result is what the reader came for, and the colour is the page's loudest
 *     statement.
 *   - **Live** matters take a light block with dark text (ON_LIGHT): white
 *     while under assessment, its status line in the brand green, and a pale
 *     container of its status colour for the rarer live states (suspended,
 *     referred to phase 2), as the list cards are tinted. A matter that has
 *     not finished has nothing to announce yet; shouting a provisional status
 *     in the same voice as a determination would tell the reader the wrong
 *     thing, and nine pages in ten are live.
 *
 * Both registers carry the same set of treatments, so the header's structure —
 * the status line, the chips hanging off it — is identical either way. That is
 * what lets "under appeal" read as the same chip in the same place whether the
 * matter under it is decided or still running, instead of needing a badge of
 * its own somewhere else on the page.
 *
 * The deep fills are the ones the dashboard card grids use for the same
 * outcomes (constants/cardStyles.js) and the pale ones mostly the merger list
 * cards' tints (constants/outcomeCard.js), so a matter reads as the same colour
 * on its card and on its page. They are kept separate from both because the
 * header needs things they don't: a link treatment, a focus-ring treatment
 * and a `tone` for the Track and Share pills that sit on the fill
 * (constants/headerButton.js).
 *
 * The contrast rules from cardStyles carry over — every layer has to clear
 * 4.5:1 against the block it sits on (WCAG 1.4.3). On the deep fills that means
 * the fill is dark enough for white text, `sub` is a full-opacity tint rather
 * than a faded one, links are underlined rather than tinted so they aren't
 * distinguished by colour alone (WCAG 1.4.1), and the focus ring is white
 * rather than the site-wide primary green, which would sit under the 3:1 a
 * focus indicator needs (WCAG 1.4.11). On the pale fills the binding constraint
 * is the other way up: `sub` is gray-600, not the gray-500 it would be on
 * white, which stays over 5.9:1 on the deepest tint (see outcomeCard.js) and
 * 6.2:1 on the primary container.
 *
 * Every colour is an M3 role from src/theme/m3.js: a decided matter's deep
 * fill is its outcome's colour role, a live one's pale fill that colour's
 * container, its heading the container's ink.
 *
 * `accent` is the status colour as a plain hex, read from the generated theme:
 * the deep fill's own colour, which the appeal fade below starts from, since a
 * gradient can't be built from a class.
 */

import { MERGER_STATUS } from './mergerStatus';
import m3 from '../theme/m3-theme.json';

const ROLE = m3.colors;

// `heading` is the status line's own colour. It is empty on a deep fill, where
// the line inherits the block's white; on a pale one it carries the status
// colour, which is what keeps a quiet header still coloured by where the matter
// stands. `onDark` says which register a style belongs to — the controls sitting
// on the fill and the appeal fade below both need to know.
const ON_DARK = {
  text: 'text-white',
  tone: 'dark',
  heading: '',
  link: 'text-white underline decoration-white/60 underline-offset-2 hover:decoration-white',
  focus: 'focus-visible:ring-white focus-visible:ring-offset-0',
  onDark: true,
};

const ON_LIGHT = {
  text: 'text-gray-900',
  tone: 'tint',
  sub: 'text-gray-600',
  link: 'text-primary hover:text-primary-dark',
  // The site-wide focus ring is already right on a pale fill.
  focus: '',
  onDark: false,
};

export const OUTCOME_HEADER_STYLES = {
  // Determinations
  [MERGER_STATUS.APPROVED]: {
    bg: 'bg-approved',
    sub: 'text-on-approved',
    accent: ROLE.approved,
    ...ON_DARK,
  },
  [MERGER_STATUS.NOT_OPPOSED]: {
    bg: 'bg-approved',
    sub: 'text-on-approved',
    accent: ROLE.approved,
    ...ON_DARK,
  },
  [MERGER_STATUS.NOT_APPROVED]: {
    bg: 'bg-refused',
    sub: 'text-on-refused',
    accent: ROLE.refused,
    ...ON_DARK,
  },
  [MERGER_STATUS.DECLINED]: {
    bg: 'bg-refused',
    sub: 'text-on-refused',
    accent: ROLE.refused,
    ...ON_DARK,
  },
  [MERGER_STATUS.ASSESSMENT_CEASED]: {
    bg: 'bg-ceased',
    sub: 'text-on-ceased',
    accent: ROLE.ceased,
    ...ON_DARK,
  },

  // Everything a matter can be carrying before it is decided. A phase 2
  // referral is a determination but not an ending, so it belongs here with the
  // statuses: the matter is still running and the header should say so in the
  // same voice.
  [MERGER_STATUS.REFERRED_TO_PHASE_2]: {
    bg: 'bg-referral-container',
    heading: 'text-on-referral-container',
    accent: ROLE.referral,
    ...ON_LIGHT,
  },
  [MERGER_STATUS.UNDER_ASSESSMENT]: {
    // White, as the matter's list card is: nothing is decided yet, and nine
    // pages in ten are this one. The brand's mint here was the loudest green
    // on the site. The status line keeps the brand green (8.7:1), and the
    // pills on it take the neutral `light` variant, since a white pill would
    // vanish into the block.
    bg: 'bg-white shadow-card',
    heading: 'text-primary',
    accent: ROLE.primary,
    ...ON_LIGHT,
    tone: 'light',
  },
  [MERGER_STATUS.ASSESSMENT_SUSPENDED]: {
    bg: 'bg-suspended-container',
    heading: 'text-on-suspended-container',
    accent: ROLE.suspended,
    ...ON_LIGHT,
  },
};

export const DEFAULT_OUTCOME_HEADER_STYLE = {
  bg: 'bg-gray-700',
  sub: 'text-gray-100',
  accent: '#374151', // gray-700
  ...ON_DARK,
};

/**
 * The header treatment for what a matter is carrying — pass the label from
 * `getHeaderStatus`, which is a determination or a status depending on how far
 * the matter has got. Anything the register throws up that has no entry lands
 * on the neutral default rather than borrowing another outcome's colour.
 */
export function getOutcomeHeaderStyle(outcomeOrStatus) {
  return OUTCOME_HEADER_STYLES[outcomeOrStatus] || DEFAULT_OUTCOME_HEADER_STYLE;
}

/**
 * The treatment that marks a header block as contested — a matter whose ACCC
 * decision is currently under review at the Australian Competition Tribunal.
 *
 * Deliberately keyed off the appeal rather than the outcome. A refusal taken
 * to the Tribunal by the parties is the common case, but a third party can
 * just as well appeal a clearance, and both are the same fact about the
 * matter: the result on the banner is not settled. So the outcome keeps the
 * block — red stays red, emerald stays emerald — and the appeal washes in from
 * the right, in the indigo AppealBadge already wears (the scheme's `appeal`
 * role, src/theme/m3.js).
 *
 * Deep fills only. The wash runs to that deep indigo, which a pale fill's dark text
 * could not survive, and washing a pale fill to a pale indigo instead would be
 * a change you have to be told about to see. A live matter under appeal says so
 * in the chip on its status line, which is the part that carries the meaning
 * anyway — the fade has never been more than reinforcement (see below).
 *
 * A left-to-right fade rather than a pattern laid over the fill. The outcome
 * holds the left edge, where the result line and the title start, and the
 * indigo arrives at the right edge under the "under appeal" chip — so the
 * gradient runs from what the ACCC decided towards who is now contesting it,
 * and the badge reads as the end of the fade rather than a sticker on it.
 * APPEAL_FADE_START keeps the first third flat so the outcome colour still
 * reads as itself before the wash begins.
 *
 * Contrast is checked across the whole ramp, not just its ends. Both endpoints
 * clear 4.5:1 against white on their own, but a gradient's midpoints are not
 * guaranteed to — interpolating between two dark colours can pass through a
 * lighter one — so the test in __tests__/outcomeHeader.test.js samples every
 * step of every outcome's ramp and pins the minimum over 4.5:1 (WCAG 1.4.3).
 * That is also why the gradient is left in sRGB rather than switched to
 * `in oklab`: the test's own interpolation matches what the browser paints,
 * so the number it checks is the number on screen.
 *
 * The fade is never the only signal that a matter is under appeal: the status
 * line in the same block says it in words (WCAG 1.4.1).
 */
export const APPEAL_FADE_COLOR = m3.colors.appeal;
const APPEAL_FADE_START = 35; // % of the width the outcome colour holds flat

const appealFadeImage = (style) =>
  `linear-gradient(90deg, ${style.accent} 0%, ${style.accent} ${APPEAL_FADE_START}%, ` +
  `${APPEAL_FADE_COLOR} 100%)`;

/**
 * Inline background for the header's title block when a matter is under
 * appeal, replacing the flat `style.bg` class. Returns null when it isn't, and
 * for the pale register, which doesn't fade — either way the caller keeps the
 * Tailwind class and no inline style is emitted.
 */
export function getAppealFadeStyle(style) {
  if (!style?.onDark) return null;
  return {
    backgroundColor: style.accent,
    backgroundImage: appealFadeImage(style),
  };
}
