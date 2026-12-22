import { GavelIcon } from '../icons';
import { APPEAL_OUTCOME_CHIP_LABELS } from '../constants/appeal';
import { GLYPH_BADGE_SHAPE_CLASSES, SOLID_BADGE_SHAPE_CLASSES, TINT_BADGE_SHAPE_CLASSES } from '../constants/mergerStatus';

const LIVE_LABEL = 'Under appeal';
const LIVE_ARIA_LABEL = 'Under appeal at the Australian Competition Tribunal';

// "Under appeal" badge shown wherever a merger under review at the Australian
// Competition Tribunal surfaces (detail page header, merger list, Phase 2
// cards). Layered on top of the ACCC outcome rather than replacing it — the
// underlying determination badge stays visible. Mirrors WaiverBadge.
//
// `solid` matches StatusBadge's loud form for sitting directly beside a solid
// StatusBadge — the merger list pairs them as "NOT APPROVED · UNDER APPEAL".
// The shape comes from the same SOLID_BADGE_SHAPE_CLASSES constant StatusBadge
// uses, so the two solid badges can't drift apart in size or weight — only
// the colour here is AppealBadge's own.
//
// `outcome` (an APPEAL_OUTCOME) says how a concluded appeal ended instead,
// "Overturned on appeal", for a card that keeps showing the ACCC's own
// determination. An outcome with no label draws nothing rather than claiming
// a live appeal.

function AppealBadge({ className = '', solid = false, glyph = false, outcome = null }) {
  const label = outcome ? APPEAL_OUTCOME_CHIP_LABELS[outcome] : LIVE_LABEL;
  if (!label) return null;
  const ariaLabel = outcome ? `${label}, Australian Competition Tribunal` : LIVE_ARIA_LABEL;

  // `glyph`: the solid colours as a symbol-only square, for the merger table
  // at phone width. The words stay in the accessible name and the tooltip.
  if (glyph) {
    return (
      <span
        className={`inline-flex items-center flex-shrink-0 border ${GLYPH_BADGE_SHAPE_CLASSES} bg-appeal text-on-appeal border-appeal ${className}`}
        role="img"
        aria-label={ariaLabel}
        title={label}
      >
        <GavelIcon className="w-3 h-3" aria-hidden="true" />
      </span>
    );
  }

  return (
    <span
      className={`inline-flex items-center border ${
        solid
          ? `${SOLID_BADGE_SHAPE_CLASSES} bg-appeal text-on-appeal border-appeal`
          : `${TINT_BADGE_SHAPE_CLASSES} bg-appeal-container text-on-appeal-container border-transparent`
      } ${className}`}
      role="img"
      aria-label={ariaLabel}
    >
      {/* The same glyph, and the same treatment of it, StatusBadge gives a
          determination — so an appeal standing next to an outcome reads as its
          peer rather than as an afterthought pinned beside it. */}
      <GavelIcon className="w-3 h-3 mr-1.5 flex-shrink-0" aria-hidden="true" />
      {label}
    </span>
  );
}

export default AppealBadge;
