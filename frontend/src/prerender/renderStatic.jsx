// Build-time rendering of real page components to static HTML.
//
// prerender.js is a plain Node module and can't import JSX, so buildWorker.js
// loads this file through Vite's SSR module loader, on a thread of its own, and
// calls renderStaticRoute for each route below. The markup is exactly what
// the page renders once React mounts, so the raw HTML crawlers read is the
// page itself rather than a hand-written approximation that can drift.
//
// Only pages whose content is fully known at build time belong here: either
// they fetch nothing (the author, privacy and copyright pages), or the data
// they would fetch is a file the prerenderer can hand over (commentary).

import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router';
import { HelmetProvider } from 'react-helmet-async';
import DashboardTop, { DASHBOARD_WRAP } from '../components/DashboardTop';
import Footer from '../components/Footer';
import StaticNavbar from './StaticNavbar';
import { navLinks } from '../constants/navbar';
import NickTwort from '../pages/NickTwort';
import PrivacyPolicy from '../pages/PrivacyPolicy';
import Copyright from '../pages/Copyright';
import { FaqPage } from '../pages/Faq';
import { CommentaryList } from '../pages/Commentary';

/**
 * Route → element factory. Each receives the parsed data the prerenderer
 * read for it (only commentary uses any).
 */
const ROUTES = {
  '/nick-twort': () => <NickTwort />,
  '/privacy': () => <PrivacyPolicy />,
  '/copyright': () => <Copyright />,
  '/faq': ({ faq }) => <FaqPage items={faq?.items || []} />,
  '/commentary': ({ commentary }) => <CommentaryList items={commentary?.items || []} />,
};

/** The routes this module can render. */
export const COMPONENT_ROUTES = Object.keys(ROUTES);

/**
 * The site footer as static HTML, for the prerendered chrome around every
 * page. It is the real component, so its links (privacy, copyright, the author
 * page) are in the raw HTML exactly as they are once React mounts.
 *
 * @returns {string}
 */
export function renderFooter() {
  return renderToStaticMarkup(
    <MemoryRouter>
      <Footer />
    </MemoryRouter>,
  );
}

/**
 * The navbar as static HTML, for the prerendered chrome around every page
 * (see StaticNavbar): one copy per navbar destination, with that page
 * highlighted, keyed by its path, plus '' for every other page, where nothing
 * is highlighted, as the Navbar highlights only an exact match.
 *
 * @returns {Record<string, string>}
 */
export function renderNavbars() {
  const paths = ['', ...navLinks.map((l) => l.path)];
  return Object.fromEntries(paths.map((path) => [path, renderToStaticMarkup(<StaticNavbar path={path} />)]));
}

/**
 * The top of the dashboard as static HTML, for the prerendered homepage: the
 * dashboard's own DashboardTop in its own wrapper, from stats.json — the file
 * the dashboard loads. What shows before React mounts is that part of the
 * real page, waivers and Tribunal appeals labelled as the dashboard labels
 * them. Promos render as a first-time visitor sees them (nothing dismissed,
 * timed wording as of the build), and no card is "new" (see isNewItem).
 *
 * @param {object} stats - parsed stats.json
 * @returns {string}
 */
export function renderHome(stats) {
  return renderToStaticMarkup(
    <MemoryRouter initialEntries={['/']}>
      <div className={DASHBOARD_WRAP}>
        <DashboardTop stats={stats} />
      </div>
    </MemoryRouter>,
  );
}

/**
 * Render one route's page body to HTML, or null if the route isn't one of
 * COMPONENT_ROUTES. <SEO> renders into Helmet's context, not the markup, so
 * the head is left to prerender.js's renderPage like every other page.
 *
 * @param {string} path
 * @param {object} [data] - e.g. { commentary } for /commentary
 * @returns {string|null}
 */
export function renderStaticRoute(path, data = {}) {
  const route = ROUTES[path];
  if (!route) return null;
  return renderToStaticMarkup(
    <HelmetProvider context={{}}>
      <MemoryRouter initialEntries={[path]}>{route(data)}</MemoryRouter>
    </HelmetProvider>,
  );
}
