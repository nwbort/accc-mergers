import { useState, useEffect, useLayoutEffect, useRef, useId } from 'react';
import { flushSync } from 'react-dom';
import { useParams, useNavigate, useLocation, Link } from 'react-router';
import { ChatBubbleIcon, ChevronLeftIcon, ChevronRightIcon, DescriptionIcon, GavelIcon, KeyboardArrowDownIcon, LinkIcon } from '../icons';
import SectionIcon from '../components/SectionIcon';
import ReactMarkdown from 'react-markdown';
import LoadingSpinner from '../components/LoadingSpinner';
import ErrorCard from '../components/ErrorCard';
import TrackButton from '../components/TrackButton';
import ShareButton from '../components/ShareButton';
import BusinessDayProgress from '../components/BusinessDayProgress';
import PreNotificationEstimate, { ConfidenceMark } from '../components/PreNotificationEstimate';
import { getBusinessDayProgress } from '../utils/businessDayProgress';
import SEO from '../components/SEO';
import ExternalLinkIcon from '../components/ExternalLinkIcon';
import QuestionnaireSection from '../components/QuestionnaireSection';
import DeterminationExplanationSection from '../components/DeterminationExplanationSection';
import Phase2NoticeMattersSection from '../components/Phase2NoticeMattersSection';
import MergerTimeline from '../components/MergerTimeline';
import MergerOutcomeHeading from '../components/MergerOutcomeHeading';
import JudicialReviewCard from '../components/JudicialReviewCard';
import MergerComingUp from '../components/MergerComingUp';
import MergerAtAGlance from '../components/MergerAtAGlance';
import MergerSwapLink from '../components/MergerSwapLink';
import SimilarMergerCards from '../components/SimilarMergerCards';
import { HEADER_BUTTON_BASE, HEADER_BUTTON_VARIANTS } from '../constants/headerButton';
import { useTracking } from '../context/TrackingContext';
import { useFetchData } from '../hooks/useFetchData';
import { formatDateMedium, formatDateLong } from '../utils/dates';
import { sortEventsNewestFirst } from '../utils/eventOrder';
import { eventAnchorId, ASSESSMENT_TIMELINE_ANCHOR } from '../utils/eventAnchor';
import { PROSE_MARKDOWN, CARD, CARD_TITLE, SECTION_HEADING, CALLOUT_CARD_LINK } from '../utils/classNames';
import { preNotificationStart } from '../utils/preNotification';
import { slugify, mergerPath, industryPath, partyPath } from '../utils/slug';
import { mergerMeta } from '../utils/pageMeta';
import { getDecidedOutcome, getHeaderStatus, getPhaseStatus, getDeterminationDocUrl, getTribunalDecisionDocUrl, getMergerTribunalDecisionDocUrl, determinationForEvent } from '../utils/mergerOutcome';
import { MERGER_STATUS } from '../constants/mergerStatus';
import { RESTORE_LIST_POSITION_STATE } from '../utils/mergerListPosition';
import { APPEAL_TYPE_LABELS, DEFAULT_APPEAL_LABEL, APPEAL_STATUS, APPEAL_OUTCOME_LABELS } from '../constants/appeal';
import { REVIEW_FORUM_FEDERAL_COURT, judicialReviewsOf } from '../constants/judicialReview';
import { OUTCOME_DOT_COLORS, DEFAULT_OUTCOME_DOT, APPEAL_DOT, getOutcomeDot } from '../constants/outcomeDotColors';
import { getAppealFadeStyle, getOutcomeHeaderStyle } from '../constants/outcomeHeader';
import { mergerDetailFetch } from '../utils/pageData';
import { mergerRendered, prefetchMerger } from '../utils/mergerTransition';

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

// The document an appeal card links to until the Tribunal has decided (then it
// is the decision, getTribunalDecisionDocUrl): the application that started
// the tribunal matter, rather than the matter page itself. Tribunal document lists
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

// A main-column section's title, set outside its card as the dashboard's
// and the app's are: M3's title-large, emphasized.
const SECTION_TITLE = 'text-xl type-emphasized text-gray-900 mb-3';

// Past this many characters a description folds to its first part, behind
// "Read more", as the app's does.
const LONG_PROSE = 1200;

function ExpandableProse({ text }) {
  const [expanded, setExpanded] = useState(false);
  const long = text.length > LONG_PROSE;
  const panelId = useId();
  return (
    <>
      {/* Folded, the rest is clipped rather than removed, so a screen reader
          still reads it all; but a link in it can still take keyboard focus,
          so the text unfolds when one does rather than hide the focus. */}
      <div
        id={panelId}
        className={`${PROSE_MARKDOWN} relative ${long && !expanded ? 'max-h-72 overflow-hidden' : ''}`}
        onFocus={long && !expanded ? () => setExpanded(true) : undefined}
      >
        <ReactMarkdown>{text}</ReactMarkdown>
        {long && !expanded && (
          <div className="pointer-events-none absolute inset-x-0 bottom-0 h-20 bg-gradient-to-t from-white" aria-hidden="true" />
        )}
      </div>
      {/* The button's target is the strip across the foot of the card, edge to
          edge: its ::before fills this wrapper, whose negative margins undo the
          card's padding. Only the pill shows. */}
      {long && (
        <div className="relative -mx-6 -mb-6 px-6 pt-2 pb-6 sm:-mx-7 sm:-mb-7 sm:px-7 sm:pb-7">
          <button
            type="button"
            onClick={() => setExpanded((open) => !open)}
            className="press-morph before:absolute before:inset-0 before:rounded-b-2xl inline-flex items-center gap-1.5 h-9 px-4 rounded-full bg-secondary-container text-on-secondary-container text-sm font-semibold hover:shadow-card-hover"
            aria-expanded={expanded}
            aria-controls={panelId}
          >
            {expanded ? 'Show less' : 'Read more'}
            <KeyboardArrowDownIcon className={`h-3 w-3 transition-transform duration-300 ease-spring ${expanded ? 'rotate-180' : ''}`} aria-hidden="true" />
          </button>
        </div>
      )}
    </>
  );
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
  let savedParams = null;
  try {
    savedParams = sessionStorage.getItem('mergers_filter_params');
  } catch {
    // Restricted storage (e.g. strict privacy mode): fall back to the unfiltered list.
  }
  const backToMergers = savedParams ? `/mergers?${savedParams}` : '/mergers';

  // Fetch the related matter ahead of the click, so moving between the pair
  // swaps one page for the other in place, with no loading screen between.
  const relatedId = merger?.related_merger?.merger_id;
  useEffect(() => {
    if (relatedId) prefetchMerger(relatedId);
  }, [relatedId]);

  // Tells an animated swap (MergerSwapLink) that its page is up.
  const renderedId = merger?.merger_id;
  useLayoutEffect(() => {
    if (renderedId) mergerRendered(renderedId);
  }, [renderedId]);

  // Such a swap keeps this component mounted, so what the reader opened on the
  // last matter is folded again here (and by the keys on the sections below).
  const [openedFor, setOpenedFor] = useState(normalizedId);
  if (openedFor !== normalizedId) {
    setOpenedFor(normalizedId);
    setExpandedParties({});
    setExpandedAppealRuns(new Set());
  }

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
      <div>
        <h3 className={`${SECTION_HEADING} mb-2`}>{title}</h3>
        {visibleParties.map((party, idx) => (
          <div key={`${partyType}-${party.name}-${party.identifier || idx}`} className="mb-2.5 last:mb-0">
            {party.party_page?.id ? (
              <Link
                to={partyPath(party.party_page.id, party.party_page.name)}
                className={party.party_page.curated
                  ? 'text-sm font-semibold text-primary hover:text-primary-dark transition-colors'
                  : 'text-sm font-semibold text-gray-900 hover:text-primary transition-colors'}
                title={`View the party page for ${party.party_page.name || party.name}`}
              >
                {party.name}
              </Link>
            ) : (
              <span className="text-sm font-semibold text-gray-900">{party.name}</span>
            )}
            {party.identifier && (
              <p className="text-xs text-gray-600">
                {party.identifier_type ? `${party.identifier_type}: ` : ''}{party.identifier}
              </p>
            )}
          </div>
        ))}
        {hasMore && (
          <button
            type="button"
            onClick={() => togglePartyExpand(partyType)}
            className="press-morph inline-flex items-center h-8 -ml-3 px-3 mt-1 rounded-full text-xs font-semibold text-primary hover:bg-primary/[0.08]"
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
  // The estimated start of pre-notification comes before anything on the
  // register, so it is always the last row.
  const preNotification = preNotificationStart(merger.pre_notification_summary);
  if (preNotification) timelineRows.push({ type: 'pre-notification' });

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
  const tribunalDecisionDocUrl = getMergerTribunalDecisionDocUrl(merger);
  // The hero's links are pills beside Track and Share, in the same tone.
  const heroButtons = HEADER_BUTTON_VARIANTS[headerStyle.tone];
  const heroLinkClass = `${HEADER_BUTTON_BASE} ${heroButtons.inactive} ${heroButtons.focus || ''}`;
  // The Tribunal's decision is the one that now stands, so its pill takes the
  // filled look of an active Track button (white on a decided matter's fill).
  const heroLinkStrongClass = `${HEADER_BUTTON_BASE} ${heroButtons.active} ${heroButtons.focus || ''}`;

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
      <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-8 animate-fade-in">
        {/* Back button */}
        <Link
          to={backToMergers}
          state={RESTORE_LIST_POSITION_STATE}
          className="press-morph inline-flex items-center gap-2 h-10 -ml-3 px-3 rounded-full text-sm font-semibold text-primary hover:bg-primary/[0.08] mb-4"
          aria-label="Return to all mergers list"
        >
          <ChevronLeftIcon className="w-4 h-4" aria-hidden="true" />
          Back to all mergers
        </Link>

        {/* Hero: as the Android app's, a block of its own filled with the
            matter's colour (deep once decided, a tint while it runs), the
            name set large, and every action a pill in one row beneath it.
            The assessment clock hangs off it as an M3 Expressive connected
            group: full corners outside, small ones where the two meet. */}
        <header
          className={`merger-hero rounded-t-3xl rounded-b-md px-6 pt-7 pb-6 sm:px-10 sm:pt-9 sm:pb-8 ${headerBlockStyle ? '' : headerStyle.bg} ${headerStyle.text}`}
          style={headerBlockStyle ?? undefined}
        >
          <MergerOutcomeHeading merger={merger} />
          <h1 className="mt-3 max-w-4xl text-[2rem] leading-[1.1] sm:text-[2.75rem] sm:leading-[1.08] type-emphasized text-balance">
            {merger.merger_name}
          </h1>
          <p className={`mt-3 text-sm font-semibold tabular-nums tracking-wide ${headerStyle.sub}`}>
            {merger.merger_id}
          </p>
          <div className="mt-6 flex flex-wrap items-center gap-2">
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
            {merger.url && (
              <a
                href={merger.url}
                target="_blank"
                rel="noopener noreferrer"
                className={heroLinkClass}
                aria-label={`ACCC register entry for ${merger.merger_name}`}
              >
                ACCC register
                <ExternalLinkIcon />
              </a>
            )}
            {/* The determination document, for a decided matter: the
                "Determination" field that used to carry it stands down. */}
            {decidedOutcome && determinationDocUrl && (
              <a
                href={determinationDocUrl}
                target="_blank"
                rel="noopener noreferrer"
                className={heroLinkClass}
                aria-label={`View the determination document for ${merger.merger_name}`}
              >
                Determination
                <ExternalLinkIcon />
              </a>
            )}
            {tribunalDecisionDocUrl && (
              <a
                href={tribunalDecisionDocUrl}
                target="_blank"
                rel="noopener noreferrer"
                className={heroLinkStrongClass}
                aria-label={`View the Tribunal determination document for ${merger.merger_name}`}
              >
                Tribunal determination
                <ExternalLinkIcon />
              </a>
            )}
          </div>
        </header>

        <section
          key={`clock-${merger.merger_id}`}
          className="merger-clock bg-white shadow-card rounded-t-md rounded-b-3xl px-6 pt-5 pb-6 sm:px-10 mt-1 mb-8"
          aria-labelledby="assessment-timeline-heading"
        >
          {/* min-h-7: the business day pill's height, held without it too, so
              the card is the same height on every matter. */}
          <div className="flex flex-wrap items-center justify-between gap-2 min-h-7 mb-1">
            <h2 id="assessment-timeline-heading" className={SECTION_HEADING}>Assessment timeline</h2>
            {businessDayProgress && <BusinessDayProgress merger={merger} />}
          </div>
          <div
            id={ASSESSMENT_TIMELINE_ANCHOR}
            className={`scroll-mt-24 rounded-lg transition-shadow duration-500 ${
              highlightedAnchor === ASSESSMENT_TIMELINE_ANCHOR ? 'ring-2 ring-primary ring-offset-4' : ''
            }`}
          >
            <MergerTimeline merger={merger} />
          </div>
        </section>

        {/* Two columns from lg: the story on the left, the record on the
            right. The record comes in two parts, so the page reads in one
            order at every width, the order a phone stacks it in: what's
            coming and the facts straight after the clock, then the story,
            then the parties and industries. From lg both parts sit in the
            right column and the story spans its two rows; the second row
            takes up any slack, so the parties stay right under the facts.
            Each card is a labelled section of its own, so neither part
            needs a landmark. */}
        <div key={`body-${merger.merger_id}`} className="flex flex-col gap-6 lg:grid lg:grid-cols-[minmax(0,1fr)_22rem] lg:grid-rows-[auto_1fr] lg:gap-x-8 lg:gap-y-6 lg:items-start">
          <div className="flex flex-col gap-6 empty:hidden lg:col-start-2 lg:row-start-1">
            <MergerComingUp merger={merger} />

            <MergerAtAGlance
              merger={merger}
              showDeterminationField={showDeterminationField}
              determinationDocUrl={determinationDocUrl}
              tribunalMatters={tribunalMatters}
              judicialReviews={judicialReviews}
            />
          </div>

          <div className="min-w-0 lg:col-start-1 lg:row-start-1 lg:row-span-2 [&>*:last-child]:mb-0">
        {/* Related merger link, first so that it holds the same place on both
            matters of a pair and a reader can flick between them. */}
        {merger.related_merger && (
          <MergerSwapLink
            related
            mergerId={merger.related_merger.merger_id}
            mergerName={merger.related_merger.merger_name}
            className={`${CALLOUT_CARD_LINK} group`}
          >
            <SectionIcon shape="square" icon={LinkIcon} tone="amber" turn />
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
            <ChevronRightIcon className="h-3.5 w-3.5 text-on-referral-container flex-shrink-0 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
          </MergerSwapLink>
        )}

        {/* Estimated start of pre-notification (inferred, mandatory-regime
            notifications only) */}
        <PreNotificationEstimate merger={merger} />

        {/* Tribunal appeal links, one per matter — mirror the related-merger
            link styling, but point to the Tribunal's decision once there is
            one, and until then the Application for Review, rather than the tribunal matter page, which
            is linked from the "Tribunal appeal" field in the header card
            instead. */}
        {tribunalMatters.map((appeal, i) => {
          const decisionUrl = getTribunalDecisionDocUrl(appeal);
          const url = decisionUrl ?? appealDocumentUrl(appeal);
          if (!url) return null;
          return (
            <a
              key={appeal.tribunal_number || i}
              href={url}
              target="_blank"
              rel="noopener noreferrer"
              className={`${CALLOUT_CARD_LINK} group`}
              aria-label={`View the ${decisionUrl ? 'Tribunal decision on the appeal' : 'appeal document'}${appeal.appellant ? ` filed by ${appeal.appellant}` : ''}${appeal.tribunal_number ? ` (${appeal.tribunal_number})` : ''}`}
            >
              {/* The digest's appeal pentagon, with the gavel AppealBadge wears. */}
              <SectionIcon shape="pentagon" icon={GavelIcon} tone="amber" turn />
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
              <ExternalLinkIcon className="h-3.5 w-3.5 text-on-referral-container flex-shrink-0" />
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
          // The site's own voice, marked by its icon rather than a fill: a
          // mint block here was one more green on a page that already uses
          // green for the brand and the outcome.
          <div className={`${CARD} mb-6 overflow-hidden divide-y divide-gray-100`}>
            {[...merger.comments]
              .sort((a, b) => (b.date || '').localeCompare(a.date || ''))
              .map((comment, commentIdx) => (
              <div key={commentIdx} className="p-6">
                <div className="flex items-start gap-4">
                  <SectionIcon shape="cookie9" icon={ChatBubbleIcon} tone="deep" />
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
                            className="inline-flex items-center px-2.5 py-1 rounded-md text-xs font-semibold leading-none bg-surface-container text-on-primary-container"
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

        {/* Description */}
        {merger.merger_description && (
          <section className="mb-6" aria-labelledby="description-heading">
            <h2 id="description-heading" className={SECTION_TITLE}>About the acquisition</h2>
            <div className={`${CARD} p-6 sm:p-7`}>
              <ExpandableProse text={merger.merger_description} />
            </div>
          </section>
        )}

        {/* Questionnaire */}
        {merger.has_questionnaire && (
          <QuestionnaireSection mergerId={merger.merger_id} events={merger.events} />
        )}

        {/* Timeline */}
        {sortedEvents.length > 0 && (
          <section aria-labelledby="events-heading">
            <h2 id="events-heading" className={SECTION_TITLE}>Timeline</h2>
            <div className={`${CARD} p-6 sm:p-7`}>
            {/* As the app's timeline: a small dot on a thin rail, the date above
                the title, the document as a tonal chip. */}
            <div className="flow-root">
              <ul className="-mb-6">
                {timelineRows.map((row, rowIdx) => {
                  const isLastRow = rowIdx === timelineRows.length - 1;
                  const connector = !isLastRow && (
                    <span
                      className="absolute top-3 left-3 sm:left-[7.75rem] -ml-px h-full w-0.5 bg-surface-container-high"
                      aria-hidden="true"
                    />
                  );

                  if (row.type === 'appeal-toggle') {
                    return (
                      <li key={`appeal-toggle-${row.idx}`}>
                        <div className="relative pb-6">
                          {connector}
                          <div className="relative flex gap-4">
                            <div className="hidden sm:block w-24 flex-shrink-0" aria-hidden="true" />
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

                  // Inferred rather than on the register, so its dot is hollow.
                  if (row.type === 'pre-notification') {
                    return (
                      <li key="pre-notification">
                        <div className="relative pb-6">
                          <div className="relative flex gap-4">
                            <p className="hidden sm:block w-24 flex-shrink-0 text-right text-xs font-semibold text-gray-600 tabular-nums leading-6">
                              {preNotification}
                            </p>
                            <span className="h-6 w-6 flex-shrink-0 rounded-full flex items-center justify-center ring-4 ring-white bg-white">
                              <span className="h-2.5 w-2.5 rounded-full border-2 border-gray-500" />
                            </span>
                            <div className="min-w-0 flex-1">
                              <p className="sm:hidden text-xs font-medium text-gray-600 tabular-nums leading-6">
                                {preNotification}
                              </p>
                              <p className="text-sm leading-6 text-gray-900 font-medium">
                                Pre-notification
                              </p>
                              <p className="text-xs text-gray-600 mt-0.5">
                                {/* Marked as the callout's date is, rating and all. */}
                                <ConfidenceMark confidence={merger.pre_notification_summary.confidence}>
                                  Estimated
                                </ConfidenceMark>
                              </p>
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
                        {/* From sm the date takes a column of its own, so the
                            list reads down its dates as an agenda does. */}
                        <p className="hidden sm:block w-24 flex-shrink-0 text-right text-xs font-semibold text-gray-600 tabular-nums leading-6">
                          {formatDateMedium(event.date)}
                        </p>
                        <span className={`h-6 w-6 flex-shrink-0 rounded-full flex items-center justify-center ring-4 ring-white ${dot.ring}`}>
                          <span className={`h-2.5 w-2.5 rounded-full ${dot.dot}`} />
                        </span>
                        <div className={`min-w-0 flex-1 rounded-lg transition-colors duration-500 ${
                          anchor && highlightedAnchor === anchor ? 'bg-primary/[0.08] ring-2 ring-primary/40 ring-offset-2' : ''
                        }`}>
                          <p className="sm:hidden text-xs font-medium text-gray-600 tabular-nums leading-6">
                            {formatDateMedium(event.date)}
                          </p>
                          <p className={`text-sm leading-6 text-gray-900 ${event.is_determination_event ? 'font-semibold' : 'font-medium'}`}>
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
                                aria-label={`View document: ${event.display_title || event.title} (opens in new tab)`}
                              >
                                <DescriptionIcon className="h-3.5 w-3.5" aria-hidden="true" />
                                View document
                                <ExternalLinkIcon className="h-3 w-3" />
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
          </section>
        )}
          </div>

          <div className="flex flex-col gap-6 lg:col-start-2 lg:row-start-2">
            <section className={`${CARD} p-6`} aria-labelledby="parties-heading">
              <h2 id="parties-heading" className={`${CARD_TITLE} mb-4`}>Parties</h2>
              <div className="space-y-5">
                {renderPartyList(merger.acquirers, 'acquirers', 'Acquirers')}
                {renderPartyList(merger.targets, 'targets', 'Targets')}
                {merger.other_parties && merger.other_parties.length > 0 &&
                  renderPartyList(merger.other_parties, 'other_parties', 'Other parties')
                }
              </div>
            </section>

            {merger.anzsic_codes && merger.anzsic_codes.length > 0 && (
              <section className={`${CARD} p-6`} aria-labelledby="industries-heading">
                <h2 id="industries-heading" className={`${CARD_TITLE} mb-4`}>Industries</h2>
                <div className="flex flex-wrap gap-2">
                  {merger.anzsic_codes.map((code) => (
                    <Link
                      key={`anzsic-${code.code || code.name}`}
                      to={code.code ? industryPath(code.code, code.name) : `/mergers?q=${encodeURIComponent(code.name)}`}
                      className="press-morph inline-flex items-center min-h-8 py-1 px-3 rounded-lg text-sm font-medium text-gray-700 border border-outline-variant hover:bg-primary/[0.08] hover:text-primary focus:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                    >
                      {code.name}
                    </Link>
                  ))}
                </div>
              </section>
            )}
          </div>
        </div>

        {/* Similar Mergers */}
        {merger.similar_mergers && merger.similar_mergers.length > 0 && (
          <section className="mt-10" aria-labelledby="similar-heading">
            <h2 id="similar-heading" className={SECTION_TITLE}>Similar mergers</h2>
            <SimilarMergerCards mergers={merger.similar_mergers} />
          </section>
        )}
      </div>
    </>
  );
}

export default MergerDetail;
