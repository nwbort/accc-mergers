import { CONFETTI } from '../constants/mergedTones';
import { shapeClipPath } from '../utils/materialShapes';

/**
 * Australia Merged's confetti: Material shapes scattered over a sheet,
 * bobbing out of step and turning a little when the card is hovered.
 *
 * Shared by the dashboard banner and the deck's opening and closing cards,
 * and drawn from the same palette as the link card
 * (scripts/generate/merged_og.py), so all three read as the same thing. The
 * parent must be `relative overflow-hidden` and carry `group` for the hover
 * turn. Everything is in pixels and fixed lists, because `clip-path: path()`
 * is pixels and the banner is prerendered.
 */

/**
 * One piece: `{shape, colour, right, top, size, turn, drift, delay, phone}`.
 * `right` and `top` are percentages of the parent, `size` pixels, `turn` its
 * resting angle, `drift`/`delay` its bob in seconds, and `phone: false` hides
 * it below the `sm` breakpoint, where the text needs the room.
 */
function Piece({ shape, colour, right, top, size, turn = 0, drift = 9, delay = 0, phone = true }) {
  return (
    <span
      aria-hidden="true"
      className={`pointer-events-none absolute ${phone ? '' : 'hidden sm:block'}`}
      style={{ right: `${right}%`, top: `${top}%`, width: size, height: size }}
    >
      {/* Drift on the outer span, the hover turn on the inner one, so the two
          transforms don't overwrite each other. */}
      <span
        className="block h-full w-full animate-m3-drift motion-reduce:animate-none"
        style={{ animationDuration: `${drift}s`, animationDelay: `${delay}s` }}
      >
        <span
          className="block h-full w-full rotate-[var(--turn)] transition-transform duration-700 ease-m3-spring group-hover:rotate-[var(--spin)] group-hover:scale-110 motion-reduce:transition-none"
          style={{
            backgroundColor: CONFETTI[colour],
            clipPath: shapeClipPath(shape, size),
            '--turn': `${turn}deg`,
            '--spin': `${turn + 45}deg`,
          }}
        />
      </span>
    </span>
  );
}

export default function ShapeConfetti({ pieces }) {
  return pieces.map((piece, i) => <Piece key={i} {...piece} />);
}
