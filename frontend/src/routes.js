// Every route the app renders, with the page that draws it.
//
// Pages are code-split: each loads its own chunk on demand, so the initial
// bundle carries only the app shell. That chunk is also why a prerendered page
// used to flash: createRoot replaces the static HTML on mount, Suspense shows
// a spinner while the page's chunk loads, then the page shows a spinner of its
// own while its data loads. preloadRoute fetches both first — the chunk for
// every route, and the data for each route that declares the fetch its first
// render waits on (`data`) — so main.jsx can keep the prerendered HTML on
// screen until the page can render in full. A route without `data` still
// shows its own loading state once mounted.
import { matchRoutes } from 'react-router';
import { dataCache } from './utils/dataCache';
import { lazyChunk } from './utils/lazyChunk';
import { withoutReload } from './utils/staleDeploy';
import {
  analysisFetch,
  commentaryFetch,
  faqFetch,
  dashboardStatsFetch,
  recentEventsFetch,
  upcomingEventsFetch,
  digestFetch,
  industriesListFetch,
  industryDivisionFetch,
  mergerDetailFetch,
  mergersListFetch,
  partiesListFetch,
  partyShardFetch,
  phase2Fetch,
  mergedFetch,
  quarterlyFetch,
  refiledNotificationsFetch,
} from './utils/pageData';

const Dashboard = lazyChunk(() => import('./pages/Dashboard'));
const Mergers = lazyChunk(() => import('./pages/Mergers'));
const MergerDetail = lazyChunk(() => import('./pages/MergerDetail'));
const Industries = lazyChunk(() => import('./pages/Industries'));
const IndustryDetail = lazyChunk(() => import('./pages/IndustryDetail'));
const Parties = lazyChunk(() => import('./pages/Parties'));
const PartyDetail = lazyChunk(() => import('./pages/PartyDetail'));
const Commentary = lazyChunk(() => import('./pages/Commentary'));
const Digest = lazyChunk(() => import('./pages/Digest'));
const NickTwort = lazyChunk(() => import('./pages/NickTwort'));
const Statistics = lazyChunk(() => import('./pages/Statistics'));
const Phase2 = lazyChunk(() => import('./pages/Phase2'));
const RefiledNotifications = lazyChunk(() => import('./pages/RefiledNotifications'));
const CurrentStatus = lazyChunk(() => import('./pages/CurrentStatus'));
const Quarterly = lazyChunk(() => import('./pages/Quarterly'));
const Merged = lazyChunk(() => import('./pages/Merged'));
const PrivacyPolicy = lazyChunk(() => import('./pages/PrivacyPolicy'));
const Copyright = lazyChunk(() => import('./pages/Copyright'));
const Faq = lazyChunk(() => import('./pages/Faq'));
const Feedback = lazyChunk(() => import('./pages/Feedback'));
const NotFound = lazyChunk(() => import('./pages/NotFound'));

// `data(params)` lists what the page's first render waits on, as the
// [cacheKey, url] pairs its useFetchData calls use (utils/pageData.js, shared
// with the pages); preloadRoute puts them in dataCache beforehand. Params
// reach `data` as useParams hands them to the page (decoded once by React
// Router's matching), and each function treats its param as its page does:
// MergerDetail uses it as is, while the industry and party pages decode it
// once more (useDecodedParam), and so do theirs.
/** useDecodedParam's decoding, for the data functions of pages that use it. */
function decode(value) {
  try {
    return decodeURIComponent(value);
  } catch {
    return value;
  }
}

const merger = ({ id }) => [mergerDetailFetch(id)];
const industry = ({ code }) => [industryDivisionFetch(decode(code))];
const party = ({ id }) => [partyShardFetch(decode(id))];

export const ROUTES = [
  { path: '/', page: Dashboard, data: () => [dashboardStatsFetch(), upcomingEventsFetch(), recentEventsFetch()] },
  { path: '/mergers', page: Mergers, data: () => [mergersListFetch()] },
  { path: '/mergers/:id', page: MergerDetail, data: merger },
  { path: '/mergers/:id/:slug', page: MergerDetail, data: merger },
  { path: '/industries', page: Industries, data: () => [industriesListFetch()] },
  { path: '/industries/:code', page: IndustryDetail, data: industry },
  { path: '/industries/:code/:slug', page: IndustryDetail, data: industry },
  { path: '/parties', page: Parties, data: () => [partiesListFetch()] },
  { path: '/parties/:id', page: PartyDetail, data: party },
  { path: '/parties/:id/:slug', page: PartyDetail, data: party },
  { path: '/commentary', page: Commentary, data: () => [commentaryFetch()] },
  { path: '/digest', page: Digest, data: () => [digestFetch()] },
  { path: '/stats', page: Statistics, data: () => [analysisFetch()] },
  { path: '/phase-2', page: Phase2, data: () => [phase2Fetch()] },
  { path: '/refiled-notifications', page: RefiledNotifications, data: () => [refiledNotificationsFetch()] },
  { path: '/current-status', page: CurrentStatus, data: () => [analysisFetch()] },
  { path: '/quarterly', page: Quarterly, data: () => [quarterlyFetch()] },
  { path: '/quarterly/:quarter', page: Quarterly, data: () => [quarterlyFetch()] },
  { path: '/merged', page: Merged, data: () => [mergedFetch()] },
  { path: '/merged/:card', page: Merged, data: () => [mergedFetch()] },
  { path: '/nick-twort', page: NickTwort },
  { path: '/privacy', page: PrivacyPolicy },
  { path: '/copyright', page: Copyright },
  { path: '/faq', page: Faq, data: () => [faqFetch()] },
  { path: '/feedback', page: Feedback },
  { path: '*', page: NotFound },
];

/**
 * The best match for `pathname` in `routes`, ranked as <Routes> ranks them
 * (React Router's own matchRoutes): a static path beats a parameter one
 * wherever each is listed. Returns `{ route, params }`, params decoded as
 * useParams has them.
 */
export function matchRoute(routes, pathname) {
  const match = matchRoutes(
    routes.map((route) => ({ path: route.path, entry: route })),
    pathname,
  )?.at(-1);
  return match && { route: match.route.entry, params: match.params };
}

/** The route that renders `pathname`, as <Routes> would pick it. */
export function routeFor(pathname) {
  return matchRoute(ROUTES, pathname).route;
}


/** The [cacheKey, url] pairs `pathname`'s page waits on for its first render. */
export function routeData(pathname) {
  const { route, params } = matchRoute(ROUTES, pathname);
  return route.data ? route.data(params) : [];
}

/**
 * Load the chunk and first-render data of the page at `pathname`. Never
 * rejects: whatever fails to load here, the page loads (and reports) itself.
 */
export function preloadRoute(pathname) {
  return Promise.allSettled([
    routeFor(pathname).page.load(),
    dataCache.preload(routeData(pathname)),
  ]);
}

/** Whether the page the reader is on is still waiting for its chunk. */
export const pageIsWaiting = () => !routeFor(window.location.pathname).page.loaded();

/**
 * preloadRoute for a page the reader may be about to open (utils/prefetch.js).
 * A chunk that fails must not reload the tab for a hover, unless the reader
 * has since clicked and is waiting for a page. Never rejects.
 */
export function prefetchRoute(pathname) {
  return Promise.allSettled([
    withoutReload(() => routeFor(pathname).page.load(), pageIsWaiting),
    dataCache.preload(routeData(pathname)),
  ]);
}
