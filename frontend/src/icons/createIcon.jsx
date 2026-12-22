// An icon component: `className` (whose size classes override the default
// 1em), `size`, and anything else (aria-*, role, style) passed to the <svg>.
function createIcon(viewBox, d, displayName, svgProps) {
  function Icon({ className, size, ...rest }) {
    const dimension = size ?? '1em';
    return (
      <svg
        viewBox={viewBox}
        fill="currentColor"
        focusable="false"
        className={className}
        width={dimension}
        height={dimension}
        {...svgProps}
        {...rest}
      >
        <path d={d} />
      </svg>
    );
  }
  Icon.displayName = displayName;
  return Icon;
}

/**
 * Turns a Material Symbols SVG (its text, from a Vite `?raw` import) into an
 * icon component.
 *
 * Material Symbols draw on a 960-unit grid with 80 units of padding on every
 * side, the 2dp of a 24dp icon that M3 keeps clear around the glyph. The
 * viewBox here is that inner 800-unit live area, so an icon fills the box its
 * class gives it, as the Font Awesome glyphs it replaced did: a 20px icon is
 * then the live area of M3's 24dp icon, and existing sizes keep their visual
 * weight. `overflow="visible"` lets the few glyphs that reach into the padding
 * do so rather than be clipped.
 */
export function createSymbol(svg, displayName) {
  const match = svg.match(/<path d="([^"]+)"/);
  if (!match) throw new Error(`${displayName}: no <path d> in the Material Symbols SVG`);
  return createIcon('80 -880 800 800', match[1], displayName, { overflow: 'visible' });
}

/** A brand mark, from its own viewBox and path. */
export function createBrandIcon(viewBox, d, displayName) {
  return createIcon(viewBox, d, displayName);
}
