import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { HelmetProvider } from 'react-helmet-async';
import { Link, MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import IndustryDetail from '../IndustryDetail';
import { TrackingProvider } from '../../context/TrackingContext';
import { dataCache } from '../../utils/dataCache';

function makeDivision(code, name, prefix, firstName) {
  const ids = Array.from({ length: 6 }, (_, i) => `${prefix}-${i + 1}`);
  const mergers = Object.fromEntries(
    ids.map((id, i) => [
      id,
      {
        merger_id: id,
        merger_name: i === 0 ? firstName : `${name} Co ${i + 1}`,
        status: 'Assessment completed',
        determination: 'Approved',
        effective_notification_datetime: `2026-02-0${i + 1}T12:00:00Z`,
      },
    ])
  );
  return {
    division: code,
    nodes: {
      [code]: {
        code,
        name,
        level: 'division',
        parent: null,
        children: [],
        mergers: ids,
        count: ids.length,
      },
    },
    mergers,
  };
}

const divisionC = makeDivision('C', 'Manufacturing', 'MN-C', 'Acme Widget Co');
const divisionA = makeDivision('A', 'Agriculture', 'MN-A', 'Pastoral Holdings');

const ok = (body) => ({ ok: true, status: 200, json: async () => body });

describe('IndustryDetail', () => {
  beforeEach(() => {
    dataCache.clear();
    localStorage.clear();
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (url) => {
      if (String(url).endsWith('/data/industries/C.json')) return ok(divisionC);
      if (String(url).endsWith('/data/industries/A.json')) return ok(divisionA);
      if (String(url).endsWith('/data/industries.json')) return ok({ industries: [] });
      if (String(url).endsWith('/data/stats.json')) return ok({});
      return { ok: false, status: 404, json: async () => null };
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    dataCache.clear();
  });

  it('clears the local merger search filter when navigating to another industry', async () => {
    const user = userEvent.setup();
    render(
      <HelmetProvider>
        <TrackingProvider>
          <MemoryRouter initialEntries={['/industries/C']}>
            <Link to="/industries/A">Go to Agriculture</Link>
            <Routes>
              <Route path="/industries/:code" element={<IndustryDetail />} />
            </Routes>
          </MemoryRouter>
        </TrackingProvider>
      </HelmetProvider>
    );

    expect(await screen.findByText('Acme Widget Co')).toBeInTheDocument();
    const input = screen.getByLabelText('Search mergers in this industry');
    await user.type(input, 'Acme');
    expect(input).toHaveValue('Acme');

    await user.click(screen.getByRole('link', { name: 'Go to Agriculture' }));

    await waitFor(() => {
      expect(screen.getByText('Pastoral Holdings')).toBeInTheDocument();
    });
    expect(screen.getByLabelText('Search mergers in this industry')).toHaveValue('');
  });
});
