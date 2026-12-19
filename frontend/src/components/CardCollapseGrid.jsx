import { useLayoutEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import ShowMoreDivider from './ShowMoreDivider';

// Shared responsive card grid with a collapse/expand control. Fewer cards show
// on mobile (single-column, where the list is a tall scroll) than from `sm` up.
// Every card is rendered and the overflow is gated with CSS so the visible
// count can differ per breakpoint; the divider only appears when there is
// something to toggle at the current breakpoint. Callers can raise either
// count (the Phase 2 page shows nine completed matters from `sm` up).
const DEFAULT_VISIBLE_MOBILE = 3;
const DEFAULT_VISIBLE_DESKTOP = 6;

// Tailwind's `sm`, where the visible count steps up to visibleDesktop.
const SM_QUERY = '(min-width: 640px)';

// The toggle animates rather than snapping. The grid's height glides between
// the two sizes (M3's emphasized curve), while revealed cards rise into place
// one after another. Collapsing plays that backwards: the hidden cards sink
// away bottom card first (the one nearest the button), then the grid closes
// over them.
const EXPAND_MS = 450;
const COLLAPSE_MS = 250;
// animate-card-out's duration (tailwind.config.js).
const CARD_OUT_MS = 180;
const STAGGER_MS = 35;
const MAX_STAGGER_MS = 300;
const OUT_STAGGER_MS = 20;
const MAX_OUT_STAGGER_MS = 100;
const EASE = 'cubic-bezier(0.2, 0, 0, 1)';

function matches(query) {
  return typeof window !== 'undefined' && typeof window.matchMedia === 'function' && window.matchMedia(query).matches;
}

// Animate `el`'s height from `from` to `to` px, clipping the cards while it
// moves, then hand the height back to the layout. Returns a cancel function.
// `el` is the wrapper around the grid, never the grid itself: a grid given a
// height stretches or squeezes its rows to fill it, so the cards would shrink
// mid-animation and snap back at the end.
function animateHeight(el, from, to, ms, done) {
  el.style.height = `${from}px`;
  el.style.overflow = 'hidden';
  void el.offsetHeight; // commit the start height before transitioning
  el.style.transition = `height ${ms}ms ${EASE}`;
  el.style.height = `${to}px`;
  const finish = () => {
    clearTimeout(timer);
    el.removeEventListener('transitionend', onEnd);
    // `done` first: a collapse hides its cards there, and the height can
    // only be let go once they are gone, or the grid shows at its open
    // height for a frame before React catches up.
    done?.();
    el.style.height = '';
    el.style.overflow = '';
    el.style.transition = '';
  };
  const onEnd = (event) => {
    if (event.target === el && event.propertyName === 'height') finish();
  };
  el.addEventListener('transitionend', onEnd);
  // Belt and braces: a transition that never runs (the height didn't change,
  // a backgrounded tab) fires no transitionend.
  const timer = setTimeout(finish, ms + 100);
  return () => {
    clearTimeout(timer);
    el.removeEventListener('transitionend', onEnd);
  };
}

// The grid's height down to the bottom of its `count`th card, from layout
// offsets: a rect or scrollHeight would count the revealed cards' rise
// (a transform) and overshoot.
function heightThrough(el, count) {
  const cards = el.children;
  const last = cards[Math.min(count, cards.length) - 1];
  if (!last) return 0;
  return last.offsetTop + last.offsetHeight - cards[0].offsetTop;
}

function CardCollapseGrid({
  items,
  getKey,
  renderBody,
  visibleMobile = DEFAULT_VISIBLE_MOBILE,
  visibleDesktop = DEFAULT_VISIBLE_DESKTOP,
}) {
  const [expanded, setExpanded] = useState(false);
  // While collapsing, the cards about to hide stay in the grid, animating out, until
  // the height animation ends and `expanded` actually flips.
  const [collapsing, setCollapsing] = useState(false);
  // The first index the last expand revealed, so only those cards rise in.
  const [revealFrom, setRevealFrom] = useState(null);
  const clipRef = useRef(null);
  const listRef = useRef(null);
  const pendingExpand = useRef(null);
  const cancelAnimation = useRef(null);

  const moreOnMobile = items.length > visibleMobile;
  const moreOnDesktop = items.length > visibleDesktop;

  const visibilityClass = (index) => {
    if (expanded) return 'flex';
    if (index < visibleMobile) return 'flex';
    if (index < visibleDesktop) return 'hidden sm:flex';
    return 'hidden';
  };

  // The expand's second half: the grid has re-rendered with every card shown,
  // so its natural height is the target.
  useLayoutEffect(() => {
    const clip = clipRef.current;
    const list = listRef.current;
    const from = pendingExpand.current;
    if (!expanded || from === null || !clip || !list) return;
    pendingExpand.current = null;
    cancelAnimation.current = animateHeight(clip, from, heightThrough(list, list.children.length), EXPAND_MS);
  }, [expanded]);

  useLayoutEffect(() => () => cancelAnimation.current?.(), []);

  const toggle = () => {
    // Ignore a click while a collapse is closing: it settles in a moment.
    if (collapsing) return;
    const clip = clipRef.current;
    const list = listRef.current;
    const el = clip && list;
    // A click mid-expand turns it around from wherever the height has got to.
    cancelAnimation.current?.();
    const reduced = matches('(prefers-reduced-motion: reduce)');
    const kept = matches(SM_QUERY) ? visibleDesktop : visibleMobile;

    if (!expanded) {
      if (el && !reduced) pendingExpand.current = clip.getBoundingClientRect().height;
      setRevealFrom(reduced ? null : kept);
      setExpanded(true);
      return;
    }

    if (!el || reduced) {
      setRevealFrom(null);
      setExpanded(false);
      return;
    }
    // Collapse to the bottom of the last card that stays.
    const to = heightThrough(list, kept);
    setCollapsing(true);
    setRevealFrom(null);
    const from = clip.getBoundingClientRect().height;
    // Let the hidden cards mostly leave, then close the grid over them.
    const hiddenCount = Math.max(list.children.length - kept, 0);
    const lastOut = Math.min(Math.max(hiddenCount - 1, 0) * OUT_STAGGER_MS, MAX_OUT_STAGGER_MS);
    const delay = setTimeout(() => {
      cancelAnimation.current = animateHeight(clip, from, to, COLLAPSE_MS, () => {
        // Synchronously, so the cards are hidden before the height is freed.
        flushSync(() => {
          setCollapsing(false);
          setExpanded(false);
        });
      });
    }, lastOut + CARD_OUT_MS * 0.5);
    cancelAnimation.current = () => clearTimeout(delay);
  };

  const keptWhileCollapsing = matches(SM_QUERY) ? visibleDesktop : visibleMobile;

  return (
    <>
      <div ref={clipRef}>
      <ul ref={listRef} className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {items.map((item, index) => {
          const revealing = expanded && !collapsing && revealFrom !== null && index >= revealFrom;
          const leaving = collapsing && index >= keptWhileCollapsing;
          return (
            // A bare cell: renderBody draws the whole card (MergerGridCard),
            // hover and press motion included.
            <li
              key={getKey(item, index)}
              className={`relative ${visibilityClass(index)} flex-col ${revealing ? 'animate-card-in' : ''} ${
                leaving ? 'animate-card-out' : ''
              }`}
              style={
                revealing
                  ? { animationDelay: `${Math.min((index - revealFrom) * STAGGER_MS, MAX_STAGGER_MS)}ms` }
                  : leaving
                    ? {
                        // Last card first, as the expand's rise in reverse.
                        animationDelay: `${Math.min((items.length - 1 - index) * OUT_STAGGER_MS, MAX_OUT_STAGGER_MS)}ms`,
                      }
                    : undefined
              }
            >
              {renderBody(item)}
            </li>
          );
        })}
      </ul>
      </div>
      {moreOnMobile && (
        <ShowMoreDivider
          expanded={expanded && !collapsing}
          onToggle={toggle}
          className={moreOnDesktop ? '' : 'sm:hidden'}
        />
      )}
    </>
  );
}

export default CardCollapseGrid;
