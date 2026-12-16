import { HourglassIcon, StacksIcon } from '../icons';
import StatCard from './StatCard';
import { getOutcomeFill } from '../constants/cardStyles';
import { summarisePhase2 } from '../utils/phase2Summary';
import { CARD } from '../utils/classNames';

// The status cards above the Phase 2 tracker: how many matters have been
// referred, how long a review runs, and how the concluded reviews split by
// outcome. Everything is derived from phase2.json (see utils/phase2Summary.js)
// so the cards can never drift from the matters listed underneath them.
//
// The two figure cards carry a number and nothing else, so they drop
// StatCard's two-line label reserve, which would otherwise leave a gap under
// a one-line title. Each goes where its figure is spelled out, as the
// dashboard's stat cards do, which is also what gives them StatCard's hover
// motion: the count to every matter that reached Phase 2 on the merger list,
// the average to the completed matters (with their durations) below.
//
// The split's segments and legend dots are filled from the same table as the
// determination-coloured cards further down the page, so an outcome is the
// same colour in both places. The dashboard's Phase 2 doughnut plots this same
// breakdown in the chart palette instead; the cards a reader is looking at
// while they read this bar win.
function Phase2SummaryCards({ current = [], completed = [] }) {
  const { total, completedCount, outcomes, averageDays } = summarisePhase2(current, completed);

  if (total === 0) return null;

  return (
    <section aria-labelledby="phase2-summary-heading" className="mb-8">
      <h2 id="phase2-summary-heading" className="sr-only">
        Phase 2 at a glance
      </h2>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <StatCard
          title="Referred to Phase 2"
          value={total}
          icon={<StacksIcon />}
          href="/mergers?phase=phase2"
          reserveTitleLines={false}
        />
        <StatCard
          title="Average time in Phase 2"
          value={averageDays === null ? 'N/A' : `${averageDays} days`}
          icon={<HourglassIcon />}
          href="#phase2-completed-heading"
          reserveTitleLines={false}
        />
      </div>

      <div className={`${CARD} mt-4 p-6`}>
        <p className="text-sm font-medium text-gray-500 leading-5">
          Outcomes of Phase 2 reviews
        </p>
        {completedCount === 0 ? (
          <p className="mt-2 text-sm text-gray-500">No Phase 2 review has concluded yet.</p>
        ) : (
          <>
            {/* Decorative: every segment is spelled out in the list below, so
                the bar would only repeat it to a screen reader. A segmented
                indicator, as M3 Expressive draws one: each outcome its own
                rounded segment, a gap between them, so two neighbouring
                colours never run together. Each segment grows by its count
                from a zero basis, so the gaps come out of the whole rather
                than throwing the shares off. */}
            <div className="mt-3 flex h-2.5 w-full gap-1" aria-hidden="true">
              {outcomes.map((outcome) => (
                <div
                  key={outcome.label}
                  className={`h-full min-w-2.5 basis-0 rounded-full ${getOutcomeFill(outcome.label)}`}
                  style={{ flexGrow: outcome.count }}
                />
              ))}
            </div>
            <ul className="mt-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-6 gap-y-2">
              {outcomes.map((outcome) => (
                <li key={outcome.label} className="flex items-baseline gap-2 text-sm">
                  <span className="flex min-w-0 items-baseline gap-2 text-gray-700">
                    <span
                      className={`h-2.5 w-2.5 flex-shrink-0 translate-y-px rounded-full ${getOutcomeFill(
                        outcome.label
                      )}`}
                    />
                    <span className="truncate">{outcome.label}</span>
                  </span>
                  <span className="whitespace-nowrap tabular-nums text-gray-500">
                    {outcome.count} · {outcome.share}%
                  </span>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </section>
  );
}

export default Phase2SummaryCards;
