/**
 * Determination outcome -> dot colour, shared by every view that marks an
 * event, endpoint or segment by outcome: the header timeline bar
 * (components/MergerTimeline.jsx), the Timeline & Events list
 * (pages/MergerDetail.jsx), and the Phase 2 tracker's outcome split
 * (components/Phase2SummaryCards.jsx).
 *
 * `dot` is the plain marker fill, the outcome's M3 colour role (src/theme/
 * m3.js), which also clears the 3:1 a marker needs on white (WCAG 1.4.11);
 * `ring` is the tinted halo used behind dots in the Timeline & Events list.
 * Full class strings are required so Tailwind's scanner keeps them at build
 * time.
 */

import { MERGER_STATUS } from './mergerStatus';

export const OUTCOME_DOT_COLORS = {
  [MERGER_STATUS.APPROVED]: { dot: 'bg-approved', ring: 'bg-approved/10' },
  // A display-only label (the register publishes a conditional clearance as a
  // plain "Approved"), so it never reaches the timeline views — the Phase 2
  // outcome split is what asks for it, and it takes the approval palette's
  // light tone (constants/cardStyles.js) so the two read as one family.
  [MERGER_STATUS.APPROVED_WITH_CONDITIONS]: { dot: 'bg-cleared-light', ring: 'bg-cleared-light/10' },
  [MERGER_STATUS.NOT_OPPOSED]: { dot: 'bg-approved', ring: 'bg-approved/10' },
  [MERGER_STATUS.DECLINED]: { dot: 'bg-refused', ring: 'bg-refused/10' },
  [MERGER_STATUS.NOT_APPROVED]: { dot: 'bg-refused', ring: 'bg-refused/10' },
  // The referral's yellow is the one fill under 3:1 on white. It is kept for
  // what the colour means everywhere else; the marker is never the only
  // place the referral is said (its event title, its tooltip).
  [MERGER_STATUS.REFERRED_TO_PHASE_2]: { dot: 'bg-referral-fixed-dim', ring: 'bg-referral-fixed-dim/10' },
  [MERGER_STATUS.ASSESSMENT_CEASED]: { dot: 'bg-ceased', ring: 'bg-ceased/10' },
};

export const DEFAULT_OUTCOME_DOT = { dot: 'bg-primary', ring: 'bg-primary/10' };

// Marker for tribunal appeal events in the Timeline & Events list — the
// scheme's `appeal` indigo, as the "Under appeal" badge wears it
// (components/AppealBadge.jsx).
export const APPEAL_DOT = { dot: 'bg-appeal', ring: 'bg-appeal/10' };

// Determination takes precedence over status, mirroring StatusBadge.
export function getOutcomeDot({ determination, status } = {}) {
  return OUTCOME_DOT_COLORS[determination] || OUTCOME_DOT_COLORS[status] || DEFAULT_OUTCOME_DOT;
}
