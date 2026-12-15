/**
 * The viewport widths at which the navbar changes layout, shared by the live
 * Navbar (which tests them with matchMedia) and Tailwind (tailwind.config.js
 * makes the two named ones screens, which the prerendered StaticNavbar and
 * prerender.js's bottom-bar padding use). One table, so the static bar that
 * shows before React mounts and the bar that replaces it change layout at the
 * same widths.
 *
 *   below `condensed`  the phone layout: brand, search and bell on top, the
 *                      links in the bottom bar (the social icon only from
 *                      `social` up)
 *   from `condensed`   Dashboard + Mergers + More, no social icon
 *   from `full`        every link, the social icon, search and bell
 *
 * Each sits a margin above the width its layout needs with Inter (the probes
 * in Navbar.jsx: about 340px of row for the phone layout with the social icon,
 * 615px condensed, 1069px full, plus the page gutter), so the layout the width
 * asks for always fits. The Navbar still measures, and steps down a layout
 * when one doesn't fit anyway (a larger default font size, say): that is the
 * only case where the static and live bars differ.
 *
 * Plain values and no imports: tailwind.config.js loads this in Node.
 */
export const NAV_SCREENS = {
  social: '390px',
  // Tailwind's own `md`, which StaticNavbar and prerender.js write as `md:`.
  condensed: '768px',
  full: '1200px',
};
