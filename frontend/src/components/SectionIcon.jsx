import MaterialShape from './MaterialShape';

// Container colour for the shape and the ink of the glyph on it, from the M3
// scheme (or, for the amber callouts, the referral yellow they are tinted from).
// Every pair keeps the glyph over 3:1 (WCAG 1.4.11).
const TONES = {
  primary: { shape: 'text-primary-container', icon: 'text-on-primary-container' },
  secondary: { shape: 'text-secondary-container', icon: 'text-on-secondary-container' },
  tertiary: { shape: 'text-tertiary-container', icon: 'text-on-tertiary-container' },
  deep: { shape: 'text-primary', icon: 'text-white' },
  amber: { shape: 'text-referral-fixed-dim', icon: 'text-on-referral-fixed' },
};

/**
 * A section's icon set in one of the app's Material shapes, as the dashboard's
 * stat cards and the digest's sections wear theirs: the shape marks the
 * section, the glyph says what it is. Each section on the merger page keeps
 * its own shape, and never one of the four outcome shapes (sunny, cookie4,
 * cookie12, gem), which mean a result wherever they appear.
 *
 * `turn` spins the shape a little when its card (a `group`) is hovered, for
 * a card you can press. Decorative: the section's title is always beside it.
 */
function SectionIcon({ shape, icon: Icon, tone = 'primary', turn = false }) {
  const colours = TONES[tone];
  return (
    <span className="relative flex h-12 w-12 flex-shrink-0 items-center justify-center" aria-hidden="true">
      <MaterialShape
        shape={shape}
        className={`absolute inset-0 h-12 w-12 ${colours.shape}${
          turn ? ' transition-transform duration-500 ease-spring group-hover:rotate-[40deg] group-hover:scale-110' : ''
        }`}
      />
      <Icon className={`relative h-5 w-5 ${colours.icon}`} />
    </span>
  );
}

export default SectionIcon;
