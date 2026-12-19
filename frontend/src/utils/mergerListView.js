/**
 * Whether the reader prefers the merger list as cards or as a table.
 *
 * A personal preference rather than part of what a link shares, so it lives
 * in localStorage, not the URL: the list opens the way each reader last left
 * it, whoever's link brought them there.
 */

import { MERGER_STATUS } from '../constants/mergerStatus';

const VIEW_KEY = 'mergers_list_view';

export const LIST_VIEWS = ['cards', 'table'];
const DEFAULT_VIEW = 'cards';

/** The saved view, or cards when nothing usable is saved or storage is blocked. */
export function loadListView() {
  try {
    const saved = localStorage.getItem(VIEW_KEY);
    return LIST_VIEWS.includes(saved) ? saved : DEFAULT_VIEW;
  } catch {
    return DEFAULT_VIEW;
  }
}

export function saveListView(view) {
  try {
    localStorage.setItem(VIEW_KEY, view);
  } catch {
    // Storage blocked or full — the choice just lasts until the page closes.
  }
}

// Whether a list entry wears the Refiled pill: a matter later re-filed
// (is_refiled), or one that is itself a re-file (is_refiling) while it is
// under assessment, as the dashboard's recently notified cards mark it.
export function showsRefiledPill(merger) {
  return Boolean(
    merger.is_refiled
      || (merger.is_refiling && merger.status === MERGER_STATUS.UNDER_ASSESSMENT),
  );
}
