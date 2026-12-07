import { afterEach, describe, expect, it, vi } from 'vitest';
import { Suspense, startTransition } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router';
import { HelmetProvider } from 'react-helmet-async';
import { ROUTES, matchRoute, preloadRoute, routeData, routeFor } from '../routes';
import { dataCache } from '../utils/dataCache';
import { DASHBOARD_STATS_KEY } from '../utils/pageData';
import { STATIC_PAGE_META } from '../utils/pageMeta';
import sources from './pageSources.js';

describe('routeFor', () => {
  it('picks the route <Routes> would, slugged or not, and the 404 otherwise', () => {
    expect(routeFor('/').path).toBe('/');
    expect(routeFor('/mergers').path).toBe('/mergers');
    expect(routeFor('/mergers/MN-01016').path).toBe('/mergers/:id');
    expect(routeFor('/mergers/MN-01016/a-b').path).toBe('/mergers/:id/:slug');
    expect(routeFor('/quarterly/26Q3').path).toBe('/quarterly/:quarter');
    expect(routeFor('/no/such/page').path).toBe('*');
  });

  it('ranks matches as <Routes> does, not by listing order', () => {
    // A static path listed after a parameter path it overlaps still wins.
    const table = [{ path: '/mergers/:id' }, { path: '/mergers/new' }, { path: '*' }];
    expect(matchRoute(table, '/mergers/new').route.path).toBe('/mergers/new');
    expect(matchRoute(table, '/mergers/MN-01016').route.path).toBe('/mergers/:id');
    expect(matchRoute(table, '/elsewhere').route.path).toBe('*');
  });

  it('lists each path once, with the 404 last', () => {
    const paths = ROUTES.map((r) => r.path);
    expect(new Set(paths).size).toBe(paths.length);
    expect(paths.at(-1)).toBe('*');
  });
});

describe('routeData', () => {
  it("gives each detail page's fetch from its URL, as the page itself builds it", () => {
    expect(routeData('/mergers/mn-01016/a-b')).toEqual([['merger-MN-01016', '/data/mergers/MN-01016.json']]);
    expect(routeData('/mergers')[0][0]).toBe('mergers-list');
    const [[industryKey, industryUrl]] = routeData('/industries/4110/supermarkets');
    expect(industryKey).toMatch(/^industry-division-/);
    expect(industryUrl).toMatch(/^\/data\/industries\/[A-Z_a-z]+\.json$/);
    // Decoded as each page decodes its own param: the party page by React
    // Router, then by useDecodedParam (so twice); the merger page by React
    // Router alone. Only an id with an encoded '%' in it tells the two apart.
    const [[partyKey, partyUrl]] = routeData('/parties/coles%20group');
    expect(partyKey).toBe(`party-shard-${partyUrl}`);
    expect(routeData('/parties/coles group')).toEqual(routeData('/parties/coles%20group'));
    expect(routeData('/parties/a%2525b')).toEqual(routeData('/parties/a%b'));
    expect(routeData('/mergers/mn-a%2525b')).toEqual([['merger-MN-A%25B', '/data/mergers/MN-A%25B.json']]);
  });

  // Every prerendered page whose first render waits on a fetch must say so,
  // or main.jsx mounts it straight into its spinner. Only a page that fetches
  // nothing at all may leave `data` out.
  it('is declared by every prerendered page that fetches', () => {
    for (const path of Object.keys(STATIC_PAGE_META)) {
      const route = routeFor(path);
      if (route.data) continue;
      const file = sources[path];
      expect(file, `${path}: add data to its route in routes.js`).toBeDefined();
      expect(file, `${path} fetches, so its route needs data`).not.toContain('useFetchData(');
    }
  });

  it('is empty for a page whose first render waits on nothing', () => {
    expect(routeData('/nick-twort')).toEqual([]);
    expect(routeData('/no/such/page')).toEqual([]);
  });
});

describe('preloadRoute', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    dataCache.clear();
  });

  it("fills the homepage's stats before the dashboard mounts", async () => {
    const stats = { total_mergers: 1 };
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({ ok: true, json: async () => stats });
    vi.spyOn(routeFor('/').page, 'load').mockResolvedValue({ default: () => null });
    await preloadRoute('/');
    expect(dataCache.get(DASHBOARD_STATS_KEY)).toEqual(stats);
  });

  it('never rejects, whatever fails: the page then loads and reports it itself', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new Error('offline'));
    vi.spyOn(routeFor('/').page, 'load').mockRejectedValue(new Error('chunk'));
    await expect(preloadRoute('/')).resolves.toBeDefined();
    expect(dataCache.has(DASHBOARD_STATS_KEY)).toBe(false);
  });
});

describe('a page chunk', () => {
  // React reads this tag to render an already-loaded page without first
  // painting the Suspense fallback; without it Chromium shows the spinner
  // for a frame or two after mount, which jsdom's renders below don't show.
  it('is tagged fulfilled once loaded, as React reads it', async () => {
    const promise = routeFor('/copyright').page.load();
    const mod = await promise;
    expect(promise.status).toBe('fulfilled');
    expect(promise.value).toBe(mod);
  });
});

describe('a preloaded page', () => {
  // How main.jsx mounts a prerendered page: after preloadRoute, in a transition.
  async function mountAfterPreload(path) {
    const { page } = routeFor(path);
    await page.load();
    const el = document.createElement('div');
    el.innerHTML = '<p>prerendered</p>';
    const painted = [];
    new MutationObserver(() => painted.push(el.textContent)).observe(el, { childList: true, subtree: true });
    const root = createRoot(el);
    const render = () =>
      root.render(
        <HelmetProvider>
          <MemoryRouter initialEntries={[path]}>
            <Suspense fallback={<p>spinner</p>}>
              <page.Component />
            </Suspense>
          </MemoryRouter>
        </HelmetProvider>,
      );
    startTransition(render);
    // Wait for the page itself, not a fixed delay: on a loaded CI runner the
    // transition can take longer than any guess, and the check then reads the
    // prerendered HTML it started from. Every frame painted on the way is
    // still in `painted`, so a spinner shown first still fails the test.
    await vi.waitFor(() => expect(el.innerHTML).toContain('<h1'), { timeout: 5000 });
    const html = el.innerHTML;
    root.unmount();
    return { painted, html };
  }

  // The first render of this page in this file: React caches a lazy page as
  // resolved once rendered, so only a first render can show the difference.
  it('goes straight from the prerendered HTML to the page, never painting the fallback', async () => {
    const { painted, html } = await mountAfterPreload('/privacy');
    expect(painted.join(' ')).not.toContain('spinner');
    expect(html).toContain('<h1');
  });
});
