import { FaSearch, FaChevronDown } from 'react-icons/fa';
import { FaEllipsis } from 'react-icons/fa6';
import BellIcon from '../components/BellIcon';
import NavLabel from '../components/NavLabel';
import { NAVBAR_SOCIAL_PROFILE } from '../constants/socialProfiles';
import {
  navLinks,
  mainNavLinks,
  moreNavLinks,
  BOTTOM_BAR_ICONS,
  bottomBarLinks,
  bottomMoreLinks,
  ICON_BUTTON,
  NAV_PILL,
  NAV_PILL_ACTIVE,
  NAV_PILL_IDLE,
  BOTTOM_ITEM,
  bottomIndicatorClass,
  bottomLabelClass,
} from '../constants/navbar';

function Pill({ path, label, active }) {
  return (
    <a
      href={path}
      aria-current={active ? 'page' : undefined}
      className={`${NAV_PILL} ${active ? NAV_PILL_ACTIVE : NAV_PILL_IDLE}`}
    >
      <NavLabel>{label}</NavLabel>
    </a>
  );
}

/**
 * The real Navbar (components/Navbar.jsx) as static HTML, for the prerendered
 * chrome around every page, with `path` highlighted as the Navbar highlights
 * the page it is on. Same table, classes and icons (constants/navbar.js), so
 * the bar doesn't change when React mounts and replaces it.
 *
 * The Navbar picks its layout from the viewport's width
 * (constants/navScreens.js), so this draws all three and lets the same widths
 * choose, as Tailwind screens: every link from `nav-full` up, Dashboard +
 * Mergers + More from `md`, and below that the phone layout (the links in the
 * bottom bar). The social link is left out of the condensed layout and below
 * `nav-social`, as the Navbar leaves it out. Until React mounts the buttons do
 * nothing; the links work.
 */
export default function StaticNavbar({ path = '' }) {
  const isActive = (p) => p === path;
  const moreActive = moreNavLinks.some((l) => isActive(l.path));
  const bottomMoreActive = bottomMoreLinks.some((l) => isActive(l.path));
  return (
    <>
      <nav aria-label="Main" className="fixed top-0 left-0 right-0 z-50 bg-surface-container-low">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex justify-between h-16 relative">
            <div className="flex items-center min-w-0">
              <a href="/" className="flex items-center rounded-full min-w-0">
                <span className="text-lg font-bold text-primary tracking-tight truncate">
                  australian merger tracker
                </span>
              </a>
              <div className="ml-8 hidden nav-full:flex gap-1">
                {navLinks.map((l) => (
                  <Pill key={l.path} {...l} active={isActive(l.path)} />
                ))}
              </div>
              <div className="ml-8 hidden md:flex nav-full:hidden items-center gap-1">
                {mainNavLinks.map((l) => (
                  <Pill key={l.path} {...l} active={isActive(l.path)} />
                ))}
                <button
                  type="button"
                  className={`${NAV_PILL} gap-1.5 ${moreActive ? NAV_PILL_ACTIVE : NAV_PILL_IDLE}`}
                  aria-expanded="false"
                  aria-haspopup="true"
                >
                  <NavLabel>More</NavLabel>
                  <FaChevronDown className="h-3 w-3" aria-hidden="true" />
                </button>
              </div>
            </div>
            <div className="flex items-center gap-0.5 flex-shrink-0">
              <a
                href={NAVBAR_SOCIAL_PROFILE.href}
                target="_blank"
                rel="noopener noreferrer me"
                className={`${ICON_BUTTON} ${NAVBAR_SOCIAL_PROFILE.hoverClass} hidden nav-social:inline-flex md:hidden nav-full:inline-flex`}
                aria-label={`mergers.fyi on ${NAVBAR_SOCIAL_PROFILE.name} (opens in a new tab)`}
                title={`Follow on ${NAVBAR_SOCIAL_PROFILE.name}`}
              >
                <NAVBAR_SOCIAL_PROFILE.Icon className="h-5 w-5" aria-hidden="true" />
              </a>
              <button type="button" className={ICON_BUTTON} aria-label="Search">
                <FaSearch className="h-[18px] w-[18px]" aria-hidden="true" />
              </button>
              <div className="relative">
                <button type="button" className={`relative ${ICON_BUTTON}`} aria-label="Notifications">
                  <BellIcon filled className="h-5 w-5" />
                </button>
              </div>
            </div>
          </div>
        </div>
      </nav>
      <nav
        aria-label="Mobile navigation"
        className="md:hidden fixed bottom-0 left-0 right-0 z-50 bg-surface-container"
        style={{ paddingBottom: 'env(safe-area-inset-bottom)' }}
      >
        <ul className="flex h-20 items-stretch justify-around px-1">
          {bottomBarLinks.map(({ path: p, label }) => {
            const Icon = BOTTOM_BAR_ICONS[p];
            const active = isActive(p);
            return (
              <li key={p} className="flex-1 min-w-0">
                <a href={p} aria-current={active ? 'page' : undefined} className={BOTTOM_ITEM}>
                  <span className={bottomIndicatorClass(active)}>
                    <Icon className="h-[18px] w-[18px]" aria-hidden="true" />
                  </span>
                  <span className={bottomLabelClass(active)}>{label}</span>
                </a>
              </li>
            );
          })}
          <li className="flex-1 min-w-0">
            <button type="button" aria-expanded="false" className={BOTTOM_ITEM}>
              <span className={bottomIndicatorClass(bottomMoreActive)}>
                <FaEllipsis className="h-[18px] w-[18px]" aria-hidden="true" />
              </span>
              <span className={bottomLabelClass(bottomMoreActive)}>More</span>
            </button>
          </li>
        </ul>
      </nav>
    </>
  );
}
