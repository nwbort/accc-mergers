import { act, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import NotificationPanel from '../NotificationPanel';

let mockTracking;
vi.mock('../../context/TrackingContext', () => ({
  useTracking: () => mockTracking,
}));

const hearing = {
  type: 'tribunal_hearing',
  event_type_display: 'Tribunal hearing',
  display_title: 'Tribunal hearing',
  title: 'Tribunal hearing',
  date: '2026-11-09',
  end_date: '2026-11-19',
  merger_id: 'MN-01068',
  merger_name: 'Coles – Kalgoorlie',
};

const panel = (isOpen = true) => (
  <MemoryRouter>
    <NotificationPanel isOpen={isOpen} onClose={() => {}} />
  </MemoryRouter>
);

const renderPanel = (events, trackedMergerIds = ['MN-01068'], trackedIndustries = []) => {
  mockTracking = {
    trackedEvents: events,
    trackedMergerIds,
    untrackMerger: vi.fn((id) => {
      mockTracking = {
        ...mockTracking,
        trackedMergerIds: mockTracking.trackedMergerIds.filter((tracked) => tracked !== id),
      };
    }),
    trackedIndustries,
    untrackIndustry: vi.fn((code) => {
      mockTracking = {
        ...mockTracking,
        trackedIndustries: mockTracking.trackedIndustries.filter((ind) => ind.code !== code),
      };
    }),
    trackedIndustryEvents: [],
    markEventsAsSeen: () => {},
    isEventSeen: () => true,
    getEventKey: (e) => `${e.merger_id}_${e.date}_${e.title}`,
    loading: false,
  };
  return render(panel());
};

describe('NotificationPanel multi-day hearings', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('shows a hearing part-way through its run as ongoing, not past', () => {
    // Tuesday 10 Nov 2026 in Sydney: day two.
    vi.setSystemTime(new Date('2026-11-10T01:00:00Z'));
    renderPanel([hearing]);
    expect(screen.getByText('Tribunal hearing')).toBeInTheDocument();
    expect(screen.getByText('09/11/2026 – 19/11/2026', { exact: false })).toBeInTheDocument();
    expect(screen.getByText('(ongoing)')).toBeInTheDocument();
    expect(screen.queryByText(/past event/)).not.toBeInTheDocument();
  });

  it('counts down to a hearing that has not begun, showing its span', () => {
    vi.setSystemTime(new Date('2026-11-06T01:00:00Z'));
    renderPanel([hearing]);
    expect(screen.getByText('(3 days)')).toBeInTheDocument();
    expect(screen.queryByText('(ongoing)')).not.toBeInTheDocument();
  });

  it('files the hearing under past events once its last day has gone', () => {
    vi.setSystemTime(new Date('2026-11-20T01:00:00Z'));
    renderPanel([hearing]);
    expect(screen.getByText('Show 1 past event')).toBeInTheDocument();
  });
});

describe('NotificationPanel mark-seen when opened during loading', () => {
  it('marks events seen once loading finishes if the panel opened while loading', () => {
    const markEventsAsSeen = vi.fn();
    mockTracking = {
      trackedEvents: [],
      trackedMergerIds: ['MN-01068'],
      trackedIndustries: [],
      trackedIndustryEvents: [],
      markEventsAsSeen,
      isEventSeen: () => false,
      getEventKey: (e) => `${e.merger_id}_${e.date}_${e.title}`,
      loading: true,
    };

    const { rerender } = render(
      <MemoryRouter>
        <NotificationPanel isOpen onClose={() => {}} />
      </MemoryRouter>
    );
    expect(markEventsAsSeen).not.toHaveBeenCalled();

    mockTracking = {
      ...mockTracking,
      trackedEvents: [hearing],
      loading: false,
    };
    rerender(
      <MemoryRouter>
        <NotificationPanel isOpen onClose={() => {}} />
      </MemoryRouter>
    );
    expect(markEventsAsSeen).toHaveBeenCalledTimes(1);
    expect(markEventsAsSeen).toHaveBeenCalledWith([hearing]);

    // Subsequent event updates while the panel remains open do not auto-mark again.
    const secondEvent = { ...hearing, title: 'Determination', display_title: 'Determination' };
    mockTracking = {
      ...mockTracking,
      trackedEvents: [hearing, secondEvent],
      loading: false,
    };
    rerender(
      <MemoryRouter>
        <NotificationPanel isOpen onClose={() => {}} />
      </MemoryRouter>
    );
    expect(markEventsAsSeen).toHaveBeenCalledTimes(1);
  });
});

describe('NotificationPanel with nothing tracked', () => {
  it('links to the industries page from the prompt', () => {
    renderPanel([], []);
    expect(screen.getByRole('link', { name: 'industry' })).toHaveAttribute('href', '/industries');
  });
});

describe('NotificationPanel untracking a merger', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-11-06T01:00:00Z'));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  const pressUntrack = () =>
    fireEvent.click(screen.getByRole('button', { name: 'Untrack Coles – Kalgoorlie' }));
  const undoButton = () => screen.queryByRole('button', { name: 'Undo untracking Coles – Kalgoorlie' });
  const wait = (ms) => act(() => vi.advanceTimersByTime(ms));

  it('untracks only once the time to undo has passed', () => {
    renderPanel([hearing]);
    pressUntrack();
    expect(undoButton()).toHaveFocus();
    expect(screen.queryByText('Tribunal hearing')).not.toBeInTheDocument();
    wait(5000);
    expect(mockTracking.untrackMerger).not.toHaveBeenCalled();
    wait(1000);
    expect(mockTracking.untrackMerger).toHaveBeenCalledExactlyOnceWith('MN-01068');
    expect(screen.getByRole('dialog')).toHaveFocus();
  });

  it('keeps the merger tracked when undone', () => {
    renderPanel([hearing]);
    pressUntrack();
    fireEvent.click(undoButton());
    expect(screen.getByText('Tribunal hearing')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Untrack Coles – Kalgoorlie' })).toHaveFocus();
    wait(10000);
    expect(mockTracking.untrackMerger).not.toHaveBeenCalled();
  });

  it('can still be undone, and still goes through, after the panel is closed', () => {
    const { rerender } = renderPanel([hearing]);
    pressUntrack();
    rerender(panel(false));
    wait(3000);
    rerender(panel(true));
    expect(undoButton()).toBeInTheDocument();
    rerender(panel(false));
    wait(3000);
    expect(mockTracking.untrackMerger).toHaveBeenCalledExactlyOnceWith('MN-01068');
  });

  it('leaves alone a merger untracked and tracked again elsewhere meanwhile', () => {
    const { rerender } = renderPanel([hearing]);
    pressUntrack();
    mockTracking = { ...mockTracking, trackedMergerIds: [] };
    rerender(panel(false));
    mockTracking = { ...mockTracking, trackedMergerIds: ['MN-01068'] };
    rerender(panel(false));
    wait(10000);
    expect(mockTracking.untrackMerger).not.toHaveBeenCalled();
  });

  it('drops an untracked merger at once, though its events are still being cleared', () => {
    renderPanel([hearing], ['MN-99999']);
    expect(screen.queryByText('Coles – Kalgoorlie')).not.toBeInTheDocument();
  });

  it('untracks at once when the page is reloaded, closed or hidden', () => {
    renderPanel([hearing]);
    pressUntrack();
    fireEvent(window, new Event('pagehide'));
    expect(mockTracking.untrackMerger).toHaveBeenCalledExactlyOnceWith('MN-01068');
    wait(10000);
    expect(mockTracking.untrackMerger).toHaveBeenCalledTimes(1);
  });

  it('keeps focus in the panel for whoever comes back to a hidden tab', () => {
    renderPanel([hearing]);
    pressUntrack();
    expect(undoButton()).toHaveFocus();
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
    fireEvent(document, new Event('visibilitychange'));
    visibility.mockRestore();
    expect(mockTracking.untrackMerger).toHaveBeenCalledExactlyOnceWith('MN-01068');
    expect(screen.getByRole('dialog')).toHaveFocus();
  });

  it('does nothing on leaving the page once undone', () => {
    renderPanel([hearing]);
    pressUntrack();
    fireEvent.click(undoButton());
    fireEvent(window, new Event('pagehide'));
    expect(mockTracking.untrackMerger).not.toHaveBeenCalled();
  });

  it('untracks an industry the same way', () => {
    renderPanel([hearing], ['MN-01068'], [{ code: '4110', name: 'Supermarkets' }]);
    const untrack = () => fireEvent.click(screen.getByRole('button', { name: 'Untrack Supermarkets' }));
    untrack();
    fireEvent.click(screen.getByRole('button', { name: 'Undo untracking Supermarkets' }));
    wait(10000);
    expect(mockTracking.untrackIndustry).not.toHaveBeenCalled();
    untrack();
    wait(6000);
    expect(mockTracking.untrackIndustry).toHaveBeenCalledExactlyOnceWith('4110');
    expect(mockTracking.untrackMerger).not.toHaveBeenCalled();
  });
});
