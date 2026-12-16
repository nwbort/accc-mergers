import { render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter } from 'react-router';
import { HelmetProvider } from 'react-helmet-async';
import Statistics from '../Statistics';
import { dataCache } from '../../utils/dataCache';

function ok(json) {
  return { ok: true, status: 200, json: () => Promise.resolve(json) };
}

// Business-day durations chosen so the ECDF has clean, distinct jump points:
// 10, 10, 20, 30, 40. The histogram is analysis.json's nested count map,
// business days -> calendar days -> number of reviews with that exact pair,
// so the repeated 10 is a count of 2 rather than two entries.
const analysisFixture = {
  phase1_duration: {
    duration_histogram: {
      10: { 15: 2 },
      20: { 28: 1 },
      30: { 42: 1 },
      40: { 56: 1 },
    },
    stats: { average: 22, median: 20, min: 10, max: 40, count: 5 },
    calendar_stats: { average: 30, median: 28, min: 15, max: 56, count: 5 },
  },
  waiver_duration: {
    duration_histogram: {},
    stats: { average: null, median: null, min: null, max: null, count: 0 },
    calendar_stats: { average: null, median: null, min: null, max: null, count: 0 },
  },
  monthly_volume: { labels: ['2025-01'], notifications: [1], waivers: [0] },
  industry_phase1_duration: [],
};

function mockAnalysis(payload) {
  vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
    if (url.includes('analysis.json')) return Promise.resolve(ok(payload));
    return Promise.reject(new Error(`Unexpected fetch: ${url}`));
  });
}

function renderStatistics() {
  return render(
    <HelmetProvider>
      <MemoryRouter>
        <Statistics />
      </MemoryRouter>
    </HelmetProvider>
  );
}

describe('Statistics phase 1 duration ECDF', () => {
  beforeEach(() => {
    dataCache.clear();
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  afterEach(() => {
    vi.restoreAllMocks();
    dataCache.clear();
  });

  it('computes cumulative percentages by expanding the duration histogram', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      if (url.includes('analysis.json')) return Promise.resolve(ok(analysisFixture));
      return Promise.reject(new Error(`Unexpected fetch: ${url}`));
    });

    renderStatistics();

    await waitFor(() => {
      expect(screen.getByText('Phase 1 duration: share of reviews concluded')).toBeInTheDocument();
    });

    const table = document.getElementById('chart-phase1-ecdf-summary');
    expect(table).toBeInTheDocument();

    // 5 completed matters, durations 10,10,20,30,40 -> jumps at 10 (2/5=40%),
    // 20 (3/5=60%), 30 (4/5=80%), 40 (5/5=100%). The repeated 10 arrives as a
    // count of 2, so it must move the curve twice while getting one row.
    const rows = within(table).getAllByRole('row').slice(1); // drop header row
    const cellsFor = (row) => within(row).getAllByRole('cell').map((c) => c.textContent);

    expect(cellsFor(rows[0])).toEqual(['10', '40%', '2 of 5']);
    expect(cellsFor(rows[1])).toEqual(['20', '60%', '3 of 5']);
    expect(cellsFor(rows[2])).toEqual(['30', '80%', '4 of 5']);
    expect(cellsFor(rows[3])).toEqual(['40', '100%', '5 of 5']);
    expect(rows).toHaveLength(4);
  });

  it('omits the ECDF section when there are no completed matters', async () => {
    const emptyFixture = {
      ...analysisFixture,
      phase1_duration: {
        ...analysisFixture.phase1_duration,
        duration_histogram: {},
      },
    };

    vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      if (url.includes('analysis.json')) return Promise.resolve(ok(emptyFixture));
      return Promise.reject(new Error(`Unexpected fetch: ${url}`));
    });

    renderStatistics();

    await waitFor(() => {
      expect(screen.getByText('Monthly notification volume')).toBeInTheDocument();
    });

    expect(screen.queryByText('Phase 1 duration: share of reviews concluded')).not.toBeInTheDocument();
  });
});

describe('Statistics waiver duration ECDF', () => {
  beforeEach(() => {
    dataCache.clear();
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  afterEach(() => {
    vi.restoreAllMocks();
    dataCache.clear();
  });

  it('computes cumulative percentages for completed waivers', async () => {
    const fixture = {
      ...analysisFixture,
      waiver_duration: {
        duration_histogram: { 10: { 15: 1 }, 20: { 28: 1 } },
        stats: { average: 15, median: 15, min: 10, max: 20, count: 2 },
        calendar_stats: { average: 21.5, median: 21.5, min: 15, max: 28, count: 2 },
      },
    };

    vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      if (url.includes('analysis.json')) return Promise.resolve(ok(fixture));
      return Promise.reject(new Error(`Unexpected fetch: ${url}`));
    });

    renderStatistics();

    await waitFor(() => {
      expect(screen.getByText('Waiver duration: share of applications concluded')).toBeInTheDocument();
    });

    const table = document.getElementById('chart-waiver-ecdf-summary');
    const rows = within(table).getAllByRole('row').slice(1);
    const cellsFor = (row) => within(row).getAllByRole('cell').map((c) => c.textContent);

    expect(cellsFor(rows[0])).toEqual(['10', '50%', '1 of 2']);
    expect(cellsFor(rows[1])).toEqual(['20', '100%', '2 of 2']);
  });

  it('omits the waiver ECDF section when there are no completed waivers', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      if (url.includes('analysis.json')) return Promise.resolve(ok(analysisFixture));
      return Promise.reject(new Error(`Unexpected fetch: ${url}`));
    });

    renderStatistics();

    await waitFor(() => {
      expect(screen.getByText('Monthly notification volume')).toBeInTheDocument();
    });

    expect(screen.queryByText('Waiver duration: share of applications concluded')).not.toBeInTheDocument();
  });
});

describe('Statistics open caseload', () => {
  const caseloadFixture = {
    ...analysisFixture,
    open_caseload: {
      labels: ['2026-06', '2026-07', '2026-08'],
      notifications: [41, 56, 52],
      as_at: '2026-08-19',
    },
  };

  beforeEach(() => {
    dataCache.clear();
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  afterEach(() => {
    vi.restoreAllMocks();
    dataCache.clear();
  });

  it('shows the latest open caseload and its movement', async () => {
    mockAnalysis(caseloadFixture);
    renderStatistics();

    await waitFor(() => {
      expect(screen.getByText(/Open caseload . notifications/)).toBeInTheDocument();
    });

    const openNow = screen.getByText('Open now').parentElement;
    expect(within(openNow).getByText('52')).toBeInTheDocument();
    expect(within(openNow).getByText('as at 19 Aug 2026')).toBeInTheDocument();

    const change = screen.getByText('Change').parentElement;
    expect(within(change).getByText('+11')).toBeInTheDocument();
    expect(within(change).getByText('since Jun 2026')).toBeInTheDocument();
  });

  it('compares against six months back once the series is long enough', async () => {
    mockAnalysis({
      ...analysisFixture,
      open_caseload: {
        labels: [
          '2026-01', '2026-02', '2026-03', '2026-04', '2026-05',
          '2026-06', '2026-07', '2026-08',
        ],
        notifications: [11, 22, 25, 32, 42, 41, 46, 52],
        as_at: '2026-08-19',
      },
    });
    renderStatistics();

    await waitFor(() => {
      expect(screen.getByText(/Open caseload . notifications/)).toBeInTheDocument();
    });

    // Six months back from Aug 2026 is Feb 2026, at 22 open.
    const change = screen.getByText('Change').parentElement;
    expect(within(change).getByText('+30')).toBeInTheDocument();
    expect(within(change).getByText('since Feb 2026')).toBeInTheDocument();
  });

  it('falls back to the start of the series when less than six months exist', async () => {
    mockAnalysis(caseloadFixture);
    renderStatistics();

    await waitFor(() => {
      expect(screen.getByText(/Open caseload . notifications/)).toBeInTheDocument();
    });

    const change = screen.getByText('Change').parentElement;
    expect(within(change).getByText('since Jun 2026')).toBeInTheDocument();
  });

  it('stacks counted and estimated open waivers on the notifications', async () => {
    mockAnalysis({
      ...analysisFixture,
      open_caseload: {
        ...caseloadFixture.open_caseload,
        waivers: [34, 30, 4],
        waivers_pending_estimate: [0, 12, 40],
      },
    });
    renderStatistics();

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Open caseload' })).toBeInTheDocument();
    });

    // The figures come in two groups, one per kind of matter.
    const notifications = screen.getByRole('group', { name: 'Notifications' });
    expect(within(within(notifications).getByText('Open now').parentElement).getByText('52')).toBeInTheDocument();
    const notificationsChange = within(notifications).getByText('Change').parentElement;
    expect(within(notificationsChange).getByText('+11')).toBeInTheDocument();
    expect(within(notificationsChange).getByText('since Jun 2026')).toBeInTheDocument();

    // The latest waiver figure is mostly estimate, so it and its movement
    // (44 now against 34 in June) read as approximate.
    const waivers = screen.getByRole('group', { name: 'Waivers' });
    const waiversOpen = within(waivers).getByText('Open now').parentElement;
    expect(within(waiversOpen).getByText('~44')).toBeInTheDocument();
    expect(within(waiversOpen).getByText('estimated')).toBeInTheDocument();
    const waiversChange = within(waivers).getByText('Change').parentElement;
    expect(within(waiversChange).getByText('~+10')).toBeInTheDocument();
    expect(within(waiversChange).getByText('since Jun 2026')).toBeInTheDocument();

    const table = screen.getByRole('table', { name: 'Open notifications and waiver applications at each month end' });
    expect(within(table).getByRole('columnheader', { name: 'Open waivers' })).toBeInTheDocument();
    expect(within(table).getByRole('columnheader', { name: 'Open waivers (estimated)' })).toBeInTheDocument();
    expect(within(table).getByText('~40')).toBeInTheDocument();
  });

  it('renders the rest of the page when the payload predates the caseload series', async () => {
    // A deployed analysis.json generated before open_caseload existed.
    mockAnalysis(analysisFixture);
    renderStatistics();

    await waitFor(() => {
      expect(screen.getByText('Monthly notification volume')).toBeInTheDocument();
    });

    expect(screen.queryByText(/Open caseload/)).not.toBeInTheDocument();
  });
});

describe('Statistics monthly volume', () => {
  beforeEach(() => {
    dataCache.clear();
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  afterEach(() => {
    vi.restoreAllMocks();
    dataCache.clear();
  });

  function volumeTable() {
    return screen.getByRole('table', { name: 'Merger notifications and waiver applications per month' });
  }

  it('adds the estimated waivers still under assessment as their own column', async () => {
    mockAnalysis({
      ...analysisFixture,
      monthly_volume: {
        labels: ['2026-09', '2026-10'],
        notifications: [31, 22],
        waivers: [35, 0],
        waivers_pending_estimate: [12, 25],
      },
    });
    renderStatistics();

    const table = await waitFor(volumeTable);
    expect(within(table).getByRole('columnheader', { name: 'Waivers under assessment (estimated)' })).toBeInTheDocument();
    expect(within(table).getByText('~25')).toBeInTheDocument();
  });

  it('shows no estimate when the payload predates it', async () => {
    mockAnalysis(analysisFixture);
    renderStatistics();

    const table = await waitFor(volumeTable);
    expect(within(table).queryByRole('columnheader', { name: /under assessment/ })).not.toBeInTheDocument();
  });
});

describe('Statistics decision-maker chart', () => {
  beforeEach(() => {
    dataCache.clear();
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  afterEach(() => {
    vi.restoreAllMocks();
    dataCache.clear();
  });

  it('lists each decision-maker in separate notification and waiver tables', async () => {
    const fixture = {
      ...analysisFixture,
      by_commission_division: [
        { division: 'Commissioner Williams', count: 3, outcome_mix: { Approved: 3 }, median_business_days: 17 },
        { division: 'A division of the Commission (s19 direction)', count: 2, outcome_mix: { Approved: 1, 'Not approved': 1 }, median_business_days: 30 },
        { division: 'Not yet determined', count: 4, outcome_mix: { Unknown: 4 }, median_business_days: null },
      ],
      waiver_by_commission_division: [
        { division: 'Commissioner Woodward', count: 5, outcome_mix: { Approved: 5 }, median_business_days: 9 },
      ],
    };
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => Promise.resolve(ok(fixture)));
    renderStatistics();
    const notifications = (await screen.findByText(/Who decides mergers: determinations/)).closest('table');
    expect(within(notifications).getByText('Commissioner Williams')).toBeTruthy();
    expect(within(notifications).getByText('A division of the Commission (s19 direction)')).toBeTruthy();
    expect(within(notifications).queryByText('Not yet determined')).toBeNull();
    expect(within(notifications).queryByText('Commissioner Woodward')).toBeNull();

    const waivers = screen.getByText(/Who decides waivers: determinations/).closest('table');
    expect(within(waivers).getByText('Commissioner Woodward')).toBeTruthy();
    expect(within(waivers).queryByText('Commissioner Williams')).toBeNull();
  });
});
