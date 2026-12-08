/**
 * The colour each kind of event wears on the dashboard's day timelines
 * (UpcomingEventsTimeline, RecentEventsTimeline, drawn by EventDayTimeline),
 * one entry per colour family so the two tables of event types can't drift:
 *
 * - `tile`: the cookie-shaped icon tile, a tonal container (the family's 100
 *   with its 800 ink), as the app's event tiles are.
 * - `text`: the type's name on the row's meta line, plain text in the
 *   family's 700 rather than the bordered pastel chip it used to sit in. All
 *   clear 4.5:1 on white and on the hover tint.
 * - `hover`: the row's hover and focus fill, and `hoverText` its name, so a
 *   row lights up in its own event's colour rather than always green.
 *
 * Full class strings so Tailwind's scanner keeps them.
 */
export const EVENT_ACCENTS = {
  blue: {
    tile: 'bg-blue-100 text-blue-800',
    text: 'text-blue-700',
    hover: 'hover:bg-blue-50 focus-visible:bg-blue-50',
    hoverText: 'group-hover:text-blue-800',
  },
  sky: {
    tile: 'bg-sky-100 text-sky-800',
    text: 'text-sky-700',
    hover: 'hover:bg-sky-50 focus-visible:bg-sky-50',
    hoverText: 'group-hover:text-sky-800',
  },
  teal: {
    tile: 'bg-teal-100 text-teal-800',
    text: 'text-teal-700',
    hover: 'hover:bg-teal-50 focus-visible:bg-teal-50',
    hoverText: 'group-hover:text-teal-800',
  },
  emerald: {
    tile: 'bg-emerald-100 text-emerald-800',
    text: 'text-emerald-700',
    hover: 'hover:bg-emerald-50 focus-visible:bg-emerald-50',
    hoverText: 'group-hover:text-emerald-800',
  },
  amber: {
    tile: 'bg-amber-100 text-amber-800',
    text: 'text-amber-800',
    hover: 'hover:bg-amber-50 focus-visible:bg-amber-50',
    hoverText: 'group-hover:text-amber-900',
  },
  orange: {
    tile: 'bg-orange-100 text-orange-800',
    text: 'text-orange-700',
    hover: 'hover:bg-orange-50 focus-visible:bg-orange-50',
    hoverText: 'group-hover:text-orange-800',
  },
  rose: {
    tile: 'bg-rose-100 text-rose-800',
    text: 'text-rose-700',
    hover: 'hover:bg-rose-50 focus-visible:bg-rose-50',
    hoverText: 'group-hover:text-rose-800',
  },
  purple: {
    tile: 'bg-purple-100 text-purple-800',
    text: 'text-purple-700',
    hover: 'hover:bg-purple-50 focus-visible:bg-purple-50',
    hoverText: 'group-hover:text-purple-800',
  },
  primary: {
    tile: 'bg-primary-container text-on-primary-container',
    text: 'text-primary',
    hover: 'hover:bg-primary/[0.06] focus-visible:bg-primary/[0.06]',
    hoverText: 'group-hover:text-primary',
  },
  gray: {
    tile: 'bg-surface-container text-gray-700',
    text: 'text-gray-700',
    hover: 'hover:bg-surface-container-low focus-visible:bg-surface-container-low',
    hoverText: 'group-hover:text-gray-900',
  },
};
