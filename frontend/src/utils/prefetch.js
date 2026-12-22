// Fetching what a click is about to need while the reader is still deciding to
// make it: spread onIntent's or routePrefetch's handlers onto a link or button.
import { preloadOverlays } from '../overlays';
import { pageIsWaiting, prefetchRoute } from '../routes';
import { dataCache } from './dataCache';
import { industriesListFetch, mergersListFetch, partiesListFetch } from './pageData';

// How long the pointer or focus must rest first. Long enough that sweeping
// across a list, scrolling it under a still pointer, starting a touch scroll
// or tabbing along fetches nothing; short enough to stay well ahead of a click.
export const INTENT_MS = 65;

// One timer for the whole page: the reader is only ever about to do one thing.
let timer;
const cancel = () => clearTimeout(timer);

/** Handlers that call `run` once the pointer or focus has rested on an element. */
export function onIntent(run) {
  const start = () => {
    cancel();
    const from = window.location.pathname;
    timer = setTimeout(() => {
      // A click got in first, and an element that unmounts fires no leave
      // event. The new page is already fetching what it needs.
      if (window.location.pathname === from) run();
    }, INTENT_MS);
  };
  return { onPointerEnter: start, onPointerLeave: cancel, onFocus: start, onBlur: cancel };
}

/** Handlers that prefetch the page at `path` (its chunk and its data). */
export const routePrefetch = (path) => onIntent(() => prefetchRoute(path));

/** Fetch the overlays' chunks, if App.jsx's idle preload hasn't (or failed). */
export const prefetchOverlays = () => preloadOverlays(pageIsWaiting);

/** Fetch the command palette and the three lists it searches. Never rejects. */
export function prefetchSearch() {
  return Promise.allSettled([
    prefetchOverlays(),
    dataCache.preload([mergersListFetch(), partiesListFetch(), industriesListFetch()]),
  ]);
}
