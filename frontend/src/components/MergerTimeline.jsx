import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { isValid } from 'date-fns';
import {
  formatDateMedium,
  calculateDuration,
  calculateBusinessDays,
  getDaysRemaining,
  getBusinessDaysRemaining,
  addBusinessDays,
  parseDateOnly,
  toDateString,
  australianToday,
} from '../utils/dates';
import { MERGER_STATUS } from '../constants/mergerStatus';
import { APPEAL_DOT, getOutcomeDot } from '../constants/outcomeDotColors';
import { SECTION_HEADING } from '../utils/classNames';
import { extensionPhaseLabel, getTimelineExtensions, PUBLIC_BENEFIT } from '../utils/timelineExtensions';
import { getTribunalReview } from '../utils/tribunalReview';
import MateriallyIncompletePending from './MateriallyIncompletePending';

// Statutory window the ACCC works to for merger waiver applications. Waivers
// aren't published with an explicit end-of-determination date, so we derive the
// deadline as this many business days after the application.
const WAIVER_BUSINESS_DAYS = 25;

// Position of `date` along the start -> end axis, clamped to [0, 100].
const axisPct = (date, start, end) =>
  Math.min(100, Math.max(0, ((date - start) / (end - start)) * 100));

// The mid-axis label/value sits in a fixed-width box centred on its marker, but
// its centre is clamped to stay MID_HALF in from each track end. So it tracks
// the marker (centred) through the middle of the track and, as the marker nears
// an edge, the box stops at the edge while the marker slides toward its side —
// keeping it centred most of the time, never overflowing onto the endpoint
// labels, and (unlike a width-relative translate) always monotonic, so it
// behaves the same on a narrow mobile track. Text aligns toward whichever edge
// the marker is approaching so it stays under the marker.
const MID_BOX = '7.5rem';
const MID_HALF = '3.75rem'; // half of MID_BOX
const MID_EDGE_ALIGN = 5; // within this % of an end, align text to that end

// Pixel widths of the two label boxes that can compete for the same stretch of
// track, used to decide whether they'd collide. These mirror MID_BOX and
// EXPECTED_BOX below at a 16px root font size; they only drive the
// hide-on-overlap check, so a non-default root size costs a little precision
// there and nothing else.
const MID_BOX_PX = 120;
const EXPECTED_BOX = '9rem';
const EXPECTED_BOX_PX = 144;
// Clear space the two labels must keep between them to count as not colliding.
const LABEL_GUTTER_PX = 8;

// Narrowest the prediction band may be drawn. A p25-p75 band can be a single
// business day wide (or zero, when there's no band at all), which would
// otherwise render as an invisible sliver.
const MIN_BAND_PX = 4;

// The "soon" pip: once the forecast window has closed but the matter is still
// running, the band is replaced by a short nub sitting just clear of the today
// marker. It's no longer pointing at a stretch of the axis — the window it
// described is behind us — so it's drawn at a fixed size rather than scaled to
// dates that no longer mean anything.
const SOON_PIP_PX = 24;
const SOON_PIP_GAP_PX = 10;

// The line is M3 Expressive's linear progress indicator: an active indicator
// in primary up to where the matter has got, a gap, then the rest of the track
// in secondary-container, ending on a stop indicator. Flat throughout, not the
// wavy variant.
const TRACK_PX = 8;
// Clear space between the active indicator, the marker at its end and the
// track that resumes after it.
const TRACK_GAP_PX = 4;
// The "today" handle is M3's slider handle: a narrow upright pill.
const HANDLE_HALF_PX = 2;
// The determination dot (h-4 w-4).
const DOT_HALF_PX = 8;

// Extensions are a band laid behind the line rather than a mark on it: time
// added to the clock, not an event, so they read apart from both the dots and
// the forecast pill. A tonal tertiary pill, outlined so it still clears 3:1
// against the card (WCAG 1.4.11), with the line running through it.
const EXTENSION_BAND_PX = TRACK_PX + 8;

// Centre of a fixed-width label box, in px along the track, clamped to keep the
// box inside the track exactly as the CSS clamp() on midStyle does.
const clampedLabelCentre = (pct, boxPx, trackPx) => {
  const half = Math.min(boxPx / 2, trackPx / 2);
  return Math.min(Math.max((pct / 100) * trackPx, half), trackPx - half);
};

// The one panel a marker's explanation opens into, referenced by whichever
// marker is currently open.
const HINT_PANEL_ID = 'merger-timeline-hint';

/**
 * A marker on the track whose detail is otherwise only reachable on hover.
 * Touch has no hover, so every marker carrying a title tooltip is also a button
 * that toggles the same detail — said in full — into a panel under the
 * timeline. A mouse keeps the tooltip and can click for the longer version.
 */
function HintMarker({ hintId, openHintId, onToggle, label, title, className, style }) {
  const open = openHintId === hintId;
  return (
    <button
      type="button"
      // The forecast band can be a few pixels wide and the dots are ~10px, so a
      // pseudo-element pads every marker out to a finger-sized tap target
      // without changing what's drawn.
      className={`${className} before:absolute before:content-[''] before:-inset-y-4 before:-inset-x-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-1`}
      style={style}
      title={title}
      aria-label={label}
      aria-expanded={open}
      aria-controls={open ? HINT_PANEL_ID : undefined}
      onClick={() => onToggle(hintId)}
    />
  );
}

/**
 * The opened explanation. Sits under the whole timeline rather than floating
 * over its marker: the track is only ~240px wide on a phone, so a popover
 * anchored to a marker would either clip or need measuring, and the marker it
 * belongs to is named in the panel's own heading. In flow rather than
 * absolutely positioned, because the detail page's header card is
 * `overflow: hidden` (it clips its own top accent rule) and would cut an
 * overlay off at its bottom edge.
 */
function HintPanel({ hint, onClose }) {
  return (
    <div
      id={HINT_PANEL_ID}
      className="mt-3 w-full sm:max-w-sm rounded-xl bg-surface-container-low px-4 py-3"
    >
      <div className="flex items-start gap-2">
        <p className="flex-1 text-sm font-semibold text-phase-1-dark">
          {hint.title}
        </p>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close explanation"
          className="-m-1 shrink-0 p-1 text-sm leading-none text-gray-500 hover:text-gray-700 transition-colors"
        >
          &times;
        </button>
      </div>
      <p className="mt-1.5 text-xs leading-relaxed text-gray-600">{hint.body}</p>
    </div>
  );
}

// Shown when we can't draw a proportional axis: a suspended assessment with no
// effective notification, a materially incomplete notification (whose register
// deadline is stale until an effective date is set), or a pending
// waiver/notification with no end date yet.
function MergerTimelineFallback({ merger, startStr }) {
  const suspended = merger.status?.toLowerCase().includes('suspended');
  const startLabel = merger.is_waiver ? 'Waiver application' : 'Notified';

  return (
    <dl className="flex flex-wrap gap-x-12 gap-y-4">
      <div>
        <dt className={`${SECTION_HEADING} mb-1.5`}>
          {startLabel}
        </dt>
        <dd className="text-sm font-medium text-gray-900">
          {merger.materially_incomplete ? (
            <>
              <MateriallyIncompletePending />
              {merger.original_notification_datetime && (
                <span className="text-gray-500 font-normal">
                  {' '}(lodged {formatDateMedium(merger.original_notification_datetime)})
                </span>
              )}
            </>
          ) : suspended && !merger.effective_notification_datetime ? (
            <>
              None &ndash; assessment suspended
              {merger.original_notification_datetime && (
                <span className="text-gray-500 font-normal">
                  {' '}(originally {formatDateMedium(merger.original_notification_datetime)})
                </span>
              )}
            </>
          ) : (
            formatDateMedium(startStr)
          )}
        </dd>
      </div>
      <div>
        <dt className={`${SECTION_HEADING} mb-1.5`}>
          Status
        </dt>
        <dd className="text-sm font-medium text-gray-900">{merger.status || 'N/A'}</dd>
      </div>
    </dl>
  );
}

// The ACCC's public benefit assessment, as the register titles it ("Summary of
// Public Benefit Assessment") — the same test the pipeline uses
// (enrichment.is_public_benefit_assessment_event), which is what stops it
// projecting a BD 20 date once the real one is published.
const isPublicBenefitAssessmentEvent = (title) => {
  const lower = (title || '').toLowerCase();
  return lower.includes('public benefit') && lower.includes('assessment') && !lower.includes('application');
};

/**
 * The public benefit phase's milestones, for a matter that reached it: the
 * application, the ACCC's assessment (published, or due by business day 20)
 * and the parties' last day to respond or offer a remedy (business day 35).
 * Each is a small dot like the Phase 2 markers, in the phase 2 family since
 * the phase follows on from it; one still ahead is drawn hollow, as the
 * deadline's own end node is. Only those strictly inside the axis are kept.
 */
function getPublicBenefitMarkers(merger, start, end) {
  if (!merger.public_benefit_in_progress && !merger.public_benefits_determination
    && !merger.public_benefit_application_date) {
    return [];
  }
  const today = australianToday();
  const markers = [];
  const add = (id, dateStr, { done, pending }) => {
    if (!dateStr) return;
    const date = parseDateOnly(dateStr);
    if (!isValid(date) || date <= start || date >= end) return;
    const ahead = date > today;
    const text = ahead ? pending : done;
    const when = formatDateMedium(dateStr);
    markers.push({
      id,
      pct: axisPct(date, start, end),
      ahead,
      title: `${text.label} \u00b7 ${when}`,
      label: `${text.label}, ${when}`,
      hint: { title: text.label, body: text.body(when) },
    });
  };

  const application = {
    label: 'Applied for public benefit determination',
    body: (when) => `The parties applied on ${when}, starting the 50 business day public benefit phase.`,
  };
  add('public-benefit-application', merger.public_benefit_application_date, {
    done: application,
    pending: application,
  });

  const assessmentEvent = (merger.events || [])
    .filter((e) => e?.date && isPublicBenefitAssessmentEvent(e.title))
    .sort((a, b) => a.date.localeCompare(b.date))[0];
  add('public-benefit-assessment', assessmentEvent?.date || merger.public_benefit_assessment_date, {
    done: {
      label: assessmentEvent ? 'Public benefit assessment published' : 'Public benefit assessment due',
      body: (when) => (assessmentEvent
        ? `The ACCC published its public benefit assessment on ${when}.`
        : `The ACCC's public benefit assessment was due by ${when}, business day 20 of the phase.`),
    },
    pending: {
      label: 'Public benefit assessment due',
      body: (when) => `The ACCC is due to publish its public benefit assessment by ${when}, business day 20 of the phase.`,
    },
  });

  add('public-benefit-response', merger.public_benefit_response_date, {
    done: {
      label: 'Public benefit responses closed',
      body: (when) => `The parties' last day to respond to the assessment or offer a remedy was ${when}, business day 35 of the phase.`,
    },
    pending: {
      label: 'Public benefit responses due',
      body: (when) => `The parties have until ${when}, business day 35 of the phase, to respond to the assessment or offer a remedy.`,
    },
  });

  return markers;
}

/**
 * Horizontal timeline for the merger detail header. Plots the assessment from
 * its start (notification or waiver application) to its end (the published
 * determination once decided, otherwise the statutory decision deadline), with
 * a "today" marker and progress fill while the assessment is still running.
 *
 * A decision taken to the Competition Tribunal carries the line on past the
 * ACCC's determination, in the appeal indigo, to the Tribunal's own decision
 * (to the day it is due, with an earlier decision marked along the way): see
 * utils/tribunalReview.js.
 */
function MergerTimeline({ merger }) {
  // Measured so the prediction label can stand down when it would collide with
  // the "Today" label: both are fixed-width boxes on a fluid track, so whether
  // they overlap depends on the rendered width and can't be decided in
  // percentages alone. Declared before any early return so the hook order
  // holds for the fallback view too. Width stays 0 where ResizeObserver and
  // layout are unavailable, which reads as "can't tell" and shows the label.
  const trackRef = useRef(null);
  const [trackWidth, setTrackWidth] = useState(0);

  // Which marker's explanation is open, if any. The markers spell their detail
  // out in a title tooltip, which a touch device never shows, so tapping one
  // opens the same detail — plus how the forecast was arrived at — in a panel
  // under the timeline. Declared with the other hooks, above the fallback
  // return, so the hook order holds either way.
  const [openHintId, setOpenHintId] = useState(null);
  const rootRef = useRef(null);

  useEffect(() => {
    if (!openHintId) return undefined;

    // A pointerdown anywhere outside the timeline closes it; one on a marker
    // lands inside, leaving that marker's own click to do the toggling.
    const onPointerDown = (event) => {
      if (!rootRef.current?.contains(event.target)) setOpenHintId(null);
    };
    const onKeyDown = (event) => {
      if (event.key === 'Escape') setOpenHintId(null);
    };
    document.addEventListener('pointerdown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('pointerdown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [openHintId]);

  const toggleHint = (id) => setOpenHintId((current) => (current === id ? null : id));

  useLayoutEffect(() => {
    const el = trackRef.current;
    if (!el) return undefined;

    const measure = () => setTrackWidth(el.getBoundingClientRect().width);
    measure();

    if (typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const startStr = merger.effective_notification_datetime || merger.original_notification_datetime;
  const isCeased = merger.status === MERGER_STATUS.ASSESSMENT_CEASED;
  // For ceased mergers the cessation date stands in for the determination date.
  const effectiveDeterminationDate = merger.determination_publication_date
    || (isCeased ? merger.ceased_date : null);
  const isComplete = Boolean(effectiveDeterminationDate);

  const start = startStr ? parseDateOnly(startStr) : null;

  // Use the published end-of-determination date when present; for waivers
  // (which have none) fall back to the statutory 25-business-day window.
  let deadlineStr = merger.end_of_determination_period;
  if (!deadlineStr && merger.is_waiver && start && isValid(start)) {
    const derived = addBusinessDays(start, WAIVER_BUSINESS_DAYS);
    deadlineStr = derived ? toDateString(derived) : null;
  }
  const deadline = deadlineStr ? parseDateOnly(deadlineStr) : null;
  const hasDeadline = start && deadline && isValid(start) && isValid(deadline) && deadline > start;

  // The right-hand endpoint is the statutory decision deadline whenever there
  // is one — including for decided mergers, where the actual determination is
  // shown as a marker along the axis so you can see how early it landed. Only
  // when there's no deadline (e.g. waivers) does a completed merger end on its
  // determination date. A Tribunal review runs past both, and its own end
  // takes over.
  const tribunal = getTribunalReview(merger);
  let endStr;
  let end;
  let endLabel;
  let endIsOutcome = false;
  if (tribunal) {
    endStr = tribunal.endStr;
    end = parseDateOnly(endStr);
    endLabel = tribunal.endLabel;
    endIsOutcome = tribunal.concluded;
  } else if (hasDeadline) {
    endStr = deadlineStr;
    end = deadline;
    endLabel = 'Deadline';
  } else if (isComplete) {
    endStr = effectiveDeterminationDate;
    end = parseDateOnly(endStr);
    endLabel = isCeased ? 'Ceased' : 'Determination';
    endIsOutcome = true;
  }

  const hasRange = start && end && isValid(start) && isValid(end) && end > start;
  if (!hasRange || merger.materially_incomplete) {
    return <MergerTimelineFallback merger={merger} startStr={startStr} />;
  }

  const startLabel = merger.is_waiver ? 'Waiver application' : 'Notified';
  const outcomeDot = getOutcomeDot({ determination: merger.accc_determination, status: merger.status }).dot;

  const duration = calculateDuration(startStr, effectiveDeterminationDate);
  const businessDuration = calculateBusinessDays(startStr, effectiveDeterminationDate);
  const daysRemaining = getDaysRemaining(deadlineStr);
  const businessDaysRemaining = getBusinessDaysRemaining(deadlineStr);

  // Mid-axis "determination" marker for decided mergers whose endpoint is the
  // deadline, or the end of a Tribunal review.
  const decisionPct = isComplete && (hasDeadline || tribunal)
    ? axisPct(parseDateOnly(effectiveDeterminationDate), start, end)
    : null;

  // For mergers referred to Phase 2, mark the Phase 1 determination date with a
  // small unlabelled dot (details on hover).
  const wentToPhase2 = merger.phase_1_determination === MERGER_STATUS.REFERRED_TO_PHASE_2
    || Boolean(merger.phase_2_determination_date);
  let phase1Pct = null;
  if (wentToPhase2 && merger.phase_1_determination_date) {
    const phase1 = parseDateOnly(merger.phase_1_determination_date);
    if (isValid(phase1) && phase1 > start && phase1 < end) {
      phase1Pct = axisPct(phase1, start, end);
    }
  }

  // A matter that went on to the public benefit phase had a Phase 2
  // determination along the way, which no longer ends its axis (the public
  // benefit deadline or determination does). Marked like the referral: a small
  // dot in the Phase 2 outcome's colour, with the detail on hover or tap.
  const wentToPublicBenefit = Boolean(
    merger.public_benefit_in_progress || merger.public_benefits_determination
  );
  let phase2Pct = null;
  if (wentToPublicBenefit && merger.phase_2_determination_date) {
    const phase2 = parseDateOnly(merger.phase_2_determination_date);
    if (isValid(phase2) && phase2 > start && phase2 < end) {
      phase2Pct = axisPct(phase2, start, end);
    }
  }
  const phase2Label = phase2Pct === null ? null
    : `Phase 2 determination: ${merger.phase_2_determination}`;
  const phase2Hint = phase2Pct === null ? null : {
    title: phase2Label,
    body: `Published on ${formatDateMedium(merger.phase_2_determination_date)}; the parties then applied for a public benefit determination.`,
  };
  const phase2Dot = phase2Pct === null ? null
    : getOutcomeDot({ determination: merger.phase_2_determination }).dot;

  // The public benefit phase's own milestones, after that Phase 2 marker.
  const publicBenefitMarkers = getPublicBenefitMarkers(merger, start, end);

  // Progress + "today" marker, only while the assessment is still running.
  // Overdue is judged on calendar days (ACCC's Australian "today") rather than
  // the raw current instant, so the deadline's own day reads as "due today"
  // instead of "overdue" from the moment it ticks over at local midnight.
  let todayPct = null;
  let overdue = false;
  let dueToday = false;
  if (!isComplete) {
    const today = australianToday();
    if (today > end) {
      overdue = true;
    } else if (today.getTime() === end.getTime()) {
      dueToday = true;
      todayPct = axisPct(today, start, end);
    } else if (today >= start) {
      todayPct = axisPct(today, start, end);
    }
  }

  // Expected determination: the at-filing estimate of how long this matter's
  // phase 1 will run (frozen per merger by the pipeline), converted back to
  // dates. It has two states, both dependent on the matter still running and a
  // today marker being on the axis to anchor them.
  //
  //  - While the forecast window is still open, it's shaded across its p25-p75
  //    range with the left edge held at today, so it reads as "the window still
  //    ahead in which we expect the determination", narrowing as time passes.
  //  - Once today is past the far end of that window, the window is behind us
  //    and the shading would be describing the past. It collapses to a short
  //    pip just right of today, reading "expected determination soon" — the
  //    matter is overdue against the forecast but still inside its statutory
  //    clock.
  //
  // Neither is drawn once the timeline has been extended: the estimate was made
  // at filing, before anyone asked for more time, so "soon" would overstate it.
  const timelineExtensions = getTimelineExtensions(merger);
  const estimate = merger.phase_1_estimate;
  let expectedLeftPct = null;
  let expectedWidthPct = null;
  let expectedCentrePct = null;
  let expectedTitle = null;
  let expectedHint = null;
  let expectedSoon = false;
  if (
    estimate?.expected_business_days != null
    && !isComplete
    && !merger.phase_1_determination_date
    && todayPct !== null
    && timelineExtensions.length === 0
  ) {
    const today = australianToday();
    const expected = addBusinessDays(start, estimate.expected_business_days);

    // An estimate landing on or past the statutory deadline says nothing useful
    // about where on this axis the determination falls, so it's dropped rather
    // than pinned to the end.
    if (expected && isValid(expected) && expected < end) {
      const [low, high] = estimate.range_business_days || [];
      // Fall back to the point estimate if either edge failed to resolve, so a
      // malformed range degrades to a marker rather than dropping the forecast.
      const rangeStart = addBusinessDays(start, low ?? estimate.expected_business_days);
      const rangeEnd = addBusinessDays(start, high ?? estimate.expected_business_days);
      const windowStart = rangeStart && isValid(rangeStart) ? rangeStart : expected;
      let windowEnd = rangeEnd && isValid(rangeEnd) ? rangeEnd : expected;
      // A range that ends before its own median is malformed; the median is the
      // figure we trust, so it sets the floor for where the window closes.
      if (windowEnd < expected) windowEnd = expected;

      if (today > windowEnd) {
        expectedSoon = true;
      } else {
        const left = Math.max(axisPct(windowStart, start, end), axisPct(today, start, end));
        const right = Math.min(axisPct(windowEnd, start, end), 100);
        expectedLeftPct = left;
        expectedWidthPct = Math.max(right - left, 0);
        expectedCentrePct = left + expectedWidthPct / 2;
      }

      const band = low != null && high != null && low !== high
        ? `${low}-${high} business days`
        : `${estimate.expected_business_days} business days`;
      expectedTitle = `Expected determination \u00b7 ${formatDateMedium(toDateString(expected))} \u00b7 ${band}`;

      const expectedDate = formatDateMedium(toDateString(expected));
      expectedHint = {
        title: expectedSoon ? 'Expected determination soon' : 'Expected determination',
        body: expectedSoon
          ? `Was expected around ${expectedDate}; still inside the deadline.`
          : `Around ${expectedDate}, ${band} after notification.`,
      };
    }
  }

  // Same treatment for the Phase 2 referral dot: unlabelled on the track, with
  // its date only in a tooltip a phone can't show.
  const phase1Hint = phase1Pct === null ? null : {
    title: 'Referred to Phase 2',
    body: `Phase 1 ended on ${formatDateMedium(merger.phase_1_determination_date)}.`,
  };

  // Timeline extensions: the stretch of statutory clock each one added, shaded
  // on the axis between the deadline before it and the deadline after it.
  const extensions = timelineExtensions
    .map((ext, i) => {
      const fromPct = axisPct(parseDateOnly(ext.from), start, end);
      const toPct = axisPct(parseDateOnly(ext.to), start, end);
      const days = `${ext.businessDays} business day${ext.businessDays === 1 ? '' : 's'}`;
      const granted = formatDateMedium(ext.date);
      const phase = extensionPhaseLabel(ext.phase);
      const deadline = ext.phase === PUBLIC_BENEFIT ? 'public benefit' : phase;
      const reason = ext.reason ? `, following ${ext.reason}` : '';
      return {
        id: `extension-${i}`,
        fromPct,
        widthPct: toPct - fromPct,
        title: `${phase} timeline extended by ${days} \u00b7 ${granted}${ext.reason ? ` \u00b7 following ${ext.reason}` : ''}`,
        label: `${phase} timeline extended by ${days} on ${granted}${reason}`,
        hint: {
          title: `${phase} timeline extended by ${days}`,
          body: `Granted ${granted}${reason}. Moved the ${deadline} deadline from ${formatDateMedium(ext.from)} to ${formatDateMedium(ext.to)}.`,
        },
      };
    })
    // An extension falling wholly off this axis (say, a Phase 2 one on a matter
    // whose axis has moved on to the public benefit phase) has nothing to shade.
    .filter((ext) => ext.widthPct > 0);

  let fillPct;
  if (decisionPct !== null) fillPct = decisionPct;
  else if (isComplete || overdue) fillPct = 100;
  else fillPct = todayPct ?? 0;

  // How far either side of the fill's end the line stands clear: the marker
  // sitting there (the today handle, or a determination dot) and a gap. An
  // overdue matter's fill simply runs into the deadline.
  let cutPx = 0;
  if (todayPct !== null) cutPx = HANDLE_HALF_PX + TRACK_GAP_PX;
  else if (decisionPct !== null || endIsOutcome) cutPx = DOT_HALF_PX + TRACK_GAP_PX;

  // The Tribunal's stretch: from filing to its decision, or to today while the
  // review is live, with the hearing marked along it.
  const tribunalFromPct = tribunal ? axisPct(parseDateOnly(tribunal.filedStr), start, end) : null;
  let tribunalToPct = null;
  let tribunalHearing = null;
  if (tribunal) {
    const today = australianToday();
    tribunalToPct = tribunal.concluded || tribunal.pending
      ? 100
      : axisPct(tribunal.closedStr ? parseDateOnly(tribunal.closedStr) : today, start, end);
    const hearing = tribunal.hearingStr ? parseDateOnly(tribunal.hearingStr) : null;
    if (hearing && isValid(hearing) && hearing > parseDateOnly(tribunal.filedStr) && hearing < end) {
      const when = formatDateMedium(tribunal.hearingStr);
      const verb = hearing > today ? 'starts' : 'started';
      tribunalHearing = {
        pct: axisPct(hearing, start, end),
        ahead: hearing > today,
        title: `Tribunal hearing ${verb} \u00b7 ${when}`,
        label: `Tribunal hearing ${verb} ${when}`,
        hint: { title: 'Tribunal hearing', body: `${verb === 'starts' ? 'Starts' : 'Started'} ${when}.` },
      };
    }
  }
  const closedStr = tribunal?.closedStr;
  const tribunalLive = Boolean(tribunal) && !tribunal.concluded && !closedStr;
  // What sits at the end of the stretch: the dot of the decision or the
  // withdrawal, or today's handle.
  const tribunalEndCutPx = (tribunalLive ? HANDLE_HALF_PX : DOT_HALF_PX) + TRACK_GAP_PX;
  const tribunalEndDot = tribunal?.outcome
    ? getOutcomeDot({ determination: merger.appeal.effective_determination || merger.accc_determination }).dot
    : APPEAL_DOT.dot;

  // A single mid-axis marker: the determination (decided) or "today" (running).
  // These are mutually exclusive.
  const midPct = decisionPct !== null ? decisionPct : todayPct;
  const midIsDetermination = decisionPct !== null;
  const midLabel = midIsDetermination ? (isCeased ? 'Ceased' : tribunal ? 'ACCC determination' : 'Determination') : 'Today';
  // Shared positioning for the mid label and value so they stay aligned.
  const midLabelStyle = (pct) => ({
    width: MID_BOX,
    maxWidth: '100%',
    left: `clamp(${MID_HALF}, ${pct}%, calc(100% - ${MID_HALF}))`,
    transform: 'translateX(-50%)',
    textAlign: pct < MID_EDGE_ALIGN ? 'left' : pct > 100 - MID_EDGE_ALIGN ? 'right' : 'center',
  });
  const midStyle = midPct === null ? null : midLabelStyle(midPct);

  // A live review has a today marker as well as the ACCC's determination, and
  // one closed early its decision or withdrawal. Where the two labels would
  // collide, a decision's wins over the determination's (it is what now stands),
  // and the determination's over the other two (a withdrawal is also on the
  // page's status line). At the very end of the line (a decision that is simply
  // pending) the endpoint speaks for it.
  const labelsCollide = tribunalToPct !== null && midPct !== null && trackWidth > 0
    && Math.abs(clampedLabelCentre(tribunalToPct, MID_BOX_PX, trackWidth)
      - clampedLabelCentre(midPct, MID_BOX_PX, trackWidth)) < MID_BOX_PX + LABEL_GUTTER_PX;
  const decidedEarly = Boolean(closedStr && tribunal.outcome);
  const showTribunalLabel = ((tribunalLive && !tribunal.pending) || closedStr)
    && (decidedEarly || !labelsCollide);
  const showMidLabel = midPct !== null && !(decidedEarly && labelsCollide);

  // Where the "Today" label's box ends, in px along the track — the point both
  // prediction labels have to stay clear of. Mirrors the CSS clamp() on
  // midStyle. Null when the track hasn't been measured, which reads as "can't
  // tell" everywhere it's used.
  const midLabelRight = midPct !== null && trackWidth > 0
    ? clampedLabelCentre(midPct, MID_BOX_PX, trackWidth) + MID_BOX_PX / 2
    : null;

  // The prediction label stands down whenever it would collide with the "Today"
  // label — the actual state of the matter outranks a forecast about it. Both
  // are fixed-width boxes clamped inside the track, so the test is done in
  // measured pixels; an unmeasured track can't show a collision, so the label
  // shows.
  let showExpectedLabel = expectedCentrePct !== null;
  if (showExpectedLabel && midLabelRight !== null) {
    const midCentre = clampedLabelCentre(midPct, MID_BOX_PX, trackWidth);
    const expectedCentre = clampedLabelCentre(expectedCentrePct, EXPECTED_BOX_PX, trackWidth);
    const clearance = (MID_BOX_PX + EXPECTED_BOX_PX) / 2 + LABEL_GUTTER_PX;
    if (Math.abs(midCentre - expectedCentre) < clearance) {
      showExpectedLabel = false;
    }
  }

  // The "soon" label sits immediately right of the "Today" label rather than
  // over its own pip: the pip is deliberately alongside the today marker, so a
  // centred label would always collide. Placed by the same clamp the "Today"
  // label uses, and dropped when the remaining track can't fit its box.
  const showSoonLabel = expectedSoon
    && (midLabelRight === null || trackWidth - midLabelRight - LABEL_GUTTER_PX >= EXPECTED_BOX_PX);

  const expectedStyle = expectedCentrePct === null ? null : {
    width: EXPECTED_BOX,
    maxWidth: '100%',
    left: `clamp(${EXPECTED_BOX_PX / 2}px, ${expectedCentrePct}%, calc(100% - ${EXPECTED_BOX_PX / 2}px))`,
    transform: 'translateX(-50%)',
    textAlign: 'center',
  };

  const soonLabelStyle = !expectedSoon ? null : {
    width: EXPECTED_BOX,
    left: `calc(clamp(${MID_HALF}, ${midPct}%, calc(100% - ${MID_HALF})) + ${MID_HALF} + ${LABEL_GUTTER_PX}px)`,
    textAlign: 'left',
  };

  const durationStr = duration !== null && businessDuration !== null
    ? `${duration} cal / ${businessDuration} bus. days`
    : null;
  const remainingStr = daysRemaining !== null && businessDaysRemaining !== null
    ? `${daysRemaining} cal / ${businessDaysRemaining} bus. days left`
    : null;

  // Note under the end date: total duration when the axis ends on the
  // determination itself, or an overdue/due-today flag when the deadline has
  // arrived.
  let endNote = null;
  let endNoteClass = 'text-gray-500';
  if (endIsOutcome && durationStr && !tribunal) {
    endNote = durationStr;
  } else if (overdue) {
    endNote = 'Overdue';
    endNoteClass = 'font-medium text-on-amber-container';
  } else if (dueToday) {
    endNote = 'Due today';
    endNoteClass = 'font-medium text-on-amber-container';
  }

  // No nowrap on labels so multi-word endpoint labels wrap within the fixed
  // column width on small screens instead of squeezing the track.
  const labelClass = SECTION_HEADING;
  const dateClass = 'text-xs sm:text-sm font-medium text-gray-900 whitespace-nowrap';
  // Every label sits its bottom this far above the line; every value sits its
  // top this far below it. Shared across endpoints and mid markers so the three
  // columns line up, with clear breathing room around the bar.
  const aboveLine = 'absolute bottom-1/2 mb-3';
  const belowLine = 'absolute top-1/2 mt-3';

  const openHint = openHintId === 'expected' ? expectedHint
    : openHintId === 'phase-1' ? phase1Hint
      : openHintId === 'phase-2' ? phase2Hint
        : extensions.find((ext) => ext.id === openHintId)?.hint
          ?? publicBenefitMarkers.find((m) => m.id === openHintId)?.hint
          ?? (openHintId === 'tribunal' ? tribunal?.hint : null)
          ?? (openHintId === 'tribunal-hearing' ? tribunalHearing?.hint : null)
          ?? null;

  return (
    // Wraps the row so an opened explanation can use the full width rather than
    // being boxed into the narrow track, and so a pointerdown can be told
    // apart from one outside the timeline.
    <div ref={rootRef}>
      <div role="group" aria-label="Merger assessment timeline" className="flex items-stretch gap-2 sm:gap-4">
        {/* Start endpoint — outside the track, hugging it from the left */}
        <div className="relative w-20 sm:w-24 shrink-0 h-24">
          <span className={`${aboveLine} inset-x-0 text-right ${labelClass}`}>{startLabel}</span>
          <span className={`${belowLine} inset-x-0 text-right ${dateClass}`}>{formatDateMedium(startStr)}</span>
        </div>

        {/* Track region — the mid marker's label and value live inside it */}
        <div ref={trackRef} className="relative flex-1 min-w-0 h-24">
          {/* Mid marker label, above the line */}
          {showMidLabel && (
            <span
              className={`${aboveLine} ${
                midIsDetermination ? labelClass : 'text-xs font-semibold text-primary tracking-wide'
              }`}
              style={midStyle}
            >
              {midLabel}
            </span>
          )}

          {showTribunalLabel && (
            <span
              className={`${aboveLine} ${
                closedStr ? labelClass : 'text-xs font-semibold text-primary tracking-wide'
              }`}
              style={midLabelStyle(tribunalToPct)}
            >
              {closedStr ? tribunal.closedLabel : 'Today'}
            </span>
          )}
          {showTribunalLabel && closedStr && (
            <span className={`${belowLine} leading-tight ${dateClass}`} style={midLabelStyle(tribunalToPct)}>
              {formatDateMedium(closedStr)}
            </span>
          )}

          {/* Expected-determination label. Suppressed when it would collide with
              the "Today" label above. */}
          {showExpectedLabel && (
            <span
              className={`${aboveLine} text-[11px] font-semibold text-phase-1-dark tracking-wide leading-tight`}
              style={expectedStyle}
            >
              Expected determination
            </span>
          )}

          {/* Same label once the forecast window has closed, tucked in beside the
              "Today" label. */}
          {showSoonLabel && (
            <span
              className={`${aboveLine} text-[11px] font-semibold text-phase-1-dark tracking-wide leading-tight`}
              style={soonLabelStyle}
            >
              Expected determination soon
            </span>
          )}

          {/* The line */}
          <div className="absolute inset-x-0 top-1/2 -translate-y-1/2" style={{ height: `${EXTENSION_BAND_PX}px` }}>
            {/* Timeline extensions, behind the line so it runs through them. */}
            {extensions.map((ext) => (
              <HintMarker
                key={ext.id}
                hintId={ext.id}
                openHintId={openHintId}
                onToggle={toggleHint}
                className="absolute top-1/2 -translate-y-1/2 rounded-full bg-tertiary-container ring-1 ring-inset ring-tertiary/70 cursor-help"
                style={{
                  left: `${ext.fromPct}%`,
                  width: `${ext.widthPct}%`,
                  minWidth: `${MIN_BAND_PX}px`,
                  height: `${EXTENSION_BAND_PX}px`,
                }}
                title={ext.title}
                label={ext.label}
              />
            ))}
            {/* The rest of the track, after the gap beyond the marker. */}
            {tribunal && (
              <>
                {/* The wait between the determination and the application. */}
                <div
                  className="pointer-events-none absolute top-1/2 -translate-y-1/2 rounded-full bg-secondary-container"
                  style={{
                    left: `calc(${fillPct}% + ${cutPx}px)`,
                    right: `calc(${100 - tribunalFromPct}% + ${TRACK_GAP_PX}px)`,
                    height: `${TRACK_PX}px`,
                  }}
                />
                <HintMarker
                  hintId="tribunal"
                  openHintId={openHintId}
                  onToggle={toggleHint}
                  className="absolute top-1/2 -translate-y-1/2 rounded-full bg-appeal cursor-help"
                  style={{
                    left: `max(${tribunalFromPct}%, calc(${fillPct}% + ${cutPx}px))`,
                    right: `calc(${100 - tribunalToPct}% + ${tribunalEndCutPx}px)`,
                    minWidth: `${MIN_BAND_PX}px`,
                    height: `${TRACK_PX}px`,
                  }}
                  title={`${tribunal.hint.title} \u00b7 ${tribunal.hint.body}`}
                  label={`${tribunal.hint.title}: ${tribunal.hint.body}`}
                />
              </>
            )}
            {(tribunal ? tribunalToPct : fillPct) < 100 && (
              <div
                className="pointer-events-none absolute right-0 top-1/2 -translate-y-1/2 rounded-full bg-secondary-container"
                style={{
                  left: tribunal
                    ? `calc(${tribunalToPct}% + ${tribunalEndCutPx}px)`
                    : `calc(${fillPct}% + ${cutPx}px)`,
                  height: `${TRACK_PX}px`,
                }}
              >
                {/* M3's stop indicator: where the track, and the clock, end. */}
                {!endIsOutcome && (
                  <span
                    className="absolute top-1/2 -translate-y-1/2 h-1 w-1 rounded-full bg-primary"
                    style={{ right: `${(TRACK_PX - 4) / 2}px` }}
                  />
                )}
              </div>
            )}
            {/* The active indicator, up to the gap before the marker. */}
            <div
              className="clock-fill pointer-events-none absolute left-0 top-1/2 -translate-y-1/2 rounded-full bg-primary"
              style={{ width: `max(0px, calc(${fillPct}% - ${cutPx}px))`, height: `${TRACK_PX}px` }}
            />
            {/* Phase 1 determination marker (referred to Phase 2). Smaller and
                unlabelled — details shown on hover via the title tooltip. */}
            {phase1Pct !== null && (
              <HintMarker
                hintId="phase-1"
                openHintId={openHintId}
                onToggle={toggleHint}
                className="absolute top-1/2 h-2.5 w-2.5 rounded-full bg-referral-fixed-dim ring-2 ring-white cursor-help"
                style={{ left: `${phase1Pct}%`, transform: 'translate(-50%, -50%)' }}
                title={`Referred to Phase 2 · ${formatDateMedium(merger.phase_1_determination_date)}`}
                label={`Referred to Phase 2 on ${formatDateMedium(merger.phase_1_determination_date)}`}
              />
            )}
            {/* Phase 2 determination marker, for a matter that went on to the
                public benefit phase. Same size and treatment as the referral. */}
            {phase2Pct !== null && (
              <HintMarker
                hintId="phase-2"
                openHintId={openHintId}
                onToggle={toggleHint}
                className={`absolute top-1/2 h-2.5 w-2.5 rounded-full ${phase2Dot} ring-2 ring-white cursor-help`}
                style={{ left: `${phase2Pct}%`, transform: 'translate(-50%, -50%)' }}
                title={`${phase2Label} · ${formatDateMedium(merger.phase_2_determination_date)}`}
                label={`${phase2Label}, made on ${formatDateMedium(merger.phase_2_determination_date)}`}
              />
            )}
            {/* Public benefit phase milestones: filled once passed, hollow
                while still ahead. */}
            {publicBenefitMarkers.map((m) => (
              <HintMarker
                key={m.id}
                hintId={m.id}
                openHintId={openHintId}
                onToggle={toggleHint}
                className={`absolute top-1/2 h-2.5 w-2.5 rounded-full cursor-help ${
                  m.ahead ? 'bg-white ring-2 ring-phase-2-light' : 'bg-phase-2-light ring-2 ring-white'
                }`}
                style={{ left: `${m.pct}%`, transform: 'translate(-50%, -50%)' }}
                title={m.title}
                label={m.label}
              />
            ))}

            {/* Expected-determination band — a forecast, so it's a pill on the
                track rather than a dot, keeping actual events (which are dots)
                visually distinct from a prediction. Carries the phase 1 colour
                the rest of the site uses for that stage. */}
            {expectedLeftPct !== null && (
              <HintMarker
                hintId="expected"
                openHintId={openHintId}
                onToggle={toggleHint}
                className="absolute top-1/2 -translate-y-1/2 rounded-full bg-phase-1/60 cursor-help"
                style={{
                  left: `${expectedLeftPct}%`,
                  width: `${expectedWidthPct}%`,
                  // Held at today, it is cut back to start after the gap beyond
                  // the handle, rounded where it now begins.
                  clipPath: expectedLeftPct === todayPct
                    ? `inset(0 0 0 ${cutPx}px round ${TRACK_PX / 2}px)`
                    : undefined,
                  // The minimum is of what shows, so it allows for that cut: on
                  // the window's last day there is no other width left.
                  minWidth: `${MIN_BAND_PX + (expectedLeftPct === todayPct ? cutPx : 0)}px`,
                  height: `${TRACK_PX}px`,
                }}
                title={expectedTitle}
                label={expectedTitle}
              />
            )}

            {/* The same forecast once its window has closed: a pip just clear of
                the today marker, held inside the track's right edge. The forecast
                window is in the past at this point, so the date/band detail in
                expectedTitle would be describing a window we're already past —
                the hover just confirms the "soon" label instead. */}
            {expectedSoon && (
              <HintMarker
                hintId="expected"
                openHintId={openHintId}
                onToggle={toggleHint}
                className="absolute top-1/2 -translate-y-1/2 rounded-full bg-phase-1/60 cursor-help"
                style={{
                  left: `min(calc(${midPct}% + ${SOON_PIP_GAP_PX}px), calc(100% - ${SOON_PIP_PX}px))`,
                  width: `${SOON_PIP_PX}px`,
                  height: `${TRACK_PX}px`,
                }}
                title="Determination expected soon"
                label="Determination expected soon"
              />
            )}

            {tribunalHearing && (
              <HintMarker
                hintId="tribunal-hearing"
                openHintId={openHintId}
                onToggle={toggleHint}
                className={`absolute top-1/2 h-2.5 w-2.5 rounded-full cursor-help ${
                  tribunalHearing.ahead ? 'bg-white ring-2 ring-appeal' : 'bg-appeal ring-2 ring-white'
                }`}
                style={{ left: `${tribunalHearing.pct}%`, transform: 'translate(-50%, -50%)' }}
                title={tribunalHearing.title}
                label={tribunalHearing.label}
              />
            )}

            {/* The Tribunal's decision, or today while its review is live.
                Neither is a `clock-marker`: that names one element per page
                for the merger swap, and the ACCC's determination has it. */}
            {tribunal?.concluded && (
              <span
                className={`absolute right-0 top-1/2 translate-x-1/2 -translate-y-1/2 h-4 w-4 rounded-full ${tribunalEndDot}`}
                role="img"
                aria-label={tribunal.outcome ? `${tribunal.endLabel}: ${tribunal.outcome}` : tribunal.endLabel}
              />
            )}
            {closedStr && (
              <HintMarker
                hintId="tribunal"
                openHintId={openHintId}
                onToggle={toggleHint}
                className={`absolute top-1/2 h-4 w-4 rounded-full ${tribunalEndDot} cursor-help`}
                style={{ left: `${tribunalToPct}%`, transform: 'translate(-50%, -50%)' }}
                title={`${tribunal.closedLabel} \u00b7 ${formatDateMedium(closedStr)}`}
                label={`${tribunal.closedLabel}${tribunal.outcome ? `: ${tribunal.outcome},` : ''} ${formatDateMedium(closedStr)}`}
              />
            )}
            {tribunalLive && (
              <span
                className="absolute top-1/2 h-6 w-1 rounded-full bg-primary"
                style={{ left: `${tribunalToPct}%`, transform: 'translate(-50%, -50%)' }}
                role="img"
                aria-label="Today"
              />
            )}

            {/* End node: the outcome, when the axis ends on the determination. */}
            {endIsOutcome && !tribunal && (
              <span
                className={`clock-marker absolute right-0 top-1/2 translate-x-1/2 -translate-y-1/2 h-4 w-4 rounded-full ${outcomeDot}`}
              />
            )}
            {/* Determination marker, at the end of the active indicator. */}
            {decisionPct !== null && (
              <span
                className={`clock-marker absolute top-1/2 h-4 w-4 rounded-full ${outcomeDot}`}
                style={{ left: `${decisionPct}%`, transform: 'translate(-50%, -50%)' }}
                role="img"
                aria-label={tribunal ? `ACCC determination: ${merger.accc_determination}` : 'Determination'}
              />
            )}
            {/* Today marker: M3's slider handle, between the gaps. */}
            {todayPct !== null && (
              <span
                className="clock-marker absolute top-1/2 h-6 w-1 rounded-full bg-primary"
                style={{ left: `${todayPct}%`, transform: 'translate(-50%, -50%)' }}
                role="img"
                aria-label="Today"
              />
            )}
          </div>

          {/* Mid marker value, below the line */}
          {showMidLabel && (
            <span
              className={`${belowLine} leading-tight`}
              style={midStyle}
            >
              {midIsDetermination ? (
                <>
                  <span className={`block ${dateClass}`}>{formatDateMedium(effectiveDeterminationDate)}</span>
                  {durationStr && (
                    <span className="block text-[11px] font-normal text-gray-500">{durationStr}</span>
                  )}
                </>
              ) : (
                remainingStr && (
                  <span className="block text-[11px] font-normal text-gray-500">{remainingStr}</span>
                )
              )}
            </span>
          )}
        </div>

        {/* End endpoint — outside the track, hugging it from the right */}
        <div className="relative w-20 sm:w-24 shrink-0 h-24">
          <span className={`${aboveLine} inset-x-0 text-left ${labelClass}`}>{endLabel}</span>
          <span className={`${belowLine} inset-x-0 text-left`}>
            <span className={`block ${dateClass}`}>{tribunal?.pending ? 'Pending' : formatDateMedium(endStr)}</span>
            {endNote && <span className={`block text-[11px] ${endNoteClass}`}>{endNote}</span>}
          </span>
        </div>
      </div>

      {openHint && <HintPanel hint={openHint} onClose={() => setOpenHintId(null)} />}
    </div>
  );
}

export default MergerTimeline;
