import { CONFETTI } from '../constants/mergedTones';
import { shapeClipPath } from '../utils/materialShapes';

// [shape, colour, angle deg, distance px, size px, spin deg]. A fixed fan
// rather than a random one, so a burst looks the same every time and the
// prerender and the browser agree. No red: this is the right-answer burst.
const PIECES = [
  ['sunny', 'mint', -100, 70, 16, 120],
  ['cookie4', 'amber', -55, 82, 14, -160],
  ['gem', 'cyan', -15, 76, 12, 200],
  ['cookie12', 'accent', 25, 88, 15, -90],
  ['clover4', 'sage', 65, 68, 13, 140],
  ['pentagon', 'amber', 110, 74, 12, -200],
  ['cookie6', 'cyan', 155, 80, 14, 160],
  ['sunny', 'accent', -160, 84, 13, -120],
  ['gem', 'mint', -130, 58, 10, 90],
  ['cookie4', 'cyan', -80, 96, 10, -60],
];

/**
 * A one-off pop of the deck's confetti, flying out from the middle of its
 * parent (which must be `relative`). Mount it when the moment happens — a
 * right answer, a perfect score — and it plays once; it draws nothing under
 * reduced motion. `scale` spreads it further for a bigger moment.
 */
export default function ConfettiBurst({ scale = 1 }) {
  return (
    <span aria-hidden="true" className="pointer-events-none absolute left-1/2 top-1/2 motion-reduce:hidden">
      {PIECES.map(([shape, colour, angle, distance, size, spin], i) => {
        const rad = (angle * Math.PI) / 180;
        const s = Math.round(size * 1.4 * Math.sqrt(scale));
        return (
          <span
            key={i}
            className="absolute animate-m3-burst"
            style={{
              width: s,
              height: s,
              marginLeft: -s / 2,
              marginTop: -s / 2,
              backgroundColor: CONFETTI[colour],
              clipPath: shapeClipPath(shape, s),
              animationDelay: `${(i % 3) * 30}ms`,
              '--dx': `${Math.round(Math.cos(rad) * distance * scale)}px`,
              '--dy': `${Math.round(Math.sin(rad) * distance * scale)}px`,
              '--rot': `${spin}deg`,
            }}
          />
        );
      })}
    </span>
  );
}
