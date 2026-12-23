import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter } from 'react-router';
import { HelmetProvider } from 'react-helmet-async';
import Industries from '../Industries';
import { TrackingProvider } from '../../context/TrackingContext';
import { dataCache } from '../../utils/dataCache';

// The treemap needs ResizeObserver, which jsdom lacks, and isn't under test.
vi.mock('../../components/Treemap', () => ({ default: () => null }));

const fixture = {
  industries: [
    { code: '6240', name: 'Financial Asset Investing', merger_count: 10, notification_count: 3, waiver_count: 7 },
    { code: '0600', name: 'Coal Mining', merger_count: 2, notification_count: 2, waiver_count: 0 },
  ],
  total_mergers: 12,
  total_notifications: 5,
  total_waivers: 7,
  total_industries: 2,
};

function renderPage(path = '/industries') {
  return render(
    <HelmetProvider>
      <TrackingProvider>
        <MemoryRouter initialEntries={[path]}>
          <Industries />
        </MemoryRouter>
      </TrackingProvider>
    </HelmetProvider>
  );
}

function rowNames() {
  return screen.getAllByRole('button', { expanded: false }).map((row) => row.textContent);
}

describe('Industries matter-type toggle', () => {
  beforeEach(() => {
    dataCache.clear();
    localStorage.clear();
    globalThis.fetch = vi.fn(() =>
      Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(fixture) })
    );
  });
  afterEach(() => vi.restoreAllMocks());

  it('counts every matter by default', async () => {
    renderPage();
    expect(await screen.findByRole('button', { name: 'All', pressed: true })).toBeInTheDocument();
    expect(screen.getByText('reviews').previousSibling).toHaveTextContent('12');
    expect(rowNames()).toHaveLength(2);
  });

  it('switches to waivers, dropping industries with none', async () => {
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: 'Waivers' }));
    expect(screen.getByRole('button', { name: 'Waivers', pressed: true })).toBeInTheDocument();
    expect(screen.getByText('waivers').previousSibling).toHaveTextContent('7');
    const rows = rowNames();
    expect(rows).toHaveLength(1);
    expect(rows[0]).toContain('Financial Asset Investing');
  });

  it('reads the selection from ?type=', async () => {
    renderPage('/industries?type=notifications');
    expect(await screen.findByRole('button', { name: 'Notifications', pressed: true })).toBeInTheDocument();
    expect(screen.getByText('notifications').previousSibling).toHaveTextContent('5');
  });

  it('tracks an industry from its row without unfolding it', async () => {
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: /^Track Coal Mining/ }));
    expect(screen.getByRole('button', { name: 'Stop tracking Coal Mining' })).toBeInTheDocument();
    expect(rowNames()).toHaveLength(2);
  });

  it('unfolds a row from the keyboard', async () => {
    renderPage();
    const row = await screen.findByRole('button', { name: 'Coal Mining' });
    row.focus();
    await userEvent.keyboard('{Enter}');
    expect(row).toHaveAttribute('aria-expanded', 'true');
  });
});
