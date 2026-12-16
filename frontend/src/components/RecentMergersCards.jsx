import { formatDateMedium } from '../utils/dates';
import { isNewItem } from '../utils/lastVisit';
import CardCollapseGrid from './CardCollapseGrid';
import DashboardMergerCard from './DashboardMergerCard';
import EmptyStateCard from './EmptyStateCard';

// A merger and its appeal can both land in the list; the appeal card gets a
// distinct key so the two never collide.
const cardKey = (item) => (item.is_appeal ? `${item.merger_id}-appeal` : item.merger_id);

// A tribunal appeal card reads as the matter does on /mergers while it is
// under appeal (its outcome with the Under appeal badge), or with the
// outcome that now stands once the appeal has concluded.
function appealStatusInput(merger) {
  return {
    status: merger.status,
    determination: merger.accc_determination,
    appeal: { status: merger.appeal_status, effective_determination: merger.effective_determination },
  };
}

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
        chrome={false}
        getKey={cardKey}
        renderBody={(merger) =>
          merger.is_appeal ? (
            <DashboardMergerCard
              mergerId={merger.merger_id}
              mergerName={merger.merger_name}
              statusInput={appealStatusInput(merger)}
              flags={{ underAppeal: merger.under_appeal }}
              meta={[
                <span key="id">{merger.merger_id}</span>,
                <span key="date">
                  {merger.tribunal_number || 'Tribunal'} appeal filed {formatDateMedium(merger.appeal_date)}
                </span>,
              ]}
            />
          ) : (
            <DashboardMergerCard
              mergerId={merger.merger_id}
              mergerName={merger.merger_name}
              statusInput={{ status: merger.status, determination: merger.accc_determination }}
              flags={{ waiver: merger.is_waiver, refiled: merger.is_refiled }}
              meta={[
                <span key="id">{merger.merger_id}</span>,
                <span key="date">
                  {merger.is_waiver ? 'Applied' : 'Notified'}{' '}
                  {formatDateMedium(merger.effective_notification_datetime)}
                </span>,
              ]}
              isNew={isNewItem(merger.merger_id)}
            />
          )
        }
      />
    </section>
  );
}

export default RecentMergersCards;
