// The animated swap from one merger page to another (MergerSwapLink): the
// browser's own View Transitions API fades the old page into the new one in
// place. Where it can't (an older browser, reduced motion, data too slow to
// arrive) the caller navigates as any link does.
import { dataCache } from './dataCache';
import { mergerDetailFetch } from './pageData';

// How long a click waits for the next matter's data before giving up on the
// animation. A link's data is usually fetched on hover, so this is rarely felt.
const DATA_WAIT_MS = 300;
// The page is frozen until the new one has rendered; never hold it past this.
const COMMIT_WAIT_MS = 600;

// Set on <html> for a swap that starts at the top of the page: index.css then
// moves the header and the assessment clock as blocks of their own.
const IN_PLACE_CLASS = 'merger-swap-in-place';
// Set beside it between the two matters of a related pair: the clock's bar and
// marker then travel from one matter's position to the other's. Only there is
// it the same deal carrying on; between unrelated matters it would mean nothing.
const RELATED_CLASS = 'merger-swap-related';

let latest = 0;
let waiting = null; // { id, resolve } for the page a swap is waiting to see

const timeout = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** Fetch a matter's detail file ahead of a click. A failure is left to its page. */
export function prefetchMerger(id) {
  const [key, url] = mergerDetailFetch(id);
  if (dataCache.has(key)) return Promise.resolve();
  return dataCache.load(key, url).then(() => {}, () => {});
}

export function canAnimateSwap() {
  return typeof document.startViewTransition === 'function'
    && !window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
}

/** MergerDetail calls this once a matter is on the page. */
export function mergerRendered(id) {
  if (waiting?.id === id) waiting.resolve();
}

/**
 * Go to matter `id` by calling `go`, animating the change if its data is in.
 * `related`: the two are a related pair, so the clock moves between them.
 */
export async function swapToMerger(id, go, { related = false } = {}) {
  const turn = ++latest;
  const from = window.location.href;
  await Promise.race([prefetchMerger(id), timeout(DATA_WAIT_MS)]);
  // Another click, or Back, got in first.
  if (turn !== latest || window.location.href !== from) return;

  if (!dataCache.has(mergerDetailFetch(id)[0])) {
    go();
    return;
  }

  const root = document.documentElement;
  const inPlace = window.scrollY < 1;
  root.classList.toggle(IN_PLACE_CLASS, inPlace);
  root.classList.toggle(RELATED_CLASS, inPlace && related);
  const transition = document.startViewTransition(async () => {
    const rendered = new Promise((resolve) => { waiting = { id, resolve }; });
    go();
    await Promise.race([rendered, timeout(COMMIT_WAIT_MS)]);
    // ScrollToTop's effect may not have run yet, and the new page is captured
    // as it stands when this returns.
    window.scrollTo(0, 0);
  });
  // `ready` rejects when a swap is skipped (a newer one, a hidden tab); the
  // page has changed all the same.
  transition.ready.catch(() => {});
  await transition.finished.catch(() => {});
  if (turn === latest) root.classList.remove(IN_PLACE_CLASS, RELATED_CLASS);
}
