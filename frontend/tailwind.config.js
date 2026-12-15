import { readFileSync } from 'node:fs';
// The extension is needed: tailwindcss has no exports map, and Node's ESM
// loader (which Tailwind tries before jiti) won't guess it.
import defaultTheme from 'tailwindcss/defaultTheme.js';
import { NAV_SCREENS } from './src/constants/navScreens.js';

// Generated, never hand-edited: see src/theme/m3.js.
const m3 = JSON.parse(readFileSync(new URL('./src/theme/m3-theme.json', import.meta.url), 'utf8'));

// Tailwind's screens plus the navbar's two of its own (`nav-social:`,
// `nav-full:`; see src/constants/navScreens.js), in width order. Not under
// `extend`, which would append them after 2xl: min-width variants only
// cascade correctly when the screens are sorted.
const screens = Object.fromEntries(
  Object.entries({
    ...defaultTheme.screens,
    'nav-social': NAV_SCREENS.social,
    'nav-full': NAV_SCREENS.full,
  }).sort(([, a], [, b]) => parseFloat(a) - parseFloat(b)),
);

/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
    // The build-time prerenderer emits Tailwind classes of its own for the
    // static HTML crawlers and first paint see. Without this entry those
    // classes are purged from the stylesheet and the prerendered pages render
    // as unstyled text until React mounts.
    "./prerender.js",
  ],
  theme: {
    screens,
    extend: {
      colors: {
        // Material 3 colour roles, built by Google's material-color-utilities
        // from the brand green (src/theme/m3.js, written to m3-theme.json by
        // `npm run theme`). Cards are `surface-container-lowest` (white) on a
        // `surface-container-low` page: M3 tells surfaces apart by tone, not
        // by shadow. Also the custom colours: each outcome's role set
        // (`approved`, `approved-container`, …) and the event kinds'
        // containers (`blue-container`, …), harmonised to the brand green.
        ...m3.colors,
        // /merged (the Australia Merged deck) was built before this theme
        // landed, on the same roles namespaced `m3-*`. Kept as an alias of the
        // generated scheme so the deck needs no rewrite; new code uses the
        // unprefixed roles.
        m3: m3.colors,
        'primary-light': '#4a6d5e',
        'primary-dark': '#223a30',
        accent: '#10b981',
        'accent-light': '#34d399',
        'accent-dark': '#059669',
        // Tailwind's grey, replaced by tones of the scheme's neutral palette
        // so every `text-gray-*` and `bg-gray-*` in the codebase sits in the
        // same tonal family as the surfaces. Contrast pinned by
        // src/theme/__tests__/m3Theme.test.js.
        gray: m3.gray,
        // Custom theme colors for digest sections
        'new-merger': {
          DEFAULT: '#5B3758',
          light: '#8B6787',
          dark: '#3D2539',
          pale: '#F3EBF2',
        },
        // `dark` is the shade used for text on white/pale surfaces, so it
        // has to clear 4.5:1 there (WCAG 1.4.3) — the DEFAULT green is a fill
        // colour and only reaches 2.5:1 as small text.
        'cleared': {
          DEFAULT: '#10b981',
          light: '#34d399',
          dark: '#047857',
          pale: '#D1FAE5',
        },
        'declined': {
          DEFAULT: '#f49097',
          light: '#F9B5BA',
          dark: '#C42A38',
          pale: '#FEE7E9',
        },
        // The family and the outcome share a name, so the family's DEFAULT
        // is the outcome's M3 colour role (src/theme/m3.js) and `bg-ceased`
        // means the same thing wherever it is written.
        'ceased': {
          DEFAULT: m3.colors.ceased,
          light: '#c084fc',
          dark: '#7e22ce',
          pale: '#faf5ff',
        },
        'tribunal-appeal': {
          DEFAULT: '#2563eb',
          light: '#60a5fa',
          dark: '#1d4ed8',
          pale: '#DBEAFE',
        },
        'phase-1': {
          DEFAULT: '#B8935C',
          light: '#D4B384',
          // Deep enough to clear 4.5:1 as small text on both white and the
          // pale fill it's paired with in the phase pills.
          dark: '#6F562F',
          pale: '#FCECC9',
        },
        'phase-2': {
          DEFAULT: '#52489c',
          light: '#7B72B8',
          dark: '#3A3372',
          pale: '#E8E5F3',
        },
        'phase-2-referral': {
          DEFAULT: '#d97706',
          light: '#f59e0b',
          dark: '#b45309',
          pale: '#fef3c7',
        },
        // Waiver merger type. Currently the same amber family as
        // phase-2-referral (see issue #668) — kept as a distinct token so the
        // two unrelated concepts can diverge without a find-and-replace.
        'waiver': {
          DEFAULT: '#fbbf24',
          light: '#fcd34d',
          dark: '#b45309',
          pale: '#fffbeb',
        },
      },
      // M3 elevation levels, tinted toward the neutral palette. Cards rest at
      // level 0 (tone does the work) and rise to level 2 on hover; menus and
      // dialogs sit at level 3.
      boxShadow: {
        'glass': '0 1px 3px 1px rgba(20, 27, 24, 0.08), 0 1px 2px rgba(20, 27, 24, 0.12)',
        'card': '0 0 0 0 rgba(0, 0, 0, 0)',
        'card-hover': '0 2px 6px 2px rgba(20, 27, 24, 0.08), 0 1px 2px rgba(20, 27, 24, 0.12)',
        'elevated': '0 4px 8px 3px rgba(20, 27, 24, 0.1), 0 1px 3px rgba(20, 27, 24, 0.14)',
      },
      // Material 3 Expressive's rounder shape scale (the app's AppShapes):
      // chips and badges 8, fields 12, small cards 16, cards 24, hero blocks
      // and dialogs 32.
      borderRadius: {
        'md': '0.5rem',
        'lg': '0.75rem',
        'xl': '1rem',
        '2xl': '1.5rem',
        '3xl': '2rem',
        '4xl': '2.5rem',
        // /merged's namespaced copy of the app's AppShapes, from before the
        // site's own scale was rounded. Kept so the deck needs no rewrite.
        'm3-xs': '0.5rem',
        'm3-sm': '0.75rem',
        'm3-md': '1.25rem',
        'm3-lg': '1.5rem',
        'm3-xl': '2rem',
      },
      // M3 motion: the emphasized curve for things that move or fade, and an
      // expressive spring (a little overshoot) for things that grow, press or
      // change shape. The default curve is the emphasized one, so every
      // `transition-*` utility moves the M3 way.
      transitionTimingFunction: {
        DEFAULT: 'cubic-bezier(0.2, 0, 0, 1)',
        'emphasized': 'cubic-bezier(0.2, 0, 0, 1)',
        'spring': 'cubic-bezier(0.34, 1.45, 0.64, 1)',
        // /merged's names for the same two curves.
        'm3-emphasized': 'cubic-bezier(0.2, 0, 0, 1)',
        'm3-spring': 'cubic-bezier(0.34, 1.45, 0.64, 1)',
      },
      backdropBlur: {
        'xs': '2px',
      },
      animation: {
        'gradient': 'gradient 8s ease infinite',
        'fade-in': 'fadeIn 0.3s cubic-bezier(0.2, 0, 0, 1)',
        'slide-up': 'slideUp 0.35s cubic-bezier(0.34, 1.45, 0.64, 1)',
        'pop-in': 'popIn 0.4s cubic-bezier(0.34, 1.45, 0.64, 1)',
        // A card revealed by "Show more" (CardCollapseGrid), rising and
        // springing into place. `both` so a staggered card waits unseen.
        'card-in': 'cardIn 0.5s cubic-bezier(0.34, 1.45, 0.64, 1) both',
        'pulse-soft': 'pulseSoft 2s ease-in-out infinite',
        // /merged: a card's contents springing in as it lands.
        'm3-rise': 'm3Rise 0.42s cubic-bezier(0.34, 1.45, 0.64, 1) both',
        'm3-pop': 'm3Pop 0.38s cubic-bezier(0.34, 1.45, 0.64, 1) both',
        'm3-nudge-up': 'm3NudgeUp 1.9s cubic-bezier(0.2, 0, 0, 1) infinite',
        'm3-nudge-down': 'm3NudgeDown 1.9s cubic-bezier(0.2, 0, 0, 1) infinite',
        // The Australia Merged banner's confetti, bobbing. Each piece sets its
        // own duration and delay so they never move in step.
        'm3-drift': 'm3Drift 9s ease-in-out infinite',
        // /merged: a right answer's confetti, a wrong answer's shake, the
        // score chip's bump and an outcome watermark's slow turn.
        'm3-burst': 'm3Burst 0.9s cubic-bezier(0.2, 0, 0, 1) both',
        'm3-wobble': 'm3Wobble 0.5s cubic-bezier(0.2, 0, 0, 1) both',
        'm3-bump': 'm3Bump 0.45s cubic-bezier(0.34, 1.45, 0.64, 1) both',
        'm3-turn': 'm3Turn 80s linear infinite',
      },
      keyframes: {
        m3Burst: {
          '0%': { opacity: '0', transform: 'translate(0, 0) scale(0.3) rotate(0deg)' },
          '15%': { opacity: '1' },
          '70%': { opacity: '1' },
          '100%': { opacity: '0', transform: 'translate(var(--dx), var(--dy)) scale(1) rotate(var(--rot))' },
        },
        m3Wobble: {
          '0%, 100%': { transform: 'rotate(0)' },
          '20%': { transform: 'rotate(-14deg)' },
          '40%': { transform: 'rotate(11deg)' },
          '60%': { transform: 'rotate(-7deg)' },
          '80%': { transform: 'rotate(4deg)' },
        },
        m3Bump: {
          '0%': { transform: 'scale(1)' },
          '40%': { transform: 'scale(1.22)' },
          '100%': { transform: 'scale(1)' },
        },
        m3Turn: {
          '0%': { transform: 'rotate(0deg)' },
          '100%': { transform: 'rotate(360deg)' },
        },
        m3Drift: {
          '0%, 100%': { transform: 'translate(0, 0)' },
          '33%': { transform: 'translate(-4px, -7px)' },
          '66%': { transform: 'translate(3px, 4px)' },
        },
        // The deck's start hint: a drift and back, not a bounce, so it reads
        // as direction rather than as an alert. Up for a swipe on touch, down
        // for a scroll or the down-arrow key on a desktop.
        m3NudgeUp: {
          '0%, 55%, 100%': { transform: 'translateY(0)' },
          '28%': { transform: 'translateY(-7px)' },
        },
        m3NudgeDown: {
          '0%, 55%, 100%': { transform: 'translateY(0)' },
          '28%': { transform: 'translateY(7px)' },
        },
        gradient: {
          '0%, 100%': { backgroundPosition: '0% 50%' },
          '50%': { backgroundPosition: '100% 50%' },
        },
        fadeIn: {
          '0%': { opacity: '0' },
          '100%': { opacity: '1' },
        },
        slideUp: {
          '0%': { opacity: '0', transform: 'translateY(10px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        popIn: {
          '0%': { opacity: '0', transform: 'scale(0.92)' },
          '100%': { opacity: '1', transform: 'scale(1)' },
        },
        pulseSoft: {
          '0%, 100%': { opacity: '1' },
          '50%': { opacity: '0.5' },
        },
        cardIn: {
          '0%': { opacity: '0', transform: 'translateY(16px) scale(0.96)' },
          '100%': { opacity: '1', transform: 'none' },
        },
        m3Rise: {
          '0%': { opacity: '0', transform: 'translateY(10px)' },
          '100%': { opacity: '1', transform: 'none' },
        },
        m3Pop: {
          '0%': { opacity: '0', transform: 'scale(0.5)' },
          '100%': { opacity: '1', transform: 'none' },
        },
      },
    },
  },
  plugins: [],
}
