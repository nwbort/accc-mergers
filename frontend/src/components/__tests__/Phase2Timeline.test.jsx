import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import Phase2Timeline from '../Phase2Timeline';

const renderTimeline = (matters) =>
  render(
    <MemoryRouter>
      <Phase2Timeline matters={matters} />
    </MemoryRouter>
  );

const makeMatter = (overrides) => ({
  merger_id: 'MN-00001',
  merger_name: 'Acme – Globex',
  referral_date: '2026-01-01T12:00:00Z',
  nocc_date: '2026-02-10T12:00:00Z',
  nocc_issued: true,
  end_of_determination_period: '2026-06-01T12:00:00Z',
  determination: null,
  determination_date: null,
  ...overrides,
});

describe('Phase2Timeline', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-03-01T00:00:00Z'));
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllEnvs();
  });

  it('renders an empty state when there are no current matters', () => {
    renderTimeline([]);
    expect(screen.getByText('No matters are currently in Phase 2.')).toBeInTheDocument();
  });

  it('renders a bar per matter with referral, NOCC and determination milestones', () => {
    renderTimeline([makeMatter()]);
    expect(screen.getByText('Acme – Globex')).toBeInTheDocument();
    expect(screen.getByText('Referred')).toBeInTheDocument();
    expect(screen.getByText('01 Jan 2026')).toBeInTheDocument();
    expect(screen.getByText('NOCC issued 10 Feb 2026')).toBeInTheDocument();
    expect(screen.getByText('Determination')).toBeInTheDocument();
    expect(screen.getByText('01 Jun 2026')).toBeInTheDocument();
  });

  it('marks today by the Australian calendar, wherever it is read', () => {
    // 9am on 2 March in Sydney, while it is still 1 March in UTC and the US.
    vi.setSystemTime(new Date('2026-03-01T22:00:00Z'));
    for (const tz of ['UTC', 'America/Los_Angeles', 'Pacific/Auckland']) {
      vi.stubEnv('TZ', tz);
      const { unmount } = renderTimeline([makeMatter()]);
      // 60 of the 151 days from 1 January to 1 June.
      expect(parseFloat(screen.getByTitle('Today').style.left)).toBeCloseTo((60 / 151) * 100, 3);
      unmount();
    }
  });

  it('labels a not-yet-issued NOCC as due, not issued', () => {
    renderTimeline([makeMatter({ nocc_issued: false })]);
    expect(screen.getByText('NOCC due 10 Feb 2026')).toBeInTheDocument();
  });

  it('omits the NOCC milestone line when no NOCC date is available', () => {
    renderTimeline([makeMatter({ nocc_date: null })]);
    expect(screen.queryByText(/NOCC/)).not.toBeInTheDocument();
  });
});
