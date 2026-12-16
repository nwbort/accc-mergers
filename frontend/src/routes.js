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
import { lazy } from 'react';
import { matchRoutes } from 'react-router';
import { dataCache } from './utils/dataCache';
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

// A page's chunk, loaded once whether main.jsx or React asks first. The
// promise is tagged fulfilled as it settles, the way React tags the promises
// it tracks: React reads that tag when main.jsx mounts (in a transition), so a
// page whose chunk has already arrived renders on the first pass. Untagged,
// React only learns of it a tick later and, in a real browser, paints the
// Suspense fallback in between (a jsdom test doesn't show this; the tag's own
// test in routes.test.jsx guards it, and it was checked in Chromium).
function page(load) {
  let promise = null;
  const loadOnce = () => {
    if (!promise) {
      const loading = load();
      promise = loading;
      loading.then(
        (mod) => {
          loading.status = 'fulfilled';
          loading.value = mod;
        },
        () => {
          promise = null; // let a later attempt retry a failed download
        },
      );
    }
    return promise;
  };
  return { Component: lazy(loadOnce), load: loadOnce };
}

const Dashboard = page(() => import('./pages/Dashboard'));
const Mergers = page(() => import('./pages/Mergers'));
const MergerDetail = page(() => import('./pages/MergerDetail'));
const Industries = page(() => import('./pages/Industries'));
const IndustryDetail = page(() => import('./pages/IndustryDetail'));
const Parties = page(() => import('./pages/Parties'));
const PartyDetail = page(() => import('./pages/PartyDetail'));
const Commentary = page(() => import('./pages/Commentary'));
const Digest = page(() => import('./pages/Digest'));
const NickTwort = page(() => import('./pages/NickTwort'));
const Statistics = page(() => import('./pages/Statistics'));
const Phase2 = page(() => import('./pages/Phase2'));
const RefiledNotifications = page(() => import('./pages/RefiledNotifications'));
const CurrentStatus = page(() => import('./pages/CurrentStatus'));
const Quarterly = page(() => import('./pages/Quarterly'));
const Merged = page(() => import('./pages/Merged'));
const PrivacyPolicy = page(() => import('./pages/PrivacyPolicy'));
const Copyright = page(() => import('./pages/Copyright'));
const Faq = page(() => import('./pages/Faq'));
const Feedback = page(() => import('./pages/Feedback'));
const NotFound = page(() => import('./pages/NotFound'));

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
    ...routeData(pathname)
      .filter(([cacheKey]) => !dataCache.has(cacheKey))
      .map(([cacheKey, url]) => dataCache.load(cacheKey, url)),
  ]);
}
