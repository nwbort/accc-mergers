import { useCallback } from 'react';
import { Link } from 'react-router';
import { ArrowForwardIcon, CloseIcon } from '../icons';
import ShapeConfetti from './ShapeConfetti';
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
 * The scatter is drawn by ShapeConfetti, shared with the deck's own opening
 * and closing cards.
 */

// Positioned from the right edge, where the text isn't.
const PIECES = [
  { shape: 'sunny', colour: 'mint', right: 6, top: 2, size: 128, drift: 9 },
  { shape: 'cookie4', colour: 'amber', right: -3, top: 52, size: 104, turn: 18, drift: 11, delay: -3 },
  { shape: 'gem', colour: 'cyan', right: 22, top: 50, size: 70, turn: 10, drift: 8, delay: -1, phone: false },
  { shape: 'cookie12', colour: 'accent', right: 11, top: 72, size: 82, drift: 10, delay: -5 },
  { shape: 'clover4', colour: 'sage', right: 31, top: 6, size: 50, turn: 30, drift: 12, delay: -2, phone: false },
  { shape: 'pentagon', colour: 'mint', right: -1, top: 6, size: 52, turn: 12, drift: 9, delay: -6 },
  { shape: 'cookie6', colour: 'cyan', right: 30, top: 74, size: 40, drift: 7, delay: -4, phone: false },
  // One red piece, and a small one: the year was hundreds of clearances
  // against a handful of refusals.
  { shape: 'cookie4', colour: 'red', right: 25, top: 30, size: 34, turn: 10, drift: 8, delay: -2, phone: false },
  { shape: 'gem', colour: 'amber', right: 2, top: -10, size: 40, turn: 8, drift: 10, delay: -7 },
  // Peeking in at the far corner, as the link card's top-left piece does.
  { shape: 'sunny', colour: 'accent', right: 96, top: 80, size: 60, drift: 12, delay: -8 },
];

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
      <ShapeConfetti pieces={PIECES} />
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
            <ArrowForwardIcon className="h-3 w-3" aria-hidden="true" />
          </span>
        )}
      </Link>
      <button
        type="button"
        onClick={dismiss}
        aria-label={`Dismiss: ${title}`}
        className="absolute right-3 top-3 rounded-full bg-primary/60 p-1.5 text-white/80 backdrop-blur-sm transition-colors hover:text-white"
      >
        <CloseIcon className="h-3.5 w-3.5" aria-hidden="true" />
      </button>
    </div>
  );
}
