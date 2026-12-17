import { CARD, CARD_TITLE } from '../utils/classNames';
import { upcomingEventsFromMerger } from '../utils/trackedEvents';
import {
  australianToday,
  formatDateLong,
  formatDateRange,
  getCalendarDaysUntil,
  isEventOngoing,
  parseDateOnly,
} from '../utils/dates';

const MONTH = new Intl.DateTimeFormat('en-AU', { month: 'short' });

function relativeDay(days) {
  if (days === null) return null;
  if (days <= 0) return 'Today';
  if (days === 1) return 'Tomorrow';
  if (days < 14) return `In ${days} days`;
  const weeks = Math.round(days / 7);
  return `In ${weeks} weeks`;
}

const shortDay = (date) => formatDateRange(date, date);

// How an event's timing reads under its name. A multi-day event (a Tribunal
// hearing over several days) carries its last day as `end_date`: once it has
// begun it reads as under way until then, as on the dashboard's timeline
// (UpcomingEventsTimeline), not as happening "Today" on a first day already
// past; before then, as when it starts and until when.
function whenText(event) {
  if (isEventOngoing(event)) {
    return getCalendarDaysUntil(event.end_date) === 0
      ? 'Ongoing, ends today'
      : `Ongoing until ${shortDay(event.end_date)}`;
  }
  const when = relativeDay(getCalendarDaysUntil(event.date));
  return event.end_date ? `${when}, until ${shortDay(event.end_date)}` : when;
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
        {events.map((event, i) => {
          const ongoing = isEventOngoing(event);
          // An event under way sits on today's tile, as the dashboard lists
          // it under today; its first day has already gone by.
          const date = ongoing ? australianToday() : parseDateOnly(event.date);
          return (
            // Two hearings can share a type and a day (one per Federal
            // Court file), so the position settles the key.
            <li key={`${event.type}-${event.date}-${i}`} className="flex items-center gap-3">
              {/* The date as a tile: day over month, in the tonal secondary
                  container, so a column of them reads as a calendar. */}
              <span
                className="flex h-12 w-12 flex-shrink-0 flex-col items-center justify-center rounded-xl bg-secondary-container text-on-secondary-container"
                aria-hidden="true"
              >
                <span className="text-lg font-bold leading-none tabular-nums">{date.getDate()}</span>
                <span className="mt-0.5 text-xs font-semibold leading-none">
                  {MONTH.format(date)}
                </span>
              </span>
              <div className="min-w-0">
                <p className="text-sm font-semibold text-gray-900">{event.display_title}</p>
                <p className="text-xs text-gray-600">
                  <span className="sr-only">
                    {ongoing ? `Began ${formatDateLong(event.date)}` : formatDateLong(event.date)}{', '}
                  </span>
                  {whenText(event)}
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
