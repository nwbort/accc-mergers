import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter } from 'react-router';
import { HelmetProvider } from 'react-helmet-async';
import Digest from '../Digest';
import { dataCache } from '../../utils/dataCache';
import { DIGEST_SIGNUP_HIDDEN_KEY } from '../../utils/digestSignupDismissal';

function ok(json) {
  return { ok: true, status: 200, json: () => Promise.resolve(json) };
}

// MN-65005's shape: refused at Phase 2, then the parties applied for a public
// benefit determination, which put the matter back under assessment.
const TO_PUBLIC_BENEFIT = {
  merger_id: 'MN-65005',
  merger_name: 'Insurance Australia Group – RAC Insurance',
  stage: 'Public benefit phase',
  phase_2_determination: 'Not approved',
  public_benefit_application_date: '2026-10-13T12:00:00Z',
  events: [],
};

function digest(overrides = {}) {
  return {
    period_start: '2026-10-12T00:00:00+11:00',
    period_end: '2026-10-18T23:59:59+11:00',
    new_deals_notified: [],
    deals_cleared: [],
    deals_referred_to_phase_2: [],
    deals_to_public_benefit: [],
    deals_declined: [],
    deals_assessment_ceased: [],
    deals_appealed_to_tribunal: [],
    ongoing_phase_1: [],
    ongoing_phase_2: [],
    ongoing_public_benefit: [],
    ongoing_tribunal_appeals: [],
    ...overrides,
  };
}

function renderPage(data) {
  vi.spyOn(globalThis, 'fetch').mockImplementation(() => Promise.resolve(ok(data)));
  return render(
    <HelmetProvider>
      <MemoryRouter>
        <Digest />
      </MemoryRouter>
    </HelmetProvider>
  );
}

describe('Digest', () => {
  beforeEach(() => {
    dataCache.clear();
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  afterEach(() => {
    vi.restoreAllMocks();
    dataCache.clear();
  });

  it('lists a move to the public benefit phase with its own chip and section', async () => {
    renderPage(digest({ deals_to_public_benefit: [TO_PUBLIC_BENEFIT] }));

    expect(await screen.findByText('To public benefit phase')).toBeInTheDocument();
    const section = document.getElementById('mergers-to-public-benefit');
    expect(section).not.toBeNull();
    expect(section).toHaveTextContent('Mergers moved to the public benefit phase');
    expect(section).toHaveTextContent('Insurance Australia Group – RAC Insurance');
    expect(section).toHaveTextContent('13 Oct 2026');
    expect(section).toHaveTextContent('Not approved');
  });

  it('leads with a Tribunal decision, saying what it did and what now stands', async () => {
    renderPage(digest({
      deals_cleared: [{ merger_id: 'MN-1', merger_name: 'Alpha – Beta', accc_determination: 'Approved', events: [] }],
      deals_decided_by_tribunal: [{
        merger_id: 'MN-01068',
        merger_name: 'Coles – supermarket and liquor site in Kalgoorlie, WA',
        accc_determination: 'Not approved',
        events: [],
        appeal: {
          status: 'concluded',
          outcome: 'affirmed',
          effective_determination: 'Not approved',
          concluded_date: '2026-12-22',
          tribunal_number: 'ACT 1 of 2026',
        },
      }],
    }));

    expect(await screen.findByText('Decided by tribunal')).toBeInTheDocument();
    const section = document.getElementById('tribunal-decisions');
    expect(section).toHaveTextContent('Decided by the Competition Tribunal');
    expect(section).toHaveTextContent('Coles – supermarket and liquor site in Kalgoorlie, WA');
    expect(section).toHaveTextContent('22 Dec 2026');
    expect(section).toHaveTextContent('ACCC decision affirmed');
    expect(section).toHaveTextContent('Not approved · confirmed on appeal · ACT 1 of 2026');
    // First of the sections, ahead of the week's clearances.
    expect(section.compareDocumentPosition(document.getElementById('mergers-approved')))
      .toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it('shows neither in a week without one, or for a digest that predates the field', async () => {
    const { deals_to_public_benefit: _omitted, ...older } = digest();
    renderPage(older);

    expect(await screen.findByText('Catch me up')).toBeInTheDocument();
    expect(screen.queryByText('To public benefit phase')).not.toBeInTheDocument();
    expect(document.getElementById('mergers-to-public-benefit')).toBeNull();
  });

  // A phone stacks each table into blocks (display: block), which can strip
  // the table role in some browsers, so the roles are explicit; and its
  // header row is only visually hidden, so the cells keep their column names.
  it('keeps each section a table with named columns when a phone stacks it', async () => {
    renderPage(digest({ deals_to_public_benefit: [TO_PUBLIC_BENEFIT] }));
    await screen.findByText('To public benefit phase');
    const section = document.getElementById('mergers-to-public-benefit');
    const table = within(section).getByRole('table');
    expect(table.className).toContain('max-sm:[&_thead]:sr-only');
    expect(table.className).not.toContain('max-sm:[&_thead]:hidden');
    expect(within(table).getAllByRole('columnheader').length).toBeGreaterThan(0);
    for (const el of table.querySelectorAll('thead, tbody')) expect(el).toHaveAttribute('role', 'rowgroup');
    for (const el of table.querySelectorAll('tr')) expect(el).toHaveAttribute('role', 'row');
    for (const el of table.querySelectorAll('th')) expect(el).toHaveAttribute('role', 'columnheader');
    for (const el of table.querySelectorAll('td')) expect(el).toHaveAttribute('role', 'cell');
  });

  describe('email signup', () => {
    const DAY = 24 * 60 * 60 * 1000;

    beforeEach(() => {
      localStorage.clear();
      window.turnstile = { render: vi.fn(() => 'widget'), remove: vi.fn(), reset: vi.fn() };
    });

    afterEach(() => {
      localStorage.clear();
      delete window.turnstile;
    });

    function hiddenForDays() {
      return (Number(localStorage.getItem(DIGEST_SIGNUP_HIDDEN_KEY)) - Date.now()) / DAY;
    }

    it('shows the form and its Turnstile widget by default', async () => {
      renderPage(digest());
      expect(await screen.findByLabelText('Get this delivered every Monday morning')).toBeInTheDocument();
      expect(window.turnstile.render).toHaveBeenCalledTimes(1);
    });

    it('dismisses for about three months, tearing down the widget', async () => {
      renderPage(digest());
      fireEvent.click(await screen.findByRole('button', { name: 'Dismiss email signup' }));

      expect(screen.queryByLabelText('Get this delivered every Monday morning')).not.toBeInTheDocument();
      expect(window.turnstile.remove).toHaveBeenCalledWith('widget');
      expect(hiddenForDays()).toBeGreaterThan(88);
      expect(hiddenForDays()).toBeLessThan(93);
    });

    it('hides for about a year once subscribed, keeping the confirmation', async () => {
      window.turnstile.render = vi.fn((_el, { callback }) => {
        callback('token');
        return 'widget';
      });
      renderPage(digest());
      fireEvent.change(await screen.findByLabelText('Get this delivered every Monday morning'), {
        target: { value: 'reader@example.com' },
      });
      fireEvent.click(screen.getByRole('button', { name: 'Subscribe' }));

      expect(await screen.findByText(/Subscribed!/)).toBeInTheDocument();
      await waitFor(() => expect(localStorage.getItem(DIGEST_SIGNUP_HIDDEN_KEY)).not.toBeNull());
      expect(hiddenForDays()).toBeGreaterThan(363);
      expect(hiddenForDays()).toBeLessThan(367);
    });

    it('while hidden, renders no form and loads no Turnstile script', async () => {
      delete window.turnstile;
      localStorage.setItem(DIGEST_SIGNUP_HIDDEN_KEY, String(Date.now() + DAY));
      renderPage(digest());

      expect(await screen.findByText('Catch me up')).toBeInTheDocument();
      expect(screen.queryByLabelText('Get this delivered every Monday morning')).not.toBeInTheDocument();
      expect(document.querySelector('script[src*="challenges.cloudflare.com"]')).toBeNull();
    });

    it('comes back once the period has passed', async () => {
      localStorage.setItem(DIGEST_SIGNUP_HIDDEN_KEY, String(Date.now() - 1));
      renderPage(digest());
      expect(await screen.findByLabelText('Get this delivered every Monday morning')).toBeInTheDocument();
    });
  });
});
