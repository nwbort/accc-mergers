import { useCallback } from 'react';
import { Link } from 'react-router';
import { FaArrowRight, FaXmark } from 'react-icons/fa6';
import { shapeClipPath } from '../utils/materialShapes';
import { FEATURE_EVENTS, pingFeatureEvent } from '../utils/trackEvent';

/**
 * The dashboard banner for Australia Merged: a double-height card that looks
 * like a frame of the deck it opens, not like the other banners.
 *
 * It is the link card (scripts/generate/merged_og.py) brought onto the page:
 * the opening card's green, the same confetti of Material shapes in the same
 * colours, one small red piece among them. Shapes are otherwise kept for
 * outcomes, but this card is the deck's own cover, as the link card is, so
 * it wears the deck's look.
 *
 * Same contract as PromoCard (`to`, `title`, `description`, `onDismiss`),
 * plus `eyebrow` and `cta`, so PromoStack renders it through a campaign's
 * `component` and handles the dismissal as for any other.
 *
 * The scatter is a fixed list and every size is in pixels, because
 * `clip-path: path()` is: the card is prerendered into the homepage and has
 * to draw the same on the server as in the browser.
 */

// Tones the deck already uses, as merged_og.py's CONFETTI.
const CONFETTI = {
  mint: '#aff0d5',
  cyan: '#b9f2fd',
  sage: '#cee9db',
  accent: '#10b981',
  amber: '#fbbf24',
  red: '#b91c1c',
};

// [shape, colour, right %, top %, size px, turn deg, drift seconds, delay s,
//  hiddenOnPhone]. Positioned from the right edge, where the text isn't.
const PIECES = [
  ['sunny', 'mint', 6, 2, 128, 0, 9, 0, false],
  ['cookie4', 'amber', -3, 52, 104, 18, 11, -3, false],
  ['gem', 'cyan', 22, 50, 70, 10, 8, -1, true],
  ['cookie12', 'accent', 11, 72, 82, 0, 10, -5, false],
  ['clover4', 'sage', 31, 6, 50, 30, 12, -2, true],
  ['pentagon', 'mint', -1, 6, 52, 12, 9, -6, false],
  ['cookie6', 'cyan', 30, 74, 40, 0, 7, -4, true],
  // One red piece, and a small one: the year was hundreds of clearances
  // against a handful of refusals.
  ['cookie4', 'red', 25, 30, 34, 10, 8, -2, true],
  ['gem', 'amber', 2, -10, 40, 8, 10, -7, false],
  // Peeking in at the far corner, as the link card's top-left piece does.
  ['sunny', 'accent', 96, 80, 60, 0, 12, -8, false],
];

function Piece({ shape, colour, right, top, size, turn, drift, delay, hiddenOnPhone }) {
  return (
    <span
      aria-hidden="true"
      className={`absolute ${hiddenOnPhone ? 'hidden sm:block' : ''}`}
      style={{ right: `${right}%`, top: `${top}%`, width: size, height: size }}
    >
      {/* Drift on the outer span, the hover spin on the inner one, so the two
          transforms don't overwrite each other. */}
      <span
        className="block h-full w-full animate-m3-drift motion-reduce:animate-none"
        style={{ animationDuration: `${drift}s`, animationDelay: `${delay}s` }}
      >
        <span
          className="block h-full w-full rotate-[var(--turn)] transition-transform duration-700 ease-m3-spring group-hover:rotate-[var(--spin)] group-hover:scale-110 motion-reduce:transition-none"
          style={{
            backgroundColor: CONFETTI[colour],
            clipPath: shapeClipPath(shape, size),
            '--turn': `${turn}deg`,
            '--spin': `${turn + 45}deg`,
          }}
        />
      </span>
    </span>
  );
}

export default function AustraliaMergedPromo({ to, title, eyebrow, description, cta, onDismiss }) {
  const dismiss = useCallback(() => {
    pingFeatureEvent(FEATURE_EVENTS.PROMO_CARD_DISMISSED);
    onDismiss();
  }, [onDismiss]);

  const clickThrough = useCallback(() => {
    pingFeatureEvent(FEATURE_EVENTS.PROMO_CARD_CLICKED);
  }, []);

  return (
    <div className="group relative overflow-hidden rounded-3xl bg-primary shadow-card transition-shadow duration-200 hover:shadow-card-hover">
      {PIECES.map(([shape, colour, right, top, size, turn, drift, delay, hiddenOnPhone], i) => (
        <Piece
          key={i}
          {...{ shape, colour, right, top, size, turn, drift, delay, hiddenOnPhone }}
        />
      ))}
      <Link
        to={to}
        onClick={clickThrough}
        className="relative flex min-h-[13rem] flex-col justify-center rounded-3xl p-6 pr-28 sm:min-h-[12.5rem] sm:p-8 sm:pr-[22rem] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white focus-visible:ring-inset"
      >
        {eyebrow && (
          <p className="text-sm font-semibold text-white/85">
            {eyebrow}
            <span className="mt-1.5 block h-0.5 w-10 rounded-full bg-white/85" aria-hidden="true" />
          </p>
        )}
        <h2 className="mt-3 text-3xl font-extrabold leading-none tracking-tight text-white sm:text-5xl">
          {title}
        </h2>
        {description && <p className="mt-2 max-w-md text-sm text-white/85 sm:text-base">{description}</p>}
        {cta && (
          <span className="mt-4 inline-flex w-fit items-center gap-2 rounded-full bg-white px-4 py-2 text-sm font-semibold text-primary transition-[gap] duration-300 ease-m3-spring group-hover:gap-3 motion-reduce:transition-none">
            {cta}
            <FaArrowRight className="h-3 w-3" aria-hidden="true" />
          </span>
        )}
      </Link>
      <button
        type="button"
        onClick={dismiss}
        aria-label={`Dismiss: ${title}`}
        className="absolute right-3 top-3 rounded-full bg-primary/60 p-1.5 text-white/80 backdrop-blur-sm transition-colors hover:text-white"
      >
        <FaXmark className="h-3.5 w-3.5" aria-hidden="true" />
      </button>
    </div>
  );
}
