// Recovering a tab that outlived its deploy.
//
// Every build names its chunks by content hash, and a deploy replaces the
// previous one's files. A tab opened before a deploy still asks for the old
// names when it next loads a page's chunk, and Pages answers a missing file
// with the SPA's index.html (a 200, as text/html), which the browser refuses
// as a module: "Expected a JavaScript-or-Wasm module script but the server
// responded with a MIME type of text/html". The page then sits there looking
// fine, its links and buttons dead — the prerendered homepage most of all,
// whose static HTML already shows every card and "Show more" button.
//
// Vite announces each failed dynamic import as a `vite:preloadError` event.
// Reloading fetches the current HTML, which names the current chunks.
//
// The same error also turns up just *after* a deploy, with the new HTML in
// hand: briefly, an edge can serve the new deployment's HTML before its
// chunks, answering those with index.html too. A single immediate reload
// lands in the same window, so reloads back off (RELOAD_DELAYS_MS),
// and stop after the last one: a deploy genuinely missing a file, or the
// network down, then reaches the error boundary rather than reloading
// forever. A streak older than STREAK_RESET_MS is forgotten, so a tab that
// outlives the next deploy gets its own retries.
//
// No reload can get past that fallback once it is *cached* under the chunk's
// URL, which a long Cache-Control on the build directory does — the redesign
// deploy of 16 Dec 2026 failed that way twice. public/_headers explains, and
// __tests__/headers.test.js keeps that header off. Cloudflare's Browser Cache
// TTL does the same for as long as it is set to, and only the dashboard can
// turn that off: see "Browser caching" in docs/deployment.md.

const KEY = 'stale-deploy-reloads';
export const RELOAD_DELAYS_MS = [0, 3_000, 10_000];
export const STREAK_RESET_MS = 60_000;

// What to do about a failed chunk now, given the reloads already tried:
// the delay before reloading and the streak to remember, or null to give up.
export function nextReload(now, streak) {
  const current = streak && now - streak.startedAt < STREAK_RESET_MS
    ? streak
    : { startedAt: now, count: 0 };
  if (current.count >= RELOAD_DELAYS_MS.length) return null;
  return {
    delay: RELOAD_DELAYS_MS[current.count],
    streak: { startedAt: current.startedAt, count: current.count + 1 },
  };
}

function readStreak() {
  try {
    const streak = JSON.parse(sessionStorage.getItem(KEY));
    return Number.isFinite(streak?.startedAt) && Number.isFinite(streak?.count) ? streak : null;
  } catch {
    return null;
  }
}

function writeStreak(streak) {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(streak));
  } catch {
    // No storage (a locked-down browser): still reload. Without the count a
    // genuinely missing chunk could loop, but such a browser can't keep it
    // across the reload anyway.
  }
}

// The withoutReload calls under way.
const quiet = new Set();

/**
 * Run `load`, a background fetch of chunks nobody has asked for yet, with a
 * failure left to reject rather than reload the tab under the reader. The event
 * doesn't say which import failed, so this covers any that fails meanwhile:
 * start it only once the page's own chunk is in, or pass `isWanted`, asked at
 * the time of a failure: true if the reader is by then waiting on a chunk, and
 * the tab reloads after all.
 */
export async function withoutReload(load, isWanted = () => false) {
  // Wrapped, so calls sharing one `isWanted` are still counted apart.
  const entry = { isWanted };
  quiet.add(entry);
  try {
    return await load();
  } finally {
    quiet.delete(entry);
  }
}

export function installStaleDeployReload(win = window) {
  // One page load can fail several chunks; only the first schedules a reload.
  let scheduled = false;
  win.addEventListener('vite:preloadError', (event) => {
    if (quiet.size > 0 && ![...quiet].some(({ isWanted }) => isWanted())) return;
    if (scheduled) {
      event.preventDefault();
      return;
    }
    const next = nextReload(Date.now(), readStreak());
    if (!next) return;
    scheduled = true;
    writeStreak(next.streak);
    event.preventDefault();
    win.setTimeout(() => win.location.reload(), next.delay);
  });
}
