import { shapePath } from '../utils/materialShapes';

/**
 * One of Material 3 Expressive's shapes (utils/materialShapes.js) as an
 * inline SVG filled with `currentColor`, so its colour is a text utility
 * (`text-primary`). Decorative by default; anything it means has to be said
 * in words beside it, as the outcome glyphs do.
 *
 * `children` are drawn on top in the same 100×100 box, for a glyph inside the
 * shape.
 *
 * `hoverShape` morphs the outline into another shape while the nearest
 * `group` is hovered. Every shape's path has the same commands, so the CSS
 * `d` property tweens between them, as LoadingSpinner's SMIL does. A browser
 * without CSS `d` (Safari) keeps the resting shape and its other transitions.
 */
function MaterialShape({ shape, hoverShape, className = '', children, style }) {
  const morph = hoverShape && hoverShape !== shape;
  return (
    <svg
      viewBox="0 0 100 100"
      className={className}
      style={style}
      aria-hidden="true"
      focusable="false"
    >
      <path
        d={shapePath(shape)}
        fill="currentColor"
        className={
          morph
            ? '[d:var(--shape-rest)] group-hover:[d:var(--shape-hover)] transition-[d] duration-500 ease-spring motion-reduce:transition-none'
            : undefined
        }
        style={
          morph
            ? { '--shape-rest': `path('${shapePath(shape)}')`, '--shape-hover': `path('${shapePath(hoverShape)}')` }
            : undefined
        }
      />
      {children}
    </svg>
  );
}

export default MaterialShape;
