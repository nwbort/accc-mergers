/**
 * The colour each kind of event wears on the dashboard's day timelines
 * (UpcomingEventsTimeline, RecentEventsTimeline, drawn by EventDayTimeline),
 * one entry per colour family so the two tables of event types can't drift:
 *
 * - `tile`: the cookie-shaped icon tile, a tonal container (the family's M3
 *   container role with its on-container ink, src/theme/m3.js), as the app's
 *   event tiles are.
 * - `text`: the type's name on the row's meta line, plain text in the same
 *   ink rather than the bordered pastel chip it used to sit in. All clear
 *   4.5:1 on white and on the hover tint.
 * - `hover`: the row's hover and focus fill, M3's state layer (the ink at 8%,
 *   10% for focus), and `hoverText` its name, so a row lights up in its own
 *   event's colour rather than always green.
 *
 * Full class strings so Tailwind's scanner keeps them.
 */
export const EVENT_ACCENTS = {
  blue: {
    tile: 'bg-blue-container text-on-blue-container',
    text: 'text-on-blue-container',
    hover: 'hover:bg-on-blue-container/[0.08] focus-visible:bg-on-blue-container/[0.1]',
    hoverText: 'group-hover:text-on-blue-container',
  },
  sky: {
    tile: 'bg-sky-container text-on-sky-container',
    text: 'text-on-sky-container',
    hover: 'hover:bg-on-sky-container/[0.08] focus-visible:bg-on-sky-container/[0.1]',
    hoverText: 'group-hover:text-on-sky-container',
  },
  teal: {
    tile: 'bg-teal-container text-on-teal-container',
    text: 'text-on-teal-container',
    hover: 'hover:bg-on-teal-container/[0.08] focus-visible:bg-on-teal-container/[0.1]',
    hoverText: 'group-hover:text-on-teal-container',
  },
  emerald: {
    tile: 'bg-emerald-container text-on-emerald-container',
    text: 'text-on-emerald-container',
    hover: 'hover:bg-on-emerald-container/[0.08] focus-visible:bg-on-emerald-container/[0.1]',
    hoverText: 'group-hover:text-on-emerald-container',
  },
  amber: {
    tile: 'bg-amber-container text-on-amber-container',
    text: 'text-on-amber-container',
    hover: 'hover:bg-on-amber-container/[0.08] focus-visible:bg-on-amber-container/[0.1]',
    hoverText: 'group-hover:text-on-amber-container',
  },
  orange: {
    tile: 'bg-orange-container text-on-orange-container',
    text: 'text-on-orange-container',
    hover: 'hover:bg-on-orange-container/[0.08] focus-visible:bg-on-orange-container/[0.1]',
    hoverText: 'group-hover:text-on-orange-container',
  },
  rose: {
    tile: 'bg-rose-container text-on-rose-container',
    text: 'text-on-rose-container',
    hover: 'hover:bg-on-rose-container/[0.08] focus-visible:bg-on-rose-container/[0.1]',
    hoverText: 'group-hover:text-on-rose-container',
  },
  purple: {
    tile: 'bg-purple-container text-on-purple-container',
    text: 'text-on-purple-container',
    hover: 'hover:bg-on-purple-container/[0.08] focus-visible:bg-on-purple-container/[0.1]',
    hoverText: 'group-hover:text-on-purple-container',
  },
  primary: {
    tile: 'bg-primary-container text-on-primary-container',
    text: 'text-primary',
    hover: 'hover:bg-on-primary-container/[0.08] focus-visible:bg-on-primary-container/[0.1]',
    hoverText: 'group-hover:text-on-primary-container',
  },
  gray: {
    tile: 'bg-surface-container text-gray-700',
    text: 'text-gray-700',
    hover: 'hover:bg-on-surface/[0.08] focus-visible:bg-on-surface/[0.1]',
    hoverText: 'group-hover:text-gray-900',
  },
};
