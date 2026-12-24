import { useRef, useEffect, useState, useCallback } from 'react';
import { flushSync } from 'react-dom';
import { Link } from 'react-router';
import { mergerPath, industryPath } from '../utils/slug';
import { CheckCircleIcon, CloseIcon, NotificationsFilledIcon } from '../icons';
import { useTracking } from '../context/TrackingContext';
import { Spinner } from './LoadingSpinner';
import PushToggle from './PushToggle';
import { formatDate, getCalendarDaysUntil, isEventPast, isEventOngoing } from '../utils/dates';
import { eventAnchorId, ASSESSMENT_TIMELINE_ANCHOR } from '../utils/eventAnchor';

// How long a card offers Undo after its × is pressed, before the merger or
// industry is actually untracked.
const UNDO_MS = 6000;

// Event types synthesised from a followed matter's upcoming deadlines (see
// TrackingContext), as opposed to things that have already happened.
const UPCOMING_EVENT_TYPES = new Set([
  'consultation_due',
  'determination_due',
  'notice_of_competition_concerns',
  'public_benefit_assessment',
  'public_benefit_response_due',
  'tribunal_hearing',
  'tribunal_decision_due',
  'federal_court_hearing',
]);

// Each event row is a link to its place on the merger's page. A new row keeps
// its emerald box (a faint tint of the emerald event colour's container, with
// M3's state layer on hover); every row gets a subtle outline on hover so it reads as
// clickable. The plain row's negative margins cancel its padding, so the
// hover box grows around the text without shifting it.
function eventRowClass(isNew) {
  return `flex items-start gap-2 group/event rounded-lg transition-colors ${
    isNew
      ? [
        'bg-[#eafdf5]', // emerald-container #96f5ce at 20% over white
        'hover:bg-[#d7efe6]', // on-emerald-container #00513b at 8% over #eafdf5
        'px-2 py-1.5 -mx-1',
      ].join(' ')
      : 'px-2 py-1 -mx-2 -my-1 hover:bg-gray-900/[0.04]'
  }`;
}

function PanelEmptyState({ iconBg, iconColor, Icon, title, subtitle }) {
  return (
    <div className="px-5 py-10 text-center">
      <div className={`w-12 h-12 rounded-2xl ${iconBg} flex items-center justify-center mx-auto mb-3`}>
        <Icon className={`h-6 w-6 ${iconColor}`} aria-hidden="true" />
      </div>
      <p className="text-sm font-medium text-gray-500 mb-1">{title}</p>
      {subtitle && <p className="text-xs text-gray-500">{subtitle}</p>}
    </div>
  );
}

// Where on the merger's page an event lives: a dated event is a row in its
// "Timeline & Events" list; an upcoming deadline is a milestone on the
// assessment timeline at the top.
function eventHref(group, event) {
  const anchor = UPCOMING_EVENT_TYPES.has(event.type)
    ? ASSESSMENT_TIMELINE_ANCHOR
    : eventAnchorId(event);
  return `${mergerPath(group.merger_id, group.merger_name)}#${anchor}`;
}

// An event's date line: one day, or the first and last day of an event that
// runs over several (a multi-day Tribunal hearing).
function eventDateLabel(event) {
  return event.end_date
    ? `${formatDate(event.date)} – ${formatDate(event.end_date)}`
    : formatDate(event.date);
}

// A tracked merger's or industry's card: *children* with an × at the top right
// or, once that is pressed, a line offering Undo.
function UntrackableCard({ name, isUntracking, onUntrack, onUndo, children }) {
  // × and Undo replace each other, so focus follows from one to the other
  // rather than dropping to the page.
  const untrackRef = useRef(null);
  const undoRef = useRef(null);
  const wasUntrackingRef = useRef(isUntracking);
  useEffect(() => {
    if (wasUntrackingRef.current === isUntracking) return;
    wasUntrackingRef.current = isUntracking;
    (isUntracking ? undoRef : untrackRef).current?.focus({ preventScroll: true });
  }, [isUntracking]);

  if (isUntracking) {
    return (
      <div className="flex items-center gap-3 py-2 pl-4 pr-2 bg-white rounded-2xl">
        <p className="flex-1 min-w-0 text-xs text-gray-600">
          Untracked
          <span className="block truncate text-sm font-medium text-gray-900">{name}</span>
        </p>
        <button
          ref={undoRef}
          type="button"
          onClick={onUndo}
          aria-label={`Undo untracking ${name}`}
          className="press-morph flex-shrink-0 rounded-full bg-secondary-container px-4 py-2 text-xs font-semibold text-on-secondary-container hover:shadow-card-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          Undo
        </button>
      </div>
    );
  }

  return (
    <div className="relative p-4 bg-white rounded-2xl">
      {children}
      <button
        ref={untrackRef}
        type="button"
        onClick={onUntrack}
        aria-label={`Untrack ${name}`}
        title="Untrack"
        className="absolute right-1.5 top-1.5 flex h-9 w-9 items-center justify-center rounded-full text-gray-500 hover:text-gray-700 hover:bg-gray-900/[0.08] transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-primary"
      >
        <CloseIcon className="w-3 h-3" aria-hidden="true" />
      </button>
    </div>
  );
}

function MergerEventGroup({ group, onClose, wasUnseenOnOpen }) {
  const [showPastEvents, setShowPastEvents] = useState(false);

  // Separate past and future events. An event running over several days
  // counts as future (ongoing) until its last day has passed.
  const pastEvents = group.events.filter((e) => isEventPast(e));
  const futureEvents = group.events.filter((e) => !isEventPast(e));

  // Past events that were unseen when the panel opened are always shown
  // so notified events can't hide behind the collapse.
  const unseenPastEvents = pastEvents.filter((e) => wasUnseenOnOpen(e));
  const seenPastEvents = pastEvents.filter((e) => !wasUnseenOnOpen(e));

  // Sort all events by date descending (most recent/latest dates first)
  futureEvents.sort((a, b) => new Date(b.date) - new Date(a.date));
  unseenPastEvents.sort((a, b) => new Date(b.date) - new Date(a.date));
  seenPastEvents.sort((a, b) => new Date(b.date) - new Date(a.date));

  return (
    <>
      {/* pr-12 keeps the name clear of the × */}
      <Link
        to={mergerPath(group.merger_id, group.merger_name)}
        onClick={onClose}
        className="block hover:bg-gray-900/[0.04] -mx-4 -mt-4 pl-4 pr-12 pt-4 pb-2 rounded-t-2xl transition-colors"
      >
        <h3 className="text-sm font-medium text-gray-900 hover:text-primary transition-colors line-clamp-2">
          {group.merger_name}
        </h3>
        <p className="text-xs text-gray-500 mt-0.5">{group.merger_id}</p>
      </Link>

      <ul className="mt-2 space-y-2">
        {/* Future/current events */}
        {futureEvents.map((event, idx) => {
          // Calendar-day count so the chip agrees with UpcomingEventsTimeline,
          // which counts day boundaries rather than full 24-hour periods.
          const daysRemaining = getCalendarDaysUntil(event.date);
          const isUpcoming = UPCOMING_EVENT_TYPES.has(event.type);
          const isOngoing = isEventOngoing(event);
          const isNew = wasUnseenOnOpen(event);

          return (
            <li
              key={`${event.merger_id}-${event.date}-future-${idx}`}
              className="text-xs"
            >
              <Link
                to={eventHref(group, event)}
                onClick={onClose}
                className={eventRowClass(isNew)}
              >
                <span className={`mt-0.5 flex-shrink-0 w-2 h-2 rounded-full ${
                  isNew ? 'bg-on-emerald-container' : isUpcoming ? 'bg-on-amber-container' : 'bg-gray-300'
                }`} />
                <div className="flex-1 min-w-0">
                  <p className={`truncate group-hover/event:text-primary transition-colors ${isNew ? 'text-gray-900 font-medium' : 'text-gray-700'}`}>
                    {event.display_title || event.event_type_display || event.title}
                    {isNew && (
                      <span className="ml-1.5 inline-block align-middle text-xs font-semibold text-on-emerald-container">
                        New
                      </span>
                    )}
                  </p>
                  <p className="text-gray-500">
                    {eventDateLabel(event)}
                    {isOngoing && (
                      <span className="ml-1 text-on-amber-container font-medium">(ongoing)</span>
                    )}
                    {isUpcoming && !isOngoing && daysRemaining > 0 && (
                      <span className="ml-1 text-on-amber-container font-medium">
                        ({daysRemaining} day{daysRemaining !== 1 ? 's' : ''})
                      </span>
                    )}
                  </p>
                </div>
              </Link>
            </li>
          );
        })}

        {/* Unseen past events: always visible so notified events can't hide behind the collapse */}
        {unseenPastEvents.map((event, idx) => (
          <li
            key={`${event.merger_id}-${event.date}-past-new-${idx}`}
            className="text-xs"
          >
            <Link
              to={eventHref(group, event)}
              onClick={onClose}
              className={eventRowClass(true)}
            >
              <span className="mt-0.5 flex-shrink-0 w-2 h-2 rounded-full bg-on-emerald-container" />
              <div className="flex-1 min-w-0">
                <p className="text-gray-900 font-medium truncate group-hover/event:text-primary transition-colors">
                  {event.display_title || event.event_type_display || event.title}
                  <span className="ml-1.5 inline-block align-middle text-xs font-semibold text-on-emerald-container">
                    New
                  </span>
                </p>
                <p className="text-gray-500">
                  {eventDateLabel(event)}
                </p>
              </div>
            </Link>
          </li>
        ))}

        {/* Seen past events collapsible */}
        {seenPastEvents.length > 0 && (
          <>
            <li className="text-xs">
              <button
                onClick={() => setShowPastEvents(!showPastEvents)}
                className="text-gray-500 hover:text-gray-700 hover:underline cursor-pointer pl-4 transition-colors"
              >
                {showPastEvents ? 'Hide' : 'Show'} {seenPastEvents.length} past event{seenPastEvents.length !== 1 ? 's' : ''}
              </button>
            </li>

            {showPastEvents && seenPastEvents.map((event, idx) => (
              <li
                key={`${event.merger_id}-${event.date}-past-${idx}`}
                className="text-xs"
              >
                <Link
                  to={eventHref(group, event)}
                  onClick={onClose}
                  className={eventRowClass(false)}
                >
                  <span className="mt-0.5 flex-shrink-0 w-2 h-2 rounded-full bg-gray-300" />
                  <div className="flex-1 min-w-0">
                    <p className="text-gray-500 truncate group-hover/event:text-primary transition-colors">
                      {event.display_title || event.event_type_display || event.title}
                    </p>
                    <p className="text-gray-500">
                      {eventDateLabel(event)}
                    </p>
                  </div>
                </Link>
              </li>
            ))}
          </>
        )}
      </ul>
    </>
  );
}

function IndustryEventGroup({ group, onClose, wasUnseenOnOpen }) {
  const [showOlder, setShowOlder] = useState(false);

  // Industry-follow events are always dated when they happened (a filing or a
  // determination), so they're effectively all "past". Keep events that were
  // unseen when the panel opened pinned to the top; collapse the rest.
  const events = [...group.events].sort((a, b) => new Date(b.date) - new Date(a.date));
  const newEvents = events.filter((e) => wasUnseenOnOpen(e));
  const olderEvents = events.filter((e) => !wasUnseenOnOpen(e));

  const renderEvent = (event, idx, isNew) => (
    <li
      key={`${event.industry_code}-${event.merger_id}-${event.date}-${idx}`}
      className="text-xs"
    >
      <Link
        to={mergerPath(event.merger_id, event.merger_name)}
        onClick={onClose}
        className={eventRowClass(isNew)}
      >
        <span className={`mt-0.5 flex-shrink-0 w-2 h-2 rounded-full ${
          isNew
            ? 'bg-on-emerald-container'
            : event.type === 'industry_new_merger' ? 'bg-primary/40' : 'bg-gray-300'
        }`} />
        <div className="flex-1 min-w-0">
          <p className={`truncate group-hover/event:text-primary transition-colors ${isNew ? 'text-gray-900 font-medium' : 'text-gray-700'}`}>
            {event.merger_name}
          </p>
          <p className="text-gray-500">
            {event.display_title} · {formatDate(event.date)}
            {isNew && (
              <span className="ml-1.5 inline-block align-middle text-xs font-semibold text-on-emerald-container">
                New
              </span>
            )}
          </p>
        </div>
      </Link>
    </li>
  );

  return (
    <>
      {/* pr-12 keeps the name clear of the × */}
      <Link
        to={industryPath(group.industry_code, group.industry_name)}
        onClick={onClose}
        className="block hover:bg-gray-900/[0.04] -mx-4 -mt-4 pl-4 pr-12 pt-4 pb-2 rounded-t-2xl transition-colors"
      >
        <h3 className="text-sm font-medium text-gray-900 hover:text-primary transition-colors line-clamp-2">
          {group.industry_name}
        </h3>
        <p className="text-xs text-gray-500 mt-0.5">Industry · {group.industry_code}</p>
      </Link>

      <ul className="mt-2 space-y-2">
        {newEvents.map((event, idx) => renderEvent(event, idx, true))}

        {olderEvents.length > 0 && (
          <>
            <li className="text-xs">
              <button
                onClick={() => setShowOlder(!showOlder)}
                className="text-gray-500 hover:text-gray-700 hover:underline cursor-pointer pl-4 transition-colors"
              >
                {showOlder ? 'Hide' : 'Show'} {olderEvents.length} earlier update{olderEvents.length !== 1 ? 's' : ''}
              </button>
            </li>
            {showOlder && olderEvents.map((event, idx) => renderEvent(event, idx, false))}
          </>
        )}
      </ul>
    </>
  );
}

function NotificationPanel({ isOpen, onClose }) {
  const panelRef = useRef(null);
  const previouslyFocusedRef = useRef(null);
  const {
    trackedEvents,
    trackedMergerIds,
    untrackMerger,
    trackedIndustries,
    untrackIndustry,
    trackedIndustryEvents,
    markEventsAsSeen,
    isEventSeen,
    getEventKey,
    loading,
  } = useTracking();

  // Snapshot which events were unseen when the panel opened, so the "new"
  // highlight persists for this viewing even after markEventsAsSeen runs.
  const [unseenOnOpen, setUnseenOnOpen] = useState(() => new Set());
  const wasUnseenOnOpen = useCallback(
    (event) => unseenOnOpen.has(getEventKey(event)),
    [unseenOnOpen, getEventKey]
  );

  // What has had its × pressed and can still be undone, keyed `merger:{id}` or
  // `industry:{code}`. The panel stays mounted while closed (LazyOverlay), so
  // closing it neither cuts the time short nor cancels the untracking.
  const [untrackingKeys, setUntrackingKeys] = useState(() => new Set());
  const pendingRef = useRef(new Map()); // key → { timer, untrack }

  const cancelUntrack = useCallback((key) => {
    clearTimeout(pendingRef.current.get(key)?.timer);
    pendingRef.current.delete(key);
    setUntrackingKeys((prev) => {
      const next = new Set(prev);
      next.delete(key);
      return next;
    });
  }, []);

  const findTrackedCard = (key) => (
    [...(panelRef.current?.querySelectorAll('[data-tracked]') ?? [])]
      .find((el) => el.dataset.tracked === key)
  );

  const startUntrack = (key, untrack) => {
    clearTimeout(pendingRef.current.get(key)?.timer);
    const timer = setTimeout(() => {
      // The focused Undo is about to go: keep focus in the panel.
      const card = findTrackedCard(key);
      if (card?.contains(document.activeElement)) panelRef.current.focus({ preventScroll: true });
      untrack();
      cancelUntrack(key);
    }, UNDO_MS);
    pendingRef.current.set(key, { timer, untrack });
    setUntrackingKeys((prev) => new Set(prev).add(key));
  };

  // Reloading, closing or leaving the page takes Undo with it, so untrack
  // straight away. Going hidden counts too: a phone can end a background tab
  // without another event. flushSync runs TrackingContext's useLayoutEffect
  // synchronously so localStorage is written before the page goes.
  useEffect(() => {
    const commitAll = () => {
      if (pendingRef.current.size === 0) return;
      const pendingKeys = [...pendingRef.current.keys()];
      const active = document.activeElement;
      if (active && pendingKeys.some((key) => findTrackedCard(key)?.contains(active))) {
        panelRef.current?.focus({ preventScroll: true });
      }
      flushSync(() => {
        [...pendingRef.current].forEach(([key, { untrack }]) => {
          untrack();
          cancelUntrack(key);
        });
      });
    };
    const onVisibilityChange = () => {
      if (document.visibilityState === 'hidden') commitAll();
    };
    window.addEventListener('pagehide', commitAll);
    document.addEventListener('visibilitychange', onVisibilityChange);
    return () => {
      window.removeEventListener('pagehide', commitAll);
      document.removeEventListener('visibilitychange', onVisibilityChange);
    };
  }, [cancelUntrack]);

  // Untracked from its own page in the meantime: drop the timer, or tracking it
  // again there would be undone when the timer ran out.
  useEffect(() => {
    if (untrackingKeys.size === 0) return;
    const tracked = new Set([
      ...trackedMergerIds.map((id) => `merger:${id}`),
      ...trackedIndustries.map((ind) => `industry:${ind.code}`),
    ]);
    untrackingKeys.forEach((key) => {
      if (!tracked.has(key)) cancelUntrack(key);
    });
  }, [trackedMergerIds, trackedIndustries, untrackingKeys, cancelUntrack]);

  useEffect(() => {
    const pending = pendingRef.current;
    return () => pending.forEach(({ timer }) => clearTimeout(timer));
  }, []);

  // Restore focus to the trigger element when the panel closes
  useEffect(() => {
    if (isOpen) {
      previouslyFocusedRef.current = document.activeElement;
    } else if (previouslyFocusedRef.current) {
      previouslyFocusedRef.current.focus?.();
      previouslyFocusedRef.current = null;
    }
  }, [isOpen]);

  // Close panel when clicking outside
  useEffect(() => {
    const handleClickOutside = (event) => {
      if (panelRef.current && !panelRef.current.contains(event.target)) {
        onClose();
      }
    };

    if (isOpen) {
      document.addEventListener('mousedown', handleClickOutside);
    }

    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
    };
  }, [isOpen, onClose]);

  // Close on escape key
  useEffect(() => {
    const handleEscape = (event) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };

    if (isOpen) {
      document.addEventListener('keydown', handleEscape);
    }

    return () => {
      document.removeEventListener('keydown', handleEscape);
    };
  }, [isOpen, onClose]);

  // Mark all events as seen once per open session — waiting until loading
  // finishes if the user opened the panel before followed events arrived.
  const markedThisOpenRef = useRef(false);
  useEffect(() => {
    if (!isOpen) {
      markedThisOpenRef.current = false;
      setUnseenOnOpen(new Set());
      return;
    }
    if (loading || markedThisOpenRef.current) return;
    markedThisOpenRef.current = true;
    const allEvents = [...trackedEvents, ...trackedIndustryEvents];
    if (allEvents.length > 0) {
      // Snapshot unseen keys before marking them as seen so we can keep
      // highlighting them for the duration of this panel view.
      const snapshot = new Set(
        allEvents.filter((e) => !isEventSeen(e)).map(getEventKey)
      );
      setUnseenOnOpen(snapshot);
      markEventsAsSeen(allEvents);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, loading]);

  if (!isOpen) return null;

  // Group events by merger for better display
  // trackedEvents is derived a moment after the follow list changes, so a merger
  // just untracked is left out here rather than flashing back.
  const mergerEvents = trackedEvents.filter((e) => trackedMergerIds.includes(e.merger_id));
  const eventsByMerger = mergerEvents.reduce((acc, event) => {
    if (!acc[event.merger_id]) {
      acc[event.merger_id] = {
        merger_id: event.merger_id,
        merger_name: event.merger_name,
        events: [],
      };
    }
    acc[event.merger_id].events.push(event);
    return acc;
  }, {});

  // Sort merger groups:
  // 1. Mergers with unseen events first (most recent unseen event at top)
  // 2. Then by soonest upcoming event
  const mergerGroups = Object.values(eventsByMerger).sort((a, b) => {
    // Check for events that were unseen when the panel opened
    const aUnseenEvents = a.events.filter((e) => wasUnseenOnOpen(e));
    const bUnseenEvents = b.events.filter((e) => wasUnseenOnOpen(e));
    const aHasUnseen = aUnseenEvents.length > 0;
    const bHasUnseen = bUnseenEvents.length > 0;

    // Mergers with unseen events come first
    if (aHasUnseen && !bHasUnseen) return -1;
    if (!aHasUnseen && bHasUnseen) return 1;

    // If both have unseen events, sort by most recent unseen event
    if (aHasUnseen && bHasUnseen) {
      const aMostRecent = Math.max(...aUnseenEvents.map((e) => new Date(e.date).getTime()));
      const bMostRecent = Math.max(...bUnseenEvents.map((e) => new Date(e.date).getTime()));
      return bMostRecent - aMostRecent; // Most recent first
    }

    // Neither has unseen events - sort by soonest upcoming (or ongoing) event
    const aFutureEvents = a.events.filter((e) => !isEventPast(e));
    const bFutureEvents = b.events.filter((e) => !isEventPast(e));

    const aSoonest = aFutureEvents.length > 0
      ? Math.min(...aFutureEvents.map((e) => new Date(e.date).getTime()))
      : Infinity;
    const bSoonest = bFutureEvents.length > 0
      ? Math.min(...bFutureEvents.map((e) => new Date(e.date).getTime()))
      : Infinity;

    return aSoonest - bSoonest; // Soonest first
  });

  // Group industry-follow events by industry for display.
  const eventsByIndustry = trackedIndustryEvents.reduce((acc, event) => {
    if (!acc[event.industry_code]) {
      acc[event.industry_code] = {
        industry_code: event.industry_code,
        industry_name: event.industry_name,
        events: [],
      };
    }
    acc[event.industry_code].events.push(event);
    return acc;
  }, {});

  // Surface followed industries even when they have no events yet, so the user
  // sees what they're following. Sort: industries with unseen updates first
  // (most recent first), then by most recent activity.
  const industryGroups = trackedIndustries
    .map((ind) => eventsByIndustry[ind.code] || {
      industry_code: ind.code,
      industry_name: ind.name,
      events: [],
    })
    .sort((a, b) => {
      const aUnseen = a.events.filter((e) => wasUnseenOnOpen(e));
      const bUnseen = b.events.filter((e) => wasUnseenOnOpen(e));
      if (aUnseen.length > 0 && bUnseen.length === 0) return -1;
      if (aUnseen.length === 0 && bUnseen.length > 0) return 1;
      const aLatest = a.events.length ? Math.max(...a.events.map((e) => new Date(e.date).getTime())) : -Infinity;
      const bLatest = b.events.length ? Math.max(...b.events.map((e) => new Date(e.date).getTime())) : -Infinity;
      return bLatest - aLatest;
    });

  const nothingTracked = trackedMergerIds.length === 0 && trackedIndustries.length === 0;
  const noRecentActivity = mergerEvents.length === 0 && trackedIndustryEvents.length === 0;

  const renderCard = (key, name, untrack, content) => (
    <div key={key} data-tracked={key}>
      <UntrackableCard
        name={name}
        isUntracking={untrackingKeys.has(key)}
        onUntrack={() => startUntrack(key, untrack)}
        onUndo={() => cancelUntrack(key)}
      >
        {content}
      </UntrackableCard>
    </div>
  );

  return (
    <div
      ref={panelRef}
      className="fixed inset-x-2 top-16 sm:absolute sm:left-auto sm:right-0 sm:top-full sm:mt-2 sm:w-96 bg-surface-container-low rounded-3xl shadow-elevated z-50 animate-pop-in origin-top-right max-h-[70vh] sm:max-h-[80vh] overflow-hidden flex flex-col focus:outline-none"
      tabIndex={-1}
      role="dialog"
      aria-label="Notifications panel"
    >
      {/* Header */}
      <div className="px-5 pt-4 pb-2 flex-shrink-0">
        <h2 className="text-lg font-semibold tracking-tight text-gray-900">
          Notifications
        </h2>
      </div>

      {/* Content */}
      <div className="overflow-y-auto flex-1 pb-3">
        {nothingTracked ? (
          <PanelEmptyState
            iconBg="bg-gray-50"
            iconColor="text-gray-300"
            Icon={NotificationsFilledIcon}
            title="Nothing tracked yet"
            subtitle={
              <>
                Track a merger, or an{' '}
                <Link to="/industries" onClick={onClose} className="font-medium text-primary underline hover:text-primary-dark">
                  industry
                </Link>{' '}
                to hear about new filings and determinations in it
              </>
            }
          />
        ) : loading ? (
          <div className="px-5 py-10 text-center">
            <Spinner className="mx-auto mb-3" />
            <p className="text-sm text-gray-500">Loading events...</p>
          </div>
        ) : noRecentActivity ? (
          <PanelEmptyState
            iconBg="bg-emerald-container"
            iconColor="text-on-emerald-container"
            Icon={CheckCircleIcon}
            title="No recent events"
            subtitle="Events for your tracked mergers and industries will appear here"
          />
        ) : (
          <>
            {mergerGroups.length > 0 && (
              <>
                <div className="px-5 pt-3 pb-2">
                  <h3 className="text-xs font-semibold tracking-wide text-gray-500">
                    Tracked mergers
                  </h3>
                </div>
                <div className="px-3 space-y-2">
                  {mergerGroups.map((group) => renderCard(
                    `merger:${group.merger_id}`,
                    group.merger_name,
                    () => untrackMerger(group.merger_id),
                    <MergerEventGroup group={group} onClose={onClose} wasUnseenOnOpen={wasUnseenOnOpen} />
                  ))}
                </div>
              </>
            )}

            {industryGroups.length > 0 && (
              <>
                <div className="px-5 pt-3 pb-2">
                  <h3 className="text-xs font-semibold tracking-wide text-gray-500">
                    Tracked industries
                  </h3>
                </div>
                <div className="px-3 space-y-2">
                  {industryGroups.map((group) => renderCard(
                    `industry:${group.industry_code}`,
                    group.industry_name,
                    () => untrackIndustry(group.industry_code),
                    <IndustryEventGroup group={group} onClose={onClose} wasUnseenOnOpen={wasUnseenOnOpen} />
                  ))}
                </div>
              </>
            )}
          </>
        )}
      </div>

      {/* Footer */}
      {!nothingTracked && (
        <div className="px-5 py-3 mt-1 bg-surface-container flex-shrink-0">
          <PushToggle />
          <div className="flex items-center gap-1.5 text-xs font-medium">
            <Link
              to="/mergers?tracked=true"
              onClick={onClose}
              className="text-primary hover:text-primary-dark transition-colors"
            >
              View tracked
            </Link>
            <span className="text-gray-500">·</span>
            <Link
              to="/industries"
              onClick={onClose}
              className="text-primary hover:text-primary-dark transition-colors"
            >
              Browse industries
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}

export default NotificationPanel;
