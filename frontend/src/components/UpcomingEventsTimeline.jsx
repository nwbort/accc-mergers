import { useMemo } from 'react';
import { BalanceIcon, ForumIcon, GavelIcon, WarningIcon } from '../icons';
import {
  formatWeekday,
  formatDateRange,
  getCalendarDaysUntil,
  isEventOngoing,
  australianToday,
  toDateString,
  formatSittingTime,
} from '../utils/dates';
import { PHASES, isPublicBenefitStage } from '../constants/mergerStatus';
import EmptyStateCard from './EmptyStateCard';
import EventDayTimeline from './EventDayTimeline';
import { mergerPath } from '../utils/slug';
import { EVENT_ACCENTS } from '../constants/eventAccents';
import { ASSESSMENT_TIMELINE_ANCHOR } from '../utils/eventAnchor';

// A day with this many or more events of the same type collapses into a
// single "N Consultations due" summary row, expandable on click/tap, so a
// busy day doesn't push everything else off screen. The combined "Later"
// entry already bundles a whole week, so it collapses a type as soon as
// there's more than one — otherwise it tends to be the longest, least
// scannable entry in the list.
const GROUP_COLLAPSE_THRESHOLD = 3;
const LATER_GROUP_COLLAPSE_THRESHOLD = 2;

// Each event type carries its own colour family (constants/eventAccents.js:
// icon tile, label, hover) so the kind of deadline is recognisable at a
// glance, independent of the urgency colouring that drives the day markers.
const EVENT_TYPES = {
  consultation_due: {
    label: 'Consultation',
    Icon: ForumIcon,
    ...EVENT_ACCENTS.blue,
  },
  notice_of_competition_concerns: {
    label: 'Concerns notice',
    Icon: WarningIcon,
    ...EVENT_ACCENTS.amber,
  },
  public_benefit_assessment: {
    label: 'Public benefit assessment',
    Icon: BalanceIcon,
    ...EVENT_ACCENTS.teal,
  },
  public_benefit_response_due: {
    label: 'Public benefit responses',
    Icon: ForumIcon,
    ...EVENT_ACCENTS.teal,
  },
  determination_due: {
    label: 'Determination',
    Icon: GavelIcon,
    ...EVENT_ACCENTS.purple,
  },
  tribunal_hearing: {
    label: 'Tribunal hearing',
    Icon: BalanceIcon,
    ...EVENT_ACCENTS.rose,
  },
  tribunal_decision_due: {
    label: 'Tribunal decision',
    Icon: GavelIcon,
    ...EVENT_ACCENTS.rose,
  },
  // The other review of an ACCC decision, styled as its peer.
  federal_court_hearing: {
    label: 'Federal Court hearing',
    Icon: BalanceIcon,
    ...EVENT_ACCENTS.rose,
  },
};

const DEFAULT_EVENT_TYPE = {
  label: 'Event',
  Icon: GavelIcon,
  ...EVENT_ACCENTS.gray,
};

const getEventType = (type) => EVENT_TYPES[type] || DEFAULT_EVENT_TYPE;

// Within a single calendar day, surface the most consequential deadlines
// first: the later the phase the higher it ranks (public benefit, then Phase
// 2, then Phase 1); within a phase a tribunal or court hearing outranks a
// determination, which ranks above concerns notices, which rank above
// consultations; ties fall back to the merger name so the order is stable.
const EVENT_TYPE_ORDER = {
  tribunal_hearing: 0,
  federal_court_hearing: 0,
  tribunal_decision_due: 0,
  determination_due: 1,
  public_benefit_assessment: 2,
  notice_of_competition_concerns: 2,
  public_benefit_response_due: 3,
  consultation_due: 3,
};

// The later the phase, the more is riding on it: a public benefit
// determination is the last word before the Tribunal.
const phaseRank = (stage) => {
  if (isPublicBenefitStage(stage)) return 0;
  return stage && stage.includes(PHASES.PHASE_2) ? 1 : 2;
};

function compareWithinDay(a, b) {
  const phaseDelta = phaseRank(a.stage) - phaseRank(b.stage);
  if (phaseDelta !== 0) return phaseDelta;

  const typeDelta =
    (EVENT_TYPE_ORDER[a.type] ?? 99) - (EVENT_TYPE_ORDER[b.type] ?? 99);
  if (typeDelta !== 0) return typeDelta;

  return a.merger_name.localeCompare(b.merger_name);
}

// Urgency drives the day marker: due today reads in the scheme's error red,
// the next few days in amber (the bright fixed-dim tone for the dot, the
// amber event colour's ink for the label, which has to read as text),
// anything further out sits in the calm primary green.
function getUrgency(daysRemaining) {
  if (daysRemaining === null || daysRemaining <= 0) {
    return { dot: 'bg-error', text: 'text-error' };
  }
  if (daysRemaining <= 3) {
    return { dot: 'bg-amber-fixed-dim', text: 'text-on-amber-container' };
  }
  return { dot: 'bg-primary', text: 'text-gray-900' };
}

function relativeLabel(daysRemaining) {
  if (daysRemaining === null || daysRemaining <= 0) return 'Today';
  if (daysRemaining === 1) return 'Tomorrow';
  return `In ${daysRemaining} days`;
}

// Everything more than a week out is bundled into a single trailing "Later"
// entry rather than one row per day, so the timeline doesn't stretch across
// two weeks of individual days. It always reads as calm/far-off.
const LATER_URGENCY = { dot: 'bg-primary', text: 'text-gray-900' };
const LATER_KEY = 'later';

// The calendar day (YYYY-MM-DD) an event is listed under. A multi-day event
// already under way (a Tribunal hearing part-way through its run) is listed
// under today, so it reads as happening now rather than slipping into the past
// after its first day.
function listedDay(event) {
  if (isEventOngoing(event)) return toDateString(australianToday());
  return event.date.slice(0, 10);
}

// How a multi-day event's span reads beside its label: "Ongoing until 19 Nov"
// once it has begun, "9 Nov – 19 Nov" before then.
function spanLabel(event) {
  if (!event.end_date) return null;
  if (isEventOngoing(event)) {
    return `Ongoing until ${formatDateRange(event.end_date, event.end_date)}`;
  }
  return formatDateRange(event.date, event.end_date);
}

// The meta line after the type's label: a multi-day event's span, or the
// time of a single sitting listed for one (a Tribunal decision handed down at
// 2:15 pm), then the matter.
function renderDetail(event) {
  const span = spanLabel(event) || (event.time && formatSittingTime(event.date, event.time));
  return (
    <>
      {span && (
        <>
          <span className="font-medium text-gray-700">{span}</span>
          <span aria-hidden="true">·</span>
        </>
      )}
      <span>{event.merger_id}</span>
      <span aria-hidden="true">·</span>
      <span className="truncate">{event.stage}</span>
    </>
  );
}

const eventKey = (event) => `${event.merger_id}-${event.date}-${event.type}`;

// A deadline isn't a row in the detail page's event list but a milestone on
// its assessment timeline, so it links there (as NotificationPanel does).
const getHref = (event) =>
  `${mergerPath(event.merger_id, event.merger_name)}#${ASSESSMENT_TIMELINE_ANCHOR}`;

const groupLabel = (group, eventType) =>
  `${group.events.length} ${eventType.label.toLowerCase()}s due`;

function UpcomingEventsTimeline({ events }) {
  // Group events into one entry per calendar day for the coming week, ordered
  // earliest first (the date portion, YYYY-MM-DD, is a stable key because
  // every event is stamped at the same UTC noon time). Anything more than a
  // week out is bundled into a single trailing "later" entry instead of one
  // row per day.
  const days = useMemo(() => {
    if (!events) return [];
    const byDay = new Map();
    [...events]
      .sort((a, b) => {
        const dayDelta = listedDay(a).localeCompare(listedDay(b));
        return dayDelta !== 0 ? dayDelta : compareWithinDay(a, b);
      })
      .forEach((event) => {
        const day = listedDay(event);
        const daysRemaining = getCalendarDaysUntil(day);
        const isLater = daysRemaining !== null && daysRemaining > 7;
        const key = isLater ? LATER_KEY : day;
        if (!byDay.has(key)) {
          byDay.set(
            key,
            isLater
              ? { key, later: true, events: [], rangeStart: day, rangeEnd: day }
              : { key, date: day, events: [] }
          );
        }
        const bucket = byDay.get(key);
        bucket.events.push(event);
        // Events are still date-sorted at this point, so the running range
        // just tracks the first and most recent later event seen.
        if (isLater) bucket.rangeEnd = day;
      });
    // The later bucket's events were sorted chronologically above; re-sort by
    // type/phase/name only, since it's presented as one combined entry rather
    // than day-by-day.
    const later = byDay.get(LATER_KEY);
    if (later) later.events.sort(compareWithinDay);
    return [...byDay.values()].map((day) => {
      if (day.later) {
        return {
          ...day,
          label: 'Later',
          sublabel: formatDateRange(day.rangeStart, day.rangeEnd),
          urgency: LATER_URGENCY,
          collapseThreshold: LATER_GROUP_COLLAPSE_THRESHOLD,
        };
      }
      const daysRemaining = getCalendarDaysUntil(day.date);
      return {
        ...day,
        label: relativeLabel(daysRemaining),
        sublabel: formatWeekday(day.date),
        urgency: getUrgency(daysRemaining),
        collapseThreshold: GROUP_COLLAPSE_THRESHOLD,
      };
    });
  }, [events]);

  if (days.length === 0) {
    return <EmptyStateCard heading="Upcoming events" message="No upcoming events." />;
  }

  return (
    <EventDayTimeline
      headingId="upcoming-events-heading"
      heading="Upcoming events"
      days={days}
      getEventType={getEventType}
      groupLabel={groupLabel}
      renderDetail={renderDetail}
      eventKey={eventKey}
      getHref={getHref}
    />
  );
}

export default UpcomingEventsTimeline;
