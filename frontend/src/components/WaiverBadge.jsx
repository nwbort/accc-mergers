import { GLYPH_BADGE_SHAPE_CLASSES, SOLID_BADGE_SHAPE_CLASSES, TINT_BADGE_SHAPE_CLASSES } from '../constants/mergerStatus';

const ARIA_LABEL = 'Merger type: Waiver application';

// role="img" rather than role="status": the badge is a static label, and
// role="status" would make every one of them a live region, so a list that
// re-renders (filtering the mergers table, say) announces each badge again.
//
// `solid` matches StatusBadge's loud form for sitting directly beside a solid
// StatusBadge — the merger list pairs them as "APPROVED · WAIVER". Shape comes
// from the same SOLID_BADGE_SHAPE_CLASSES constant StatusBadge/AppealBadge
// use; only the colour here is WaiverBadge's own. The waiver is the referral's
// yellow under its own name (src/theme/m3.js), so the solid form is its
// fixed-dim tone with the on-fixed ink, as the referral's solid badge is: a
// yellow can't carry white text.

function WaiverBadge({ className = '', solid = false, glyph = false }) {
  // `glyph`: the solid colours as a symbol-only square, for the merger table
  // at phone width. The words stay in the accessible name and the tooltip.
  if (glyph) {
    return (
      <span
        className={`inline-flex items-center flex-shrink-0 border ${GLYPH_BADGE_SHAPE_CLASSES} bg-waiver-fixed-dim text-on-waiver-fixed border-waiver-fixed-dim ${className}`}
        role="img"
        aria-label={ARIA_LABEL}
        title="Waiver"
      >
        W
      </span>
    );
  }

  return (
    <span
      className={`inline-flex items-center border ${
        solid
          ? `${SOLID_BADGE_SHAPE_CLASSES} bg-waiver-fixed-dim text-on-waiver-fixed border-waiver-fixed-dim`
          : `${TINT_BADGE_SHAPE_CLASSES} bg-waiver-container text-on-waiver-container border-transparent`
      } ${className}`}
      role="img"
      aria-label={ARIA_LABEL}
    >
      Waiver
    </span>
  );
}

export default WaiverBadge;
