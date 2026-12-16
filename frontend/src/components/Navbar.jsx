import { Link, useLocation } from 'react-router';
import { useState, useEffect, useLayoutEffect, useRef } from 'react';
import { FaSearch, FaBars, FaTimes, FaChevronDown } from 'react-icons/fa';
import { useTracking } from '../context/TrackingContext';
import NotificationPanel from './NotificationPanel';
import BellIcon from './BellIcon';
import { NAVBAR_SOCIAL_PROFILE } from '../constants/socialProfiles';
import { NAV_PAGES } from '../constants/navPages';

const SCROLL_HIDE_THRESHOLD_PX = 50;

// Every navbar link, for the full layout. The condensed layout's More menu and
// the phone menu leave out the ones marked fullNavbarOnly (constants/navPages.js).
const navLinks = NAV_PAGES.filter((p) => p.inNavbar)
  .sort((a, b) => a.navOrder - b.navOrder)
  .map(({ path, label, navbarLabel, shortcut, fullNavbarOnly }) => ({
    path,
    label: navbarLabel || label,
    shortcut,
    fullNavbarOnly: Boolean(fullNavbarOnly),
  }));
const compactNavLinks = navLinks.filter((link) => !link.fullNavbarOnly);

const mainNavLinks = compactNavLinks.slice(0, 2);
const moreNavLinks = compactNavLinks.slice(2);

// One desktop nav link. Full mode renders the whole of navLinks with it and
// condensed mode the first two, which is why it is a component rather than
// the same markup typed out under each branch.
function DesktopNavLink({ path, label, shortcut, active, showShortcutHint }) {
  return (
    <Link
      to={path}
      aria-current={active ? 'page' : undefined}
      className={`relative inline-flex items-center px-3 py-2 rounded-lg text-sm font-medium transition-all duration-150 ${
        active
          ? 'bg-primary/10 text-primary'
          : 'text-gray-500 hover:text-gray-900 hover:bg-gray-100/80'
      }`}
    >
      {label}
      {shortcut && showShortcutHint && (
        <span className="absolute -top-1 -right-1 flex items-center justify-center w-4 h-4 rounded bg-primary text-[10px] font-bold text-white shadow-sm animate-fade-in">
          {shortcut}
        </span>
      )}
    </Link>
  );
}

function Navbar({ onOpenSearch }) {
  const location = useLocation();
  const [isVisible, setIsVisible] = useState(true);
  const [lastScrollY, setLastScrollY] = useState(0);
  const [isScrolled, setIsScrolled] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const [notificationPanelOpen, setNotificationPanelOpen] = useState(false);
  const [showShortcutHints, setShowShortcutHints] = useState(false);
  const [navMode, setNavMode] = useState('full'); // 'full' | 'condensed' | 'mobile' | 'tiny'
  // In full mode, whether the fullNavbarOnly links fit too. They are the
  // first thing to go as the bar narrows, before the rest fold into More.
  const [fullShowsAll, setFullShowsAll] = useState(true);
  // Whether the hamburger layout has room for the social icon as well.
  const [mobileSocialFits, setMobileSocialFits] = useState(true);
  const containerRef = useRef(null);
  const probeFullRef = useRef(null);
  const probeFullCompactRef = useRef(null);
  const probeCondensedRef = useRef(null);
  const probeMobileRef = useRef(null);
  const probeMobileSocialRef = useRef(null);
  const moreMenuRef = useRef(null);
  const moreButtonRef = useRef(null);
  const { unseenCount } = useTracking();

  useLayoutEffect(() => {
    const container = containerRef.current;
    const probeFull = probeFullRef.current;
    const probeFullCompact = probeFullCompactRef.current;
    const probeCondensed = probeCondensedRef.current;
    const probeMobile = probeMobileRef.current;
    const probeMobileSocial = probeMobileSocialRef.current;
    if (!container || !probeFull || !probeFullCompact || !probeCondensed || !probeMobile || !probeMobileSocial) return;
    const check = () => {
      const available = container.clientWidth;
      setMobileSocialFits(probeMobileSocial.offsetWidth <= available);
      setFullShowsAll(probeFull.offsetWidth <= available);
      if (probeFullCompact.offsetWidth <= available) {
        setNavMode('full');
      } else if (probeCondensed.offsetWidth <= available) {
        setNavMode('condensed');
      } else if (probeMobile.offsetWidth <= available) {
        setNavMode('mobile');
      } else {
        setNavMode('tiny');
      }
    };
    check();
    const ro = new ResizeObserver(check);
    ro.observe(container);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    if (!moreOpen) return;
    const handleClick = (e) => {
      if (moreMenuRef.current && !moreMenuRef.current.contains(e.target)) {
        setMoreOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClick);
    return () => document.removeEventListener('mousedown', handleClick);
  }, [moreOpen]);

  // Escape closes the "More" menu and puts focus back on its trigger, so a
  // keyboard user isn't stranded inside an open dropdown.
  useEffect(() => {
    if (!moreOpen) return;
    const handleEscape = (e) => {
      if (e.key !== 'Escape') return;
      setMoreOpen(false);
      moreButtonRef.current?.focus();
    };
    document.addEventListener('keydown', handleEscape);
    return () => document.removeEventListener('keydown', handleEscape);
  }, [moreOpen]);

  // Reset menu state when navMode changes (recommended pattern over useEffect:
  // https://react.dev/reference/react/useState#storing-information-from-previous-renders)
  const [prevNavMode, setPrevNavMode] = useState(navMode);
  if (prevNavMode !== navMode) {
    setPrevNavMode(navMode);
    if (navMode !== 'mobile' && navMode !== 'tiny' && mobileMenuOpen) setMobileMenuOpen(false);
    if (navMode !== 'condensed' && moreOpen) setMoreOpen(false);
  }

  const isActive = (path) => location.pathname === path;
  const isHamburger = navMode === 'mobile' || navMode === 'tiny';
  const showSocial = navMode === 'full' || (isHamburger && mobileSocialFits);
  // Four icons only fit beside the brand on a phone if they sit closer together.
  const compactIcons = isHamburger && showSocial;
  const iconPad = compactIcons ? 'p-1.5' : 'p-2';
  const isMoreActive = moreNavLinks.some(({ path }) => isActive(path));

  // Show shortcut hint badges while "g" is held/pending
  useEffect(() => {
    let timer = null;
    const handleKeyDown = (e) => {
      if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA' || e.target.tagName === 'SELECT' || e.target.isContentEditable) return;
      if (e.key === 'g' && !e.ctrlKey && !e.metaKey && !e.altKey) {
        setShowShortcutHints(true);
        clearTimeout(timer);
        timer = setTimeout(() => setShowShortcutHints(false), 2000);
      }
    };
    const handleKeyUp = (e) => {
      if (showShortcutHints && e.key !== 'g') {
        setShowShortcutHints(false);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    window.addEventListener('keyup', handleKeyUp);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
      window.removeEventListener('keyup', handleKeyUp);
      clearTimeout(timer);
    };
  }, [showShortcutHints]);

  useEffect(() => {
    const handleScroll = () => {
      const currentScrollY = window.scrollY;
      setIsScrolled(currentScrollY > 10);
      if (currentScrollY < lastScrollY) {
        setIsVisible(true);
      } else if (currentScrollY > lastScrollY && currentScrollY > SCROLL_HIDE_THRESHOLD_PX) {
        setIsVisible(false);
      }
      setLastScrollY(currentScrollY);
    };
    window.addEventListener('scroll', handleScroll, { passive: true });
    return () => window.removeEventListener('scroll', handleScroll);
  }, [lastScrollY]);

  return (
    <nav
      aria-label="Main"
      className={`fixed top-0 left-0 right-0 z-50 transition-all duration-300 ${
        isVisible ? 'translate-y-0' : '-translate-y-full'
      } ${
        isScrolled
          ? 'bg-white/80 backdrop-blur-lg shadow-glass border-b border-gray-200/50'
          : 'bg-white border-b border-gray-100'
      }`}
    >
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:top-4 focus:left-4 focus:z-50 focus:bg-primary focus:text-white focus:px-4 focus:py-2 focus:rounded-lg"
      >
        Skip to main content
      </a>
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div ref={containerRef} className="flex justify-between h-16 relative">

          {/* Full probes: all links, then all but the fullNavbarOnly ones,
              each with the social icon + search + bell */}
          {[
            [probeFullRef, navLinks],
            [probeFullCompactRef, compactNavLinks],
          ].map(([ref, links], i) => (
            <div
              key={i}
              ref={ref}
              aria-hidden="true"
              className="absolute top-0 left-0 invisible pointer-events-none flex items-center h-16 whitespace-nowrap"
            >
              <span className="text-lg font-bold tracking-tight">australian merger tracker</span>
              <div className="ml-10 flex space-x-1">
                {links.map(({ label }) => (
                  <span key={label} className="px-3 py-2 text-sm font-medium">{label}</span>
                ))}
              </div>
              <div className="ml-1 flex items-center gap-1">
                <div className="w-9 h-9" />
                <div className="w-9 h-9" />
                <div className="w-9 h-9" />
              </div>
            </div>
          ))}

          {/* Condensed probe: Dashboard + Mergers + More + search + bell */}
          <div
            ref={probeCondensedRef}
            aria-hidden="true"
            className="absolute top-0 left-0 invisible pointer-events-none flex items-center h-16 whitespace-nowrap"
          >
            <span className="text-lg font-bold tracking-tight">australian merger tracker</span>
            <div className="ml-10 flex space-x-1">
              <span className="px-3 py-2 text-sm font-medium">Dashboard</span>
              <span className="px-3 py-2 text-sm font-medium">Mergers</span>
              <span className="px-3 py-2 text-sm font-medium">More ▾</span>
            </div>
            <div className="ml-1 flex items-center gap-1">
              <div className="w-9 h-9" />
              <div className="w-9 h-9" />
            </div>
          </div>

          {/* Mobile probe: brand + search + bell + hamburger */}
          <div
            ref={probeMobileRef}
            aria-hidden="true"
            className="absolute top-0 left-0 invisible pointer-events-none flex items-center h-16 whitespace-nowrap"
          >
            <span className="text-lg font-bold tracking-tight">australian merger tracker</span>
            <div className="ml-4 flex items-center gap-1">
              <div className="w-9 h-9" />
              <div className="w-9 h-9" />
              <div className="w-9 h-9" />
            </div>
          </div>

          {/* Mobile + social probe: brand + social icon + search + bell +
              hamburger, with the tighter icon spacing used when all four show */}
          <div
            ref={probeMobileSocialRef}
            aria-hidden="true"
            className="absolute top-0 left-0 invisible pointer-events-none flex items-center h-16 whitespace-nowrap"
          >
            <span className="text-lg font-bold tracking-tight">australian merger tracker</span>
            <div className="ml-3 flex items-center">
              <div className="w-8 h-8" />
              <div className="w-8 h-8" />
              <div className="w-8 h-8" />
              <div className="w-8 h-8" />
            </div>
          </div>

          {/* Left: brand + nav links */}
          <div className="flex items-center">
            <Link to="/" className="flex items-center gap-2.5 group">
              <span className="text-lg font-bold text-primary tracking-tight">
                australian merger tracker
              </span>
            </Link>

            {/* Full mode: all links (the fullNavbarOnly ones only if they fit) */}
            {navMode === 'full' && (
              <div className="ml-10 flex space-x-1">
                {(fullShowsAll ? navLinks : compactNavLinks).map(({ path, label, shortcut }) => (
                  <DesktopNavLink
                    key={path}
                    path={path}
                    label={label}
                    shortcut={shortcut}
                    active={isActive(path)}
                    showShortcutHint={showShortcutHints}
                  />
                ))}
              </div>
            )}

            {/* Condensed mode: Dashboard + Mergers + More dropdown */}
            {navMode === 'condensed' && (
              <div className="ml-10 flex items-center space-x-1">
                {mainNavLinks.map(({ path, label, shortcut }) => (
                  <DesktopNavLink
                    key={path}
                    path={path}
                    label={label}
                    shortcut={shortcut}
                    active={isActive(path)}
                    showShortcutHint={showShortcutHints}
                  />
                ))}
                <div ref={moreMenuRef} className="relative">
                  <button
                    ref={moreButtonRef}
                    onClick={() => setMoreOpen(!moreOpen)}
                    className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-medium transition-all duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 ${
                      isMoreActive || moreOpen
                        ? 'bg-primary/10 text-primary'
                        : 'text-gray-500 hover:text-gray-900 hover:bg-gray-100/80'
                    }`}
                    aria-expanded={moreOpen}
                    aria-haspopup="true"
                  >
                    More
                    <FaChevronDown
                      className={`h-3 w-3 transition-transform duration-150 ${moreOpen ? 'rotate-180' : ''}`}
                      aria-hidden="true"
                    />
                  </button>
                  {moreOpen && (
                    <div className="absolute top-full left-0 mt-1 w-44 bg-white shadow-lg rounded-lg border border-gray-100 py-1 z-50">
                      {moreNavLinks.map(({ path, label }) => (
                        <Link
                          key={path}
                          to={path}
                          aria-current={isActive(path) ? 'page' : undefined}
                          className={`block px-4 py-2 text-sm font-medium transition-all duration-150 ${
                            isActive(path)
                              ? 'bg-primary/10 text-primary'
                              : 'text-gray-600 hover:bg-gray-50 hover:text-gray-900'
                          }`}
                          onClick={() => setMoreOpen(false)}
                        >
                          {label}
                        </Link>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>

          {/* Right: social icon, search, bell, mobile hamburger. The social
              icon (constants/socialProfiles.js) is left out of the condensed
              layout, where the row is tightest, and out of the hamburger
              layout when it doesn't fit. */}
          <div className={`flex items-center ${compactIcons ? '' : 'gap-1'}`}>
            {showSocial && (
              <a
                href={NAVBAR_SOCIAL_PROFILE.href}
                target="_blank"
                rel="noopener noreferrer me"
                className={`inline-flex items-center justify-center ${iconPad} rounded-lg text-gray-500 ${NAVBAR_SOCIAL_PROFILE.hoverClass} hover:bg-gray-100/80 transition-all duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2`}
                aria-label={`mergers.fyi on ${NAVBAR_SOCIAL_PROFILE.name} (opens in a new tab)`}
                title={`Follow on ${NAVBAR_SOCIAL_PROFILE.name}`}
              >
                <NAVBAR_SOCIAL_PROFILE.Icon className="h-5 w-5" aria-hidden="true" />
              </a>
            )}
            <button
              onClick={onOpenSearch}
              className={`inline-flex items-center justify-center ${iconPad} rounded-lg text-gray-500 hover:text-gray-900 hover:bg-gray-100/80 transition-all duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2`}
              aria-label="Search"
            >
              <FaSearch className="h-5 w-5" aria-hidden="true" />
            </button>
            <div className="relative">
              <button
                onMouseDown={(e) => e.stopPropagation()}
                onClick={() => setNotificationPanelOpen(!notificationPanelOpen)}
                className={`relative inline-flex items-center justify-center ${iconPad} rounded-lg text-gray-500 hover:text-gray-900 hover:bg-gray-100/80 transition-all duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2`}
                aria-expanded={notificationPanelOpen}
                aria-label={`Notifications${unseenCount > 0 ? `, ${unseenCount} new` : ''}`}
              >
                <BellIcon filled className="h-5 w-5" />
                {unseenCount > 0 && (
                  <span className="absolute top-1 right-1 flex h-4 w-4 items-center justify-center">
                    <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-accent opacity-40"></span>
                    <span className="relative inline-flex h-3.5 w-3.5 items-center justify-center rounded-full bg-accent text-[10px] font-bold text-white">
                      {unseenCount > 9 ? '9+' : unseenCount}
                    </span>
                  </span>
                )}
              </button>
              <NotificationPanel
                isOpen={notificationPanelOpen}
                onClose={() => setNotificationPanelOpen(false)}
              />
            </div>
            {(navMode === 'mobile' || navMode === 'tiny') && (
              <button
                onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
                className={`inline-flex items-center justify-center ${iconPad} rounded-lg text-gray-500 hover:text-gray-900 hover:bg-gray-100/80 transition-all duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2`}
                aria-expanded={mobileMenuOpen}
                aria-controls="mobile-menu"
                aria-label={mobileMenuOpen ? "Close main menu" : "Open main menu"}
              >
                <span className="sr-only">{mobileMenuOpen ? "Close" : "Open"} main menu</span>
                {mobileMenuOpen ? (
                  <FaTimes className="block h-5 w-5" aria-hidden="true" />
                ) : (
                  <FaBars className="block h-5 w-5" aria-hidden="true" />
                )}
              </button>
            )}
          </div>
        </div>
      </div>

      {(navMode === 'mobile' || navMode === 'tiny') && mobileMenuOpen && (
        <div id="mobile-menu" className="border-t border-gray-100 bg-white/95 backdrop-blur-lg">
          <nav aria-label="Mobile navigation" className="px-3 py-3 space-y-1">
            {compactNavLinks.map(({ path, label }) => (
              <Link
                key={path}
                to={path}
                aria-current={isActive(path) ? 'page' : undefined}
                className={`block px-3 py-2.5 rounded-lg text-sm font-medium transition-all duration-150 ${
                  isActive(path)
                    ? 'bg-primary/10 text-primary'
                    : 'text-gray-600 hover:bg-gray-100 hover:text-gray-900'
                }`}
                onClick={() => setMobileMenuOpen(false)}
              >
                {label}
              </Link>
            ))}
          </nav>
        </div>
      )}
    </nav>
  );
}

export default Navbar;
