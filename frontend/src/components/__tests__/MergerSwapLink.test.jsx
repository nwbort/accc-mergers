import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, useLocation } from 'react-router';
import MergerSwapLink from '../MergerSwapLink';
import { dataCache } from '../../utils/dataCache';
import { mergerRendered } from '../../utils/mergerTransition';

const Where = () => <output>{useLocation().pathname}</output>;

const renderLink = (props) => render(
  <MemoryRouter initialEntries={['/mergers/WA-1']}>
    <MergerSwapLink mergerId="MN-2" mergerName="B" {...props}>Go</MergerSwapLink>
    <Where />
  </MemoryRouter>,
);
const click = (init) => act(async () => {
  fireEvent.click(screen.getByText('Go'), init);
  await vi.advanceTimersByTimeAsync(350);
});
const path = () => screen.getByRole('status').textContent;

describe('MergerSwapLink', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.stubGlobal('scrollTo', vi.fn());
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => ({ merger_id: 'MN-2' }) })));
    document.startViewTransition = vi.fn((update) => {
      const finished = Promise.resolve(update());
      return { ready: Promise.resolve(), finished };
    });
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    delete document.startViewTransition;
    dataCache.clear();
    document.documentElement.className = '';
  });

  it('animates once the data is in, and tidies up after', async () => {
    renderLink();
    await click();
    expect(document.startViewTransition).toHaveBeenCalledTimes(1);
    expect(path()).toBe('/mergers/MN-2/b');
    expect(document.documentElement).toHaveClass('merger-swap-in-place');
    expect(document.documentElement).not.toHaveClass('merger-swap-related');
    await act(async () => mergerRendered('MN-2'));
    expect(window.scrollTo).toHaveBeenCalledWith(0, 0);
    expect(document.documentElement).not.toHaveClass('merger-swap-in-place');
  });

  it('moves the clock only between a related pair', async () => {
    renderLink({ related: true });
    await click();
    expect(document.documentElement).toHaveClass('merger-swap-related');
    await act(async () => mergerRendered('MN-2'));
    expect(document.documentElement).not.toHaveClass('merger-swap-related');
  });

  it('navigates plainly when the data is slow', async () => {
    fetch.mockImplementation(() => new Promise(() => {}));
    renderLink();
    await click();
    expect(document.startViewTransition).not.toHaveBeenCalled();
    expect(path()).toBe('/mergers/MN-2/b');
  });

  it('navigates plainly without view transitions or under reduced motion', async () => {
    vi.stubGlobal('matchMedia', () => ({ matches: true }));
    const { unmount } = renderLink();
    await click();
    expect(document.startViewTransition).not.toHaveBeenCalled();
    expect(path()).toBe('/mergers/MN-2/b');
    unmount();
    vi.stubGlobal('matchMedia', () => ({ matches: false }));
    delete document.startViewTransition;
    renderLink();
    await click();
    expect(path()).toBe('/mergers/MN-2/b');
  });

  it('leaves a modified click to the browser', async () => {
    renderLink();
    await click({ ctrlKey: true });
    expect(document.startViewTransition).not.toHaveBeenCalled();
    expect(path()).toBe('/mergers/WA-1');
  });
});
