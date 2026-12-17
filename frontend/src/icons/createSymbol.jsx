/**
 * Turns a Material Symbols SVG (its text, from a Vite `?raw` import) into an
 * icon component with react-icons' props: `className` (whose size classes
 * override the default 1em), `size`, and anything else (aria-*, role,
 * style) passed to the <svg>.
 *
 * Material Symbols draw on a 960-unit grid with 80 units of padding on every
 * side, the 2dp of a 24dp icon that M3 keeps clear around the glyph. The
 * viewBox here is that inner 800-unit live area, so an icon fills the box its
 * class gives it, as the Font Awesome glyphs it replaced did: a 20px icon is
 * then the live area of M3's 24dp icon, and existing sizes keep their visual
 * weight. `overflow="visible"` lets the few glyphs that reach into the padding
 * do so rather than be clipped.
 */
const VIEW_BOX = '80 -880 800 800';

export function createSymbol(svg, displayName) {
  const match = svg.match(/<path d="([^"]+)"/);
  if (!match) throw new Error(`${displayName}: no <path d> in the Material Symbols SVG`);
  const d = match[1];

  function SymbolIcon({ className, size, ...rest }) {
    // As react-icons: 1em unless sized, and a size class overrides it.
    const dimension = size ?? '1em';
    return (
      <svg
        viewBox={VIEW_BOX}
        fill="currentColor"
        overflow="visible"
        focusable="false"
        className={className}
        width={dimension}
        height={dimension}
        {...rest}
      >
        <path d={d} />
      </svg>
    );
  }
  SymbolIcon.displayName = displayName;
  return SymbolIcon;
}
