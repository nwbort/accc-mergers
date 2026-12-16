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
// Reloading fetches the current HTML, which names the current chunks. Once
// only: if the reload fails the same way within RETRY_WINDOW_MS (a deploy
// genuinely missing a file, or the network down), the error is let through
// to the error boundary instead of reloading forever.

const KEY = 'stale-deploy-reload-at';
export const RETRY_WINDOW_MS = 10_000;

export function shouldReload(now, lastReloadAt) {
  return !(lastReloadAt && now - lastReloadAt < RETRY_WINDOW_MS);
}

function readLast() {
  try {
    return Number(sessionStorage.getItem(KEY)) || 0;
  } catch {
    return 0;
  }
}

function writeLast(now) {
  try {
    sessionStorage.setItem(KEY, String(now));
  } catch {
    // No storage (a locked-down browser): still reload. Without the guard a
    // genuinely missing chunk could loop, but such a browser can't keep the
    // timestamp across the reload anyway.
  }
}

export function installStaleDeployReload(win = window) {
  win.addEventListener('vite:preloadError', (event) => {
    const now = Date.now();
    if (!shouldReload(now, readLast())) return;
    writeLast(now);
    event.preventDefault();
    win.location.reload();
  });
}
