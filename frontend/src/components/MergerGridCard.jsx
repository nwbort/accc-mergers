import { Link } from 'react-router';
import MergerCardFace from './MergerCardFace';
import NewBadge from './NewBadge';
import { getOutcomeCardTint } from '../constants/outcomeCard';
import { NEW_ITEM_BORDER, TRIBUNAL_DECISION_FRAME } from '../constants/cardStyles';
import { mergerPath } from '../utils/slug';
import { MERGER_CARD_MOTION } from '../utils/classNames';
import { routePrefetch } from '../utils/prefetch';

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
 * `tribunalDecision` marks a card that is the Competition Tribunal's decision
 * rather than the ACCC's: framed in the appeal's indigo, a gavel for its glyph.
 */
function MergerGridCard({ mergerId, mergerName, statusInput, flags, meta, isNew = false, tribunalDecision = false }) {
  const path = mergerPath(mergerId, mergerName);
  return (
    <Link
      to={path}
      {...routePrefetch(path)}
      aria-label={`View merger details for ${mergerName}`}
      className={`group block h-full w-full rounded-2xl ${
        tribunalDecision ? TRIBUNAL_DECISION_FRAME : 'px-4 py-3.5 focus:outline-none'
      } ${getOutcomeCardTint(statusInput, { deep: true })} ${
        isNew ? NEW_ITEM_BORDER : ''
      } ${MERGER_CARD_MOTION} focus-visible:ring-2 focus-visible:ring-primary`}
    >
      <MergerCardFace
        {...statusInput}
        deep
        clampName
        tribunalDecision={tribunalDecision}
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
