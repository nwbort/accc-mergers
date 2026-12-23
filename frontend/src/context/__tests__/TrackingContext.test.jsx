import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { TrackingProvider, useTracking } from '../TrackingContext';
import { dataCache } from '../../utils/dataCache';

// Minimal Response stand-in (matches the style in useFetchData.test.js).
function okResponse(json) {
  return {
    ok: true,
    status: 200,
    json: () => Promise.resolve(json),
  };
}

function notFoundResponse() {
  return {
    ok: false,
    status: 404,
    json: () => Promise.resolve({}),
  };
}

// Stub globalThis.fetch from a map of merger_id -> detail object. Any merger not
// in the map resolves to a 404 (mirrors a missing per-merger JSON file). Assigns
// directly (rather than spyOn) so a test can swap the dataset mid-flight to
// simulate the data being refreshed between visits.
const originalFetch = globalThis.fetch;
function mockFetchFromMergers(mergers) {
  globalThis.fetch = vi.fn((url) => {
    const match = /\/data\/mergers\/([^/]+)\.json$/.exec(url);
    if (match) {
      const merger = mergers[match[1]];
      return Promise.resolve(merger ? okResponse(merger) : notFoundResponse());
    }
    // Industry detail / anything else: irrelevant to these tests.
    return Promise.resolve(notFoundResponse());
  });
}

const wrapper = ({ children }) => <TrackingProvider>{children}</TrackingProvider>;

// The provider reads followed files through the module-level dataCache, which
// a real visit starts empty. Tests reuse merger ids with different data.
beforeEach(() => {
  dataCache.clear();
});

describe('TrackingContext auto-tracking of related mergers', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  it('auto-tracks the re-filed matter when tracking the earlier (waiver) one', async () => {
    mockFetchFromMergers({
      'WA-1': {
        merger_id: 'WA-1',
        merger_name: 'Waiver',
        events: [],
        related_merger: { merger_id: 'MN-2', relationship: 'refiled_as', merger_name: 'Notification' },
      },
      'MN-2': {
        merger_id: 'MN-2',
        merger_name: 'Notification',
        events: [],
        related_merger: { merger_id: 'WA-1', relationship: 'refiled_from', merger_name: 'Waiver' },
      },
    });

    const { result } = renderHook(() => useTracking(), { wrapper });

    act(() => {
      result.current.trackMerger('WA-1');
    });

    await waitFor(() => {
      expect(result.current.trackedMergerIds).toContain('MN-2');
    });
    expect(result.current.trackedMergerIds).toEqual(expect.arrayContaining(['WA-1', 'MN-2']));
  });

  it('does NOT auto-track the historical matter when tracking the re-filed one', async () => {
    mockFetchFromMergers({
      'WA-1': {
        merger_id: 'WA-1',
        merger_name: 'Waiver',
        events: [],
        related_merger: { merger_id: 'MN-2', relationship: 'refiled_as', merger_name: 'Notification' },
      },
      'MN-2': {
        merger_id: 'MN-2',
        merger_name: 'Notification',
        events: [],
        related_merger: { merger_id: 'WA-1', relationship: 'refiled_from', merger_name: 'Waiver' },
      },
    });

    const { result } = renderHook(() => useTracking(), { wrapper });

    act(() => {
      result.current.trackMerger('MN-2');
    });

    // Give any (incorrect) auto-track a chance to run before asserting.
    await waitFor(() => {
      expect(result.current.trackedMergerIds).toContain('MN-2');
    });
    expect(result.current.trackedMergerIds).not.toContain('WA-1');
  });

  it('auto-tracks the re-filed matter for a suspended-then-refiled pair', async () => {
    mockFetchFromMergers({
      'MN-10': {
        merger_id: 'MN-10',
        merger_name: 'Suspended',
        events: [],
        related_merger: { merger_id: 'MN-20', relationship: 'suspended_refiled_as', merger_name: 'Refiled' },
      },
      'MN-20': {
        merger_id: 'MN-20',
        merger_name: 'Refiled',
        events: [],
        related_merger: { merger_id: 'MN-10', relationship: 'suspended_refiled_from', merger_name: 'Suspended' },
      },
    });

    const { result } = renderHook(() => useTracking(), { wrapper });

    act(() => {
      result.current.toggleTracking('MN-10');
    });

    await waitFor(() => {
      expect(result.current.trackedMergerIds).toContain('MN-20');
    });
  });

  it('auto-tracks the resubmission for a resubmitted pair', async () => {
    mockFetchFromMergers({
      'WA-35048': {
        merger_id: 'WA-35048',
        merger_name: 'Kiwa - CSA Group',
        events: [],
        related_merger: { merger_id: 'WA-10054', relationship: 'resubmitted_as', merger_name: 'Kiwa - CSA Group' },
      },
      'WA-10054': {
        merger_id: 'WA-10054',
        merger_name: 'Kiwa - CSA Group',
        events: [],
        related_merger: { merger_id: 'WA-35048', relationship: 'resubmitted_from', merger_name: 'Kiwa - CSA Group' },
      },
    });

    const { result } = renderHook(() => useTracking(), { wrapper });

    act(() => {
      result.current.toggleTracking('WA-35048');
    });

    await waitFor(() => {
      expect(result.current.trackedMergerIds).toContain('WA-10054');
    });
  });

  it('does not re-add a related matter that was untracked while the source stays tracked', async () => {
    mockFetchFromMergers({
      'WA-1': {
        merger_id: 'WA-1',
        merger_name: 'Waiver',
        events: [],
        related_merger: { merger_id: 'MN-2', relationship: 'refiled_as', merger_name: 'Notification' },
      },
      'MN-2': {
        merger_id: 'MN-2',
        merger_name: 'Notification',
        events: [],
        related_merger: { merger_id: 'WA-1', relationship: 'refiled_from', merger_name: 'Waiver' },
      },
    });

    const { result } = renderHook(() => useTracking(), { wrapper });

    act(() => {
      result.current.trackMerger('WA-1');
    });
    await waitFor(() => {
      expect(result.current.trackedMergerIds).toContain('MN-2');
    });

    // Untracking the re-filed matter must stick even though its source is tracked.
    act(() => {
      result.current.untrackMerger('MN-2');
    });
    await waitFor(() => {
      expect(result.current.trackedMergerIds).not.toContain('MN-2');
    });
    expect(result.current.trackedMergerIds).toContain('WA-1');
  });

  it('follows a forward chain of re-filings', async () => {
    mockFetchFromMergers({
      'A': {
        merger_id: 'A',
        merger_name: 'A',
        events: [],
        related_merger: { merger_id: 'B', relationship: 'refiled_as', merger_name: 'B' },
      },
      'B': {
        merger_id: 'B',
        merger_name: 'B',
        events: [],
        related_merger: { merger_id: 'C', relationship: 'suspended_refiled_as', merger_name: 'C' },
      },
      'C': {
        merger_id: 'C',
        merger_name: 'C',
        events: [],
        related_merger: { merger_id: 'B', relationship: 'suspended_refiled_from', merger_name: 'B' },
      },
    });

    const { result } = renderHook(() => useTracking(), { wrapper });

    act(() => {
      result.current.trackMerger('A');
    });

    await waitFor(() => {
      expect(result.current.trackedMergerIds).toEqual(expect.arrayContaining(['A', 'B', 'C']));
    });
  });

  it('surfaces an auto-tracked re-filing as an unseen notification (ping)', async () => {
    mockFetchFromMergers({
      'WA-1': {
        merger_id: 'WA-1',
        merger_name: 'Waiver',
        events: [{ date: '2024-01-01', title: 'Waiver lodged' }],
        related_merger: { merger_id: 'MN-2', relationship: 'refiled_as', merger_name: 'Notification' },
      },
      'MN-2': {
        merger_id: 'MN-2',
        merger_name: 'Notification',
        events: [{ date: '2024-06-01', title: 'Notification lodged' }],
        related_merger: { merger_id: 'WA-1', relationship: 'refiled_from', merger_name: 'Waiver' },
      },
    });

    const { result } = renderHook(() => useTracking(), { wrapper });

    act(() => {
      result.current.trackMerger('WA-1');
    });

    await waitFor(() => {
      expect(result.current.trackedMergerIds).toContain('MN-2');
    });

    // The re-filed matter's events surface as unseen → the user gets a ping.
    await waitFor(() => {
      expect(result.current.unseenEvents.some((e) => e.merger_id === 'MN-2')).toBe(true);
    });
    expect(result.current.unseenCount).toBeGreaterThan(0);

    // The manually-tracked source's own events stay seen (tracking it yourself
    // shouldn't ping you about its history).
    expect(result.current.unseenEvents.some((e) => e.merger_id === 'WA-1')).toBe(false);
  });

  it('auto-tracks a re-filing that is only recorded after the source was tracked', async () => {
    // First visit: the waiver is tracked while still live — no re-filing exists
    // yet, so its detail carries no related_merger link.
    mockFetchFromMergers({
      'WA-1': { merger_id: 'WA-1', merger_name: 'Waiver', events: [] },
    });

    const first = renderHook(() => useTracking(), { wrapper });
    act(() => {
      first.result.current.trackMerger('WA-1');
    });
    await waitFor(() => {
      expect(first.result.current.loading).toBe(false);
    });
    expect(first.result.current.trackedMergerIds).toEqual(['WA-1']);
    first.unmount();
    dataCache.clear(); // a new visit starts with an empty cache

    // Later visit: the waiver was declined and re-filed, the pair is now recorded,
    // and WA-1's detail carries the forward link. (localStorage still holds the
    // WA-1 tracking from the first visit.)
    mockFetchFromMergers({
      'WA-1': {
        merger_id: 'WA-1',
        merger_name: 'Waiver',
        events: [],
        related_merger: { merger_id: 'MN-2', relationship: 'refiled_as', merger_name: 'Notification' },
      },
      'MN-2': {
        merger_id: 'MN-2',
        merger_name: 'Notification',
        events: [],
        related_merger: { merger_id: 'WA-1', relationship: 'refiled_from', merger_name: 'Waiver' },
      },
    });

    const second = renderHook(() => useTracking(), { wrapper });
    await waitFor(() => {
      expect(second.result.current.trackedMergerIds).toContain('MN-2');
    });
    expect(second.result.current.trackedMergerIds).toContain('WA-1');
  });
});

// Stub globalThis.fetch to serve a phase2.json payload (current + completed) and
// treat any per-merger detail URL as an empty, event-less matter so the main
// event-fetch effect resolves cleanly.
function mockFetchFromPhase2(phase2) {
  globalThis.fetch = vi.fn((url) => {
    if (/\/data\/phase2\.json$/.test(url)) {
      return Promise.resolve(okResponse(phase2));
    }
    const match = /\/data\/mergers\/([^/]+)\.json$/.exec(url);
    if (match) {
      return Promise.resolve(okResponse({ merger_id: match[1], merger_name: match[1], events: [] }));
    }
    return Promise.resolve(notFoundResponse());
  });
}

describe('TrackingContext synthetic upcoming events', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  // Far-future deadline so the "due date is in the future" check always passes.
  const FUTURE = '2099-01-01T12:00:00Z';

  it('synthesises a determination-due event for an undetermined merger', async () => {
    mockFetchFromMergers({
      'MN-1': {
        merger_id: 'MN-1',
        merger_name: 'Open matter',
        status: 'Under assessment',
        events: [],
        end_of_determination_period: FUTURE,
      },
    });

    const { result } = renderHook(() => useTracking(), { wrapper });
    act(() => {
      result.current.trackMerger('MN-1');
    });

    await waitFor(() => {
      expect(result.current.trackedEvents.some((e) => e.type === 'determination_due')).toBe(true);
    });
  });

  it('skips due events once accc_determination is set, even without a publication date', async () => {
    // The register sometimes publishes the outcome before the date field is
    // scraped; the panel must not keep showing "Determination due" (mirrors
    // upcoming_events.py's candidate filter).
    mockFetchFromMergers({
      'MN-1': {
        merger_id: 'MN-1',
        merger_name: 'Decided matter',
        status: 'Assessment completed',
        accc_determination: 'Approved',
        events: [],
        end_of_determination_period: FUTURE,
      },
    });

    const { result } = renderHook(() => useTracking(), { wrapper });
    act(() => {
      result.current.trackMerger('MN-1');
    });

    await waitFor(() => {
      expect(result.current.loading).toBe(false);
    });
    expect(result.current.trackedEvents.some((e) => e.type === 'determination_due')).toBe(false);
  });
});

describe('TrackingContext multi-day tribunal hearings', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.spyOn(console, 'error').mockImplementation(() => {});
    // Only Date is faked, so waitFor's own timers still run. "Today" is
    // Tuesday 10 Nov 2026 in Sydney: day two of a hearing that began Monday.
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date('2026-11-10T01:00:00Z'));
  });

  afterEach(() => {
    vi.useRealTimers();
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  const appealed = (appeal) => ({
    'MN-01068': {
      merger_id: 'MN-01068',
      merger_name: 'Coles – Kalgoorlie',
      status: 'Assessment completed',
      accc_determination: 'Not approved',
      under_appeal: true,
      events: [],
      appeal: { tribunal_number: 'ACT 1 of 2026', status: 'current', ...appeal },
    },
  });

  const hearingEvents = async (appeal) => {
    mockFetchFromMergers(appealed(appeal));
    const { result } = renderHook(() => useTracking(), { wrapper });
    act(() => {
      result.current.trackMerger('MN-01068');
    });
    await waitFor(() => {
      expect(result.current.loading).toBe(false);
    });
    return result.current.trackedEvents.filter((e) => e.type === 'tribunal_hearing');
  };

  it('keeps a hearing that has started but not finished, carrying its end date', async () => {
    const [hearing, ...rest] = await hearingEvents({
      hearing_date: '2026-11-09',
      hearing_end_date: '2026-11-19',
    });
    expect(rest).toHaveLength(0);
    expect(hearing.date).toBe('2026-11-09');
    expect(hearing.end_date).toBe('2026-11-19');
  });

  it('keeps a single-day hearing through its own day', async () => {
    const events = await hearingEvents({ hearing_date: '2026-11-10' });
    expect(events).toHaveLength(1);
    expect(events[0].end_date).toBeUndefined();
  });

  it('drops a hearing once its last day has passed', async () => {
    expect(
      await hearingEvents({ hearing_date: '2026-11-02', hearing_end_date: '2026-11-09' })
    ).toHaveLength(0);
    expect(await hearingEvents({ hearing_date: '2026-11-09' })).toHaveLength(0);
  });

  it('adds a further listing as a hearing of its own, with its time and livestream', async () => {
    const events = await hearingEvents({
      hearing_date: '2026-11-02',
      hearing_end_date: '2026-11-09',
      listings: [
        { date: '2026-12-22', time: '14:15', livestream_url: 'https://www.youtube.com/watch?v=x' },
        { date: '2026-11-09' },
      ],
    });
    expect(events).toHaveLength(1);
    expect(events[0].date).toBe('2026-12-22');
    expect(events[0].end_date).toBeUndefined();
    expect(events[0].time).toBe('14:15');
    expect(events[0].livestream_url).toBe('https://www.youtube.com/watch?v=x');
  });
});

describe('TrackingContext auto-tracking of Phase 2 matters', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  it('does nothing while the setting is off', async () => {
    mockFetchFromPhase2({ current: [{ merger_id: 'MN-1' }], completed: [] });

    const { result } = renderHook(() => useTracking(), { wrapper });

    await waitFor(() => {
      expect(result.current.loading).toBe(false);
    });
    expect(result.current.autoTrackPhase2).toBe(false);
    expect(result.current.trackedMergerIds).not.toContain('MN-1');
  });

  it('tracks all current Phase 2 matters when the setting is enabled', async () => {
    mockFetchFromPhase2({
      current: [{ merger_id: 'MN-1' }, { merger_id: 'MN-2' }],
      completed: [{ merger_id: 'MN-OLD' }],
    });

    const { result } = renderHook(() => useTracking(), { wrapper });

    act(() => {
      result.current.toggleAutoTrackPhase2();
    });

    await waitFor(() => {
      expect(result.current.trackedMergerIds).toEqual(expect.arrayContaining(['MN-1', 'MN-2']));
    });
    // Completed matters are not retroactively tracked.
    expect(result.current.trackedMergerIds).not.toContain('MN-OLD');
  });

  it('does not re-add a Phase 2 matter the user untracked while the setting stays on', async () => {
    mockFetchFromPhase2({ current: [{ merger_id: 'MN-1' }], completed: [] });

    const { result, unmount } = renderHook(() => useTracking(), { wrapper });

    act(() => {
      result.current.toggleAutoTrackPhase2();
    });
    await waitFor(() => {
      expect(result.current.trackedMergerIds).toContain('MN-1');
    });

    act(() => {
      result.current.untrackMerger('MN-1');
    });
    await waitFor(() => {
      expect(result.current.trackedMergerIds).not.toContain('MN-1');
    });

    // Re-mounting (a later visit) with the same feed must not silently re-add it.
    unmount();
    const second = renderHook(() => useTracking(), { wrapper });
    await waitFor(() => {
      expect(second.result.current.loading).toBe(false);
    });
    expect(second.result.current.trackedMergerIds).not.toContain('MN-1');
  });

  it('picks up a matter that reaches Phase 2 after the setting was enabled', async () => {
    mockFetchFromPhase2({ current: [{ merger_id: 'MN-1' }], completed: [] });

    const first = renderHook(() => useTracking(), { wrapper });
    act(() => {
      first.result.current.toggleAutoTrackPhase2();
    });
    await waitFor(() => {
      expect(first.result.current.trackedMergerIds).toContain('MN-1');
    });
    first.unmount();
    dataCache.clear(); // a new visit starts with an empty cache

    // Later visit: a new matter has entered Phase 2. The setting persists via
    // localStorage, so the new matter is auto-tracked too.
    mockFetchFromPhase2({ current: [{ merger_id: 'MN-1' }, { merger_id: 'MN-3' }], completed: [] });
    const second = renderHook(() => useTracking(), { wrapper });
    await waitFor(() => {
      expect(second.result.current.trackedMergerIds).toContain('MN-3');
    });
    expect(second.result.current.trackedMergerIds).toContain('MN-1');
  });
});

describe('TrackingContext tribunal appeal document comments', () => {
  const appealEvent = (comment) => {
    const base = 'Tribunal appeal – Directions';
    const display = comment ? `${base} (${comment})` : base;
    return {
      date: '2026-09-21T12:00:00Z',
      title: display.replace('Tribunal appeal – ', ''),
      display_title: display,
      appeal_base_title: base,
      url: 'https://tribunal.example/260921-Directions.pdf',
      is_appeal: true,
    };
  };
  const merger = (comment) => ({
    'MN-1': { merger_id: 'MN-1', merger_name: 'Appealed', events: [appealEvent(comment)] },
  });

  beforeEach(() => {
    localStorage.clear();
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  const renderTracking = async () => {
    localStorage.setItem('merger_tracker_tracked', JSON.stringify(['MN-1']));
    const { result } = renderHook(() => useTracking(), { wrapper });
    await waitFor(() => {
      expect(result.current.trackedEvents.some((e) => e.is_appeal)).toBe(true);
    });
    return result;
  };
  const unseenAppeals = (result) => result.current.unseenEvents.filter((e) => e.is_appeal).length;

  it('does not re-announce a seen document once a comment is added to it', async () => {
    mockFetchFromMergers(merger(null));
    const first = await renderTracking();
    expect(unseenAppeals(first)).toBe(1);
    act(() => first.current.markEventsAsSeen(first.current.trackedEvents));
    await waitFor(() => expect(unseenAppeals(first)).toBe(0));

    mockFetchFromMergers(merger('re timetabling'));
    const second = await renderTracking();
    expect(unseenAppeals(second)).toBe(0);
  });

  it.each([
    ['without its comment', null],
    ['with its comment', 're timetabling'],
  ])('keeps a document seen under its old title-based key (%s) seen', async (_label, seenWith) => {
    const legacyTitle = appealEvent(seenWith).display_title;
    localStorage.setItem(
      'merger_tracker_seen_events',
      JSON.stringify([`MN-1_2026-09-21T12:00:00Z_${legacyTitle}`])
    );
    mockFetchFromMergers(merger('re timetabling'));
    const result = await renderTracking();
    await waitFor(() => expect(unseenAppeals(result)).toBe(0));
  });
});

describe('TrackingContext re-dated re-uploads', () => {
  // MN-75031: the ACCC re-uploaded the remedy offer and the pipeline re-dated
  // its event from 30 to 26 November, recording the old date.
  const remedy = (date, previous) => ({
    date,
    title: 'Remedy offer',
    display_title: 'Remedy offer',
    url: 'https://www.accc.gov.au/remedy_1.pdf',
    ...(previous ? { previous_dates: previous } : {}),
  });

  beforeEach(() => {
    localStorage.clear();
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  it('keeps an event seen under its old date seen', async () => {
    localStorage.setItem('merger_tracker_tracked', JSON.stringify(['MN-1']));
    localStorage.setItem(
      'merger_tracker_seen_events',
      JSON.stringify(['MN-1_2026-11-30T12:00:00Z_Remedy offer'])
    );
    mockFetchFromMergers({
      'MN-1': {
        merger_id: 'MN-1',
        merger_name: 'Vets',
        events: [remedy('2026-11-26T12:00:00Z', ['2026-11-30T12:00:00Z'])],
      },
    });
    const { result } = renderHook(() => useTracking(), { wrapper });
    await waitFor(() => expect(result.current.trackedEvents.length).toBe(1));
    await waitFor(() => expect(result.current.unseenEvents.length).toBe(0));
  });
});

describe('TrackingContext industry-follow usage ping', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.spyOn(console, 'error').mockImplementation(() => {});
    mockFetchFromMergers({});
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  const eventPings = () =>
    globalThis.fetch.mock.calls
      .filter(([url]) => String(url).endsWith('/event'))
      .map(([, init]) => JSON.parse(init.body).type);

  it('pings track_industry_{code} when an industry is followed, not when unfollowed', async () => {
    const { result } = renderHook(() => useTracking(), { wrapper });

    act(() => {
      result.current.toggleIndustryTracking('4520', 'Retail');
    });
    expect(eventPings()).toEqual(['track_industry_4520']);

    act(() => {
      result.current.toggleIndustryTracking('4520', 'Retail');
    });
    act(() => {
      result.current.trackIndustry('F', 'Wholesale Trade');
    });
    // Re-following an already-followed industry is a no-op.
    act(() => {
      result.current.trackIndustry('F', 'Wholesale Trade');
    });
    expect(eventPings()).toEqual(['track_industry_4520', 'track_industry_F']);
  });
});

describe('TrackingContext: a tracked merger wins over a followed industry', () => {
  // Manufacturing (division C) holds two mergers filed today: MN-1, which the
  // reader also tracks individually, and MN-2, which they only hear about
  // through the industry.
  const division = {
    division: 'C',
    nodes: { C: { name: 'Manufacturing', level: 'division', children: [], mergers: ['MN-1', 'MN-2'], count: 2 } },
    mergers: {
      'MN-1': { merger_id: 'MN-1', merger_name: 'Tracked deal', notification_date: '2026-11-10T12:00:00Z' },
      'MN-2': { merger_id: 'MN-2', merger_name: 'Industry-only deal', notification_date: '2026-11-10T12:00:00Z' },
    },
  };

  beforeEach(() => {
    localStorage.clear();
    dataCache.clear();
    vi.spyOn(console, 'error').mockImplementation(() => {});
    localStorage.setItem('merger_tracker_tracked', JSON.stringify(['MN-1']));
    localStorage.setItem(
      'merger_tracker_tracked_industries',
      JSON.stringify([{ code: 'C', name: 'Manufacturing' }])
    );
    globalThis.fetch = vi.fn((url) => {
      if (/\/data\/industries\/C\.json$/.test(url)) return Promise.resolve(okResponse(division));
      if (/\/data\/mergers\/MN-1\.json$/.test(url)) {
        return Promise.resolve(okResponse({
          merger_id: 'MN-1',
          merger_name: 'Tracked deal',
          events: [{ date: '2026-11-10T12:00:00Z', title: 'Merger notified' }],
        }));
      }
      return Promise.resolve(notFoundResponse());
    });
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    dataCache.clear();
    vi.restoreAllMocks();
  });

  it('leaves the tracked merger out of the industry, so it is announced once', async () => {
    const { result } = renderHook(() => useTracking(), { wrapper });

    await waitFor(() => {
      expect(result.current.trackedIndustryEvents.map((e) => e.merger_id)).toEqual(['MN-2']);
    });
    await waitFor(() => expect(result.current.unseenEvents).toHaveLength(1));
    // One for MN-1's own filing, one for MN-2 through the industry.
    expect(result.current.unseenCount).toBe(2);
  });

  it('does not resurface the industry event once the merger is untracked', async () => {
    const { result } = renderHook(() => useTracking(), { wrapper });
    await waitFor(() => {
      expect(result.current.trackedIndustryEvents.map((e) => e.merger_id)).toEqual(['MN-2']);
    });

    act(() => {
      result.current.untrackMerger('MN-1');
    });

    await waitFor(() => {
      expect(result.current.trackedIndustryEvents.map((e) => e.merger_id).sort()).toEqual(['MN-1', 'MN-2']);
    });
    expect(result.current.unseenIndustryEvents.map((e) => e.merger_id)).toEqual(['MN-2']);
  });
});

describe('TrackingContext reads followed files through dataCache', () => {
  const merger = (id, events = []) => ({ merger_id: id, merger_name: `Deal ${id}`, events });
  const detailRequests = () =>
    globalThis.fetch.mock.calls
      .map(([url]) => /\/data\/mergers\/([^/]+)\.json$/.exec(url)?.[1])
      .filter(Boolean);

  beforeEach(() => {
    localStorage.clear();
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    dataCache.clear();
    vi.restoreAllMocks();
  });

  it('downloads only the newly followed merger, not every followed one', async () => {
    const ids = ['MN-1', 'MN-2', 'MN-3', 'MN-4', 'MN-5'];
    localStorage.setItem('merger_tracker_tracked', JSON.stringify(ids));
    mockFetchFromMergers(Object.fromEntries([...ids, 'MN-6'].map((id) => [id, merger(id)])));

    const { result } = renderHook(() => useTracking(), { wrapper });
    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(detailRequests().sort()).toEqual(ids);
    globalThis.fetch.mockClear();

    act(() => {
      result.current.trackMerger('MN-6');
    });
    await waitFor(() => expect(result.current.trackedMergerIds).toContain('MN-6'));
    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(detailRequests()).toEqual(['MN-6']);
  });

  it('shares the detail file with the merger page under the same cache key', async () => {
    localStorage.setItem('merger_tracker_tracked', JSON.stringify(['MN-1']));
    const page = merger('MN-1', [{ date: '2026-11-10T12:00:00Z', title: 'Merger notified' }]);
    dataCache.set('merger-MN-1', page);
    mockFetchFromMergers({});

    const { result } = renderHook(() => useTracking(), { wrapper });

    await waitFor(() => expect(result.current.trackedEvents).toHaveLength(1));
    expect(detailRequests()).toEqual([]);
  });

  it('joins a load already in flight rather than starting another', async () => {
    localStorage.setItem('merger_tracker_tracked', JSON.stringify(['MN-1']));
    mockFetchFromMergers({ 'MN-1': merger('MN-1') });
    // The route preload for /mergers/MN-1 (routes.js) got there first.
    const preload = dataCache.load('merger-MN-1', '/data/mergers/MN-1.json');

    const { result } = renderHook(() => useTracking(), { wrapper });
    await preload;
    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(detailRequests()).toEqual(['MN-1']);
  });

  it('revalidates followed files on refreshEvents, and shows what changed', async () => {
    localStorage.setItem('merger_tracker_tracked', JSON.stringify(['MN-1']));
    mockFetchFromMergers({ 'MN-1': merger('MN-1') });

    const { result } = renderHook(() => useTracking(), { wrapper });
    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.trackedEvents).toHaveLength(0);

    // A push arrives while the site is open (PushContext calls refreshEvents).
    mockFetchFromMergers({
      'MN-1': merger('MN-1', [{ date: '2026-11-20T12:00:00Z', title: 'Determination published' }]),
    });
    act(() => {
      result.current.refreshEvents();
    });

    await waitFor(() => expect(result.current.trackedEvents).toHaveLength(1));
    expect(globalThis.fetch).toHaveBeenCalledWith('/data/mergers/MN-1.json', { cache: 'no-cache' });
  });

  it('revalidates phase2.json with cache: no-cache when autoTrackPhase2 refreshes', async () => {
    localStorage.setItem('merger_tracker_auto_track_phase2', 'true');
    mockFetchFromPhase2({ current: [{ merger_id: 'MN-10' }], completed: [] });

    const { result } = renderHook(() => useTracking(), { wrapper });
    await waitFor(() => expect(result.current.trackedMergerIds).toContain('MN-10'));
    expect(globalThis.fetch).toHaveBeenCalledWith('/data/phase2.json', { cache: 'no-cache' });

    mockFetchFromPhase2({ current: [{ merger_id: 'MN-10' }, { merger_id: 'MN-11' }], completed: [] });
    act(() => {
      result.current.refreshEvents();
    });

    await waitFor(() => expect(result.current.trackedMergerIds).toContain('MN-11'));
    expect(globalThis.fetch).toHaveBeenCalledWith('/data/phase2.json', { cache: 'no-cache' });
  });

  it('registers followed files for background refresh and picks up a change', async () => {
    localStorage.setItem('merger_tracker_tracked', JSON.stringify(['MN-1']));
    localStorage.setItem(
      'merger_tracker_tracked_industries',
      JSON.stringify([{ code: 'C', name: 'Manufacturing' }, { code: '11', name: 'Food' }])
    );
    mockFetchFromMergers({ 'MN-1': merger('MN-1') });

    const { result, unmount } = renderHook(() => useTracking(), { wrapper });
    await waitFor(() => expect(result.current.loading).toBe(false));

    // Without browser notifications, useBackgroundRefresh is what keeps them
    // fresh. Both industries are in division C: one file between them.
    expect(dataCache.activeEntries()).toEqual([
      ['merger-MN-1', '/data/mergers/MN-1.json'],
      ['industry-division-C.json', '/data/industries/C.json'],
    ]);

    mockFetchFromMergers({
      'MN-1': merger('MN-1', [{ date: '2026-11-20T12:00:00Z', title: 'Determination published' }]),
    });
    await act(() => dataCache.revalidate('merger-MN-1', '/data/mergers/MN-1.json'));
    await waitFor(() => expect(result.current.trackedEvents).toHaveLength(1));

    unmount();
    expect(dataCache.activeEntries()).toEqual([]);
  });
});

describe('TrackingContext loading with only industries followed', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
  });

  it('stays loading until the industry events are in', async () => {
    localStorage.setItem(
      'merger_tracker_tracked_industries',
      JSON.stringify([{ code: 'C', name: 'Manufacturing' }])
    );
    let respond;
    globalThis.fetch = vi.fn(() => new Promise((resolve) => { respond = resolve; }));

    const { result } = renderHook(() => useTracking(), { wrapper });
    // Let the merger side, which has nothing to fetch, settle.
    await act(async () => {});
    expect(result.current.loading).toBe(true);

    await act(async () => {
      respond(okResponse({
        division: 'C',
        nodes: { C: { name: 'Manufacturing', level: 'division', mergers: ['MN-2'], count: 1 } },
        mergers: { 'MN-2': { merger_id: 'MN-2', merger_name: 'Two', notification_date: '2026-11-02' } },
      }));
    });
    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.trackedIndustryEvents).toHaveLength(1);
  });

  it('is not left loading when the industry file fails', async () => {
    localStorage.setItem(
      'merger_tracker_tracked_industries',
      JSON.stringify([{ code: 'C', name: 'Manufacturing' }])
    );
    mockFetchFromMergers({});
    const { result } = renderHook(() => useTracking(), { wrapper });
    await waitFor(() => expect(result.current.loading).toBe(false));
  });
});
