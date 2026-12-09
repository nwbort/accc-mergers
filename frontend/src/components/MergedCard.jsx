import ReactMarkdown from 'react-markdown';
import ConfettiBurst from './ConfettiBurst';
import MergedGlyph from './MergedGlyph';
import ShapeConfetti from './ShapeConfetti';
import { outcomeShape, shapeClipPath } from '../utils/materialShapes';
import { sheetTone } from '../constants/mergedTones';
import { useCountUp, useEntrance, useRailFill } from '../hooks/useEntrance';
import { formatDateMedium } from '../utils/dates';
import { rightAnswers } from '../utils/quizAnswers';

/**
 * One card of the Australia Merged deck.
 *
 * Every card is a tonal sheet on the Material 3 shape scale's hero radius,
 * rendered from whatever `merged.json` says it is. The component holds no
 * figures and no sentences: the generator
 * (scripts/generate/static_data/outputs/merged.py) writes both, so the page
 * and the data can never disagree. Adding a card is a change there, not here;
 * only a *new kind* of card needs a branch below.
 */

/**
 * Every link in the deck opens in a new tab, the ones to this site included.
 *
 * A reader is partway through: a quiz half answered, a score counted up,
 * fourteen cards of scrolling behind them. None of that is in the URL — the
 * answers are component state and the card number is written with
 * replaceState — so leaving the deck spends it and Back does not bring it
 * home. The matter opens beside the deck instead.
 */
export function DeckLink({ href, className = '', children }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className={className}>
      {children}
      <span className="sr-only"> (opens in a new tab)</span>
    </a>
  );
}

/**
 * Markdown inline, so `**bold**` in a generated sentence stays one line, and
 * a matter named in that sentence is a link to its page. The generator writes
 * those as plain markdown links to /mergers/{id}.
 */
const INLINE = {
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

function Prose({ children, className = '' }) {
  return (
    <p className={className}>
      <ReactMarkdown components={INLINE}>{children}</ReactMarkdown>
    </p>
  );
}

function Eyebrow({ card }) {
  if (!card.eyebrow && !card.glyph) return null;
  return (
    <p className="mb-4 flex items-center gap-3 text-sm font-semibold opacity-80">
      {card.glyph && <MergedGlyph status={card.glyph} size={36} decorative />}
      <span>{card.eyebrow}</span>
    </p>
  );
}

function Stat({ card }) {
  // Hooks run before the early return, so the card without a figure still
  // calls them; `target` is 0 there and nothing is rendered.
  const target = typeof card.stat === 'number' ? card.stat : 0;
  // Count to the figure's own precision: 99.7 counts in tenths, 896 in whole
  // matters. tabular-nums keeps the digits from jittering on the way up.
  const decimals = String(card.stat ?? '').split('.')[1]?.length ?? 0;
  const [ref, shown] = useCountUp(target);

  if (card.stat === undefined || card.stat === null) return null;
  return (
    <span
      ref={ref}
      className="mb-1 block text-[clamp(3rem,16vw,6rem)] font-extrabold leading-[0.88] tracking-[-0.04em] tabular-nums"
    >
      {shown.toFixed(decimals)}
      {card.stat_suffix}
    </span>
  );
}

function Figures({ figures }) {
  if (!figures?.length) return null;
  // Two figures are a comparison and read across: the number on the left,
  // what it measures on the right. Three or more are a row of tiles, where
  // the same layout would leave each one too narrow to say anything.
  const across = figures.length <= 2;
  return (
    <div className={`my-4 flex gap-2.5 ${across ? 'flex-col' : 'flex-wrap'}`}>
      {figures.map((figure) => (
        <div
          key={figure.label}
          className={`min-w-0 rounded-m3-md bg-[color-mix(in_srgb,currentColor_9%,transparent)] px-4 py-3 ${
            across ? 'flex items-baseline justify-between gap-4' : ''
          }`}
        >
          <span className="block flex-shrink-0 text-2xl font-bold leading-tight tracking-tight tabular-nums sm:text-3xl">
            {figure.value}
            {figure.suffix}
          </span>
          <span className={`block text-xs font-semibold opacity-80 ${across ? 'text-right' : ''}`}>
            {figure.label}
          </span>
        </div>
      ))}
    </div>
  );
}

function Body({ card }) {
  return (
    <>
      {card.lede && <Prose className="mb-3 text-lg font-medium sm:text-xl">{card.lede}</Prose>}
      {(card.body || []).map((paragraph) => (
        <Prose key={paragraph} className="mb-3 max-w-prose last:mb-0">
          {paragraph}
        </Prose>
      ))}
      {/* `lede` sets a card up and `coda` closes it — "Almost.", "An
          extension is the tell." Same treatment, opposite ends of the body,
          and the generator picks which one a line is. */}
      {card.coda && (
        <Prose className="mt-4 text-lg font-medium sm:text-xl">
          {card.coda_merger_id ? `[${card.coda}](/mergers/${card.coda_merger_id})` : card.coda}
        </Prose>
      )}
      {card.note && (
        <p className="mt-4 max-w-prose text-xs leading-relaxed opacity-75">{card.note}</p>
      )}
    </>
  );
}

/** A matter's name, linked to its page where the card names the matter. */
function MergerLink({ id, children }) {
  if (!id) return children;
  return (
    <DeckLink
      href={`/mergers/${id}`}
      className="decoration-current/40 underline-offset-4 hover:underline"
    >
      {children}
    </DeckLink>
  );
}

function Rows({ rows }) {
  if (!rows?.length) return null;
  return (
    <ul className="my-3 flex list-none flex-col gap-2.5 p-0">
      {rows.map((row) => (
        <li key={row.text} className="flex min-w-0 items-center gap-3">
          <MergedGlyph status={row.glyph} size={28} decorative />
          <span className="min-w-0">
            <ReactMarkdown components={INLINE}>{row.text}</ReactMarkdown>
          </span>
        </li>
      ))}
    </ul>
  );
}

/** "09 Nov – 19 Nov 2026": a hearing that sits over several days, said once. */
function dateRange(start, end) {
  const from = formatDateMedium(start);
  const to = formatDateMedium(end);
  const year = to.slice(-4);
  return `${from.endsWith(year) ? from.slice(0, -5) : from} – ${to}`;
}

function Timeline({ entries }) {
  const dated = (entries || []).filter((entry) => entry.date);
  if (!dated.length) return null;
  return (
    // The grid is the list, not each row: with a grid per row every date
    // column sized itself, and a nine-day hearing's range pushed its own row
    // out of line with the rest.
    <ol className="my-3 grid list-none grid-cols-[max-content_1fr] gap-x-3 gap-y-2 p-0">
      {dated.map((entry) => (
        <li key={entry.label} className="col-span-2 grid grid-cols-subgrid items-baseline">
          <span className="whitespace-nowrap text-xs font-semibold tabular-nums opacity-70">
            {entry.end_date ? dateRange(entry.date, entry.end_date) : formatDateMedium(entry.date)}
          </span>
          <span className="min-w-0">
            <ReactMarkdown components={INLINE}>{entry.label}</ReactMarkdown>
          </span>
        </li>
      ))}
    </ol>
  );
}

/**
 * A row of bars with a data table beside it. A canvas would buy nothing at
 * this size — eleven months, seven weekdays — so these are plain elements
 * paired with an `sr-only` table, the same pairing the site's real charts use
 * (docs/accessibility.md).
 *
 * Each bar is `{key, label, value, extra, row, fill}`: `row` is how the table
 * names it, `fill` the class it wears where it isn't the ordinary one, and
 * `extra` an estimate stacked on top of the count in a paler shade of the
 * same colour — part of the bar's height, never part of its number.
 */
function Bars({ bars, caption, unit, height = 'h-44' }) {
  const [ref, entered] = useEntrance();
  if (!bars?.length) return null;
  const peak = Math.max(...bars.map((bar) => bar.value + (bar.extra || 0)));
  const grown = (value) =>
    // Drawn at nothing until the chart is in view, so the CSS transition has
    // somewhere to grow from. `entered` is true from the first render
    // wherever the animation won't run, so the bars are never left flat. A
    // real but tiny value keeps a sliver rather than vanishing — the exact
    // count is in the table, which is where the precision lives.
    entered && value > 0 ? `max(2px, ${(value / peak) * 100}%)` : '0%';
  const grow = 'transition-[height] duration-700 ease-m3-spring motion-reduce:transition-none';
  return (
    <>
      <div ref={ref} className={`my-4 flex items-end gap-1 ${height}`} aria-hidden="true">
        {bars.map((bar) => (
          <div key={bar.key} className="flex h-full min-w-0 flex-1 flex-col justify-end gap-1.5">
            {/* The stack's own column, so the label below keeps its height. */}
            <div className="flex min-h-0 flex-1 flex-col justify-end">
              {bar.extra > 0 && (
                <div
                  data-part="estimate"
                  className={`rounded-t-m3-xs bg-m3-primary/35 ${grow}`}
                  style={{ height: grown(bar.extra) }}
                />
              )}
              <div
                className={`${bar.extra > 0 ? '' : 'rounded-t-m3-xs'} ${grow} ${bar.fill || 'bg-m3-primary'}`}
                style={{ height: grown(bar.value) }}
              />
            </div>
            <div className="text-center text-[0.6875rem] font-semibold opacity-70">{bar.label}</div>
          </div>
        ))}
      </div>
      <div className="sr-only">
        <table>
          <caption>{caption}</caption>
          <thead>
            <tr>
              <th scope="col">{unit}</th>
              <th scope="col">Matters</th>
            </tr>
          </thead>
          <tbody>
            {bars.map((bar) => (
              <tr key={bar.key}>
                <th scope="row">{bar.row}</th>
                <td>{bar.cell ?? bar.value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

// Stripes of #335145, solid and at 35%.
const PARTIAL_FILL =
  'bg-[repeating-linear-gradient(135deg,#335145_0_5px,rgb(51_81_69/0.35)_5px_10px)]';

/** The year's inflow, month by month. */
function Months({ months, year }) {
  return (
    <Bars
      caption={`Matters filed per month, ${year}`}
      unit="Month"
      bars={(months || []).map((month) => ({
        key: month.month,
        label: month.label,
        value: month.count,
        // Waivers filed but not yet decided, estimated: shaded on top of the
        // solid count, so the latest months don't read as a slump that is
        // only the ACCC's in-tray.
        extra: month.estimated || 0,
        row: `${month.name} ${year}`,
        cell:
          `${month.count}` +
          (month.estimated ? `, plus about ${month.estimated} waivers not yet decided` : '') +
          (month.partial ? ' (month incomplete)' : ''),
        // Hatched, not just short: the month is still running, and a short
        // bar would read as a collapse in filings. A month with an estimate
        // on top has already said that, solid and shaded, so it stays solid.
        fill: month.partial && !month.estimated ? PARTIAL_FILL : undefined,
      }))}
    />
  );
}

/**
 * The week the busiest day sits in. One record day means little without an
 * ordinary one beside it — and the weekend bars are slivers on purpose,
 * because that is the finding.
 */
function Weekdays({ weekdays, year, fill }) {
  return (
    <Bars
      height="h-28"
      caption={`Matters filed by day of the week, ${year}`}
      unit="Day"
      bars={(weekdays || []).map((day) => ({
        key: day.day,
        label: day.short,
        value: day.count,
        row: day.day,
        // The chart answers the question above it, so it is drawn in the
        // colour that marked the answer rather than the deck's default.
        fill: day.weekend ? 'bg-m3-outline' : fill,
      }))}
    />
  );
}

/**
 * A ranking as horizontal bars, each one drawing after the one above it.
 *
 * The stagger is the point: four bars arriving together is a chart, four
 * arriving in order is a countdown, and the order is what the card is about.
 * Lengths are relative to the longest, so the leader fills the width and the
 * rest are read against it.
 */
function Ranking({ ranking, unit, caption }) {
  const [ref, entered] = useEntrance();
  if (!ranking?.length) return null;
  const peak = Math.max(...ranking.map((row) => row.value));
  return (
    <>
      <ol ref={ref} className="my-4 flex list-none flex-col gap-3 p-0" aria-hidden="true">
        {ranking.map((row, index) => (
          <li key={row.label} className="min-w-0">
            <div className="mb-1 flex items-baseline justify-between gap-3 text-sm font-semibold">
              <span className="min-w-0 truncate">{row.label}</span>
              <span className="flex-shrink-0 tabular-nums">{row.value}</span>
            </div>
            <div className="h-2.5 overflow-hidden rounded-full bg-[color-mix(in_srgb,currentColor_12%,transparent)]">
              <div
                className="h-full rounded-full bg-m3-primary transition-[width] duration-500 ease-m3-emphasized motion-reduce:transition-none"
                style={{
                  width: entered ? `${(row.value / peak) * 100}%` : '0%',
                  // Each bar waits for the one above it to finish.
                  transitionDelay: entered ? `${index * 420}ms` : '0ms',
                }}
              />
            </div>
          </li>
        ))}
      </ol>
      <div className="sr-only">
        <table>
          <caption>{caption}</caption>
          <thead>
            <tr>
              <th scope="col">{unit}</th>
              <th scope="col">Matters</th>
            </tr>
          </thead>
          <tbody>
            {ranking.map((row) => (
              <tr key={row.label}>
                <th scope="row">{row.label}</th>
                <td>{row.value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

/**
 * A review's clock, one tick per business day: green to the statutory limit,
 * red past it, with the limit marked.
 */
function Rail({ rail }) {
  // Hooks before the early return: a card without a rail still calls them.
  const [ref, frame] = useRailFill({
    used: rail?.used ?? 0,
    total: rail?.total ?? 0,
    statutory: rail?.statutory ?? 0,
  });
  if (!rail?.total) return null;

  // The rail is as wide as the clock it is drawing, so while that clock grows
  // the marker slides left and the ticks squeeze — which is the overrun made
  // visible rather than just coloured.
  const span = Math.max(1, frame.total);
  const markAt = (rail.mark / span) * 100;
  const ticks = Array.from({ length: Math.round(frame.total) }, (_, index) => index + 1);
  return (
    <div className="relative my-4">
      <div ref={ref} className="relative flex h-10 gap-0.5" aria-hidden="true">
        {ticks.map((day) => (
          <i
            key={day}
            className={`min-w-0 flex-1 rounded-sm ${
              day > frame.filled
                ? 'bg-[color-mix(in_srgb,currentColor_16%,transparent)]'
                : day > rail.statutory
                  ? 'bg-refused'
                  : 'bg-approved'
            }`}
          />
        ))}
        <span
          className="absolute -top-1.5 -bottom-1.5 w-0.5 rounded-sm bg-current"
          style={{ left: `${markAt}%` }}
        />
      </div>
      <div className="relative mt-2 h-5 text-xs font-semibold opacity-80">
        <span className="absolute left-0 top-0 whitespace-nowrap">{rail.start_label}</span>
        {/* Centred on the marker, except near either end, where a centred
            label would hang off the card. While a growing rail is still only
            its clock wide the marker sits at 100%, which is exactly that
            case. */}
        <span
          className="absolute top-0 whitespace-nowrap opacity-100"
          style={
            markAt >= 85
              ? { right: 0 }
              : markAt <= 15
                ? { left: 0 }
                : { left: `${markAt}%`, transform: 'translateX(-50%)' }
          }
        >
          {rail.mark_label}
        </span>
        {/* Held back until the rail has actually grown: while it is still
            only the statutory clock wide, the end label sits on top of the
            marker that is also at its far right. */}
        {(rail.total <= rail.statutory || Math.round(frame.total) > rail.statutory) && (
          <span className="absolute right-0 top-0 whitespace-nowrap">
            {Math.round(frame.total) === rail.total
              ? rail.end_label
              : `Day ${Math.round(frame.total)}`}
          </span>
        )}
      </div>
      <p className="sr-only">
        {`${rail.used} of ${rail.total} business days used, against a statutory ${rail.statutory}.`}
      </p>
    </div>
  );
}

/** The M3 pill button that squares off under the finger and springs back. */
// The shape morph uses the emphasized curve, not the spring: a spring
// overshoots its target, and overshooting a border-radius on its way from
// 9999px down to 24px lands below zero, so the pill squared off into a sharp
// rectangle mid-answer and came back. Springs are for things that can pass
// their target and look better for it, like a bar's height.
const PILL =
  'w-full rounded-full px-5 py-3.5 text-left text-base font-semibold ' +
  'transition-[border-radius,background-color,color,opacity] duration-[350ms] ' +
  'ease-m3-emphasized active:rounded-m3-sm motion-reduce:transition-none ' +
  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-m3-primary focus-visible:ring-offset-2';

// A quiz marks right and wrong in the outcome palette, because most of these
// questions are *about* an outcome. A card whose answer isn't one opts out
// with `answer_fill`: a day of the week has no cleared/refused reading, and
// green there spends a colour that means something specific everywhere else
// in the deck.
const ANSWER_FILLS = {
  default: {
    pill: 'bg-approved text-on-approved',
    onPill: '!bg-white !text-approved',
    badge: '',
    bar: undefined,
  },
  navy: {
    pill: 'bg-blue-900 text-white',
    onPill: '!bg-white !text-blue-900',
    badge: '!bg-blue-900 !text-white',
    bar: 'bg-blue-900',
  },
};
const TINTED_TONES = new Set(['cleared', 'refused', 'phase-2', 'appeal']);

const WRONG_FILL = { pill: 'bg-refused text-on-refused', onPill: '!bg-white !text-refused' };

// Once answered, the list collapses to the reader's own pick: the faded
// pills nobody can press again are noise, and on a phone they push the reveal
// off the card. The reveal names the answer, so nothing is lost — but a card
// with no reveal copy keeps the right option on screen as well, or a wrong
// guess would never learn it.

function Quiz({ card, year, answered, onAnswer, fresh }) {
  const picked = answered;
  const done = picked != null;
  const rightKeys = rightAnswers(card);
  const correct = done && rightKeys.includes(picked);
  const right = ANSWER_FILLS[card.answer_fill] || ANSWER_FILLS.default;
  const keepAnswer = !card.body?.length && !card.coda;
  // On an outcome-tinted sheet (a red refusal, say) the options are white, so
  // the card keeps its colour instead of wearing green pills over it.
  const idle = TINTED_TONES.has(card.tone)
    ? 'bg-m3-surface-container-lowest text-m3-on-surface'
    : 'bg-m3-secondary-container text-m3-on-secondary-container';
  const options = done
    ? card.options.filter((o) => o.key === picked || (keepAnswer && rightKeys.includes(o.key)))
    : card.options;
  return (
    <>
      <h2
        id={`merged-${card.id}`}
        className="mb-4 text-xl font-bold leading-tight tracking-tight text-balance sm:text-2xl"
      >
        {card.question}
      </h2>
      <div className="flex flex-col gap-2">
        {options.map((option) => {
          const isAnswer = rightKeys.includes(option.key);
          const isPick = option.key === picked;
          const state = !done
            ? `${idle} hover:brightness-[0.97]`
            : isAnswer
              ? `rounded-m3-lg ${right.pill}`
              : isPick
                ? `rounded-m3-lg ${WRONG_FILL.pill}`
                : `${idle} opacity-45`;
          return (
            <button
              key={option.key}
              type="button"
              disabled={done}
              aria-pressed={done ? isPick : undefined}
              onClick={() => onAnswer(option.key)}
              className={`${PILL} flex items-center gap-3 disabled:cursor-default ${state}`}
            >
              {done && (isAnswer || isPick) && (
                // On a filled pill the tile inverts: white shape, the fill's
                // own colour as the glyph, so it reads against the fill
                // instead of disappearing into it.
                <span className="animate-m3-pop motion-reduce:animate-none">
                  <MergedGlyph
                    status={isAnswer ? 'Approved' : 'Not approved'}
                    size={26}
                    decorative
                    className={isAnswer ? right.onPill : WRONG_FILL.onPill}
                  />
                </span>
              )}
              <span className="min-w-0">{option.label}</span>
            </button>
          );
        })}
      </div>
      {done && (
        <div className="mt-4 animate-m3-rise rounded-m3-lg bg-m3-surface-container-lowest p-5 text-m3-on-surface motion-reduce:animate-none">
          <p
            className={`flex items-center gap-2.5 text-lg font-bold tracking-tight ${
              card.body?.length || card.weekdays || card.coda ? 'mb-2' : ''
            }`}
          >
            {/* Only for an answer given just now: a reveal restored from an
                earlier visit doesn't celebrate (or sulk) again. */}
            <span
              className={`relative inline-grid ${
                fresh && !correct ? 'animate-m3-wobble motion-reduce:animate-none' : ''
              }`}
            >
              <MergedGlyph
                status={correct ? 'Approved' : 'Not approved'}
                size={32}
                decorative
                className={correct ? right.badge : ''}
              />
              {fresh && correct && <ConfettiBurst />}
            </span>
            {correct ? 'Correct' : 'Not quite'}
          </p>
          <Body card={card} />
          {card.weekdays && (
            <Weekdays weekdays={card.weekdays} year={year} fill={right.bar} />
          )}
        </div>
      )}
    </>
  );
}

// The opening and closing cards are the deck's covers, so they wear the
// banner's and the link card's confetti. Kept to the corners and the right
// edge, where the big heading isn't; the smaller pieces stay off phones.
const COVER_CONFETTI = {
  opening: [
    { shape: 'sunny', colour: 'mint', right: -9, top: -14, size: 112, drift: 10 },
    { shape: 'cookie4', colour: 'amber', right: -7, top: 80, size: 88, turn: 18, drift: 11, delay: -3 },
    { shape: 'gem', colour: 'cyan', right: 14, top: 4, size: 44, turn: 10, drift: 8, delay: -1, phone: false },
    { shape: 'cookie12', colour: 'accent', right: 14, top: 84, size: 56, drift: 9, delay: -5, phone: false },
    { shape: 'cookie4', colour: 'red', right: 3, top: 42, size: 26, turn: 10, drift: 8, delay: -2, phone: false },
    { shape: 'clover4', colour: 'sage', right: 92, top: 88, size: 54, turn: 30, drift: 12, delay: -6 },
  ],
  closing: [
    { shape: 'cookie12', colour: 'accent', right: -5, top: -6, size: 104, drift: 10 },
    { shape: 'sunny', colour: 'mint', right: 88, top: -10, size: 70, drift: 11, delay: -4 },
    { shape: 'pentagon', colour: 'amber', right: -5, top: 86, size: 72, turn: 12, drift: 9, delay: -2 },
    { shape: 'gem', colour: 'cyan', right: 14, top: 8, size: 38, turn: 8, drift: 8, delay: -6, phone: false },
    { shape: 'cookie6', colour: 'sage', right: 92, top: 86, size: 56, drift: 12, delay: -1 },
  ],
};

/**
 * An outcome card's own shape, big and faint in the corner, turning very
 * slowly: the shape is the outcome's (the cleared seal, the refused cookie),
 * so it says what the card is about rather than decorating it.
 */
function Watermark({ glyph }) {
  const size = 260;
  return (
    <span
      aria-hidden="true"
      className="pointer-events-none absolute -right-16 -top-16 opacity-[0.09]"
      style={{ width: size, height: size }}
    >
      <span
        className="block h-full w-full animate-m3-turn bg-current motion-reduce:animate-none"
        style={{ clipPath: shapeClipPath(outcomeShape(glyph), size) }}
      />
    </span>
  );
}

export default function MergedCard({ card, year, answer, onAnswer, fresh, slot, after }) {
  const confetti = COVER_CONFETTI[card.kind];
  return (
    <section
      data-card
      aria-labelledby={`merged-${card.id}`}
      // items-center, and an article sized to its content: a card that fits
      // sits in the middle of the viewport, and one that doesn't starts at the
      // top of its section instead of being centred in a section that grew.
      //
      // No scroll-mt here: `.merged-snap` sets scroll-padding-top on the
      // document (index.css), and a margin as well would land every card a
      // second navbar's height down the page.
      //
      // The height is what lies between the top navbar and the phone bottom
      // navigation bar (--bottom-bar, unset from md), so a card that fits is
      // centred in what the reader can see, and pb-24 still clears the
      // floating toolbar, which sits just above that bar.
      className="flex min-h-[calc(100svh-4rem-var(--bottom-bar,0px))] snap-start flex-col items-center justify-center px-4 pb-24 pt-14 sm:px-6"
    >
      <article
        className={`group relative mx-auto w-full min-w-0 max-w-2xl overflow-hidden rounded-m3-xl p-6 sm:p-10 ${sheetTone(card.tone)}`}
      >
        {confetti && <ShapeConfetti pieces={confetti} />}
        {card.glyph && <Watermark glyph={card.glyph} />}
        <div className="relative animate-m3-rise motion-reduce:animate-none">
          <Eyebrow card={card} />
          <Stat card={card} />

          {card.kind === 'quiz' ? (
            <Quiz card={card} year={year} answered={answer} onAnswer={onAnswer} fresh={fresh} />
          ) : (
            <>
              {card.heading && card.kind !== 'personal' && (
                <h2
                  id={`merged-${card.id}`}
                  className={`mb-3 font-bold leading-tight tracking-tight text-balance ${
                    card.kind === 'opening' || card.kind === 'closing'
                      ? 'text-[clamp(2.25rem,9vw,3.5rem)] leading-[0.98]'
                      : 'text-2xl sm:text-3xl'
                  }`}
                >
                  <MergerLink id={card.merger_id}>{card.heading}</MergerLink>
                </h2>
              )}
              {card.kind === 'months' && <Months months={card.months} year={year} />}
              {card.kind === 'rail' && <Rail rail={card.rail} />}
              {card.kind === 'rows' && <Rows rows={card.rows} />}
              {card.kind === 'ranking' && (
                <Ranking
                  ranking={card.ranking}
                  unit={card.ranking_unit}
                  caption={`${card.eyebrow}, ${year}`}
                />
              )}
              {card.kind === 'timeline' && <Timeline entries={card.timeline} />}
              <Figures figures={card.figures} />
              {/* The personal card has no generated body: its heading and
                  wording are templates the page fills from this browser's own
                  follows, so rendering `card` here would print the `{followed}`
                  placeholder above the real line. */}
              {card.kind === 'personal' ? null : <Body card={card} />}
              {slot}
            </>
          )}
        </div>
      </article>
      {/* Outside the sheet, under it: a control about the deck rather than
          about this card. */}
      {after && <div className="mt-6 w-full text-center">{after}</div>}
    </section>
  );
}
