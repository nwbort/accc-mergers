import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import Navbar from '../../components/Navbar';
import MergerGridCard from '../../components/MergerGridCard';
import MergerListCard from '../../components/MergerListCard';
import MergerListTable from '../../components/MergerListTable';
import { TrackingProvider } from '../../context/TrackingContext';
import { preloadOverlays } from '../../overlays';
import { prefetchRoute } from '../../routes';
import { dataCache } from '../dataCache';
import { INTENT_MS } from '../prefetch';

vi.mock('../../routes', () => ({ prefetchRoute: vi.fn(), pageIsWaiting: () => false }));
vi.mock('../../overlays', async (original) => ({ ...(await original()), preloadOverlays: vi.fn() }));

const merger = { merger_id: 'MN-1', merger_name: 'A B', status: 'Under assessment' };
const PATH = '/mergers/MN-1/a-b';
const show = (ui) => render(<MemoryRouter>{ui}</MemoryRouter>);

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
  prefetchRoute.mockClear();
});
afterEach(() => {
  vi.clearAllTimers();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  window.history.replaceState(null, '', '/');
  dataCache.clear();
});

describe('prefetching on intent', () => {
  it.each([
    ['grid card', <MergerGridCard mergerId="MN-1" mergerName="A B" statusInput={{ status: 'Under assessment' }} />, () => screen.getByRole('link')],
    ['list card', <MergerListCard merger={merger} onToggleTracking={() => {}} />, () => screen.getByRole('link')],
    ['table row', <MergerListTable mergers={[merger]} isTracked={() => false} onSort={() => {}} />, () => screen.getByRole('link').closest('tr')],
  ])('a %s, on hover or focus', (_, ui, target) => {
    show(ui);
    fireEvent.pointerEnter(target());
    expect(prefetchRoute).not.toHaveBeenCalled();
    vi.advanceTimersByTime(INTENT_MS);
    expect(prefetchRoute).toHaveBeenCalledExactlyOnceWith(PATH);
    fireEvent.focus(screen.getByRole('link'));
    vi.advanceTimersByTime(INTENT_MS);
    expect(prefetchRoute).toHaveBeenCalledTimes(2);
  });

  it('fetches nothing for a pointer passing over', () => {
    show(<MergerListCard merger={merger} onToggleTracking={() => {}} />);
    fireEvent.pointerEnter(screen.getByRole('link'));
    fireEvent.pointerLeave(screen.getByRole('link'));
    vi.runAllTimers();
    expect(prefetchRoute).not.toHaveBeenCalled();
  });

  it('fetches nothing for a finger, a cancelled pointer or under Data Saver', () => {
    show(<MergerListCard merger={merger} onToggleTracking={() => {}} />);
    const card = screen.getByRole('link');
    fireEvent.pointerEnter(card, { pointerType: 'touch' });
    vi.runAllTimers();
    fireEvent.pointerEnter(card, { pointerType: 'pen' });
    fireEvent.pointerCancel(card);
    vi.runAllTimers();
    vi.stubGlobal('navigator', { connection: { saveData: true } });
    fireEvent.pointerEnter(card, { pointerType: 'mouse' });
    vi.runAllTimers();
    expect(prefetchRoute).not.toHaveBeenCalled();
  });

  it('leaves it to the page once a click has navigated', () => {
    show(<MergerListCard merger={merger} onToggleTracking={() => {}} />);
    fireEvent.pointerEnter(screen.getByRole('link'));
    window.history.pushState(null, '', PATH);
    vi.runAllTimers();
    expect(prefetchRoute).not.toHaveBeenCalled();
  });

  it('covers the navbar links, and warms the palette from its button', () => {
    const fetchSpy = vi.fn(async (url) => ({ ok: true, json: async () => ({ url }) }));
    vi.stubGlobal('fetch', fetchSpy);
    show(<TrackingProvider><Navbar onOpenSearch={() => {}} /></TrackingProvider>);
    fireEvent.pointerEnter(screen.getByRole('link', { name: 'Mergers' }));
    vi.advanceTimersByTime(INTENT_MS);
    expect(prefetchRoute).toHaveBeenCalledWith('/mergers');
    fetchSpy.mockClear();
    fireEvent.pointerEnter(screen.getByRole('button', { name: 'Search' }));
    vi.advanceTimersByTime(INTENT_MS);
    expect(preloadOverlays).toHaveBeenCalled();
    expect(fetchSpy.mock.calls.map(([url]) => url)).toEqual([
      '/data/mergers/list.json', '/data/parties.json', '/data/industries.json',
    ]);
  });
});
