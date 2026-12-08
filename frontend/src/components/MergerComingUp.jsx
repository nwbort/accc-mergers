import { CARD, CARD_TITLE } from '../utils/classNames';
import { upcomingEventsFromMerger } from '../utils/trackedEvents';
import { formatDateLong, getCalendarDaysUntil, parseDateOnly } from '../utils/dates';

const MONTH = new Intl.DateTimeFormat('en-AU', { month: 'short' });

function whenText(days) {
  if (days === null) return null;
  if (days <= 0) return 'Today';
  if (days === 1) return 'Tomorrow';
  if (days < 14) return `In ${days} days`;
  const weeks = Math.round(days / 7);
  return `In ${weeks} weeks`;
}

/**
 * What is still to come on this matter (determination due, consultation
 * closing, a hearing), as the Android app's "Coming up" on a merger's page:
 * each a date tile and what happens then. The same events a follow alerts on
 * (utils/trackedEvents.js), so the page and the bell never disagree. Renders
 * nothing once there is nothing ahead.
 */
function MergerComingUp({ merger }) {
  const events = upcomingEventsFromMerger(merger)
    .filter((event) => event.date)
    .sort((a, b) => a.date.localeCompare(b.date));
  if (events.length === 0) return null;

  return (
    <section className={`${CARD} p-6`} aria-labelledby="coming-up-heading">
      <h2 id="coming-up-heading" className={`${CARD_TITLE} mb-4`}>Coming up</h2>
      <ul className="space-y-3">
        {events.map((event) => {
          const date = parseDateOnly(event.date);
          const days = getCalendarDaysUntil(event.date);
          return (
            <li key={`${event.type}-${event.date}`} className="flex items-center gap-3">
              {/* The date as a tile: day over month, in the tonal secondary
                  container, so a column of them reads as a calendar. */}
              <span
                className="flex h-12 w-12 flex-shrink-0 flex-col items-center justify-center rounded-xl bg-secondary-container text-on-secondary-container"
                aria-hidden="true"
              >
                <span className="text-lg font-bold leading-none tabular-nums">{date.getDate()}</span>
                <span className="mt-0.5 text-[11px] font-semibold uppercase leading-none tracking-wide">
                  {MONTH.format(date)}
                </span>
              </span>
              <div className="min-w-0">
                <p className="text-sm font-semibold text-gray-900">{event.display_title}</p>
                <p className="text-xs text-gray-600">
                  <span className="sr-only">
                    {formatDateLong(event.date)}{', '}
                  </span>
                  {whenText(days)}
                </p>
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export default MergerComingUp;
