import { act, cleanup, configure, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Link, MemoryRouter, Route, Routes, useLocation, useNavigate } from 'react-router';
import { HelmetProvider } from 'react-helmet-async';
import Mergers from '../Mergers';
import { TrackingProvider } from '../../context/TrackingContext';
import { dataCache } from '../../utils/dataCache';
import { RESTORE_LIST_POSITION_STATE, saveListPosition } from '../../utils/mergerListPosition';

function ok(json) {
  return { ok: true, status: 200, json: () => Promise.resolve(json) };
}

// 200 matters, enough to run past the pages loaded automatically. Every
// tenth is a Phase 1 retail deal; the rest are wholesale waivers.
const MERGERS = Array.from({ length: 200 }, (_, i) => {
  const retail = i % 10 === 0;
  const day = String((i % 28) + 1).padStart(2, '0');
  return {
    merger_id: `${retail ? 'MN' : 'WA'}-${10000 + i}`,
    merger_name: `${retail ? 'Retail' : 'Wholesale'} deal ${String(i).padStart(3, '0')}`,
    status: 'Assessment completed',
    accc_determination: 'Approved',
    is_waiver: !retail,
    stage: retail ? 'Phase 1 - initial assessment' : 'Waiver application',
    effective_notification_datetime: `2026-0${(i % 9) + 1}-${day}T12:00:00Z`,
    determination_publication_date: `2026-0${(i % 9) + 1}-${day}T12:00:00Z`,
    latest_event_date: `2026-0${(i % 9) + 1}-${day}T12:00:00Z`,
    acquirers: [],
    targets: [],
    other_parties: [],
    anzsic_codes: [retail ? { code: '4000', name: 'Fuel Retailing' } : { code: '3600', name: 'Grocery Wholesaling' }],
  };
});

// jsdom has no IntersectionObserver. This one records what it watches, and
// scrollToEnd() reports the infinite-scroll sentinel as visible, as a reader
// reaching the bottom of the list would.
const observers = new Set();
class StubIntersectionObserver {
  constructor(callback) {
    this.callback = callback;
  }
  observe() {
    observers.add(this);
  }
  disconnect() {
    observers.delete(this);
  }
}

// The observer is created in an effect after the list renders, so on a slow
// run the results count can be on screen before anything is watching the
// sentinel. Wait for it, or the scroll is reported to nobody.
async function scrollToEnd() {
  await waitFor(() => expect(observers.size).toBeGreaterThan(0));
  act(() => {
    observers.forEach((o) => o.callback([{ isIntersecting: true }]));
  });
}

// The results count is one sentence split across spans (phones see only
// "50 of 200"), so match it on the paragraph's whole text.
function shown(expected) {
  return (_, el) => el?.tagName === 'P'
    && (typeof expected === 'string' ? el.textContent === expected : expected.test(el.textContent));
}

// These tests render up to 200 cards at a time. Run alone that is quick, but
// in the full parallel suite a render can outlast Testing Library's default
// one-second wait, so the async queries here get longer.
configure({ asyncUtilTimeout: 5000 });

// Stands in for the detail page: just a way back.
function GoBack() {
  const navigate = useNavigate();
  return <button type="button" onClick={() => navigate(-1)}>Back</button>;
}

let fetchSpy;

beforeEach(() => {
  dataCache.clear();
  sessionStorage.clear();
  localStorage.clear();
  observers.clear();
  vi.stubGlobal('IntersectionObserver', StubIntersectionObserver);
  window.matchMedia = window.matchMedia || (() => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation((url) => (
    url.includes('mergers/list.json')
      ? Promise.resolve(ok({ mergers: MERGERS }))
      : Promise.reject(new Error(`Unexpected fetch: ${url}`))
  ));
});

afterEach(() => {
  // Unmount before the stubs go: a render still in flight would otherwise
  // mount its infinite-scroll observer after IntersectionObserver is gone.
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function renderPage(entry = '/mergers') {
  return render(
    <HelmetProvider>
      <TrackingProvider>
        <MemoryRouter initialEntries={[entry]}>
          <Mergers />
        </MemoryRouter>
      </TrackingProvider>
    </HelmetProvider>
  );
}

describe('industries above the merger list', () => {
  const INDUSTRIES = {
    industries: [
      { code: '4000', name: 'Fuel Retailing', merger_count: 20 },
      { code: '4123', name: 'Liquor Retailing', merger_count: 12 },
      { code: '3911', name: 'Car Retailing', merger_count: 8 },
    ],
    broader: [{ code: 'G', name: 'Retail Trade', level: 'division', merger_count: 40 }],
  };

  beforeEach(() => dataCache.set('industries-list', INDUSTRIES));

  it('shows the first few matches and unfolds the rest', async () => {
    renderPage('/mergers?q=retail');
    const section = await screen.findByRole('region', { name: 'Industries matching “retail”' });
    expect(within(section).getAllByRole('link').map((a) => a.textContent))
      .toEqual(['Retail Trade', 'Fuel Retailing', 'Liquor Retailing']);
    await userEvent.click(within(section).getByRole('button', { name: 'Show all 4' }));
    expect(within(section).getAllByRole('link')).toHaveLength(4);
    expect(screen.getByText(shown('Showing 20 of 20 mergers'))).toBeInTheDocument();
  });

  it('tracks an industry in place', async () => {
    renderPage('/mergers?industry=G');
    await userEvent.click(await screen.findByRole('button', { name: /^Track Retail Trade/ }));
    expect(screen.getByRole('button', { name: 'Stop tracking Retail Trade' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('stays out of the way when no industry matches', async () => {
    renderPage('/mergers?q=deal');
    await screen.findByText(shown(/^Showing/));
    expect(screen.queryByRole('region')).not.toBeInTheDocument();
  });
});

describe('Mergers', () => {
  it('loads the whole list in one request', async () => {
    renderPage();
    expect(await screen.findByText(shown(/^Showing \d+ of 200 mergers$/))).toBeInTheDocument();
    const listFetches = fetchSpy.mock.calls.filter(([url]) => url.includes('/data/mergers/'));
    expect(listFetches).toHaveLength(1);
  });

  it('loads the next 50 as the reader scrolls to the end of the list', async () => {
    renderPage();
    expect(await screen.findByText(shown('Showing 50 of 200 mergers'))).toBeInTheDocument();
    await scrollToEnd();
    expect(screen.getByText(shown('Showing 100 of 200 mergers'))).toBeInTheDocument();
  });

  it('filters by industry division from the URL', async () => {
    renderPage('/mergers?industry=G');
    expect(await screen.findByText(shown('Showing 20 of 20 mergers'))).toBeInTheDocument();
  });

  it('shows each filter option with its count', async () => {
    const user = userEvent.setup();
    renderPage('/mergers?phase=waivers');
    await screen.findByText(shown(/^Showing/));
    // A filter in the URL opens the panel only on wide screens.
    if (!screen.queryByLabelText('Industry')) {
      await user.click(screen.getByRole('button', { name: 'Toggle filters' }));
    }
    const industry = screen.getByLabelText('Industry');
    // Counted under the phase filter: only the 180 wholesale waivers remain.
    expect(within(industry).getByRole('option', { name: 'Wholesale Trade (180)' })).toBeInTheDocument();
    expect(within(industry).getByRole('option', { name: 'Retail Trade (0)' })).toBeInTheDocument();
    // The phase select's own counts ignore the phase filter.
    expect(within(screen.getByLabelText('Phase')).getByRole('option', { name: /^Phase 1.*\(20\)$/ })).toBeInTheDocument();
  });

  it('switches to a table whose headers sort the list', async () => {
    const user = userEvent.setup();
    renderPage('/mergers?industry=G');
    await screen.findByText(shown(/^Showing/));
    await user.click(screen.getByRole('button', { name: 'Table view' }));
    const table = await screen.findByRole('table');
    expect(within(table).getAllByRole('row')).toHaveLength(21);

    await user.click(within(table).getByRole('button', { name: 'Merger' }));
    const header = within(table).getByRole('columnheader', { name: 'Merger' });
    expect(header).toHaveAttribute('aria-sort', 'ascending');
    const firstRow = within(table).getAllByRole('row')[1];
    expect(within(firstRow).getByRole('link', { name: 'Retail deal 000' })).toBeInTheDocument();

    await user.click(within(table).getByRole('button', { name: 'Merger' }));
    expect(header).toHaveAttribute('aria-sort', 'descending');
  });

  it('comes back to as many pages as were showing when returning to the list', async () => {
    saveListPosition('', 4, 0);
    render(
      <HelmetProvider>
        <TrackingProvider>
          <MemoryRouter initialEntries={[{ pathname: '/mergers', state: RESTORE_LIST_POSITION_STATE }]}>
            <Mergers />
          </MemoryRouter>
        </TrackingProvider>
      </HelmetProvider>
    );
    expect(await screen.findByText(shown('Showing 200 of 200 mergers'))).toBeInTheDocument();
  });

  it('comes back to as many pages as were showing on Back', async () => {
    const user = userEvent.setup();
    render(
      <HelmetProvider>
        <TrackingProvider>
          <MemoryRouter initialEntries={['/mergers']}>
            <Routes>
              <Route path="/mergers" element={<Mergers />} />
              <Route path="/mergers/:id/:slug" element={<GoBack />} />
            </Routes>
          </MemoryRouter>
        </TrackingProvider>
      </HelmetProvider>
    );
    await screen.findByText(shown('Showing 50 of 200 mergers'));
    for (let i = 0; i < 3; i++) await scrollToEnd();
    expect(screen.getByText(shown('Showing 200 of 200 mergers'))).toBeInTheDocument();
    await user.click(screen.getByRole('link', { name: 'View merger details for Wholesale deal 171' }));
    await user.click(await screen.findByRole('button', { name: 'Back' }));
    expect(await screen.findByText(shown('Showing 200 of 200 mergers'))).toBeInTheDocument();
  });

  it('starts from the top on an ordinary visit', async () => {
    saveListPosition('', 4, 0);
    const user = userEvent.setup();
    render(
      <HelmetProvider>
        <TrackingProvider>
          <MemoryRouter initialEntries={['/']}>
            <Routes>
              <Route path="/" element={<Link to="/mergers">Mergers</Link>} />
              <Route path="/mergers" element={<Mergers />} />
            </Routes>
          </MemoryRouter>
        </TrackingProvider>
      </HelmetProvider>
    );
    // A link to the list, with no restore state: back to the first page.
    await user.click(screen.getByRole('link', { name: 'Mergers' }));
    expect(await screen.findByText(shown('Showing 50 of 200 mergers'))).toBeInTheDocument();
  });

  it('remembers the chosen view for the next visit, without putting it in the URL', async () => {
    const user = userEvent.setup();
    const first = renderPage();
    await screen.findByText(shown(/^Showing/));
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Table view' }));
    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(localStorage.getItem('mergers_list_view')).toBe('table');
    first.unmount();

    renderPage();
    expect(await screen.findByRole('table')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Table view' })).toHaveAttribute('aria-pressed', 'true');
  });

  describe('search box', () => {
    // Shows the URL's search params, and counts how often they change.
    let urls;
    function Url() {
      const { search } = useLocation();
      if (urls[urls.length - 1] !== search) urls.push(search);
      return null;
    }

    async function renderSearch(entry = '/mergers') {
      urls = [];
      render(
        <HelmetProvider>
          <TrackingProvider>
            <MemoryRouter initialEntries={[entry]}>
              <Url />
              <Link to="/mergers">All mergers</Link>
              <Link to="/mergers?q=wholesale">Wholesale</Link>
              <Mergers />
            </MemoryRouter>
          </TrackingProvider>
        </HelmetProvider>
      );
      await screen.findByText(shown(/^Showing/));
      return screen.getByRole('textbox', { name: /^Search mergers/ });
    }

    it('filters and updates the URL once, after the reader pauses', async () => {
      const box = await renderSearch();
      // In one go: on a busy machine userEvent can take longer than the
      // debounce between two keys, which is a pause.
      for (const typed of ['r', 're', 'ret', 'reta', 'retai', 'retail']) {
        fireEvent.change(box, { target: { value: typed } });
      }
      expect(box).toHaveValue('retail');
      expect(await screen.findByText(shown('Showing 20 of 20 mergers'))).toBeInTheDocument();
      expect(urls).toEqual(['', '?q=retail']);
      // Saved in an effect, which can run just after the results are shown.
      await waitFor(() => {
        expect(sessionStorage.getItem('mergers_filter_params')).toBe('q=retail');
      });
    });

    it('keeps a word still being typed when a filter is picked', async () => {
      const user = userEvent.setup();
      const box = await renderSearch();
      await user.click(screen.getByRole('button', { name: 'Change sort order to Oldest first' }));
      await user.type(box, 'retail');
      await user.click(screen.getByRole('button', { name: /^Change sort order/ }));
      expect(await screen.findByText(shown('Showing 20 of 20 mergers'))).toBeInTheDocument();
      expect(box).toHaveValue('retail');
    });

    it('follows a link to the list, over whatever was being typed', async () => {
      const user = userEvent.setup();
      const box = await renderSearch('/mergers?q=retail');
      expect(box).toHaveValue('retail');
      await user.type(box, ' deal');
      await user.click(screen.getByRole('link', { name: 'Wholesale' }));
      expect(box).toHaveValue('wholesale');
      expect(screen.getByText(shown('Showing 50 of 180 mergers'))).toBeInTheDocument();
      await user.click(screen.getByRole('link', { name: 'All mergers' }));
      expect(box).toHaveValue('');
      // The abandoned word never comes back.
      await new Promise((resolve) => { setTimeout(resolve, 400); });
      expect(box).toHaveValue('');
      expect(urls[urls.length - 1]).toBe('');
    });

    it('clears at once', async () => {
      const user = userEvent.setup();
      const box = await renderSearch('/mergers?q=retail');
      await user.click(screen.getByRole('button', { name: 'Clear search' }));
      expect(box).toHaveValue('');
      expect(screen.getByText(shown('Showing 50 of 200 mergers'))).toBeInTheDocument();
    });
  });

  describe('date filter', () => {
    const notifiedIn = (from, to) => MERGERS.filter((m) => {
      const d = m.effective_notification_datetime.slice(0, 10);
      return d >= from && d <= to;
    }).length;

    beforeEach(() => {
      // Pin "today" (and so the quick ranges) without faking the timers
      // userEvent and the debounce run on.
      vi.useFakeTimers({ toFake: ['Date'] });
      vi.setSystemTime(new Date('2026-10-22T02:00:00Z'));
    });
    afterEach(() => {
      vi.useRealTimers();
    });

    async function openFilters(user, entry = '/mergers') {
      renderPage(entry);
      await screen.findByText(shown(/^Showing/));
      if (!screen.queryByRole('group', { name: 'Quick date ranges' })) {
        await user.click(screen.getByRole('button', { name: 'Toggle filters' }));
      }
    }

    it('filters on the notification date only', async () => {
      const user = userEvent.setup();
      // Give five matters a 2025 determination: a 2025 range still finds none,
      // since none of them was notified then.
      MERGERS.forEach((m, i) => { if (i < 5) m.determination_publication_date = '2025-06-01T12:00:00Z'; });
      try {
        await openFilters(user, '/mergers?from=2025-01-01&to=2025-12-31');
        expect(screen.getByText(shown('Showing 0 of 0 mergers'))).toBeInTheDocument();
        expect(screen.getByText('Notification date', { selector: 'p' })).toBeInTheDocument();
        expect(screen.queryByRole('button', { name: 'Determined' })).not.toBeInTheDocument();
      } finally {
        MERGERS.forEach((m) => { m.determination_publication_date = m.effective_notification_datetime; });
      }
    });

    it('applies and clears a quick range', async () => {
      const user = userEvent.setup();
      await openFilters(user);
      const quick = screen.getByRole('button', { name: /^Last 90 days/ });
      await user.click(quick);
      const recent = notifiedIn('2026-07-25', '2026-10-22');
      expect(screen.getByText(shown(`Showing ${Math.min(50, recent)} of ${recent} mergers`))).toBeInTheDocument();
      expect(quick).toHaveAttribute('aria-pressed', 'true');
      await user.click(screen.getByRole('button', { name: 'Clear dates' }));
      expect(screen.getByText(shown('Showing 50 of 200 mergers'))).toBeInTheDocument();
    });

    it('reads a range from the URL, open-ended or not', async () => {
      const user = userEvent.setup();
      await openFilters(user, '/mergers?from=2026-09-01');
      const fromSept = notifiedIn('2026-09-01', '2026-12-31');
      expect(screen.getByText(shown(`Showing ${fromSept} of ${fromSept} mergers`))).toBeInTheDocument();
      expect(screen.getByText('From 01 Sep 2026')).toBeInTheDocument();
    });
  });

  it('does not crash when sessionStorage.setItem throws', async () => {
    const setItemSpy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('Blocked', 'SecurityError');
    });
    try {
      renderPage('/mergers?status=Under+assessment');
      expect(await screen.findByText(shown(/^Showing \d+ of \d+ mergers$/))).toBeInTheDocument();
    } finally {
      setItemSpy.mockRestore();
    }
  });
});
