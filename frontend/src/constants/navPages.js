// Single source of truth for the site's top-level pages and the three surfaces
// that list them: the Navbar, the CommandPalette and the keyboard shortcuts
// (both the `g` chords themselves and the `?` help overlay).
//
// Each entry declares which surfaces it appears on, so a page can be on any
// combination of them — a shortcut with no navbar or palette entry is a
// deliberate option, not an oversight. The fields:
//
//   inNavbar / navOrder      — shown in the navbar, in navOrder order
//   fullNavbarOnly           — with inNavbar: shown only in the full (widest)
//                              navbar, never in the condensed layout's More
//                              menu or the phone's bottom bar
//   inPalette / paletteOrder — listed in the command palette, in paletteOrder
//   shortcut                 — the key that follows `g` to reach the page. Also
//                              what the navbar draws as a hint badge while `g`
//                              is held. Must be unique across this table;
//                              navPages.test.js enforces that.
//   aliases                  — other words the command palette finds the page
//                              by, besides its label and navbarLabel: a name
//                              it used to go by, say, so a returning reader
//                              typing the old one still finds it.
//
// Array order is itself meaningful: it is the order the keyboard-shortcut help
// overlay lists the chords in, so keep this list in a sensible reading order.
// The navbar and palette ignore it and sort by their own *Order fields.
export const NAV_PAGES = [
  { label: 'Dashboard', path: '/', shortcut: 'd', inNavbar: true, navOrder: 1, inPalette: true, paletteOrder: 1 },
  { label: 'Mergers', path: '/mergers', shortcut: 'm', inNavbar: true, navOrder: 2, inPalette: true, paletteOrder: 2 },
  { label: 'Current status', path: '/current-status', shortcut: 's', inNavbar: true, navOrder: 3, inPalette: true, paletteOrder: 9 },
  { label: 'Phase 2', path: '/phase-2', inNavbar: true, navOrder: 4, inPalette: true, paletteOrder: 3 },
  // Industries keeps its `g i` shortcut and its palette entry; it is off the
  // navbar to make room for Current status without a seventh link.
  { label: 'Industries', path: '/industries', shortcut: 'i', inNavbar: false, inPalette: true, paletteOrder: 4 },
  { label: 'Parties', path: '/parties', shortcut: 'p', inNavbar: false, inPalette: true, paletteOrder: 5 },
  // Was "Analysis" at /analysis (which 301s here), hence its `g a` chord.
  { label: 'Statistics', navbarLabel: 'Stats', aliases: ['Analysis'], path: '/stats', shortcut: 'a', inNavbar: true, navOrder: 5, inPalette: true, paletteOrder: 6 },
  { label: 'Commentary', path: '/commentary', shortcut: 'c', inNavbar: false, inPalette: true, paletteOrder: 7 },
  {
    label: 'Digest',
    navbarLabel: 'Catch me up',
    path: '/digest',
    inNavbar: true,
    navOrder: 6,
    inPalette: true,
    paletteOrder: 8,
  },
  // Who runs the site. A link in the widest navbar only: the condensed and
  // phone layouts have no room to spare, and the footer reaches it there.
  { label: 'About', path: '/nick-twort', inNavbar: true, fullNavbarOnly: true, navOrder: 7, inPalette: false },
  { label: 'Refiled waivers', path: '/refiled-notifications', inNavbar: false, inPalette: true, paletteOrder: 10 },
  { label: 'Quarterly report', path: '/quarterly', shortcut: 'q', inNavbar: false, inPalette: true, paletteOrder: 11 },
  // Australia Merged, the year in review. Seasonal, so it stays off the
  // navbar; the dashboard promo banner is what points at it in season.
  { label: 'Australia Merged', path: '/merged', shortcut: 'y', inNavbar: false, inPalette: true, paletteOrder: 12 },
  // How the site works, rather than what the register says, so it is in the
  // palette and the footer and nowhere near the navbar.
  { label: 'FAQ', aliases: ['Frequently asked questions'], path: '/faq', inNavbar: false, inPalette: true, paletteOrder: 13 },
];

/**
 * The pages reachable by a `g` chord, in the order the help overlay lists them.
 *
 * Both the hook that handles the chords and the overlay that documents them
 * read this, so a shortcut cannot exist without being listed or be listed
 * without working.
 */
export const SHORTCUT_PAGES = NAV_PAGES.filter((page) => page.shortcut);

/** `{ key: path }` for the chord handler — the same table, keyed for lookup. */
export const SHORTCUT_ROUTES = Object.fromEntries(
  SHORTCUT_PAGES.map(({ shortcut, path }) => [shortcut, path])
);
