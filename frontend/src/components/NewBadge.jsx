import { SOLID_BADGE_SHAPE_CLASSES } from '../constants/mergerStatus';

// Flags a dashboard card the visitor hasn't seen yet. Solid, in the same shape
// as every other badge's solid form, and in the `new-item` blue, the colour of
// the ring the card wears for the same reason (NEW_ITEM_BORDER), so the two
// read as one signal. Its own blue, not the refile's cyan or the appeal's
// indigo, since those flags sit beside it on the same card.
function NewBadge({ className = '' }) {
  return (
    <span
      className={`inline-flex items-center border ${SOLID_BADGE_SHAPE_CLASSES} bg-new-item text-on-new-item border-new-item ${className}`}
      role="img"
      aria-label="New item since last visit"
    >
      New
    </span>
  );
}

export default NewBadge;
