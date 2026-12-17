/**
 * The site's Material 3 colour scheme, worked out by Google's
 * material-color-utilities from the brand green, the way an M3 app derives
 * its scheme from a seed colour.
 *
 * The result is written to m3-theme.json, which tailwind.config.js reads, so
 * neither the build nor the browser runs the library. Regenerate it with
 * `npm run theme` after changing anything here; __tests__/m3Theme.test.js
 * fails while the JSON and this module disagree, and holds the scheme's
 * contrast pairs to WCAG.
 *
 * Variant: TonalSpot, M3's default, on the 2025 colour spec (the one M3
 * Expressive ships with). One departure: `primary` stays the brand green
 * itself, as it does in the Android app's scheme (ui/theme/Theme.kt). Tonal
 * spot would move it to a lighter, more saturated tone of the same hue, which
 * is no longer the colour the site and the app are known by. Every other role
 * (the containers, the surfaces, outlines, error) is the library's.
 *
 * The greys: Tailwind's `gray` scale is replaced by tones of the scheme's
 * neutral palette, so the codebase's many `text-gray-*`/`bg-gray-*` classes
 * land in the same tonal family as the surfaces. Each step is the M3 tone
 * nearest the lightness of the Tailwind grey it replaces, nudged where text
 * contrast needs it (gray-500 is the muted text on every surface).
 *
 * The colours that carry meaning (an outcome, an event's kind) are M3 custom
 * colours, each worked out from the colour the site and the Android app drew
 * it in before, the way M3 adds a colour of its own to a scheme:
 *
 * - Harmonised. The source's hue is turned toward the seed with the library's
 *   Blend.harmonize (half the gap, at most 15°), so it sits in the brand
 *   green's family rather than Tailwind's. That is the greens and blues. The
 *   warm colours and purple are left alone, as the scheme's own error colour
 *   is: harmonising pulls red toward orange, orange toward yellow, yellow
 *   toward lime and purple toward indigo, and each of those is told apart
 *   from its neighbour by hue (a refusal from a suspension, a cessation from
 *   an appeal).
 * - Tonal. Each becomes one tonal palette (one hue, one chroma), its chroma
 *   capped at the scheme's error palette's, so no custom colour is louder than
 *   the loudest colour M3 put in the scheme.
 * - Roles at fixed tones, as the scheme's own: the colour at 40 with white on
 *   it, its container at 90 with its ink at 30. An outcome gets all four
 *   (`approved`, `on-approved`, `approved-container`, `on-approved-container`;
 *   likewise `refused`, `ceased`, `suspended`, `referral`). The dashboard's
 *   event kinds, named after their hue (`blue`, `teal`, …), need only the
 *   container and its ink.
 *
 * Yellow is the one colour tone 40 can't carry: there it is brown. The
 * referral's solid form is M3's fixed-dim tone (80) with the on-fixed ink
 * (10) instead, the same yellow it always was. The waiver badge is the same
 * yellow (issue #668) under a name of its own, and gets the same pair.
 *
 * The flags a matter can carry beside its outcome get the four roles too:
 * `appeal` (a Tribunal appeal or a Federal Court judicial review, the indigo
 * the detail header washes to) and `refiled` (a waiver declined and re-filed
 * as a notification). `new-item` is a flag of the reader's rather than the
 * matter's: the dashboard's "New" badge and ring, for a card the visitor
 * hasn't seen. Pinned to blue-700, a true blue, so it is told apart from the
 * refile's cyan and the appeal's indigo, both of which share its row.
 *
 * The colour families (`phase-1`, `phase-2`, `tribunal-appeal`, …: a
 * DEFAULT, `light`, `dark` and `pale` each) predate the scheme and are used
 * all over the digest, the quarterly report and the timelines. Each is now one
 * of these tonal palettes, read at the scheme's tones: DEFAULT the colour (40),
 * `dark` its container ink (30), so text stays on `dark` as it always has,
 * `light` the fixed-dim tone (80) and `pale` the container (90). A yellow
 * family's DEFAULT is its fixed-dim tone, as the referral's is. Where a family
 * means an outcome (`cleared`, `declined`, `ceased`) it is that outcome's
 * palette, so the two can't drift.
 *
 * Tailwind's own hue scales are left as they are: rebuilt as single tonal
 * palettes, amber goes peach at the light end, and harmonised step by step,
 * sky, cyan and teal close up on each other, and those are told apart by hue.
 */
import {
  Blend,
  Hct,
  argbFromHex,
  hexFromArgb,
  DynamicScheme,
  SchemeTonalSpot,
  TonalPalette,
  Variant,
  MaterialDynamicColors,
} from '@material/material-color-utilities';
import tailwindColors from 'tailwindcss/colors';

export const SEED = '#335145';

// The page behind everything, pinned to the colour it was before the redesign
// (Tailwind's slate-50), as `primary` is pinned to the brand. Readers missed
// it: on the scheme's own surface-container-low, a pale green, the brand
// colour ran from the page through every control, and green could no longer
// say "approved".
export const PAGE = '#f8fafc';

// The neutrals, in place of TonalSpot's, which carry the seed's green into
// every surface, outline and grey. A cool grey near slate-50's own hue, at
// little more chroma than slate-50 has, so the greys read as the Tailwind
// greys the site used to have. Secondary takes the neutral-variant palette
// too: its container is the fill of every tonal control (the search field's
// neighbours, filter and sort, the selected nav item), and in the seed's hue
// those were mint. Colour on the page is then left to mean something.
const NEUTRAL = { hue: 230, chroma: 4 };
const NEUTRAL_VARIANT = { hue: 230, chroma: 6 };

const ROLES = {
  'primary-container': 'primaryContainer',
  'on-primary-container': 'onPrimaryContainer',
  secondary: 'secondary',
  'secondary-container': 'secondaryContainer',
  'on-secondary-container': 'onSecondaryContainer',
  tertiary: 'tertiary',
  'on-tertiary': 'onTertiary',
  'tertiary-container': 'tertiaryContainer',
  'on-tertiary-container': 'onTertiaryContainer',
  error: 'error',
  'error-container': 'errorContainer',
  'on-error-container': 'onErrorContainer',
  'on-surface': 'onSurface',
  'on-surface-variant': 'onSurfaceVariant',
  outline: 'outline',
  'outline-variant': 'outlineVariant',
  surface: 'surface',
  'surface-dim': 'surfaceDim',
  'surface-container-lowest': 'surfaceContainerLowest',
  'surface-container-low': 'surfaceContainerLow',
  'surface-container': 'surfaceContainer',
  'surface-container-high': 'surfaceContainerHigh',
  'surface-container-highest': 'surfaceContainerHighest',
};

// Tailwind grey step -> neutral-palette tone (M3 tone = CIE L*).
const GRAY_TONES = {
  50: 98, 100: 95, 200: 91, 300: 84, 400: 66, 500: 44,
  600: 34, 700: 26, 800: 17, 900: 10, 950: 5,
};

// M3 custom colours, each from the colour the site and the Android app drew
// it in before (the app's statusColors are these same Tailwind fills).
// Outcomes get the four roles a scheme colour has; the dashboard's event
// categories, named after their hue, need only the container pair.
const OUTCOMES = {
  approved: tailwindColors.emerald[700],
  refused: tailwindColors.red[700],
  ceased: tailwindColors.purple[700],
  // amber-600, not the orange-700 it was: at the roles' tone 40, orange-700
  // lands 12° from the refusal's red and its tint was the refusal's own pink.
  suspended: tailwindColors.amber[600],
  referral: tailwindColors.amber[400],
};
// Outcome colours pinned to their source, as `primary` is to the brand. At
// tone 40 the approval's emerald goes dark enough to read as the brand green
// beside it, which is what made a cleared matter and a live one (the brand's
// colour) hard to tell apart; emerald-700 itself still carries white text at
// 5.5:1. Its container roles stay the palette's.
const PINNED = {
  approved: tailwindColors.emerald[700],
  // At tone 40 the blue goes slate; blue-700 carries white at 6.7:1.
  'new-item': tailwindColors.blue[700],
};
// Flags a matter carries beside its outcome: the four roles, as an outcome.
const FLAGS = {
  appeal: tailwindColors.indigo[700],
  refiled: tailwindColors.cyan[700],
  'new-item': tailwindColors.blue[700],
};
// The waiver badge's yellow: the referral's source, under its own name.
const WAIVER = tailwindColors.amber[400];
const CATEGORIES = ['blue', 'sky', 'teal', 'emerald', 'amber', 'orange', 'rose', 'purple'];

// The pre-scheme colour families, each as one palette: an outcome's own, or
// the DEFAULT it was drawn in before. `yellow` marks a family whose DEFAULT
// is a light fill carrying dark text, read at the fixed-dim tone (and its
// `light` a step darker, at 70, so a border still shows against it).
const FAMILIES = {
  'new-merger': { source: '#5B3758' },
  cleared: { outcome: 'approved' },
  declined: { outcome: 'refused' },
  ceased: { outcome: 'ceased' },
  'tribunal-appeal': { source: '#2563eb' },
  'phase-1': { source: '#B8935C' },
  'phase-2': { source: '#52489c' },
  'phase-2-referral': { source: '#d97706' },
  waiver: { source: WAIVER, yellow: true },
};
const FAMILY_TONES = { DEFAULT: 40, light: 80, dark: 30, pale: 90 };

// Left unharmonised, as M3 leaves its error colour, wherever the turn toward
// the seed would carry a colour toward a neighbour it is told apart from:
// red toward orange, the referral's yellow toward lime, the suspension's
// orange toward that yellow, the cessation's purple toward the appeal indigo,
// the appeal's indigo toward the Tribunal blue, the refile's cyan toward the
// teal event tile; and the families in those same hues (the new merger's
// plum, the phase tan, the Phase 2 violet, the referral orange, the waiver
// yellow). The Tribunal blue is harmonised, as the event blue is.
const UNHARMONISED = new Set([
  'refused', 'referral', 'suspended', 'ceased', 'rose', 'amber', 'orange', 'purple',
  'appeal', 'refiled', 'new-item', 'waiver', 'new-merger', 'phase-1', 'phase-2', 'phase-2-referral',
]);

// A role is a fixed tone, as in the scheme. `fixed-dim` and its ink are the
// one pair outside the usual four, for the referral's yellow: see the top.
const ROLE_TONES = [['%s', 40], ['on-%s', 100], ['%s-container', 90], ['on-%s-container', 30]];
const CONTAINER_TONES = ROLE_TONES.slice(2);
const FIXED_TONES = [['%s-fixed-dim', 80], ['on-%s-fixed', 10]];

// No custom colour is louder than the loudest palette in the scheme, its
// error palette (chroma 60 on the 2025 spec).
const chromaCap = (scheme) => scheme.errorPalette.chroma;

/** A custom colour's tonal palette, harmonised toward the seed unless exempt. */
function customPalette(name, hex, seed, cap) {
  const argb = UNHARMONISED.has(name) ? argbFromHex(hex) : Blend.harmonize(argbFromHex(hex), seed);
  const hct = Hct.fromInt(argb);
  return TonalPalette.fromHueAndChroma(hct.hue, Math.min(hct.chroma, cap));
}

function addRoles(colors, name, palette, tones) {
  for (const [role, t] of tones) colors[role.replace('%s', name)] = hexFromArgb(palette.tone(t));
}

export function buildTheme() {
  const source = Hct.fromInt(argbFromHex(SEED));
  const tonalSpot = new SchemeTonalSpot(source, false, 0, '2025', 'phone');
  const neutralVariant = TonalPalette.fromHueAndChroma(NEUTRAL_VARIANT.hue, NEUTRAL_VARIANT.chroma);
  const scheme = new DynamicScheme({
    sourceColorHct: source,
    variant: Variant.TONAL_SPOT,
    contrastLevel: 0,
    isDark: false,
    specVersion: '2025',
    platform: 'phone',
    primaryPalette: tonalSpot.primaryPalette,
    secondaryPalette: neutralVariant,
    tertiaryPalette: tonalSpot.tertiaryPalette,
    neutralPalette: TonalPalette.fromHueAndChroma(NEUTRAL.hue, NEUTRAL.chroma),
    neutralVariantPalette: neutralVariant,
    errorPalette: tonalSpot.errorPalette,
  });
  const colors = { primary: SEED, 'on-primary': '#ffffff' };
  for (const [name, role] of Object.entries(ROLES)) {
    colors[name] = hexFromArgb(MaterialDynamicColors[role].getArgb(scheme));
  }
  colors['surface-container-low'] = PAGE;
  // The Australia Merged deck (/merged, the `m3-*` aliases) keeps TonalSpot's
  // own roles, its green surfaces and secondary included: the deck is drawn
  // in the Android app's language and was never part of the site's chrome.
  const deck = { primary: SEED, 'on-primary': '#ffffff' };
  for (const [name, role] of Object.entries(ROLES)) {
    deck[name] = hexFromArgb(MaterialDynamicColors[role].getArgb(tonalSpot));
  }
  const gray = {};
  for (const [step, t] of Object.entries(GRAY_TONES)) {
    gray[step] = hexFromArgb(scheme.neutralPalette.tone(t));
  }

  const seed = argbFromHex(SEED);
  const cap = chromaCap(scheme);
  for (const [name, hex] of Object.entries(OUTCOMES)) {
    addRoles(colors, name, customPalette(name, hex, seed, cap), ROLE_TONES);
    if (PINNED[name]) colors[name] = PINNED[name];
  }
  addRoles(colors, 'referral', customPalette('referral', OUTCOMES.referral, seed, cap), FIXED_TONES);
  for (const [name, hex] of Object.entries(FLAGS)) {
    addRoles(colors, name, customPalette(name, hex, seed, cap), ROLE_TONES);
    if (PINNED[name]) colors[name] = PINNED[name];
  }
  const waiver = customPalette('waiver', WAIVER, seed, cap);
  addRoles(colors, 'waiver', waiver, [...CONTAINER_TONES, ...FIXED_TONES]);
  for (const hue of CATEGORIES) {
    // Amber is the referral's yellow, which the 700 step has already left.
    const source = hue === 'amber' ? OUTCOMES.referral : tailwindColors[hue][700];
    const palette = customPalette(hue, source, seed, cap);
    addRoles(colors, hue, palette, CONTAINER_TONES);
    // Amber also gets the fixed-dim tone, the bright amber a marker needs (the
    // upcoming-events timeline's "in the next few days" dot): its ink is
    // brown at marker size.
    if (hue === 'amber') addRoles(colors, hue, palette, [FIXED_TONES[0]]);
  }

  const families = {};
  for (const [name, { source, outcome, yellow }] of Object.entries(FAMILIES)) {
    const palette = customPalette(outcome ?? name, source ?? OUTCOMES[outcome], seed, cap);
    const tones = yellow ? { ...FAMILY_TONES, DEFAULT: 80, light: 70 } : FAMILY_TONES;
    families[name] = Object.fromEntries(
      Object.entries(tones).map(([shade, t]) => [shade, hexFromArgb(palette.tone(t))]),
    );
    if (PINNED[outcome]) families[name].DEFAULT = PINNED[outcome];
  }

  return { seed: SEED, variant: 'tonalSpot', spec: '2025', colors, gray, families, deck };
}
