import { Link } from 'react-router';
import MergerCardFace from './MergerCardFace';
import NewBadge from './NewBadge';
import { getOutcomeCardTint } from '../constants/outcomeCard';
import { NEW_ITEM_BORDER } from '../constants/cardStyles';
import { mergerPath } from '../utils/slug';

/**
 * A merger on the dashboard's recent determinations and recently notified
 * grids, drawn as the merger list draws it (MergerCardFace on the outcome's
 * tint) so a matter looks the same here as on /mergers. It carries less: the
 * id and one date, no stage and no business-day count. A matter the visitor
 * hasn't seen since their last visit wears the New badge on its status line
 * and the tertiary ring around the card.
 */
function DashboardMergerCard({ mergerId, mergerName, statusInput, flags, meta, isNew = false }) {
  return (
    <Link
      to={mergerPath(mergerId, mergerName)}
      aria-label={`View merger details for ${mergerName}`}
      className={`group block h-full w-full rounded-2xl px-4 py-3.5 ${getOutcomeCardTint(statusInput)} ${
        isNew ? NEW_ITEM_BORDER : ''
      } transition-[transform,box-shadow] duration-300 ease-spring hover:shadow-card-hover active:scale-[0.97] focus:outline-none focus-visible:ring-2 focus-visible:ring-primary`}
    >
      <MergerCardFace
        {...statusInput}
        flags={flags}
        Heading="h3"
        name={mergerName}
        meta={meta}
        trailing={isNew ? <NewBadge className="flex-shrink-0" /> : null}
      />
    </Link>
  );
}

export default DashboardMergerCard;
