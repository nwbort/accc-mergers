import { useState, useEffect, useRef } from 'react';
import { flushSync } from 'react-dom';
import { useParams, useNavigate, useLocation, Link } from 'react-router';
import { FaChevronLeft, FaChevronRight, FaLink, FaComment, FaGavel, FaRegFileAlt } from 'react-icons/fa';
import ReactMarkdown from 'react-markdown';
import LoadingSpinner from '../components/LoadingSpinner';
import ErrorCard from '../components/ErrorCard';
import TrackButton from '../components/TrackButton';
import ShareButton from '../components/ShareButton';
import BusinessDayProgress from '../components/BusinessDayProgress';
import PreNotificationEstimate from '../components/PreNotificationEstimate';
import { getBusinessDayProgress } from '../utils/businessDayProgress';
import SEO from '../components/SEO';
import ExternalLinkIcon from '../components/ExternalLinkIcon';
import QuestionnaireSection from '../components/QuestionnaireSection';
import DeterminationExplanationSection from '../components/DeterminationExplanationSection';
import Phase2NoticeMattersSection from '../components/Phase2NoticeMattersSection';
import MergerTimeline from '../components/MergerTimeline';
import MergerOutcomeHeading from '../components/MergerOutcomeHeading';
import JudicialReviewCard from '../components/JudicialReviewCard';
import StatusGlyph from '../components/StatusGlyph';
import { useTracking } from '../context/TrackingContext';
import { useFetchData } from '../hooks/useFetchData';
import { formatDateMedium, formatDateLong } from '../utils/dates';
import { sortEventsNewestFirst } from '../utils/eventOrder';
import { eventAnchorId, ASSESSMENT_TIMELINE_ANCHOR } from '../utils/eventAnchor';
import { PROSE_MARKDOWN, CARD, CARD_TITLE, SECTION_HEADING, CALLOUT_CARD_LINK, CALLOUT_ICON } from '../utils/classNames';
import { slugify, mergerPath, industryPath, partyPath } from '../utils/slug';
import { mergerMeta } from '../utils/pageMeta';
import { getDecidedOutcome, getHeaderStatus, getPhaseStatus, getDeterminationDocUrl, determinationForEvent } from '../utils/mergerOutcome';
import { MERGER_STATUS } from '../constants/mergerStatus';
import { RESTORE_LIST_POSITION_STATE } from '../utils/mergerListPosition';
import { APPEAL_TYPE_LABELS, DEFAULT_APPEAL_LABEL, APPEAL_STATUS, APPEAL_OUTCOME_LABELS } from '../constants/appeal';
import { REVIEW_FORUM_FEDERAL_COURT, judicialReviewsOf, judicialReviewState } from '../constants/judicialReview';
import { OUTCOME_DOT_COLORS, DEFAULT_OUTCOME_DOT, APPEAL_DOT, getOutcomeDot } from '../constants/outcomeDotColors';
import { getAppealFadeStyle, getOutcomeHeaderStyle } from '../constants/outcomeHeader';
import { mergerDetailFetch } from '../utils/pageData';

// Display text for each related-merger relationship. Keys match the
// `relationship` values produced by the data pipeline (see
// scripts/generate/static_data/loaders.py). A pair can override its side's
// text with a hand-written `label` (from_label / to_label in
// data/processed/related_mergers.json), which wins over these.
const RELATED_MERGER_LABELS = {
  refiled_as: 'Waiver declined – subsequently notified',
  refiled_from: 'Originally filed as a waiver application',
  suspended_refiled_as: 'Assessment suspended – subsequently refiled',
  suspended_refiled_from: 'Refiled after an earlier assessment was suspended',
  resubmitted_as: 'Subsequently resubmitted as a separate matter',
  resubmitted_from: 'Resubmission of an earlier application',
};

function relatedMergerLabel(related) {
  return related.label
    || RELATED_MERGER_LABELS[related.relationship]
    || RELATED_MERGER_LABELS.refiled_from;
}

// The document an appeal card links to: the application that started the
// tribunal matter, rather than the matter page itself. Tribunal document lists
// aren't reliably date-sorted, so match on the description instead of
// assuming a fixed position — loosely, since applicants word it differently
// ("Application for Review", "Application to Tribunal for Review") — and fall
// back to the last-listed document, which is where it typically sits.
const APPLICATION_FOR_REVIEW = /application\b.*\bfor review/i;
function appealDocumentUrl(appeal) {
  const documents = appeal.documents;
  const document = documents?.find(doc => APPLICATION_FOR_REVIEW.test(doc.description ?? ''))
    ?? documents?.[documents.length - 1];
  return document?.url_gh ?? document?.url ?? appeal.tribunal_url;
}

// Tribunal appeal and Federal Court documents tend to arrive in a burst and
// clutter the timeline, as do documents released together under FOI. When more
// than two of one kind land back-to-back (most recent first, since
// sortedEvents is date-descending), keep only the newest one visible and
// collapse the rest behind a toggle. Both review forums' documents count
// towards one run, since they interleave by date when a decision is before
// both at once; an FOI release is a run of its own. appealRunLength maps the
// run's start index to its size; appealRunStart maps every other member of
// that run back to the start index so it can be hidden until expanded.
const collapsibleGroup = (event) => {
  if (event.is_appeal) return 'review';
  if (event.is_foi) return `foi:${event.foi_reference ?? ''}`;
  return null;
};

function findAppealRuns(sortedEvents) {
  const appealRunLength = new Map();
  const appealRunStart = new Map();
  for (let i = 0; i < sortedEvents.length; i++) {
    const group = collapsibleGroup(sortedEvents[i]);
    if (!group) continue;
    let j = i;
    while (j < sortedEvents.length && collapsibleGroup(sortedEvents[j]) === group) j++;
    if (j - i > 2) {
      appealRunLength.set(i, j - i);
      for (let k = i + 1; k < j; k++) appealRunStart.set(k, i);
    }
    i = j - 1;
  }
  return { appealRunLength, appealRunStart };
}

// What a collapsed run's toggle calls the documents it hides, by where they
// came from.
function reviewDocumentsLabel(events) {
  if (events.some((e) => e.is_foi)) return 'FOI documents';
  const federalCourt = events.some((e) => e.review_forum === REVIEW_FORUM_FEDERAL_COURT);
  const tribunal = events.some((e) => e.review_forum !== REVIEW_FORUM_FEDERAL_COURT);
  if (federalCourt && tribunal) return 'Tribunal and Federal Court documents';
  return federalCourt ? 'Federal Court documents' : 'tribunal appeal documents';
}

// How long a row reached from a notification link stays highlighted.
const ANCHOR_HIGHLIGHT_MS = 2500;

function MergerDetail() {
  const { id, slug } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  // Merger IDs (e.g. MN-01016) are always uppercase in the static data files,
  // so a lowercase/mixed-case URL would otherwise 404. Fetch by the
  // normalised ID and let the effect below fix up the visible URL.
  const normalizedId = id ? id.toUpperCase() : id;
  const [mergerKey, mergerUrl] = mergerDetailFetch(id);
  const { data: merger, loading, error } = useFetchData(mergerUrl, { cacheKey: mergerKey });
  const isNotFound = error === 'HTTP 404';

  // Keep the address bar on the canonical `/mergers/{id}/{slug}` form. When the
  // page is reached via a bare-id link, a lowercase/mixed-case ID, or a
  // stale/incorrect slug, rewrite the URL (history replace, no extra entry)
  // once the merger data has loaded so the visible URL matches the
  // <link rel="canonical"> and sitemap entry.
  useEffect(() => {
    if (!merger) return;
    const canonicalSlug = slugify(merger.merger_name);
    if (id !== merger.merger_id || (slug || '') !== canonicalSlug) {
      // Keep the hash: a notification link to one of this matter's events
      // may arrive on a bare-id or stale-slug URL.
      navigate(mergerPath(merger.merger_id, merger.merger_name) + location.hash, { replace: true });
    }
  }, [merger, id, slug, navigate, location.hash]);
  const [expandedParties, setExpandedParties] = useState({});
  const [expandedAppealRuns, setExpandedAppealRuns] = useState(() => new Set());
  const toggleAppealRun = (startIdx) => {
    setExpandedAppealRuns(prev => {
      const next = new Set(prev);
      if (next.has(startIdx)) next.delete(startIdx);
      else next.add(startIdx);
      return next;
    });
  };

  // Scroll to the event a notification link points at (`#event-...`, or the
  // assessment timeline for an upcoming deadline). The target may sit in a
  // collapsed run of appeal documents, so that run is expanded (synchronously,
  // so the row exists) before scrolling. Handled once per navigation
  // (location.key), so a background refresh of the data doesn't yank the page
  // back. The hash is then dropped from the address bar: it has done its job,
  // and a reload or shared link shouldn't keep jumping to the event.
  const [highlightedAnchor, setHighlightedAnchor] = useState(null);
  const handledNavigationRef = useRef(null);
  useEffect(() => {
    if (!merger || !location.hash) return;
    // Wait for the canonical-URL redirect above, which carries the hash over.
    // Dropping the hash before it lands would leave ScrollToTop seeing a
    // pathname change with no hash, and it would scroll back to the top.
    if (location.pathname !== mergerPath(merger.merger_id, merger.merger_name)) return;
    if (handledNavigationRef.current === location.key) return;
    const anchor = decodeURIComponent(location.hash.slice(1));
    const events = sortEventsNewestFirst(merger.events);
    const idx = events.findIndex((event) => eventAnchorId(event) === anchor);
    const runStart = idx === -1 ? undefined : findAppealRuns(events).appealRunStart.get(idx);
    const frame = requestAnimationFrame(() => {
      handledNavigationRef.current = location.key;
      if (runStart !== undefined) {
        flushSync(() => {
          setExpandedAppealRuns((prev) => (prev.has(runStart) ? prev : new Set(prev).add(runStart)));
        });
      }
      const el = document.getElementById(anchor);
      if (el) {
        const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
        el.scrollIntoView?.({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'center' });
        setHighlightedAnchor(anchor);
      }
      navigate(location.pathname + location.search, { replace: true, state: location.state });
    });
    return () => cancelAnimationFrame(frame);
  }, [merger, location, navigate]);

  useEffect(() => {
    if (!highlightedAnchor) return;
    const timer = setTimeout(() => setHighlightedAnchor(null), ANCHOR_HIGHLIGHT_MS);
    return () => clearTimeout(timer);
  }, [highlightedAnchor]);

  const { isTracked, toggleTracking } = useTracking();
  const tracked = isTracked(normalizedId);
  const savedParams = sessionStorage.getItem('mergers_filter_params');
  const backToMergers = savedParams ? `/mergers?${savedParams}` : '/mergers';

  const togglePartyExpand = (partyType) => {
    setExpandedParties(prev => ({
      ...prev,
      [partyType]: !prev[partyType]
    }));
  };

  const renderPartyList = (parties, partyType, title) => {
    const VISIBLE_COUNT = 2;
    const isExpanded = expandedParties[partyType];
    const hasMore = parties.length > VISIBLE_COUNT;
    const visibleParties = hasMore && !isExpanded ? parties.slice(0, VISIBLE_COUNT) : parties;
    const hiddenCount = parties.length - VISIBLE_COUNT;

    return (
      <div className={`${CARD} p-6`}>
        <h2 className={`${CARD_TITLE} mb-4`}>{title}</h2>
        {visibleParties.map((party, idx) => (
          <div key={`${partyType}-${party.name}-${party.identifier || idx}`} className="mb-3 last:mb-0">
            {party.party_page?.id ? (
              <Link
                to={partyPath(party.party_page.id, party.party_page.name)}
                className={party.party_page.curated
                  ? 'font-medium text-primary hover:text-primary-dark transition-colors'
                  : 'font-medium text-gray-900 hover:text-primary transition-colors'}
                title={`View the party page for ${party.party_page.name || party.name}`}
              >
                {party.name}
              </Link>
            ) : (
              <span className="font-medium text-gray-900">{party.name}</span>
            )}
            {party.identifier && (
              <p className="text-sm text-gray-500">
                {party.identifier_type ? `${party.identifier_type}: ` : ''}{party.identifier}
              </p>
            )}
          </div>
        ))}
        {hasMore && (
          <button
            type="button"
            onClick={() => togglePartyExpand(partyType)}
            className="text-sm text-primary hover:text-primary-dark font-medium mt-2 transition-colors"
            aria-expanded={isExpanded}
          >
            {isExpanded ? 'Show less' : `Show ${hiddenCount} more`}
          </button>
        )}
      </div>
    );
  };

  if (loading) return <LoadingSpinner />;
  if (error) {
    return (
      <ErrorCard
        title={isNotFound ? "Merger not found" : "Error loading merger"}
        message={isNotFound
          ? `We couldn't find a merger with ID "${id}". It may have been removed or the ID might be incorrect.`
          : error
        }
        backTo={backToMergers}
        backLabel="Back to all mergers"
        secondaryAction={{
          href: `https://www.accc.gov.au/public-registers/acquisitions-and-mergers-registers/acquisitions-register?init=1&query=${id}`,
          label: 'Check ACCC website',
          ariaLabel: `Search for ${id} on ACCC website`,
        }}
      />
    );
  }
  if (!merger) return null;

  const businessDayProgress = getBusinessDayProgress(merger);

  const sortedEvents = sortEventsNewestFirst(merger.events);

  const { appealRunLength, appealRunStart } = findAppealRuns(sortedEvents);

  // In-page anchor for each event a notification can link to. Only the first
  // event with a given anchor gets it, so ids stay unique.
  const anchorByIdx = new Map();
  const seenAnchors = new Set();
  sortedEvents.forEach((event, i) => {
    const anchor = eventAnchorId(event);
    if (seenAnchors.has(anchor)) return;
    seenAnchors.add(anchor);
    anchorByIdx.set(i, anchor);
  });

  // Flatten sortedEvents into the rows the timeline actually renders: hidden
  // run members are dropped, and a toggle row is inserted right after the
  // visible head of each collapsed run.
  const timelineRows = [];
  for (let i = 0; i < sortedEvents.length; i++) {
    const runStart = appealRunStart.get(i);
    if (runStart !== undefined && !expandedAppealRuns.has(runStart)) continue;
    timelineRows.push({ type: 'event', event: sortedEvents[i], idx: i });
    const runLength = appealRunLength.get(i);
    if (runLength) {
      timelineRows.push({
        type: 'appeal-toggle',
        idx: i,
        runLength,
        expanded: expandedAppealRuns.has(i),
        documentsLabel: reviewDocumentsLabel(sortedEvents.slice(i + 1, i + runLength)),
      });
    }
  }

  // The event marking referral to Phase 2 — the same point the header timeline
  // flags with an amber marker (both keyed off phase_1_determination_date). It
  // gets the matching amber dot in the events list below.
  const isPhase2ReferralEvent = (event) =>
    event.phase === 'Phase 2'
    && merger.phase_1_determination_date
    && event.date === merger.phase_1_determination_date;

  // The event marking the assessment being ceased — the same point the header
  // timeline flags with a purple endpoint (both keyed off ceased_date). It gets
  // the matching purple dot in the events list below.
  const isCeasedEvent = (event) =>
    merger.ceased_date && event.date === merger.ceased_date;

  // Dot styling for an event: the ceased and Phase 2 referral events keep their
  // amber/purple, the final determination event (a Phase 1 approval or the
  // Phase 2 determination) is coloured by outcome to match the header timeline's
  // endpoint, and everything else falls back to the primary colour.
  const dotStyleForEvent = (event) => {
    if (event.is_appeal) return APPEAL_DOT;
    if (isCeasedEvent(event)) return OUTCOME_DOT_COLORS[MERGER_STATUS.ASSESSMENT_CEASED];
    if (isPhase2ReferralEvent(event)) return OUTCOME_DOT_COLORS[MERGER_STATUS.REFERRED_TO_PHASE_2];
    if (event.is_determination_event) {
      return getOutcomeDot({ determination: determinationForEvent(merger, event) });
    }
    return DEFAULT_OUTCOME_DOT;
  };

  // The header card's title block is filled with the colour of whatever the
  // matter is carrying — its outcome once decided, the status it is sitting at
  // until then — and MergerOutcomeHeading states that above the title. A
  // decided matter gets the deep fill and everything in the block flips to its
  // on-dark treatment; a live one gets a pale tint and keeps the light one.
  // Either way the status badge and "Determination" field stand down rather
  // than repeat what the block already says.
  const headerStatus = getHeaderStatus(merger);
  const headerStyle = getOutcomeHeaderStyle(headerStatus?.label);
  const decidedOutcome = getDecidedOutcome(merger);
  // A matter currently before the Competition Tribunal has that fill wash out
  // to the appeal indigo across the block, so the banner says where it stands
  // is contested rather than settled. Keyed off the appeal, not the outcome: a
  // third party appealing a clearance is as unsettled as a party appealing a
  // refusal, and a live matter with something short of a final determination
  // under appeal gets the same fade from its own colour. A live Federal Court
  // judicial review contests the decision just as much, so it fades the same.
  const appealFade = merger.under_appeal || merger.under_judicial_review ? headerStyle : null;
  const headerBlockStyle = getAppealFadeStyle(appealFade);
  // Kept for the rare matter carrying a determination that getDecidedOutcome
  // doesn't recognise as an ending; otherwise the header block is the only
  // place the outcome appears.
  const showDeterminationField = Boolean(merger.accc_determination) && !decidedOutcome;
  const determinationDocUrl = getDeterminationDocUrl(merger);
  const headerLinkClass =
    `inline-flex items-center gap-1 text-sm transition-colors ${headerStyle.link} ${headerStyle.focus}`;

  // One entry per tribunal matter: each applicant can lodge its own (both
  // parties to MN-65005 did), and each has its own number, page and outcome.
  // `merger.appeal` is the merger-level summary of them; a detail file from
  // before `appeals` existed has only that, and it stands for its one matter.
  const tribunalMatters = merger.appeals?.length
    ? merger.appeals
    : (merger.appeal ? [merger.appeal] : []);
  const severalMatters = tribunalMatters.length > 1;
  // Likewise one entry per Federal Court file.
  const judicialReviews = judicialReviewsOf(merger);
  const severalReviews = judicialReviews.length > 1;
  const reviewFields = (tribunalMatters.length > 0 ? 1 : 0) + (judicialReviews.length > 0 ? 1 : 0);

  // Built by the same helper the build-time prerenderer uses, so the raw HTML
  // crawlers read and the head React renders here cannot drift apart.
  const meta = mergerMeta(merger);

  // What a shared link says about the matter:
  // "{name} · ACCC assessment · Phase 1 approved".
  const phaseStatus = getPhaseStatus(merger);
  const shareTitle = [merger.merger_name, 'ACCC assessment', phaseStatus]
    .filter(Boolean)
    .join(' · ');

  return (
    <>
      <SEO
        title={meta.title}
        description={meta.description}
        url={meta.path}
        image={meta.image}
        type={meta.type}
        publishedTime={meta.publishedTime}
        modifiedTime={meta.modifiedTime}
        section={meta.section}
        structuredData={meta.structuredData}
      />
      <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-8 animate-fade-in">
        {/* Back button */}
        <Link
          to={backToMergers}
          state={RESTORE_LIST_POSITION_STATE}
          className="press-morph inline-flex items-center gap-2 h-10 -ml-3 px-3 rounded-full text-sm font-semibold text-primary hover:bg-primary/[0.08] mb-4"
          aria-label="Return to all mergers list"
        >
          <FaChevronLeft className="w-4 h-4" aria-hidden="true" />
          Back to all mergers
        </Link>

        {/* Header: as the Android app's, a hero block of its own filled with
            the matter's colour, then the clock and timeline on a white card
            joined to it. The pair is an M3 Expressive connected group: full
            corners on the outside, small ones where they meet, 4px apart. */}
        <header
          className={`rounded-t-3xl rounded-b-md px-6 pt-6 pb-7 sm:px-8 sm:pt-7 sm:pb-8 ${headerBlockStyle ? '' : headerStyle.bg} ${headerStyle.text}`}
          style={headerBlockStyle ?? undefined}
        >
          <div className="flex flex-col gap-5 sm:flex-row sm:items-start sm:justify-between">
            <div className="min-w-0">
              <MergerOutcomeHeading merger={merger} />
              <h1 className="mt-3 text-[1.75rem] leading-tight sm:text-4xl sm:leading-tight type-emphasized text-balance">
                {merger.merger_name}
              </h1>
              <div className="mt-4 flex items-center gap-x-4 gap-y-2 flex-wrap">
                <p className={`text-sm font-medium tabular-nums ${headerStyle.sub}`}>
                  {merger.merger_id}
                </p>
                {merger.url && (
                  <a
                    href={merger.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className={headerLinkClass}
                    aria-label={`View ${merger.merger_name} on ACCC website`}
                  >
                    View on ACCC website
                    <ExternalLinkIcon />
                  </a>
                )}
                {/* The determination document moves up here for a decided
                    matter, since the "Determination" field that used to
                    carry it stands down below. */}
                {decidedOutcome && determinationDocUrl && (
                  <a
                    href={determinationDocUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className={headerLinkClass}
                    aria-label={`View the determination document for ${merger.merger_name}`}
                  >
                    View determination
                    <ExternalLinkIcon />
                  </a>
                )}
              </div>
            </div>
            {/* The status badge that used to sit here, and the appeal badge
                beside it, both stand down: the heading above states the
                status and carries the appeal, so the corner is the Track and
                Share buttons alone, in a row under the title on a phone. */}
            <div className="flex flex-shrink-0 items-center gap-2">
              <TrackButton
                active={tracked}
                onClick={() => toggleTracking(normalizedId)}
                activeLabel="Tracking"
                inactiveLabel="Track"
                activeAriaLabel="Stop tracking this merger"
                inactiveAriaLabel="Track this merger for updates"
                tone={headerStyle.tone}
              />
              <ShareButton
                path={meta.path}
                title={shareTitle}
                tone={headerStyle.tone}
              />
            </div>
          </div>
        </header>

        <div className="bg-white rounded-t-md rounded-b-3xl p-6 sm:px-8 mt-1 mb-6">
          {/* Business day progress (non-waiver matters under assessment) */}
          {businessDayProgress && (
            <div className="mb-4">
              <BusinessDayProgress merger={merger} />
            </div>
          )}

          {/* Assessment timeline */}
          <div
            id={ASSESSMENT_TIMELINE_ANCHOR}
            className={`scroll-mt-24 rounded-lg transition-shadow duration-500 ${
              highlightedAnchor === ASSESSMENT_TIMELINE_ANCHOR ? 'ring-2 ring-accent ring-offset-4' : ''
            }`}
          >
            <MergerTimeline merger={merger} />
          </div>

          {/* Determination & appeal. The stage that used to lead this row
              now rides on the status line above the title. */}
          {(showDeterminationField || reviewFields > 0) && (
            <div className={`grid grid-cols-1 ${
              (showDeterminationField ? 1 : 0) + reviewFields > 1 ? 'md:grid-cols-2' : 'md:grid-cols-1'
            } gap-6 mt-6 pt-6 border-t border-surface-container-high`}>
              {showDeterminationField && (
                <div>
                  <h2 className={`${SECTION_HEADING} mb-1.5`}>
                    Determination
                  </h2>
                  <p className="text-sm font-medium text-gray-900">
                    {determinationDocUrl ? (
                      <a
                        href={determinationDocUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-primary hover:text-primary-dark transition-colors"
                        aria-label={`View determination document: ${merger.accc_determination} (opens in new tab)`}
                      >
                        {merger.accc_determination}
                        <ExternalLinkIcon />
                      </a>
                    ) : (
                      merger.accc_determination
                    )}
                  </p>
                </div>
              )}
              {tribunalMatters.length > 0 && (
                <div>
                  <h2 className={`${SECTION_HEADING} mb-1.5`}>
                    {severalMatters ? 'Tribunal appeals' : 'Tribunal appeal'}
                  </h2>
                  <ul className="space-y-1">
                    {tribunalMatters.map((appeal, i) => {
                      const state = appeal.status === APPEAL_STATUS.CONCLUDED
                        ? (APPEAL_OUTCOME_LABELS[appeal.outcome] || 'Concluded')
                        : 'Ongoing';
                      // With several matters, each says which it is.
                      const text = severalMatters && appeal.tribunal_number
                        ? `${appeal.tribunal_number}: ${state}`
                        : state;
                      return (
                        <li key={appeal.tribunal_number || i} className="text-sm font-medium text-gray-900">
                          {appeal.tribunal_url ? (
                            <a
                              href={appeal.tribunal_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex items-center gap-1 text-primary hover:text-primary-dark transition-colors"
                              aria-label={`View this matter on the Australian Competition Tribunal website${appeal.tribunal_number ? ` (${appeal.tribunal_number})` : ''}: ${state}`}
                            >
                              {text}
                              <ExternalLinkIcon />
                            </a>
                          ) : (
                            text
                          )}
                        </li>
                      );
                    })}
                  </ul>
                </div>
              )}
              {judicialReviews.length > 0 && (
                <div>
                  <h2 className={`${SECTION_HEADING} mb-1.5`}>
                    {severalReviews ? 'Judicial reviews' : 'Judicial review'}
                  </h2>
                  <ul className="space-y-1">
                    {judicialReviews.map((review, i) => {
                      const state = judicialReviewState(review);
                      // As for the Tribunal: with several files, each says which it is.
                      const text = severalReviews && review.case_number
                        ? `${review.case_number}: ${state}`
                        : state;
                      return (
                        <li key={review.case_number || i} className="text-sm font-medium text-gray-900">
                          {review.case_url ? (
                            <a
                              href={review.case_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex items-center gap-1 text-primary hover:text-primary-dark transition-colors"
                              aria-label={`View this file on the Commonwealth Courts Portal${review.case_number ? ` (${review.case_number})` : ''}: ${state}`}
                            >
                              {text}
                              <ExternalLinkIcon />
                            </a>
                          ) : (
                            text
                          )}
                        </li>
                      );
                    })}
                  </ul>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Estimated start of pre-notification (inferred, mandatory-regime
            notifications only) */}
        <PreNotificationEstimate merger={merger} />

        {/* Related Merger Link */}
        {merger.related_merger && (
          <Link
            to={mergerPath(merger.related_merger.merger_id, merger.related_merger.merger_name)}
            className={`${CALLOUT_CARD_LINK} group`}
          >
            <div className={CALLOUT_ICON}>
              <FaLink className="h-4 w-4" aria-hidden="true" />
            </div>
            {/* As the app's related-merger card: the pair's own wording, then
                the other matter's name and number. */}
            <div className="flex-1 min-w-0">
              <p className="text-sm font-semibold text-gray-900">
                {relatedMergerLabel(merger.related_merger)}
              </p>
              <p className="text-xs text-gray-600 mt-0.5 truncate">
                {[merger.related_merger.merger_name, merger.related_merger.merger_id].filter(Boolean).join(' · ')}
              </p>
            </div>
            <FaChevronRight className="h-3.5 w-3.5 text-amber-900 flex-shrink-0 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
          </Link>
        )}

        {/* Tribunal appeal links, one per matter — mirror the related-merger
            link styling, but point to the appeal document itself (e.g. the
            Application for Review) rather than the tribunal matter page, which
            is linked from the "Tribunal appeal" field in the header card
            instead. */}
        {tribunalMatters.map((appeal, i) => {
          const url = appealDocumentUrl(appeal);
          if (!url) return null;
          return (
            <a
              key={appeal.tribunal_number || i}
              href={url}
              target="_blank"
              rel="noopener noreferrer"
              className={`${CALLOUT_CARD_LINK} group`}
              aria-label={`View the appeal document${appeal.appellant ? ` filed by ${appeal.appellant}` : ''}${appeal.tribunal_number ? ` (${appeal.tribunal_number})` : ''}`}
            >
              <div className={CALLOUT_ICON}>
                <FaGavel className="h-4 w-4" aria-hidden="true" />
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-sm font-semibold text-gray-900">
                  {appeal.appellant ? `Decision appealed by ${appeal.appellant}` : (APPEAL_TYPE_LABELS[appeal.appeal_type] || DEFAULT_APPEAL_LABEL)}
                  {appeal.filed_date ? ` on ${formatDateLong(appeal.filed_date)}` : ''}
                  {appeal.status === APPEAL_STATUS.CONCLUDED && (
                    <span className="ml-2 inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-semibold bg-white/70 text-gray-700 align-middle">
                      Concluded
                    </span>
                  )}
                </p>
                <p className="text-xs text-gray-600 mt-0.5">
                  Australian Competition Tribunal
                  {appeal.tribunal_number ? ` · ${appeal.tribunal_number}` : ''}
                  {appeal.status === APPEAL_STATUS.CONCLUDED && appeal.outcome
                    ? ` · ${APPEAL_OUTCOME_LABELS[appeal.outcome] || appeal.outcome}`
                    : ''}
                </p>
              </div>
              <ExternalLinkIcon className="h-3.5 w-3.5 text-amber-900 flex-shrink-0" />
            </a>
          );
        })}

        {/* Federal Court judicial reviews, one card per file, below the
            Tribunal's and built the same way: the card links the file on the
            Courts Portal, and everything that has happened on it (listings,
            orders, judgments, documents filed) is on the timeline. */}
        {judicialReviews.map((review, i) => (
          <JudicialReviewCard key={review.case_number || i} review={review} />
        ))}

        {/* Determination explanation (waivers and Phase 1 approved notifications) */}
        <DeterminationExplanationSection merger={merger} />

        {/* Matters the ACCC intends to investigate (Phase 2 Notice) */}
        <Phase2NoticeMattersSection merger={merger} />

        {/* Commentary */}
        {merger.comments && merger.comments.length > 0 && (
          // The site's own voice, so it takes the scheme's primary container
          // (as the app's commentary does), softened halfway to white so the
          // prose's gray-600 keeps its contrast.
          <div className="bg-[color-mix(in_srgb,#aff0d5_50%,white)] rounded-2xl mb-6 overflow-hidden divide-y divide-primary/10">
            {[...merger.comments]
              .sort((a, b) => (b.date || '').localeCompare(a.date || ''))
              .map((comment, commentIdx) => (
              <div key={commentIdx} className="p-6">
                <div className="flex items-start gap-4">
                  <div className="flex-shrink-0 w-10 h-10 rounded-full bg-primary text-white flex items-center justify-center">
                    <FaComment className="h-4 w-4" aria-hidden="true" />
                  </div>
                  <div className="flex-1 min-w-0">
                    {commentIdx === 0 && (
                      <h2 className={`${CARD_TITLE} mb-3 pt-2`}>
                        Commentary
                      </h2>
                    )}
                    {comment.commentary && (
                      <div className={PROSE_MARKDOWN}>
                        <ReactMarkdown>{comment.commentary}</ReactMarkdown>
                      </div>
                    )}
                    {comment.tags && comment.tags.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 mt-3">
                        {comment.tags.map((tag, idx) => (
                          <span
                            key={`tag-${tag}-${idx}`}
                            className="inline-flex items-center px-2.5 py-1 rounded-md text-xs font-semibold leading-none bg-white/80 text-on-primary-container"
                          >
                            {tag}
                          </span>
                        ))}
                      </div>
                    )}
                    <div className="flex items-center gap-3 mt-3">
                      {comment.date && (
                        <p className="text-xs text-gray-600">
                          Updated {formatDateMedium(comment.date)}
                        </p>
                      )}
                      {comment.author && (
                        <p className="text-xs text-gray-600">
                          by {comment.author}
                        </p>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Parties */}
        <div className={`grid grid-cols-1 ${merger.other_parties && merger.other_parties.length > 0 ? 'md:grid-cols-3' : 'md:grid-cols-2'} gap-4 mb-6`}>
          {renderPartyList(merger.acquirers, 'acquirers', 'Acquirers')}
          {renderPartyList(merger.targets, 'targets', 'Targets')}
          {merger.other_parties && merger.other_parties.length > 0 &&
            renderPartyList(merger.other_parties, 'other_parties', 'Other parties')
          }
        </div>

        {/* Description */}
        {merger.merger_description && (
          <div className={`${CARD} p-6 mb-6`}>
            <h2 className={`${CARD_TITLE} mb-4`}>
              Description
            </h2>
            <div className={PROSE_MARKDOWN}>
              <ReactMarkdown>{merger.merger_description}</ReactMarkdown>
            </div>
          </div>
        )}

        {/* Questionnaire */}
        {merger.has_questionnaire && (
          <QuestionnaireSection mergerId={merger.merger_id} events={merger.events} />
        )}

        {/* Industries */}
        {merger.anzsic_codes && merger.anzsic_codes.length > 0 && (
          <div className={`${CARD} p-6 mb-6`}>
            <h2 className={`${CARD_TITLE} mb-4`}>
              Industries
            </h2>
            <div className="flex flex-wrap gap-2">
              {merger.anzsic_codes.map((code) => (
                <Link
                  key={`anzsic-${code.code || code.name}`}
                  to={code.code ? industryPath(code.code, code.name) : `/mergers?q=${encodeURIComponent(code.name)}`}
                  className="press-morph inline-flex items-center h-8 px-3 rounded-lg text-sm font-medium text-gray-700 border border-outline-variant hover:bg-primary/[0.08] hover:text-primary focus:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                >
                  {code.name}
                </Link>
              ))}
            </div>
          </div>
        )}

        {/* Timeline */}
        {sortedEvents.length > 0 && (
          <div className={`${CARD} p-6`}>
            <h2 className={`${CARD_TITLE} mb-6`}>
              Timeline & Events
            </h2>
            {/* As the app's timeline: a small dot on a thin rail, the date above
                the title, the document as a tonal chip. */}
            <div className="flow-root">
              <ul className="-mb-6">
                {timelineRows.map((row, rowIdx) => {
                  const isLastRow = rowIdx === timelineRows.length - 1;
                  const connector = !isLastRow && (
                    <span
                      className="absolute top-3 left-3 -ml-px h-full w-0.5 bg-surface-container-high"
                      aria-hidden="true"
                    />
                  );

                  if (row.type === 'appeal-toggle') {
                    return (
                      <li key={`appeal-toggle-${row.idx}`}>
                        <div className="relative pb-6">
                          {connector}
                          <div className="relative flex gap-4">
                            <div className="h-6 w-6 flex-shrink-0" aria-hidden="true" />
                            <div className="min-w-0 flex-1 -mt-1">
                              <button
                                type="button"
                                onClick={() => toggleAppealRun(row.idx)}
                                className="press-morph inline-flex items-center h-8 -ml-3 px-3 rounded-full text-xs font-semibold text-primary hover:bg-primary/[0.08]"
                                aria-expanded={row.expanded}
                              >
                                {row.expanded
                                  ? `Show fewer ${row.documentsLabel}`
                                  : `Show ${row.runLength - 1} more ${row.documentsLabel}`}
                              </button>
                            </div>
                          </div>
                        </div>
                      </li>
                    );
                  }

                  const { event, idx } = row;
                  const dot = dotStyleForEvent(event);
                  const anchor = anchorByIdx.get(idx);
                  return (
                  <li
                    key={`event-${event.date}-${event.display_title || event.title}-${idx}`}
                    id={anchor}
                    className="scroll-mt-24"
                  >
                    <div className="relative pb-6">
                      {connector}
                      <div className="relative flex gap-4">
                        <span className={`h-6 w-6 flex-shrink-0 rounded-full flex items-center justify-center ring-4 ring-white ${dot.ring}`}>
                          <span className={`h-2.5 w-2.5 rounded-full ${dot.dot}`} />
                        </span>
                        <div className={`min-w-0 flex-1 rounded-lg transition-colors duration-500 ${
                          anchor && highlightedAnchor === anchor ? 'bg-accent/10 ring-2 ring-accent/40 ring-offset-2' : ''
                        }`}>
                          <p className="text-xs font-medium text-gray-500 tabular-nums leading-6">
                            {formatDateMedium(event.date)}
                          </p>
                          <p className={`text-sm text-gray-900 ${event.is_determination_event ? 'font-semibold' : 'font-medium'}`}>
                            {event.display_title || event.title}
                          </p>
                          {event.is_appeal && (event.appeal_filed_by || event.appeal_confidentiality || event.court_outcome) && (
                            <p className="text-xs text-gray-600 mt-0.5">
                              {[
                                event.appeal_filed_by,
                                event.appeal_confidentiality,
                                // A Federal Court listing's outcome, on it and
                                // on the orders or judgment made at it.
                                event.court_outcome,
                                // Which matter or file, when there is more than one.
                                event.review_forum === REVIEW_FORUM_FEDERAL_COURT
                                  ? (severalReviews ? event.case_number : null)
                                  : (severalMatters ? event.tribunal_number : null),
                              ].filter(Boolean).join(' · ')}
                            </p>
                          )}
                          {event.is_foi && event.foi_reference && (
                            <p className="text-xs text-gray-600 mt-0.5">
                              {event.foi_url ? (
                                <a
                                  href={event.foi_url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="text-primary hover:text-primary-dark transition-colors"
                                >
                                  ACCC FOI request {event.foi_reference}
                                </a>
                              ) : `ACCC FOI request ${event.foi_reference}`}
                              {event.foi_document_number != null && ` · Document ${event.foi_document_number}`}
                            </p>
                          )}
                          {event.url_gh && (
                            <div className="mt-2">
                              <a
                                href={event.url_gh}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="press-morph inline-flex items-center gap-1.5 h-7 px-3 rounded-full text-xs font-semibold bg-secondary-container text-on-secondary-container hover:shadow-card-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                                aria-label={`View document: ${event.display_title || event.title}`}
                              >
                                <FaRegFileAlt className="h-3 w-3" aria-hidden="true" />
                                View document
                              </a>
                            </div>
                          )}
                        </div>
                      </div>
                    </div>
                  </li>
                  );
                })}
              </ul>
            </div>
          </div>
        )}

        {/* Similar Mergers */}
        {merger.similar_mergers && merger.similar_mergers.length > 0 && (
          <div className={`${CARD} p-6 mt-6`}>
            <h2 className={`${CARD_TITLE} mb-4`}>
              You might be interested in
            </h2>
            {/* As the app's list rows: the outcome's shape leading, the name
                and parties, and the outcome in words at the end. */}
            <ul className="-mx-3 space-y-1">
              {merger.similar_mergers.map((similar) => (
                <li key={similar.merger_id}>
                  <Link
                    to={mergerPath(similar.merger_id, similar.merger_name)}
                    className="flex items-center gap-3 px-3 py-2.5 rounded-xl hover:bg-primary/[0.06] focus:outline-none focus-visible:ring-2 focus-visible:ring-primary transition-colors group"
                  >
                    <StatusGlyph
                      status={similar.status}
                      determination={similar.accc_determination}
                      decorative
                    />
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-semibold text-gray-900 group-hover:text-primary transition-colors truncate">
                        {similar.merger_name}
                      </p>
                      <p className="text-xs text-gray-600 mt-0.5 truncate">
                        {[
                          ...(similar.acquirers || []),
                          '→',
                          ...(similar.targets || []),
                        ].join(' ')}
                      </p>
                    </div>
                    {(similar.accc_determination || similar.status) && (
                      <span className="flex-shrink-0 text-xs font-medium text-gray-600">
                        {similar.accc_determination || similar.status}
                      </span>
                    )}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </>
  );
}

export default MergerDetail;
