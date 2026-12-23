import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useParams } from 'react-router';
import { ArrowBackIcon, ArrowDownwardIcon, ArrowUpwardIcon, RedoIcon } from '../icons';
import ReactMarkdown from 'react-markdown';
import { format } from 'date-fns';
import { parseDateOnly } from '../utils/dates';
import ConfettiBurst from '../components/ConfettiBurst';
import ErrorMessage from '../components/ErrorMessage';
import LoadingSpinner from '../components/LoadingSpinner';
import MergedCard, { DeckLink } from '../components/MergedCard';
import { rightAnswers } from '../utils/quizAnswers';
import SEO from '../components/SEO';
import ShareButton from '../components/ShareButton';
import { useEntrance } from '../hooks/useEntrance';
import { useFetchData } from '../hooks/useFetchData';
import { useTracking } from '../context/TrackingContext';
import { mergedFetch } from '../utils/pageData';
import {
  MERGED_EVENTS,
  mergedAnswerEvent,
  mergedScoreEvent,
  mergedShareEvent,
  pingFeatureEvent,
} from '../utils/trackEvent';
import { STATIC_PAGE_META } from '../utils/pageMeta';

/**
 * Australia Merged — the year in review, at /merged.
 *
 * A deck of tonal cards the reader moves through, in the Android app's
 * Material 3 Expressive language. Everything it says comes from merged.json
 * (scripts/generate/static_data/outputs/merged.py): the page holds the
 * movement, the score and the one card the generator cannot write, and no
 * arithmetic at all.
 *
 * Two deliberate choices about how it moves. There is **no auto-advance**:
 * Wrapped's timed progress bars are a WCAG 2.2.1 failure and are also just
 * annoying when the thing on screen is a number you are reading. And the deck
 * is **one scrolling document** of sections, snapped rather than swapped, so
 * it still reads top to bottom with assistive technology, with the keyboard,
 * and with the scroll wheel, instead of only under a finger.
 */

const PAGE_META = STATIC_PAGE_META['/merged'];

/**
 * Where the reader is: the card filling most of the viewport.
 *
 * The deck scrolls the document rather than a container of its own — the page
 * is inside App's `min-h-screen flex flex-col`, between the navbar and the
 * footer, and a nested scroller would have to fight that. `.merged-snap` on
 * <html> (index.css) is what makes the document snap, for as long as this
 * page is mounted.
 */
function useCurrentCard(count) {
  const { card: param } = useParams();
  // The card in the URL is 1-based, as a reader counts them.
  const opened = useMemo(() => {
    const n = Number.parseInt(param ?? '1', 10);
    return Number.isFinite(n) && n > 0 ? n - 1 : 0;
  }, [param]);

  const [current, setCurrent] = useState(opened);
  const deck = useRef(null);
  // Until the deck has scrolled to the card the URL named, the observer is
  // reporting the top of the page rather than where the reader asked to be,
  // and the URL must not be rewritten from it.
  const landed = useRef(opened === 0);

  // Only once there is a deck to snap through. The teaser shown before the
  // deck is published is one card and no scroll, and card-to-card snapping on
  // it would be a deck behaviour on a page that is not one.
  useEffect(() => {
    if (!count) return undefined;
    const root = document.documentElement;
    root.classList.add('merged-snap');
    return () => root.classList.remove('merged-snap');
  }, [count]);

  // A link straight to a card lands on it, once the deck has rendered.
  useEffect(() => {
    if (landed.current || !count) return undefined;
    const section = deck.current?.querySelectorAll('[data-card]')[opened];
    if (!section) {
      landed.current = true;
      return undefined;
    }
    section.scrollIntoView();
    // The smooth scroll is still running; believe the observer again once it
    // has arrived.
    const timer = setTimeout(() => {
      landed.current = true;
    }, 600);
    return () => clearTimeout(timer);
  }, [count, opened]);

  // The card in the URL reflects where the reader has scrolled to, so it is
  // written with history.replaceState rather than a router navigation. Going
  // through the router would be a pathname change, which ScrollToTop answers
  // by scrolling to the top — which moves the reader to the card before,
  // which rewrites the URL again, all the way back to the first card.
  //
  // replaceState and not pushState for the ordinary reason: Back should leave
  // the deck, not walk up through twenty-three of its cards.
  useEffect(() => {
    if (!landed.current) return;
    const here = window.location.pathname;
    // Gone to a merger's page: not ours to rewrite any more.
    if (here !== '/merged' && !here.startsWith('/merged/')) return;
    const path = current === 0 ? '/merged' : `/merged/${current + 1}`;
    if (here !== path) window.history.replaceState(window.history.state, '', path);
  }, [current]);

  useEffect(() => {
    const root = deck.current;
    if (!root || typeof IntersectionObserver === 'undefined') return undefined;
    const sections = Array.from(root.querySelectorAll('[data-card]'));
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting && entry.intersectionRatio > 0.55) {
            setCurrent(sections.indexOf(entry.target));
          }
        });
      },
      { threshold: [0.55] },
    );
    sections.forEach((section) => observer.observe(section));
    return () => observer.disconnect();
  }, [count]);

  const go = useCallback(
    (index) => {
      const root = deck.current;
      if (!root) return;
      const target = Math.max(0, Math.min(count - 1, index));
      landed.current = true;
      root.querySelectorAll('[data-card]')[target]?.scrollIntoView({ block: 'start' });
      setCurrent(target);
    },
    [count],
  );

  return { current, go, deck };
}

/**
 * The reader's own year, from the follows this browser already holds.
 *
 * The only card the generator cannot write, because its figures never leave
 * the device: merged.json supplies the wording with `{followed}` and
 * `{industries}` left in it, and this fills them.
 */
/**
 * The closing card's one figure: the reader's own score, which no generated
 * card can carry. It stands at 0 before anything is answered rather than
 * hiding, so the card is never a heading over empty space, and the matching
 * line appears underneath only once every question has been answered.
 */
// Where this browser remembers what the reader answered. Per-viewer and
// losable by design: a cleared history or a private window starts the deck
// fresh, which is the right failure. Every read and write is guarded, because
// the accessor itself throws where site data is blocked.
const ANSWERS_KEY = 'merged_quiz_answers';

function readAnswers() {
  try {
    const raw = localStorage.getItem(ANSWERS_KEY);
    const parsed = raw ? JSON.parse(raw) : null;
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {};
  } catch {
    return {};
  }
}

function writeAnswers(answers) {
  try {
    if (Object.keys(answers).length) localStorage.setItem(ANSWERS_KEY, JSON.stringify(answers));
    else localStorage.removeItem(ANSWERS_KEY);
  } catch {
    // Nothing to do: the deck plays the same, it just forgets.
  }
}

/**
 * The stored answers that still mean something.
 *
 * The deck is regenerated several times a day, so a stored answer can name a
 * card that no longer exists or an option that has moved. Either would score
 * a question the reader never saw, so both are dropped.
 */
function usableAnswers(stored, cards) {
  const out = {};
  for (const card of cards) {
    const picked = stored[card.id];
    if (picked == null || card.kind !== 'quiz') continue;
    if ((card.options || []).some((option) => option.key === picked)) out[card.id] = picked;
  }
  return out;
}

function ScoreTile({ label, score, total, line }) {
  // A perfect score pops its confetti once the tile is in view, not when the
  // last answer lands fourteen cards up the page.
  const [ref, entered] = useEntrance();
  if (!total) return null;
  return (
    <div className="mb-4">
      <div
        ref={ref}
        className="relative inline-flex min-w-0 flex-col rounded-m3-md bg-[color-mix(in_srgb,currentColor_9%,transparent)] px-5 py-3.5"
      >
        {entered && score === total && <ConfettiBurst scale={1.8} />}
        <span className="text-xs font-semibold uppercase tracking-wide opacity-80">{label}</span>
        <span
          role="img"
          aria-label={`${score} out of ${total}`}
          className="text-4xl font-extrabold leading-tight tracking-tight tabular-nums sm:text-5xl"
        >
          {score} / {total}
        </span>
      </div>
      {line && (
        <p className="mt-3 max-w-prose text-lg font-medium">
          <ReactMarkdown components={PROSE_LINK}>{line}</ReactMarkdown>
        </p>
      )}
    </div>
  );
}

/**
 * The two lines the page writes rather than the generator — the score and the
 * reader's own card — both point somewhere, so both render as markdown rather
 * than as text. Their links are in-app, and both cards are a deep fill, so a
 * link takes the colour of the ink around it.
 */
const PROSE_LINK = {
  p: ({ children }) => <>{children}</>,
  a: ({ href, children }) => (
    <DeckLink
      href={href}
      className="underline decoration-current/40 underline-offset-2 hover:decoration-current"
    >
      {children}
    </DeckLink>
  ),
};

/**
 * What /merged is until the deck is published (`LIVE` in outputs/merged.py).
 *
 * One card, drawn by the deck's own component from the copy the generator
 * sends instead of the deck, so the teaser is a card of the deck rather than
 * a second thing to keep looking like one. Nothing else: no snap, no rail,
 * no toolbar, since there is nowhere to go.
 */
function ComingSoon({ card }) {
  return (
    <div className="-mt-16 bg-m3-surface-container-low pt-16 text-m3-on-surface">
      <MergedCard
        card={card}
        after={
          <Link
            to="/"
            className="inline-flex items-center gap-2.5 text-sm font-semibold text-m3-on-surface-variant hover:text-m3-on-surface"
          >
            <ArrowBackIcon aria-hidden="true" />
            Back to the dashboard
          </Link>
        }
      />
    </div>
  );
}

/**
 * The nudge under the first card: a deck of 20 looks like one page until
 * something says otherwise.
 *
 * A touch reader swipes and a desktop reader has a keyboard, so each is told
 * the thing that applies to them, with the arrow centred under the words and
 * nudging the way that reader moves: up with the finger on touch, down with
 * the scroll or the key on a desktop. `motion-reduce` stops the nudge.
 */
function NudgeArrow({ coarse }) {
  const Arrow = coarse ? ArrowUpwardIcon : ArrowDownwardIcon;
  return (
    <Arrow
      aria-hidden="true"
      className={`${coarse ? 'animate-m3-nudge-up' : 'animate-m3-nudge-down'} motion-reduce:animate-none`}
    />
  );
}

function StartHint({ coarse, asAt }) {
  // While the year is still running, say where the figures stop, so a reader
  // in late December doesn't take a frozen deck for the whole year.
  const dataTo = asAt ? format(parseDateOnly(asAt), 'd MMMM') : null;
  return (
    <p className="mt-7 inline-flex flex-col items-center gap-2 text-sm font-semibold text-m3-on-surface-variant">
      {dataTo ? <span>Data to {dataTo}</span> : null}
      {coarse ? 'Swipe up to begin' : 'Scroll, or press the down arrow'}
      <NudgeArrow coarse={coarse} />
    </p>
  );
}

/**
 * How long a reader can sit on a card before the arrow comes back to say
 * there is more. Long enough to read a card with a reveal on it without
 * being hurried, short enough to catch someone who has stopped because they
 * don't know the deck goes on.
 */
const IDLE_HINT_MS = 8000;

/**
 * The arrow alone, under a card the reader has stayed on for IDLE_HINT_MS.
 * Its line is always there, invisible until then, so fading in never moves
 * the card; it is decorative, since the toolbar's buttons and the keys are
 * the real way on.
 */
function IdleHint({ coarse, shown }) {
  return (
    <div
      aria-hidden="true"
      data-idle-hint={shown ? 'shown' : 'hidden'}
      className={`mt-1 flex h-5 justify-center text-m3-on-surface-variant transition-opacity duration-700 ease-m3-emphasized motion-reduce:transition-none ${
        shown ? 'opacity-100' : 'opacity-0'
      }`}
    >
      {shown && <NudgeArrow coarse={coarse} />}
    </div>
  );
}

/** "Retail, Mining and 18 others" — a follow list that stays a sentence. */
function industryNames(list) {
  const names = list.map((industry) => industry.name || industry.code);
  if (names.length <= 3) return names.join(', ');
  // Past a handful the names stop being information and start being a wall,
  // so only the first two are read out and the rest are counted.
  const rest = names.length - 2;
  return `${names.slice(0, 2).join(', ')} and ${rest} others`;
}

function YourYear({ card }) {
  const { trackedMergerIds, trackedIndustries } = useTracking();
  const followed = trackedMergerIds?.length || 0;
  const industries = trackedIndustries?.length || 0;
  const heading = followed
    ? card.heading.replace('{followed}', `${followed} ${followed === 1 ? 'matter' : 'matters'}`)
    : card.empty_heading;
  const lines = followed ? card.body || [] : [card.empty_body];

  return (
    <>
      <h2 id="merged-your-year" className="mb-3 text-2xl font-bold leading-tight tracking-tight sm:text-3xl">
        {heading}
      </h2>
      {lines.map((line) => (
        <p key={line} className="mb-3 text-lg font-medium">
          <ReactMarkdown components={PROSE_LINK}>{line}</ReactMarkdown>
        </p>
      ))}
      {followed > 0 && industries > 0 && card.industries_line && (
        <p className="mb-3">
          {card.industries_line
            .replace('{industries}', `${industries} ${industries === 1 ? 'industry' : 'industries'}`)
            .replace('{names}', industryNames(trackedIndustries))}
        </p>
      )}
    </>
  );
}

const PILL_BUTTON =
  'inline-flex items-center gap-2.5 rounded-m3-lg px-6 py-4 text-base font-bold ' +
  'transition-[border-radius] duration-[350ms] ease-m3-emphasized active:rounded-full ' +
  'motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-2 ' +
  'focus-visible:ring-current focus-visible:ring-offset-2';

export default function Merged() {
  const [cacheKey, url] = mergedFetch();
  const { data, loading, error } = useFetchData(url, { cacheKey });
  const [answers, setAnswers] = useState(readAnswers);
  // Decided once, as useEntrance does: a pointer does not change mid-visit,
  // and reading it in an effect would re-render the whole deck to learn it.
  const [coarse] = useState(
    () => typeof window !== 'undefined' && !!window.matchMedia?.('(pointer: coarse)').matches,
  );

  const cards = useMemo(() => data?.cards || [], [data]);
  const { current, go, deck } = useCurrentCard(cards.length);

  const quizzes = useMemo(() => cards.filter((card) => card.kind === 'quiz'), [cards]);
  // What the reader answered, minus anything a regenerated deck has moved on
  // from. Scoring and the count both read this rather than the raw store.
  const picked = useMemo(() => usableAnswers(answers, cards), [answers, cards]);
  const score = useMemo(
    () => quizzes.filter((card) => rightAnswers(card).includes(picked[card.id])).length,
    [quizzes, picked],
  );

  // The question answered in this visit, most recently: its reveal is the
  // one that celebrates. Restored answers just show.
  const [fresh, setFresh] = useState(null);

  const answer = (id, key) => {
    setFresh(id);
    const next = { ...answers, [id]: key };
    setAnswers(next);
    writeAnswers(next);

    // Anonymous, aggregate counts (utils/trackEvent.js): this pick, and the
    // score once this pick is the one that finishes the quiz. Restored
    // answers never come through here, so a return visit counts nothing.
    pingFeatureEvent(mergedAnswerEvent(id, key));
    const before = usableAnswers(answers, cards);
    const after = usableAnswers(next, cards);
    const finished = (set) => quizzes.every((card) => set[card.id] != null);
    if (quizzes.length && finished(after) && !finished(before)) {
      const final = quizzes.filter((card) => rightAnswers(card).includes(after[card.id])).length;
      pingFeatureEvent(mergedScoreEvent(final, quizzes.length));
    }
  };

  const startAgain = () => {
    setAnswers({});
    writeAnswers({});
    go(0);
  };

  // The arrow comes back under a card the reader has stayed on: reset on
  // every move and every answer (a fresh reveal is something to read).
  // The timer records *which* moment went idle — this card, these answers —
  // so a move or an answer makes it stale by itself, with nothing to reset.
  const moment = `${current}|${JSON.stringify(answers)}`;
  const [idleAt, setIdleAt] = useState(null);
  useEffect(() => {
    const timer = setTimeout(() => setIdleAt(moment), IDLE_HINT_MS);
    return () => clearTimeout(timer);
  }, [moment]);
  const idle = idleAt === moment;

  // How far readers get, counted once each per visit: the deck opened, moved
  // past its first card, reached its last.
  const counted = useRef(new Set());
  const live = !!data && !(data.live === false && data.coming_soon) && cards.length > 0;
  useEffect(() => {
    if (!live) return;
    const once = (event) => {
      if (counted.current.has(event)) return;
      counted.current.add(event);
      pingFeatureEvent(event);
    };
    once(MERGED_EVENTS.OPEN);
    if (current > 0) once(MERGED_EVENTS.START);
    if (current === cards.length - 1) once(MERGED_EVENTS.COMPLETE);
  }, [live, current, cards.length]);

  useEffect(() => {
    function onKey(event) {
      // Alt+Left is the browser's Back, Cmd+Down its end of page.
      if (event.altKey || event.ctrlKey || event.metaKey) return;
      const target = event.target;
      if (
        target instanceof HTMLButtonElement
        || target instanceof HTMLInputElement
        || target instanceof HTMLTextAreaElement
        || target instanceof HTMLSelectElement
        || target?.isContentEditable
        || target?.closest?.('[role="dialog"]')
        // A press on a modal's plain text leaves focus on the body.
        || document.querySelector('[aria-modal="true"]')
      ) return;
      const forward = ['ArrowRight', 'ArrowDown', 'PageDown'];
      const back = ['ArrowLeft', 'ArrowUp', 'PageUp'];
      if (forward.includes(event.key)) {
        event.preventDefault();
        go(current + 1);
      } else if (back.includes(event.key)) {
        event.preventDefault();
        go(current - 1);
      }
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [current, go]);

  if (loading) return <LoadingSpinner />;
  if (error) return <ErrorMessage error={error} />;
  // Not published yet: the generator sends the teaser in the deck's place,
  // and sends no facts, cards or answers with it.
  if (data.live === false && data.coming_soon) {
    return (
      <>
        <SEO
          title={PAGE_META.title}
          description={PAGE_META.description}
          url="/merged"
          image={PAGE_META.image}
          imageAlt={PAGE_META.imageAlt}
        />
        <ComingSoon card={data.coming_soon} />
      </>
    );
  }
  if (!cards.length) return <ErrorMessage error={new Error('No year in review to show yet.')} />;

  // Counted off the deck's own quiz cards rather than off the stored keys,
  // which can hold answers to questions this deck no longer asks.
  const total = quizzes.length;
  const shareText = (data.share_text || '')
    .replace('{matters}', data.facts?.volume?.matters ?? '')
    .replace('{refused}', data.facts?.outcomes?.refused?.length ?? '')
    .replace('{score}', score)
    .replace('{total}', total)
    .replace('{year}', data.year);
  // shareTargets() appends the URL itself, so the post text is everything
  // above it.
  const sharePost = shareText.split('\n').slice(0, -1).join('\n');

  return (
    <>
      <SEO
        title={PAGE_META.title}
        description={PAGE_META.description}
        url="/merged"
        image={PAGE_META.image}
        imageAlt={PAGE_META.imageAlt}
      />

      {/* The whole deck is one h1; each card carries its own h2. */}
      <h1 className="sr-only">{`Australia Merged: the ${data.year} year in review`}</h1>

      {/* The progress rail carries its own band from the very top, because the
          navbar above it hides itself on a downward scroll: anchored at top-16
          instead, the strip it left behind would show the previous card
          sliding past. The navbar sits at z-50 and covers this while it is
          there. */}
      <div
        className="fixed inset-x-0 top-0 z-20 flex gap-1 bg-gradient-to-b from-m3-surface-container-low from-80% to-transparent px-4 pb-4 pt-[4.25rem] sm:px-6"
        role="tablist"
        aria-label="Cards"
      >
        {cards.map((card, index) => (
          <button
            key={card.id}
            type="button"
            role="tab"
            aria-selected={index === current}
            aria-label={`Card ${index + 1} of ${cards.length}`}
            onClick={() => go(index)}
            className={`min-w-0 flex-1 rounded-sm transition-[background-color,height] duration-300 ease-m3-emphasized motion-reduce:transition-none ${
              index === current
                ? 'h-1.5 bg-m3-primary'
                : index < current
                  ? 'h-1 bg-[#335145]/[0.55]'
                  : 'h-1 bg-[#2b3530]/[0.18]'
            }`}
          />
        ))}
      </div>

      <div ref={deck} className="-mt-16 bg-m3-surface-container-low pt-16 text-m3-on-surface">
        {cards.map((card, index) => (
          <MergedCard
            key={card.id}
            card={card}
            year={data.year}
            answer={picked[card.id]}
            onAnswer={(key) => answer(card.id, key)}
            fresh={fresh === card.id}
            slot={
              card.kind === 'personal' ? (
                <YourYear card={card} />
              ) : card.kind === 'closing' ? (
                <>
                  <ScoreTile
                    label={card.score_label}
                    score={score}
                    total={total}
                    // From the start, answered or not: a question skipped is
                    // a question not got right, so there is nothing to wait
                    // for before the line can be read.
                    line={data.score_lines?.[String(score)]}
                  />
                  {/* One button, not two: copying the result is the first
                      item in the site's own share menu, beside LinkedIn,
                      Bluesky and email — or the phone's share sheet, which
                      offers its own copy. It wears the deck's pill rather
                      than the header pill every other page shares from. */}
                  <ShareButton
                    path="/merged"
                    title={sharePost}
                    onDark
                    label={card.share_label}
                    className={`${PILL_BUTTON} mt-2 bg-m3-surface-container-lowest text-m3-on-surface`}
                    copy={{ text: shareText, label: card.copy_label, done: 'Copied' }}
                    copyOnOpen
                    onShare={(method) => pingFeatureEvent(mergedShareEvent(method))}
                  />
                </>
              ) : null
            }
            after={
              card.kind === 'opening' ? (
                // Only while they are still on it: once the deck has moved,
                // the reader has worked out how it goes.
                current === 0 ? <StartHint coarse={coarse} asAt={data.complete ? null : data.as_at} /> : null
              ) : card.kind === 'closing' ? (
                <button
                  type="button"
                  onClick={startAgain}
                  className={`${PILL_BUTTON} mt-6 border border-current/25 bg-transparent text-m3-on-surface`}
                >
                  <RedoIcon aria-hidden="true" />
                  Start again
                </button>
              ) : (
                // Not on a question still waiting for its answer: there the
                // thing to do is answer, not move on.
                <IdleHint
                  coarse={coarse}
                  shown={
                    idle &&
                    index === current &&
                    !(card.kind === 'quiz' && picked[card.id] == null)
                  }
                />
              )
            }
          />
        ))}
      </div>

      {/* The app's floating toolbar: where you are, and the way out of here.
          It floats above the phone bottom navigation bar (--bottom-bar, set
          by Navbar), as FeedbackPopup does, or the bar covers it. */}
      <div className="fixed bottom-[calc(var(--bottom-bar,0px)+1rem)] left-1/2 z-20 flex -translate-x-1/2 items-center gap-1 rounded-full bg-m3-surface-container-highest p-1.5 shadow-card-hover">
        <button
          type="button"
          onClick={() => go(current - 1)}
          disabled={current === 0}
          aria-label="Previous card"
          className="grid h-10 w-10 place-items-center rounded-full text-m3-on-surface transition-[border-radius] duration-300 ease-m3-emphasized hover:bg-[#2b3530]/[0.09] active:rounded-m3-sm disabled:opacity-35 motion-reduce:transition-none"
        >
          <ArrowUpwardIcon aria-hidden="true" />
        </button>
        <span
          // Keyed on the score, so each point remounts it and it bumps.
          key={score}
          role="img"
          aria-label={`Score: ${score} of ${total}`}
          className={`grid h-10 place-items-center rounded-full bg-m3-primary-container px-4 text-sm font-bold tabular-nums text-m3-on-primary-container ${
            score > 0 ? 'animate-m3-bump motion-reduce:animate-none' : ''
          }`}
        >
          {`${score} / ${total}`}
        </span>
        <button
          type="button"
          onClick={() => go(current + 1)}
          disabled={current === cards.length - 1}
          aria-label="Next card"
          className="grid h-10 w-10 place-items-center rounded-full text-m3-on-surface transition-[border-radius] duration-300 ease-m3-emphasized hover:bg-[#2b3530]/[0.09] active:rounded-m3-sm disabled:opacity-35 motion-reduce:transition-none"
        >
          <ArrowDownwardIcon aria-hidden="true" />
        </button>
      </div>
    </>
  );
}
