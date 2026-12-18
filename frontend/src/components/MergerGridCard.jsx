import { Link } from 'react-router';
import MergerCardFace from './MergerCardFace';
import NewBadge from './NewBadge';
import { getOutcomeCardTint } from '../constants/outcomeCard';
import { NEW_ITEM_BORDER } from '../constants/cardStyles';
import { mergerPath } from '../utils/slug';
import { MERGER_CARD_MOTION } from '../utils/classNames';

/**
 * A merger in one of the CardCollapseGrid grids (the dashboard's recent
 * determinations and recently notified, the Phase 2 tracker's completed
 * matters), drawn with the merger list's MergerCardFace but filled in the
 * outcome's own colour rather than tinted (the deep register in
 * constants/outcomeCard.js), as the detail page's header is: a grid is a
 * handful of cards, so it can afford to say the outcome loudly. The caller
 * picks the meta line, which carries less than the list's: the id and one
 * date or duration, no stage and no business-day count. A matter the visitor
 * hasn't seen since their last visit (`isNew`) wears the New badge on its
 * status line and the tertiary ring around the card. A long name is cut to
 * two lines with an ellipsis, so one long title doesn't stretch its row.
 */
function MergerGridCard({ mergerId, mergerName, statusInput, flags, meta, isNew = false }) {
  return (
    <Link
      to={mergerPath(mergerId, mergerName)}
      aria-label={`View merger details for ${mergerName}`}
      className={`group block h-full w-full rounded-2xl px-4 py-3.5 ${getOutcomeCardTint(statusInput, { deep: true })} ${
        isNew ? NEW_ITEM_BORDER : ''
      } ${MERGER_CARD_MOTION} focus:outline-none focus-visible:ring-2 focus-visible:ring-primary`}
    >
      <MergerCardFace
        {...statusInput}
        deep
        clampName
        flags={flags}
        Heading="h3"
        name={mergerName}
        meta={meta}
        trailing={isNew ? <NewBadge className="flex-shrink-0" /> : null}
      />
    </Link>
  );
}

export default MergerGridCard;
