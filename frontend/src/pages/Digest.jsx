import { useState, useEffect, useRef, Fragment } from 'react';
import { Link, useLocation } from 'react-router';
import { mergerPath } from '../utils/slug';
import ReactMarkdown from 'react-markdown';
import LoadingSpinner from '../components/LoadingSpinner';
import ErrorMessage from '../components/ErrorMessage';
import ExternalLinkIcon from '../components/ExternalLinkIcon';
import PromoStack from '../components/PromoStack';
import SEO from '../components/SEO';
import { DIGEST_PROMOS } from '../constants/promo';
import { SUBSCRIBE_ENDPOINT } from '../config';
import { formatDateMedium, formatDigestRange } from '../utils/dates';
import { useFetchData } from '../hooks/useFetchData';
import { useTurnstile } from '../hooks/useTurnstile';
import {
  DISMISSED_HIDE_MONTHS,
  SUBSCRIBED_HIDE_MONTHS,
  hideDigestSignup,
  isDigestSignupHidden,
} from '../utils/digestSignupDismissal';
import {
  DIGEST_COLOR_KEYS,
  DIGEST_COLOR_CLASSES as COLOR_CLASSES,
  MERGER_STATUS,
} from '../constants/mergerStatus';
import { CARD, SECTION_HEADING, TEXT_FIELD } from '../utils/classNames';
import {
  APPEAL_OUTCOME_LABELS,
  APPEAL_TYPE_LABELS,
  DEFAULT_APPEAL_LABEL,
  resolveEffectiveDetermination,
} from '../constants/appeal';
import { STATIC_PAGE_META } from '../utils/pageMeta';
import { digestFetch } from '../utils/pageData';
import MaterialShape from '../components/MaterialShape';
import { AddIcon, ArrowOutwardIcon, BlockIcon, CheckIcon, CloseIcon, GavelIcon, GroupIcon, ScheduleIcon } from '../icons';

// Each section's own Material shape, on its count card and its heading, as
// the app's Catch me up screen (DigestSection.shape() in DigestScreen.kt). A
// decision takes its outcome's shape: cleared's sunny seal, refused's
// four-sided cookie, ceased's gem; whatever is still running, the twelve-sided
// cookie the app gives a live matter.
const SECTION_SHAPES = {
  'new-mergers': 'cookie9',
  'mergers-approved': 'sunny',
  'mergers-declined': 'cookie4',
  'mergers-ceased': 'gem',
  'mergers-to-public-benefit': 'clover4',
  'mergers-appealed': 'pentagon',
  'tribunal-decisions': 'pentagon',
  'ongoing-tribunal-appeals': 'pentagon',
  'mergers-referred': 'cookie12',
  'ongoing-phase-1': 'cookie12',
  'ongoing-phase-2': 'cookie12',
  'ongoing-public-benefit': 'cookie12',
};

// The glyph inside each section's shape, so the shape says what the section
// is rather than only decorating it. Decisions take their outcome's glyph
// (constants/outcomeIcons.js), appeals the gavel AppealBadge wears, and
// whatever is still running the clock the merger list's StatusGlyph gives a
// live matter.
const SECTION_ICONS = {
  'new-mergers': AddIcon,
  'mergers-approved': CheckIcon,
  'mergers-declined': CloseIcon,
  'mergers-ceased': BlockIcon,
  'mergers-to-public-benefit': GroupIcon,
  'mergers-appealed': GavelIcon,
  'tribunal-decisions': GavelIcon,
  'ongoing-tribunal-appeals': GavelIcon,
  'mergers-referred': ArrowOutwardIcon,
  'ongoing-phase-1': ScheduleIcon,
  'ongoing-phase-2': ScheduleIcon,
  'ongoing-public-benefit': ScheduleIcon,
};

// A section's shape in its colour with its glyph in white on top, as the
// merger list's StatusGlyph. Decorative: the section's name is always beside it.
function SectionGlyph({ id, className = '', shapeClassName = '', iconClassName = 'h-3 w-3' }) {
  const Icon = SECTION_ICONS[id];
  return (
    <span className={`relative inline-flex flex-shrink-0 items-center justify-center ${className}`} aria-hidden="true">
      <MaterialShape shape={SECTION_SHAPES[id]} className={`absolute inset-0 h-full w-full ${shapeClassName}`} />
      {Icon && <Icon className={`relative text-white ${iconClassName}`} />}
    </span>
  );
}

// Title and description live in the shared table so this page and the
// build-time prerenderer emit the same <head>.
const PAGE_META = STATIC_PAGE_META['/digest'];

// Zero-count chips are hidden, so the number of summary cards varies week to
// week. Match the desktop column count to the number of cards so the row always
// fills instead of leaving an orphan (7 cards in a 6-wide grid) or a gap.
// Full class names are required for Tailwind's build-time scanner.
const SUMMARY_GRID_COLS = {
  1: 'lg:grid-cols-1',
  2: 'lg:grid-cols-2',
  3: 'lg:grid-cols-3',
  4: 'lg:grid-cols-4',
  5: 'lg:grid-cols-5',
  6: 'lg:grid-cols-6',
  7: 'lg:grid-cols-7',
};

// Above seven cards a single row gets too cramped, so split into two even rows.
const summaryGridCols = (cardCount) =>
  SUMMARY_GRID_COLS[cardCount > 7 ? Math.ceil(cardCount / 2) : cardCount] || '';

// The navbar slides away while the page scrolls down and comes back while
// it scrolls up, so where a section card should stop depends on which way
// the jump goes: just under the top of the window going down (a fixed
// scroll-margin left the end of the section before showing above it), and
// clear of the returning navbar going up.
const NAVBAR_HEIGHT_PX = 64;
const SECTION_GAP_PX = 16;

function scrollToSectionCard(element) {
  const top = element.getBoundingClientRect().top + window.scrollY;
  const goingDown = top - SECTION_GAP_PX > window.scrollY;
  const offset = goingDown ? SECTION_GAP_PX : NAVBAR_HEIGHT_PX + SECTION_GAP_PX;
  window.scrollTo({ top: Math.max(0, top - offset), behavior: 'smooth' });
}

const scrollToTop = () => {
  window.scrollTo({ top: 0, behavior: 'smooth' });
};

function ScrollToTopButton() {
  return (
    <button
      onClick={scrollToTop}
      className="p-1 text-gray-500 hover:text-gray-700 transition-all"
      aria-label="Scroll to top"
      title="Back to top"
    >
      <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" strokeWidth="2" stroke="currentColor">
        <path strokeLinecap="round" strokeLinejoin="round" d="M4.5 10.5L12 3m0 0l7.5 7.5M12 3v18" />
      </svg>
    </button>
  );
}

// Below `sm`, turn a digest table into a stack of row blocks: the header row
// out of sight, each visible cell on its own line, the row's padding on its
// first and last cell and a small gap between. Full class strings for
// Tailwind's scanner.
//
// Still a table to a screen reader. A table element given another `display`
// can lose its table role in some browsers (WebKit drops it), so every table
// element in this file carries its role explicitly (role="table", "rowgroup",
// "row", "columnheader", "cell"), and the header row is visually hidden rather
// than display: none, so each cell keeps its column's name. A column the
// phone doesn't show hides its header and its cells alike
// (`hidden sm:table-cell`), so the two still line up.
const STACK_ON_PHONE = [
  'max-sm:block',
  'max-sm:[&_thead]:sr-only',
  'max-sm:[&_tbody]:block',
  'max-sm:[&_tr]:block',
  'max-sm:[&_td:not(.hidden)]:block',
  'max-sm:[&_td]:py-0',
  'max-sm:[&_td:first-child]:pt-4',
  'max-sm:[&_td:last-child]:pb-4',
  'max-sm:[&_td:not(:first-child)]:pt-2',
  'max-sm:[&_td]:whitespace-normal',
].join(' ');

// The card shell every digest section wears: coloured left rail, header with
// the back-to-top control, and the table head. Only the tbody differs between
// the flat and grouped sections, so it comes in as children.
//
// Sections are only rendered when they have rows (see the `sections` list in
// Digest), so there is no empty state to handle here.
function DigestSectionCard({ id, title, colorKey, columns, children }) {
  const c = COLOR_CLASSES[colorKey];
  return (
    <div id={id} className="bg-white rounded-2xl shadow-card overflow-hidden scroll-mt-20">
      <div className={`px-5 sm:px-6 py-4 ${c.tint}`}>
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-3 text-lg font-semibold tracking-tight text-gray-900">
            <SectionGlyph id={id} className={`h-7 w-7 ${c.text}`} />
            {title}
          </h2>
          <ScrollToTopButton />
        </div>
      </div>
      {/* A table from `sm` up. On a phone it stacks instead: each row is a
          block, its cells one under another (the name with its dates, then
          the summary or outcome at full width), since two columns at 390px
          squeezed names into a strip and summaries into a ribbon. Cells the
          phone doesn't show carry `hidden sm:table-cell`, so the stacking
          rules leave any `.hidden` cell alone. */}
      <div className="sm:overflow-x-auto">
        <table role="table" className={`min-w-full divide-y divide-surface-container-high ${STACK_ON_PHONE}`}>
          <thead role="rowgroup">
            <tr role="row">
              {columns.map((col) => {
                const label = typeof col === 'string' ? col : col.label;
                const thClassName = typeof col === 'string' ? '' : (col.thClassName || '');
                return (
                  <th key={label} scope="col" role="columnheader" className={`px-5 sm:px-6 py-3.5 text-left ${SECTION_HEADING} ${thClassName}`}>
                    {label}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody role="rowgroup" className="divide-y divide-surface-container-high">{children}</tbody>
        </table>
      </div>
    </div>
  );
}

function DigestSection({ id, title, colorKey, mergers, columns, renderRow }) {
  return (
    <DigestSectionCard id={id} title={title} colorKey={colorKey} columns={columns}>
      {mergers.map((merger) => renderRow(merger))}
    </DigestSectionCard>
  );
}

function MergerNameCell({ merger, colorKey, mobileMeta }) {
  const c = COLOR_CLASSES[colorKey];
  return (
    <td role="cell" className="px-5 sm:px-6 py-4 text-sm text-gray-900">
      <div className="flex items-start gap-2">
        <Link
          to={mergerPath(merger.merger_id, merger.merger_name)}
          className={`${c.text} ${c.hoverText} font-medium transition-colors after:absolute after:inset-0`}
          aria-label={`View merger details for ${merger.merger_name}`}
        >
          {merger.merger_name}
        </Link>
      </div>
      {/* The id, then on a phone the dates the hidden columns hold, as one
          wrapping line like a merger card's: each date a flex item of this
          line (the wrapper is display: contents), a middot after each but the
          last, so a wrapped line never starts with one. */}
      <div className="mt-0.5 flex flex-wrap gap-x-1.5 text-xs text-gray-500">
        <span className={mobileMeta ? "max-sm:after:ml-1.5 max-sm:after:content-['·']" : undefined}>{merger.merger_id}</span>
        {mobileMeta && (
          <div className="max-sm:contents sm:hidden [&>*:not(:last-child)]:after:ml-1.5 [&>*:not(:last-child)]:after:content-['·']">
            {mobileMeta}
          </div>
        )}
      </div>
    </td>
  );
}

function DeterminationCell({ merger, colorKey, defaultDetermination, getDeterminationPdf }) {
  const c = COLOR_CLASSES[colorKey];
  const pdfUrl = getDeterminationPdf(merger.events);
  const determination = merger.accc_determination || merger.phase_1_determination || merger.phase_2_determination || defaultDetermination;
  return (
    <td role="cell" className="px-5 sm:px-6 py-4 whitespace-nowrap text-sm">
      {pdfUrl ? (
        <a
          href={pdfUrl}
          target="_blank"
          rel="noopener noreferrer"
          className={`${c.text} ${c.hoverText} font-medium transition-colors relative z-10 inline-flex items-center gap-1`}
          onClick={(e) => e.stopPropagation()}
        >
          {determination}
          <ExternalLinkIcon className="h-3.5 w-3.5" />
        </a>
      ) : (
        <span className="text-gray-600">{determination}</span>
      )}
    </td>
  );
}

function GroupedDeterminationSection({
  id,
  title,
  colorKey,
  mergers,
  matchValues,
  defaultDetermination,
  getDeterminationPdf,
  rowHoverClass,
  groupHeaderBgClass,
}) {
  const columns = ['Merger', { label: 'Determination date', thClassName: 'hidden sm:table-cell' }, 'Determination'];

  const isMatch = (value) => matchValues.includes(value);
  const phase2 = mergers.filter(m => isMatch(m.phase_2_determination));
  const phase1 = mergers.filter(m => isMatch(m.phase_1_determination) && !isMatch(m.phase_2_determination));
  const general = mergers.filter(m => !isMatch(m.phase_2_determination) && !isMatch(m.phase_1_determination));

  const groups = [
    { label: 'Phase 2 – detailed assessment', items: phase2 },
    { label: 'Phase 1 – initial assessment', items: phase1 },
    { label: 'Waiver', items: general },
  ].filter(g => g.items.length > 0);

  const renderRow = (merger) => (
    <tr role="row" key={merger.merger_id} className={`relative ${rowHoverClass} transition-colors`}>
      <MergerNameCell
        merger={merger}
        colorKey={colorKey}
        mobileMeta={
          <span>
            Determined {merger.determination_publication_date
              ? formatDateMedium(merger.determination_publication_date)
              : 'N/A'}
          </span>
        }
      />
      <td role="cell" className="px-5 sm:px-6 py-4 whitespace-nowrap text-sm text-gray-600 hidden sm:table-cell">
        {merger.determination_publication_date
          ? formatDateMedium(merger.determination_publication_date)
          : 'N/A'}
      </td>
      <DeterminationCell
        merger={merger}
        colorKey={colorKey}
        defaultDetermination={defaultDetermination}
        getDeterminationPdf={getDeterminationPdf}
      />
    </tr>
  );

  return (
    <DigestSectionCard id={id} title={title} colorKey={colorKey} columns={columns}>
      {groups.map((group) => (
        <Fragment key={group.label}>
          <tr role="row">
            <td role="cell" colSpan={3} className={`px-5 sm:px-6 py-2 max-sm:!py-2 ${SECTION_HEADING} ${groupHeaderBgClass}`}>
              {group.label}
            </td>
          </tr>
          {group.items.map(renderRow)}
        </Fragment>
      ))}
    </DigestSectionCard>
  );
}

// The signup, unless the reader subscribed or dismissed it recently
// (utils/digestSignupDismissal.js). While hidden, the form never mounts, so
// neither does its Turnstile widget: the challenge script isn't fetched.
function DigestSignup() {
  const [hidden, setHidden] = useState(() => isDigestSignupHidden());
  if (hidden) return null;
  return (
    <DigestSignupForm
      onDismiss={() => {
        hideDigestSignup(DISMISSED_HIDE_MONTHS);
        setHidden(true);
      }}
    />
  );
}

function DigestSignupForm({ onDismiss }) {
  const [email, setEmail] = useState('');
  const [status, setStatus] = useState('idle'); // idle | loading | success | error
  const [errorMsg, setErrorMsg] = useState('');
  const { ref: turnstileRef, token: turnstileToken, reset: resetTurnstile } = useTurnstile();
  const inputRef = useRef(null);

  const handleSubmit = async (e) => {
    e.preventDefault();
    const trimmed = email.trim();
    if (!trimmed || !turnstileToken) return;
    setStatus('loading');
    setErrorMsg('');
    try {
      const resp = await fetch(SUBSCRIBE_ENDPOINT, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: trimmed, 'cf-turnstile-response': turnstileToken }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        setErrorMsg(data.error || 'Something went wrong. Please try again.');
        setStatus('error');
        resetTurnstile();
      } else {
        // Hidden from the next visit on; this one keeps the confirmation.
        hideDigestSignup(SUBSCRIBED_HIDE_MONTHS);
        setStatus('success');
      }
    } catch {
      setErrorMsg('Could not connect. Please try again.');
      setStatus('error');
      resetTurnstile();
    }
  };

  if (status === 'success') {
    return (
      <div className="mb-6 flex items-center gap-3 rounded-2xl bg-primary-container/50 px-5 py-4" role="status">
        <svg className="h-5 w-5 shrink-0 text-primary" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
          <path fillRule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.857-9.809a.75.75 0 00-1.214-.882l-3.483 4.79-1.88-1.88a.75.75 0 10-1.06 1.061l2.5 2.5a.75.75 0 001.137-.089l4-5.5z" clipRule="evenodd" />
        </svg>
        <p className="text-sm font-medium text-primary">
          Subscribed! You&rsquo;ll get the digest every Monday morning.
        </p>
      </div>
    );
  }

  return (
    <div className={`relative mb-6 ${CARD} px-5 py-4`}>
      <button
        type="button"
        onClick={onDismiss}
        aria-label="Dismiss email signup"
        className="absolute right-1.5 top-1.5 inline-flex h-8 w-8 items-center justify-center rounded-full text-gray-500 transition-colors hover:bg-gray-900/[0.08] hover:text-gray-700"
      >
        <CloseIcon className="h-3.5 w-3.5" aria-hidden="true" />
      </button>
      <form onSubmit={handleSubmit} className="flex flex-col gap-3">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:gap-4">
          <div className="flex-1">
            <label htmlFor="digest-email" className="mb-1 block pr-8 text-sm font-medium text-gray-700">
              Get this delivered every Monday morning
            </label>
            <input
              ref={inputRef}
              id="digest-email"
              type="email"
              autoComplete="email"
              required
              placeholder="you@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={status === 'loading'}
              className={`w-full ${TEXT_FIELD}`}
            />
          </div>
          <button
            type="submit"
            disabled={status === 'loading' || !email.trim() || !turnstileToken}
            className="press-morph shrink-0 rounded-full bg-primary px-6 h-12 text-sm font-semibold text-white hover:bg-primary-dark disabled:opacity-50"
          >
            {status === 'loading' ? 'Subscribing…' : 'Subscribe'}
          </button>
        </div>
        <div ref={turnstileRef} />
      </form>
      {status === 'error' && (
        <p className="mt-2 text-xs text-error" role="alert">{errorMsg}</p>
      )}
    </div>
  );
}

function Digest() {
  const [digestKey, digestUrl] = digestFetch();
  const { data: digest, loading, error } = useFetchData(digestUrl, { cacheKey: digestKey });
  const { hash } = useLocation();

  // Section anchors (e.g. /digest#mergers-referred, linked from the weekly
  // email) only exist in the DOM once `digest` has loaded and the real
  // sections have rendered — the prerendered static HTML for this route has
  // no section markup to jump to, so the browser's native fragment scroll on
  // page load has nothing to find. Scroll to the target ourselves once the
  // data (and therefore the anchor) is actually there.
  useEffect(() => {
    if (!digest || !hash) return;
    const element = document.getElementById(hash.slice(1));
    if (element) scrollToSectionCard(element);
  }, [digest, hash]);

  const getFirstParagraph = (description) => {
    if (!description) return '';

    const paragraphs = description.split('\n\n').map(p => p.trim()).filter(p => p);

    for (const para of paragraphs) {
      const plainText = para.replace(/\*\*/g, '').replace(/\*/g, '').trim();
      const wordCount = plainText.split(/\s+/).length;

      if (wordCount > 1) {
        return para;
      }
    }

    return paragraphs[0] || '';
  };

  const getDeterminationPdf = (events) => {
    if (!events || events.length === 0) return null;

    const determinationEvent = events
      .filter(e => e.display_title && e.display_title.includes('determination') && e.url_gh)
      .sort((a, b) => new Date(b.date) - new Date(a.date))[0];

    return determinationEvent?.url_gh || null;
  };

  const scrollToSection = (sectionId) => {
    const element = document.getElementById(sectionId);
    if (element) scrollToSectionCard(element);
  };

  if (loading) return <LoadingSpinner />;
  if (error) return <ErrorMessage error={error} />;
  if (!digest) return null;

  const dateRange = formatDigestRange(digest.period_start, digest.period_end);

  const newMergers = digest.new_deals_notified || [];
  const clearedMergers = digest.deals_cleared || [];
  const referredMergers = digest.deals_referred_to_phase_2 || [];
  const toPublicBenefitMergers = digest.deals_to_public_benefit || [];
  const declinedMergers = digest.deals_declined || [];
  const ceasedMergers = digest.deals_assessment_ceased || [];
  const appealedMergers = digest.deals_appealed_to_tribunal || [];
  const tribunalDecided = digest.deals_decided_by_tribunal || [];
  const ongoingPhase1 = digest.ongoing_phase_1 || [];
  const ongoingPhase2 = digest.ongoing_phase_2 || [];
  const ongoingPublicBenefit = digest.ongoing_public_benefit || [];
  const ongoingAppeals = digest.ongoing_tribunal_appeals || [];

  // A chip and its table appear together, or not at all — an empty section is
  // just a heading saying nothing happened, which is not worth the space.
  // A Tribunal decision leads: it is rarer than anything else here, and the
  // last word on a matter the ACCC has already decided.
  const summaryCards = [
    { id: 'tribunal-decisions', colorKey: DIGEST_COLOR_KEYS.TRIBUNAL_APPEAL, count: tribunalDecided.length, label: 'Decided by tribunal' },
    { id: 'new-mergers', colorKey: DIGEST_COLOR_KEYS.NEW_MERGER, count: newMergers.length, label: 'New deals notified' },
    { id: 'mergers-approved', colorKey: DIGEST_COLOR_KEYS.CLEARED, count: clearedMergers.length, label: 'Deals cleared' },
    { id: 'mergers-referred', colorKey: DIGEST_COLOR_KEYS.PHASE_2_REFERRAL, count: referredMergers.length, label: 'Referred to phase 2' },
    { id: 'mergers-to-public-benefit', colorKey: DIGEST_COLOR_KEYS.PHASE_2, count: toPublicBenefitMergers.length, label: 'To public benefit phase' },
    { id: 'mergers-declined', colorKey: DIGEST_COLOR_KEYS.DECLINED, count: declinedMergers.length, label: 'Deals declined' },
    { id: 'mergers-ceased', colorKey: DIGEST_COLOR_KEYS.CEASED, count: ceasedMergers.length, label: 'Assessment ceased' },
    { id: 'mergers-appealed', colorKey: DIGEST_COLOR_KEYS.TRIBUNAL_APPEAL, count: appealedMergers.length, label: 'Appealed to tribunal' },
    { id: 'ongoing-phase-1', colorKey: DIGEST_COLOR_KEYS.PHASE_1, count: ongoingPhase1.length, label: 'Ongoing phase 1' },
    { id: 'ongoing-phase-2', colorKey: DIGEST_COLOR_KEYS.PHASE_2, count: ongoingPhase2.length, label: 'Ongoing phase 2' },
    { id: 'ongoing-public-benefit', colorKey: DIGEST_COLOR_KEYS.PHASE_2, count: ongoingPublicBenefit.length, label: 'Public benefit phase' },
    { id: 'ongoing-tribunal-appeals', colorKey: DIGEST_COLOR_KEYS.TRIBUNAL_APPEAL, count: ongoingAppeals.length, label: 'Ongoing ACT appeals' },
  ].filter(({ count }) => count > 0);

  return (
    <>
      <SEO
        title={PAGE_META.title}
        description={PAGE_META.description}
        url="/digest"
        image={PAGE_META.image}
        imageAlt={PAGE_META.imageAlt}
      />

      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 animate-fade-in">
        <header className="mb-6">
          <h1 className="text-3xl sm:text-4xl type-emphasized text-gray-900">
            Catch me up
          </h1>
          <p className="mt-1 text-sm text-gray-500 max-w-xl">
            Weekly digest of merger activity from {dateRange}
          </p>
        </header>

        {/* Email signup */}
        <DigestSignup />

        {/* Seasonal banners, the dashboard's (constants/promo.js) */}
        <PromoStack promos={DIGEST_PROMOS} />

        {/* Summary Cards */}
        {summaryCards.length > 0 && (
          <div className={`grid grid-cols-2 md:grid-cols-3 ${summaryGridCols(summaryCards.length)} gap-4 mb-8`}>
            {summaryCards.map(({ id, colorKey, count, label }) => {
              const c = COLOR_CLASSES[colorKey];
              return (
                <button
                  key={id}
                  onClick={() => scrollToSection(id)}
                  className={`press-morph relative overflow-hidden ${c.tint} rounded-3xl p-4 hover:rounded-2xl hover:shadow-card-hover cursor-pointer text-left group`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className={`text-3xl type-emphasized ${c.text} ${c.groupHoverText} transition-colors`}>
                      {count}
                    </div>
                    <SectionGlyph
                      id={id}
                      className={`h-8 w-8 ${c.text}`}
                      shapeClassName="transition-transform duration-500 ease-spring group-hover:rotate-45"
                      iconClassName="h-3.5 w-3.5"
                    />
                  </div>
                  <div className={`text-sm ${c.labelText} font-medium`}>{label}</div>
                </button>
              );
            })}
          </div>
        )}

        {/* Tables */}
        {summaryCards.length === 0 && (
          <div className={`${CARD} px-5 sm:px-6 py-8 text-center`}>
            <p className="text-sm text-gray-500">
              No merger activity to report for this period.
            </p>
          </div>
        )}

        <div className="space-y-6">
          {tribunalDecided.length > 0 && (
            <DigestSection
              id="tribunal-decisions"
              title="Decided by the Competition Tribunal"
              colorKey={DIGEST_COLOR_KEYS.TRIBUNAL_APPEAL}
              mergers={tribunalDecided}
              columns={['Merger', { label: 'Decided', thClassName: 'hidden sm:table-cell' }, 'Outcome']}
              renderRow={(merger) => {
                const appeal = merger.appeal || {};
                const { determination, appealSuffix, conditions } = resolveEffectiveDetermination(
                  merger.accc_determination,
                  appeal
                );
                const conditional =
                  determination === MERGER_STATUS.APPROVED &&
                  (conditions ?? (Boolean(merger.has_conditions) && merger.accc_determination === MERGER_STATUS.APPROVED));
                const stands = [
                  determination && `${determination}${conditional ? ' with conditions' : ''}`,
                  appealSuffix,
                ].filter(Boolean).join(' · ');
                return (
                  <tr role="row" key={merger.merger_id} className="relative hover:bg-tribunal-appeal-dark/[0.08] transition-colors">
                    <MergerNameCell
                      merger={merger}
                      colorKey={DIGEST_COLOR_KEYS.TRIBUNAL_APPEAL}
                      mobileMeta={<span>Decided {appeal.concluded_date ? formatDateMedium(appeal.concluded_date) : 'N/A'}</span>}
                    />
                    <td role="cell" className="px-5 sm:px-6 py-4 whitespace-nowrap text-sm text-gray-600 hidden sm:table-cell">
                      {appeal.concluded_date ? formatDateMedium(appeal.concluded_date) : 'N/A'}
                    </td>
                    <td role="cell" className="px-5 sm:px-6 py-4 text-sm text-gray-600">
                      <div className="font-medium text-gray-900">
                        {APPEAL_OUTCOME_LABELS[appeal.outcome] || 'Appeal concluded'}
                      </div>
                      {(stands || appeal.tribunal_number) && (
                        <div className="text-xs text-gray-500 mt-0.5">
                          {[stands, appeal.tribunal_number].filter(Boolean).join(' · ')}
                        </div>
                      )}
                    </td>
                  </tr>
                );
              }}
            />
          )}

          {newMergers.length > 0 && (
            <DigestSection
              id="new-mergers"
              title="New mergers"
              colorKey={DIGEST_COLOR_KEYS.NEW_MERGER}
              mergers={newMergers}
              columns={['Merger', { label: 'Notification date', thClassName: 'hidden sm:table-cell' }, 'Summary']}
              renderRow={(merger) => (
                <tr role="row" key={merger.merger_id} className="relative hover:bg-new-merger-dark/[0.08] transition-colors">
                  <MergerNameCell
                    merger={merger}
                    colorKey={DIGEST_COLOR_KEYS.NEW_MERGER}
                    mobileMeta={
                      <span>
                        Notified {merger.effective_notification_datetime
                          ? formatDateMedium(merger.effective_notification_datetime)
                          : 'N/A'}
                      </span>
                    }
                  />
                  <td role="cell" className="px-5 sm:px-6 py-4 whitespace-nowrap text-sm text-gray-600 hidden sm:table-cell">
                    {merger.effective_notification_datetime
                      ? formatDateMedium(merger.effective_notification_datetime)
                      : 'N/A'}
                  </td>
                  <td role="cell" className="px-5 sm:px-6 py-4 text-sm text-gray-600">
                    <div role="article" aria-label="Merger summary" className="prose prose-sm max-w-none">
                      <ReactMarkdown>
                        {getFirstParagraph(merger.merger_description)}
                      </ReactMarkdown>
                    </div>
                  </td>
                </tr>
              )}
            />
          )}

          {clearedMergers.length > 0 && (
            <GroupedDeterminationSection
              id="mergers-approved"
              title="Mergers approved"
              colorKey={DIGEST_COLOR_KEYS.CLEARED}
              mergers={clearedMergers}
              matchValues={[MERGER_STATUS.APPROVED]}
              defaultDetermination={MERGER_STATUS.APPROVED}
              getDeterminationPdf={getDeterminationPdf}
              rowHoverClass="hover:bg-cleared-dark/[0.08]"
              groupHeaderBgClass="bg-cleared-pale/20"
            />
          )}

          {ceasedMergers.length > 0 && (
            <DigestSection
              id="mergers-ceased"
              title="Assessment ceased"
              colorKey={DIGEST_COLOR_KEYS.CEASED}
              mergers={ceasedMergers}
              columns={['Merger', { label: 'Date ceased', thClassName: 'hidden sm:table-cell' }, 'Stage']}
              renderRow={(merger) => (
                <tr role="row" key={merger.merger_id} className="relative hover:bg-ceased-dark/[0.08] transition-colors">
                  <MergerNameCell
                    merger={merger}
                    colorKey={DIGEST_COLOR_KEYS.CEASED}
                    mobileMeta={<span>Ceased {merger.ceased_date ? formatDateMedium(merger.ceased_date) : 'N/A'}</span>}
                  />
                  <td role="cell" className="px-5 sm:px-6 py-4 whitespace-nowrap text-sm text-gray-600 hidden sm:table-cell">
                    {merger.ceased_date ? formatDateMedium(merger.ceased_date) : 'N/A'}
                  </td>
                  <td role="cell" className="px-5 sm:px-6 py-4 whitespace-nowrap text-sm text-gray-600">
                    {merger.stage || 'N/A'}
                  </td>
                </tr>
              )}
            />
          )}

          {referredMergers.length > 0 && (
            <DigestSection
              id="mergers-referred"
              title="Mergers referred to phase 2"
              colorKey={DIGEST_COLOR_KEYS.PHASE_2_REFERRAL}
              mergers={referredMergers}
              columns={['Merger', { label: 'Referral date', thClassName: 'hidden sm:table-cell' }, 'Determination']}
              renderRow={(merger) => (
                <tr role="row" key={merger.merger_id} className="relative hover:bg-phase-2-referral-dark/[0.08] transition-colors">
                  <MergerNameCell
                    merger={merger}
                    colorKey={DIGEST_COLOR_KEYS.PHASE_2_REFERRAL}
                    mobileMeta={
                      <span>
                        Referred {merger.phase_1_determination_date ? formatDateMedium(merger.phase_1_determination_date) : 'N/A'}
                      </span>
                    }
                  />
                  <td role="cell" className="px-5 sm:px-6 py-4 whitespace-nowrap text-sm text-gray-600 hidden sm:table-cell">
                    {merger.phase_1_determination_date
                      ? formatDateMedium(merger.phase_1_determination_date)
                      : 'N/A'}
                  </td>
                  <DeterminationCell merger={merger} colorKey={DIGEST_COLOR_KEYS.PHASE_2_REFERRAL} defaultDetermination={MERGER_STATUS.REFERRED_TO_PHASE_2} getDeterminationPdf={getDeterminationPdf} />
                </tr>
              )}
            />
          )}

          {toPublicBenefitMergers.length > 0 && (
            <DigestSection
              id="mergers-to-public-benefit"
              title="Mergers moved to the public benefit phase"
              colorKey={DIGEST_COLOR_KEYS.PHASE_2}
              mergers={toPublicBenefitMergers}
              columns={['Merger', { label: 'Application date', thClassName: 'hidden sm:table-cell' }, 'Determination']}
              renderRow={(merger) => (
                <tr role="row" key={merger.merger_id} className="relative hover:bg-phase-2-dark/[0.08] transition-colors">
                  <MergerNameCell
                    merger={merger}
                    colorKey={DIGEST_COLOR_KEYS.PHASE_2}
                    mobileMeta={
                      <span>
                        Applied {merger.public_benefit_application_date ? formatDateMedium(merger.public_benefit_application_date) : 'N/A'}
                      </span>
                    }
                  />
                  <td role="cell" className="px-5 sm:px-6 py-4 whitespace-nowrap text-sm text-gray-600 hidden sm:table-cell">
                    {merger.public_benefit_application_date
                      ? formatDateMedium(merger.public_benefit_application_date)
                      : 'N/A'}
                  </td>
                  {/* The determination the application seeks to overturn: the
                      Phase 2 outcome, or a conditional Phase 1 clearance. */}
                  <td role="cell" className="px-5 sm:px-6 py-4 whitespace-nowrap text-sm text-gray-600">
                    {merger.phase_2_determination || merger.phase_1_determination || 'N/A'}
                  </td>
                </tr>
              )}
            />
          )}

          {declinedMergers.length > 0 && (
            <GroupedDeterminationSection
              id="mergers-declined"
              title="Mergers declined"
              colorKey={DIGEST_COLOR_KEYS.DECLINED}
              mergers={declinedMergers}
              matchValues={[MERGER_STATUS.NOT_APPROVED, MERGER_STATUS.DECLINED]}
              defaultDetermination={MERGER_STATUS.NOT_APPROVED}
              getDeterminationPdf={getDeterminationPdf}
              rowHoverClass="hover:bg-declined-dark/[0.08]"
              groupHeaderBgClass="bg-declined-pale/20"
            />
          )}

          {appealedMergers.length > 0 && (
            <DigestSection
              id="mergers-appealed"
              title="Appealed to tribunal"
              colorKey={DIGEST_COLOR_KEYS.TRIBUNAL_APPEAL}
              mergers={appealedMergers}
              columns={['Merger', { label: 'Filed', thClassName: 'hidden sm:table-cell' }, 'Appeal']}
              renderRow={(merger) => {
                const appeal = merger.appeal || {};
                return (
                  <tr role="row" key={merger.merger_id} className="relative hover:bg-tribunal-appeal-dark/[0.08] transition-colors">
                    <MergerNameCell
                      merger={merger}
                      colorKey={DIGEST_COLOR_KEYS.TRIBUNAL_APPEAL}
                      mobileMeta={<span>Filed {appeal.filed_date ? formatDateMedium(appeal.filed_date) : 'N/A'}</span>}
                    />
                    <td role="cell" className="px-5 sm:px-6 py-4 whitespace-nowrap text-sm text-gray-600 hidden sm:table-cell">
                      {appeal.filed_date ? formatDateMedium(appeal.filed_date) : 'N/A'}
                    </td>
                    <td role="cell" className="px-5 sm:px-6 py-4 text-sm text-gray-600">
                      <div>{APPEAL_TYPE_LABELS[appeal.appeal_type] || DEFAULT_APPEAL_LABEL}</div>
                      {(appeal.tribunal_number || appeal.appellant) && (
                        <div className="text-xs text-gray-500 mt-0.5">
                          {[
                            appeal.appellant ? `Lodged by ${appeal.appellant}` : null,
                            appeal.tribunal_number,
                          ].filter(Boolean).join(' · ')}
                        </div>
                      )}
                    </td>
                  </tr>
                );
              }}
            />
          )}

          {ongoingPhase1.length > 0 && (
            <DigestSection
              id="ongoing-phase-1"
              title="Ongoing - phase 1 - initial assessment"
              colorKey={DIGEST_COLOR_KEYS.PHASE_1}
              mergers={ongoingPhase1}
              columns={['Merger', { label: 'Notification date', thClassName: 'hidden sm:table-cell' }, { label: 'Determination due date', thClassName: 'hidden sm:table-cell' }, 'Summary']}
              renderRow={(merger) => (
                <tr role="row" key={merger.merger_id} className="relative hover:bg-phase-1-dark/[0.08] transition-colors">
                  <MergerNameCell
                    merger={merger}
                    colorKey={DIGEST_COLOR_KEYS.PHASE_1}
                    mobileMeta={
                      <>
                        <div>
                          Notified {merger.effective_notification_datetime
                            ? formatDateMedium(merger.effective_notification_datetime)
                            : 'N/A'}
                        </div>
                        <div>
                          Due {merger.end_of_determination_period
                            ? formatDateMedium(merger.end_of_determination_period)
                            : 'N/A'}
                        </div>
                      </>
                    }
                  />
                  <td role="cell" className="px-5 sm:px-6 py-4 whitespace-nowrap text-sm text-gray-600 hidden sm:table-cell">
                    {merger.effective_notification_datetime
                      ? formatDateMedium(merger.effective_notification_datetime)
                      : 'N/A'}
                  </td>
                  <td role="cell" className="px-5 sm:px-6 py-4 whitespace-nowrap text-sm text-gray-600 hidden sm:table-cell">
                    {merger.end_of_determination_period
                      ? formatDateMedium(merger.end_of_determination_period)
                      : 'N/A'}
                  </td>
                  <td role="cell" className="px-5 sm:px-6 py-4 text-sm text-gray-600">
                    <div role="article" aria-label="Merger summary" className="prose prose-sm max-w-none">
                      <ReactMarkdown>
                        {getFirstParagraph(merger.merger_description)}
                      </ReactMarkdown>
                    </div>
                  </td>
                </tr>
              )}
            />
          )}

          {/* The public benefit phase follows a Phase 2 determination and is
              laid out the same way, in the same colour. */}
          {[
            { id: 'ongoing-phase-2', title: 'Ongoing - phase 2 - detailed assessment', mergers: ongoingPhase2 },
            { id: 'ongoing-public-benefit', title: 'Ongoing - public benefit phase', mergers: ongoingPublicBenefit },
          ].filter(({ mergers }) => mergers.length > 0).map(({ id, title, mergers }) => (
            <DigestSection
              key={id}
              id={id}
              title={title}
              colorKey={DIGEST_COLOR_KEYS.PHASE_2}
              mergers={mergers}
              columns={['Merger', { label: 'Notification date', thClassName: 'hidden sm:table-cell' }, { label: 'Determination due date', thClassName: 'hidden sm:table-cell' }, 'Summary']}
              renderRow={(merger) => (
                <tr role="row" key={merger.merger_id} className="relative hover:bg-phase-2-dark/[0.08] transition-colors">
                  <MergerNameCell
                    merger={merger}
                    colorKey={DIGEST_COLOR_KEYS.PHASE_2}
                    mobileMeta={
                      <>
                        <div>
                          Notified {merger.effective_notification_datetime
                            ? formatDateMedium(merger.effective_notification_datetime)
                            : 'N/A'}
                        </div>
                        <div>
                          Due {merger.end_of_determination_period
                            ? formatDateMedium(merger.end_of_determination_period)
                            : 'N/A'}
                        </div>
                      </>
                    }
                  />
                  <td role="cell" className="px-5 sm:px-6 py-4 whitespace-nowrap text-sm text-gray-600 hidden sm:table-cell">
                    {merger.effective_notification_datetime
                      ? formatDateMedium(merger.effective_notification_datetime)
                      : 'N/A'}
                  </td>
                  <td role="cell" className="px-5 sm:px-6 py-4 whitespace-nowrap text-sm text-gray-600 hidden sm:table-cell">
                    {merger.end_of_determination_period
                      ? formatDateMedium(merger.end_of_determination_period)
                      : 'N/A'}
                  </td>
                  <td role="cell" className="px-5 sm:px-6 py-4 text-sm text-gray-600">
                    <div role="article" aria-label="Merger summary" className="prose prose-sm max-w-none">
                      <ReactMarkdown>
                        {getFirstParagraph(merger.merger_description)}
                      </ReactMarkdown>
                    </div>
                  </td>
                </tr>
              )}
            />
          ))}

          {ongoingAppeals.length > 0 && (
            <DigestSection
              id="ongoing-tribunal-appeals"
              title="Ongoing - tribunal appeals"
              colorKey={DIGEST_COLOR_KEYS.TRIBUNAL_APPEAL}
              mergers={ongoingAppeals}
              columns={['Merger', { label: 'Filed', thClassName: 'hidden sm:table-cell' }, { label: 'Hearing', thClassName: 'hidden sm:table-cell' }, 'Appeal']}
              renderRow={(merger) => {
                const appeal = merger.appeal || {};
                return (
                  <tr role="row" key={merger.merger_id} className="relative hover:bg-tribunal-appeal-dark/[0.08] transition-colors">
                    <MergerNameCell
                      merger={merger}
                      colorKey={DIGEST_COLOR_KEYS.TRIBUNAL_APPEAL}
                      mobileMeta={
                        <>
                          <div>Filed {appeal.filed_date ? formatDateMedium(appeal.filed_date) : 'N/A'}</div>
                          <div>Hearing {appeal.hearing_date ? formatDateMedium(appeal.hearing_date) : 'TBC'}</div>
                        </>
                      }
                    />
                    <td role="cell" className="px-5 sm:px-6 py-4 whitespace-nowrap text-sm text-gray-600 hidden sm:table-cell">
                      {appeal.filed_date ? formatDateMedium(appeal.filed_date) : 'N/A'}
                    </td>
                    <td role="cell" className="px-5 sm:px-6 py-4 whitespace-nowrap text-sm text-gray-600 hidden sm:table-cell">
                      {appeal.hearing_date ? formatDateMedium(appeal.hearing_date) : 'TBC'}
                    </td>
                    <td role="cell" className="px-5 sm:px-6 py-4 text-sm text-gray-600">
                      <div>{APPEAL_TYPE_LABELS[appeal.appeal_type] || DEFAULT_APPEAL_LABEL}</div>
                      {(appeal.tribunal_number || appeal.appellant) && (
                        <div className="text-xs text-gray-500 mt-0.5">
                          {[
                            appeal.appellant ? `Lodged by ${appeal.appellant}` : null,
                            appeal.tribunal_number,
                          ].filter(Boolean).join(' · ')}
                        </div>
                      )}
                    </td>
                  </tr>
                );
              }}
            />
          )}
        </div>
      </div>
    </>
  );
}

export default Digest;
