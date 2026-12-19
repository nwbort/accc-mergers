/**
 * The navbar's link lists and shared classes, read by the live Navbar and by
 * the prerendered one (prerender/StaticNavbar.jsx), so the static top bar that
 * shows before React mounts is drawn from the same table and classes as the
 * bar that replaces it.
 */
import { BalanceIcon, HomeFilledIcon, HomeIcon, ListIcon, NewspaperFilledIcon, NewspaperIcon } from '../icons';
import { NAV_PAGES } from './navPages';

// Every link the full (widest) layout shows, in order.
export const fullNavLinks = NAV_PAGES.filter((p) => p.inNavbar)
  .sort((a, b) => a.navOrder - b.navOrder)
  .map(({ path, label, navbarLabel, shortcut, fullNavbarOnly }) => ({
    path,
    label: navbarLabel || label,
    shortcut,
    fullNavbarOnly: Boolean(fullNavbarOnly),
  }));

// The links every layout shows: the condensed layout's pills and More menu
// and the phone's bottom bar and its More sheet are cut from these.
export const navLinks = fullNavLinks.filter((l) => !l.fullNavbarOnly);

export const mainNavLinks = navLinks.slice(0, 2);
export const moreNavLinks = navLinks.slice(2);

// On a phone the navbar's links move to a bottom navigation bar, as the
// Android app's tabs do: these destinations get a slot each (in navbar order)
// and the rest go under "More". Four plus More is what fits at 360px.
// Each is [idle, active]: as in M3's navigation bar, the selected
// destination's icon is filled. (The list and the scales have no filled form.)
export const BOTTOM_BAR_ICONS = {
  '/': [HomeIcon, HomeFilledIcon],
  '/mergers': [ListIcon, ListIcon],
  '/phase-2': [BalanceIcon, BalanceIcon],
  '/digest': [NewspaperIcon, NewspaperFilledIcon],
};
export const bottomBarLinks = navLinks.filter(({ path }) => BOTTOM_BAR_ICONS[path]);
export const bottomMoreLinks = navLinks.filter(({ path }) => !BOTTOM_BAR_ICONS[path]);

// The height the bottom bar takes, published as --bottom-bar so the page can
// leave room for it (App.jsx pads the layout by it).
export const BOTTOM_BAR_HEIGHT = '5rem';

// An M3 icon button: a 40px circle with a state layer on hover.
export const ICON_BUTTON =
  'press-morph inline-flex items-center justify-center h-10 w-10 rounded-full text-gray-600 hover:text-gray-900 hover:bg-gray-900/[0.08] focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2';

// A desktop nav pill (a link, or the condensed layout's "More" button) in
// either state.
export const NAV_PILL =
  'press-morph relative inline-flex items-center h-10 px-4 rounded-full text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2';
export const NAV_PILL_ACTIVE = 'bg-secondary-container text-on-secondary-container font-semibold';
export const NAV_PILL_IDLE = 'text-gray-600 font-medium hover:text-gray-900 hover:bg-gray-900/[0.08]';

// One bottom-bar destination: the icon in M3's pill indicator over its label.
export const BOTTOM_ITEM =
  'group flex h-full w-full flex-col items-center justify-center gap-1 rounded-2xl focus:outline-none focus-visible:ring-2 focus-visible:ring-primary';
export const bottomIndicatorClass = (active) =>
  `flex h-8 w-14 items-center justify-center rounded-full transition-all duration-300 ease-spring ${
    active ? 'bg-secondary-container text-on-secondary-container' : 'text-gray-600 group-hover:bg-gray-900/[0.08] group-active:bg-gray-900/[0.12]'
  }`;
export const bottomLabelClass = (active) =>
  `text-[11px] sm:text-xs whitespace-nowrap ${active ? 'font-bold text-gray-900' : 'font-medium text-gray-600'}`;
