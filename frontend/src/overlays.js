// The panels that open over a page only when asked for, kept out of the
// initial bundle. Render them with components/LazyOverlay.
//
// They are fetched in the background once the page itself is in (App.jsx), not
// on the click that opens them: by then the palette opens at once and catches
// what is typed straight after Ctrl+K, and a tab left open across a deploy, or
// gone offline, already has them.
//
// FeedbackPopup is not here: it opens itself, minutes in, and it is too small
// (~0.6 KB gzipped) to be worth a request.
import { lazyChunk } from './utils/lazyChunk';
import { withoutReload } from './utils/staleDeploy';

export const CommandPalette = lazyChunk(() => import('./components/CommandPalette'));
export const KeyboardShortcutsHelp = lazyChunk(() => import('./components/KeyboardShortcutsHelp'));
export const NotificationPanel = lazyChunk(() => import('./components/NotificationPanel'));

const OVERLAYS = [CommandPalette, KeyboardShortcutsHelp, NotificationPanel];

/**
 * Fetch every overlay's chunk. Never rejects, and never reloads the tab: a
 * failure here is nothing the reader asked for, and opening the overlay tries
 * again. `isWanted` is withoutReload's, for a call that may come before the
 * page's own chunk is in.
 */
export function preloadOverlays(isWanted) {
  return withoutReload(() => Promise.allSettled(OVERLAYS.map((overlay) => overlay.load())), isWanted);
}
