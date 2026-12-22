import { formatDateMedium } from '../utils/dates';
import { isNewItem } from '../utils/lastVisit';
import CardCollapseGrid from './CardCollapseGrid';
import MergerGridCard from './MergerGridCard';
import EmptyStateCard from './EmptyStateCard';

function RecentDeterminationsCards({ determinations }) {
  if (!determinations || determinations.length === 0) {
    return (
      <EmptyStateCard heading="Recent determinations" message="No recent determinations." />
    );
  }

  return (
    <section aria-labelledby="recent-determinations-heading">
      <h2
        id="recent-determinations-heading"
        className="text-xl font-bold tracking-tight text-gray-900 mb-4"
      >
        Recent determinations
      </h2>
      <CardCollapseGrid
        items={determinations}
        getKey={(item) =>
          `${item.merger_id}-${item.determination_date}-${item.determination_type}`
        }
        renderBody={(item) => (
          <MergerGridCard
            mergerId={item.merger_id}
            mergerName={item.merger_name}
            statusInput={{
              determination: item.determination,
              hasConditions: item.has_conditions,
              // Only a Tribunal decision's card carries one.
              appeal: item.appeal,
            }}
            flags={{ waiver: item.is_waiver }}
            meta={[
              <span key="id">{item.merger_id}</span>,
              <span key="date">Determined {formatDateMedium(item.determination_date)}</span>,
            ]}
            tribunalDecision={item.determination_type === 'tribunal'}
            isNew={isNewItem(item.merger_id)}
          />
        )}
      />
    </section>
  );
}

export default RecentDeterminationsCards;
