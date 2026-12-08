import { formatDate } from '../utils/dates';
import { isNewItem } from '../utils/lastVisit';
import { MERGER_STATUS } from '../constants/mergerStatus';
import { getCardStyle, NEW_ITEM_BORDER } from '../constants/cardStyles';
import CardCollapseGrid from './CardCollapseGrid';
import MergerCardBody, { CHIP_BASE_CLASS } from './MergerCardBody';
import WaiverBadge from './WaiverBadge';
import RefiledBadge from './RefiledBadge';
import EmptyStateCard from './EmptyStateCard';

// Mergers still under assessment stay calm: a white card with a green
// (primary) border, the inline chips tinted green to sit on the white
// surface. Anything with a determination (e.g. approved) falls through to
// getCardStyle so it renders identically to the recent determinations cards.
const UNDER_ASSESSMENT_STYLE = {
  bg: 'bg-white border border-primary/40 hover:border-primary',
  text: 'text-gray-900',
  sub: 'text-gray-500',
  chip: 'bg-primary/5 text-primary border border-primary/20',
};

// The same card when it is new: its grey border would sit just inside the blue
// ring as a second line, so the border goes transparent and the ring alone
// outlines it.
const UNDER_ASSESSMENT_NEW_STYLE = {
  ...UNDER_ASSESSMENT_STYLE,
  bg: 'bg-white border border-transparent',
};

// Tribunal appeal activity cards get their own indigo treatment (matching the
// "Under appeal" badge) so they read as a distinct kind of event among the
// recent notifications.
const APPEAL_CARD_STYLE = {
  bg: 'bg-indigo-700 hover:bg-indigo-800',
  text: 'text-white',
  sub: 'text-indigo-100',
  chip: 'bg-black/20 text-white',
};

function getMergerCardStyle(merger) {
  if (merger.is_appeal) return APPEAL_CARD_STYLE;
  const isNew = isNewItem(merger.merger_id);
  const base =
    !merger.accc_determination && merger.status === MERGER_STATUS.UNDER_ASSESSMENT
      ? isNew ? UNDER_ASSESSMENT_NEW_STYLE : UNDER_ASSESSMENT_STYLE
      : getCardStyle({
          determination: merger.accc_determination,
          status: merger.status,
        });
  // Highlight recently notified mergers the visitor hasn't seen yet (those that
  // also show a "New" badge) with a blue ring so they stand out.
  return isNew ? { ...base, border: NEW_ITEM_BORDER } : base;
}

// A merger and its appeal can both land in the list; the appeal card gets a
// distinct key so the two never collide.
const cardKey = (item) => (item.is_appeal ? `${item.merger_id}-appeal` : item.merger_id);

function RecentMergersCards({ mergers }) {
  if (!mergers || mergers.length === 0) {
    return (
      <EmptyStateCard
        heading="Recently notified mergers"
        message="No recently notified mergers."
      />
    );
  }

  return (
    <section aria-labelledby="recent-mergers-heading">
      <h2
        id="recent-mergers-heading"
        className="text-xl font-bold tracking-tight text-gray-900 mb-4"
      >
        Recently notified mergers
      </h2>
      <CardCollapseGrid
        items={mergers}
        getKey={cardKey}
        getStyle={getMergerCardStyle}
        renderBody={(merger, style) =>
          merger.is_appeal ? (
            <MergerCardBody
              style={style}
              label={merger.under_appeal ? 'Under appeal' : 'Appeal concluded'}
              mergerId={merger.merger_id}
              mergerName={merger.merger_name}
            >
              <span>{merger.merger_id}</span>
              <span aria-hidden="true">·</span>
              <span>Appeal filed {formatDate(merger.appeal_date)}</span>
              <span className={`${CHIP_BASE_CLASS} font-medium ${style.chip}`}>
                {merger.tribunal_number || 'Tribunal'}
              </span>
            </MergerCardBody>
          ) : (
            <MergerCardBody
              style={style}
              label={merger.accc_determination || merger.status}
              isNew={isNewItem(merger.merger_id)}
              mergerId={merger.merger_id}
              mergerName={merger.merger_name}
            >
              <span>{merger.merger_id}</span>
              <span aria-hidden="true">·</span>
              <span>
                {merger.is_waiver ? 'Applied' : 'Notified'}{' '}
                {formatDate(merger.effective_notification_datetime)}
              </span>
              {merger.is_waiver && <WaiverBadge solid />}
              {merger.is_refiled && <RefiledBadge solid />}
            </MergerCardBody>
          )
        }
      />
    </section>
  );
}

export default RecentMergersCards;
