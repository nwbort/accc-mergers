import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import MergerAtAGlance from '../MergerAtAGlance';
import MergerComingUp from '../MergerComingUp';

const glance = (merger) => render(
  <MergerAtAGlance
    merger={merger}
    showDeterminationField={false}
    determinationDocUrl={null}
    tribunalMatters={[]}
    judicialReviews={[]}
  />,
);

const row = (label) => screen.getByText(label).closest('div');

// An outcome row: what was decided, with the date on its own line beneath.
const expectOutcome = (label, outcome, date) => {
  const value = within(row(label)).getByRole('definition');
  expect(value).toHaveTextContent(`${outcome} ${date}`);
  expect(within(value).getByText(date)).toHaveClass('block');
};

describe('MergerAtAGlance', () => {
  it('lists the phases a matter has been through, with their dates', () => {
    glance({
      status: 'Under assessment',
      effective_notification_datetime: '2026-03-03T12:00:00Z',
      original_notification_datetime: '2026-03-03T12:00:00Z',
      phase_1_determination: 'Referred to phase 2',
      phase_1_determination_date: '2026-04-16T12:00:00Z',
      phase_2_determination: 'Not approved',
      phase_2_determination_date: '2026-09-23T12:00:00Z',
    });
    expect(within(row('Notified')).getByText('03 Mar 2026')).toBeInTheDocument();
    expect(within(row('Referred to phase 2')).getByText('16 Apr 2026')).toBeInTheDocument();
    expectOutcome('Phase 2 determination', 'Not approved', '23 Sep 2026');
    // Notified once, so no separate first-notified row.
    expect(screen.queryByText('First notified')).toBeNull();
  });

  describe('once the Tribunal has decided', () => {
    // MN-01068: refused at phase 2, cleared by the Tribunal.
    const refused = {
      status: 'Assessment completed',
      accc_determination: 'Not approved',
      determination_publication_date: '2026-07-01T12:00:00Z',
      phase_2_determination: 'Not approved',
      phase_2_determination_date: '2026-07-01T12:00:00Z',
    };
    const appeal = (overrides) => ({
      status: 'concluded',
      outcome: 'set_aside',
      effective_determination: 'Approved',
      concluded_date: '2026-12-22',
      ...overrides,
    });

    it('gives its decision its own row, without needing an event for it', () => {
      glance({ ...refused, appeal: appeal(), events: [] });
      expectOutcome('Phase 2 determination', 'Not approved', '01 Jul 2026');
      expectOutcome('Tribunal determination', 'Approved', '22 Dec 2026');
      expect(screen.queryByText('Determined')).toBeNull();
      expect(screen.queryByText('ACCC determination')).toBeNull();
    });

    it('links each outcome to its own document', () => {
      const decided = appeal();
      glance({
        ...refused,
        appeal: decided,
        appeals: [{
          ...decided,
          documents: [{ date: '2026-12-22', filed_by: '-', description: 'Summary of Determination', url_gh: '/tribunal.pdf' }],
        }],
        events: [
          { date: '2026-06-30T12:00:00Z', title: 'Phase 2 determination', phase: 'Phase 2', is_determination_event: true, url_gh: '/accc.pdf' },
        ],
      });
      expect(screen.getByRole('link', { name: /^Phase 2 determination: Not approved/ })).toHaveAttribute('href', '/accc.pdf');
      expect(screen.getByRole('link', { name: /^Tribunal determination: Approved/ })).toHaveAttribute('href', '/tribunal.pdf');
    });

    it('names the ACCC determination when phase 2 has not already given it', () => {
      glance({
        status: 'Assessment completed',
        accc_determination: 'Approved',
        determination_publication_date: '2026-07-01T12:00:00Z',
        appeal: appeal({ effective_determination: 'Not approved' }),
      });
      expectOutcome('ACCC determination', 'Approved', '01 Jul 2026');
      expectOutcome('Tribunal determination', 'Not approved', '22 Dec 2026');
    });

    it.each([
      ['a refusal affirmed', { outcome: 'affirmed', effective_determination: 'Not approved' }, 'Not approved'],
      ['a clearance on conditions', { effective_has_conditions: true }, 'Approved with conditions'],
      ['no word on what stands', { effective_determination: null }, 'ACCC decision set aside'],
    ])('reads %s', (_, overrides, expected) => {
      glance({ ...refused, appeal: appeal(overrides) });
      expectOutcome('Tribunal determination', expected, '22 Dec 2026');
    });

    it.each([
      ['live', { status: 'current', outcome: null, effective_determination: null, concluded_date: null }],
      ['withdrawn', { outcome: 'withdrawn', effective_determination: 'Not approved' }],
    ])('adds nothing for a %s review', (_, overrides) => {
      glance({ ...refused, appeal: appeal(overrides) });
      expect(screen.queryByText('Tribunal determination')).toBeNull();
      expect(within(row('Determined')).getByText('01 Jul 2026')).toBeInTheDocument();
    });
  });

  it('gives a waiver its application date and no phase 1 forecast', () => {
    glance({
      status: 'Under assessment',
      is_waiver: true,
      effective_notification_datetime: '2026-11-17T12:00:00Z',
      phase_1_estimate: { expected_business_days: 20, range_business_days: [16, 26] },
    });
    expect(screen.getByText('Applied')).toBeInTheDocument();
    expect(screen.queryByText('Typical phase 1')).toBeNull();
  });

  it('shows the phase 1 forecast while a notification is still in phase 1', () => {
    glance({
      status: 'Under assessment',
      effective_notification_datetime: '2026-10-09T12:00:00Z',
      phase_1_estimate: { expected_business_days: 20, range_business_days: [16, 26] },
    });
    expect(within(row('Typical phase 1')).getByText('About 20 business days')).toBeInTheDocument();
  });
});

describe('MergerComingUp', () => {
  it('renders nothing once there is nothing ahead', () => {
    const { container } = render(
      <MergerComingUp merger={{ status: 'Under assessment', accc_determination: 'Approved' }} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it('lists what is ahead, soonest first', () => {
    render(
      <MergerComingUp
        merger={{
          status: 'Under assessment',
          end_of_determination_period: '2099-03-01T12:00:00Z',
          consultation_response_due_date: '2099-01-10T12:00:00Z',
        }}
      />,
    );
    const items = screen.getAllByRole('listitem');
    expect(items[0]).toHaveTextContent('Consultation responses due');
    expect(items[1]).toHaveTextContent('Determination due');
  });

  describe('a hearing over several days', () => {
    afterEach(() => {
      vi.useRealTimers();
    });

    // Fake the clock. 01:00Z is midday in Sydney (AEDT) on that day.
    const at = (iso) => {
      vi.useFakeTimers({ toFake: ['Date'] });
      vi.setSystemTime(new Date(iso));
    };
    const hearing = (start, end) => ({
      status: 'Assessment completed',
      accc_determination: 'Not approved',
      under_appeal: true,
      appeal: { hearing_date: start, hearing_end_date: end, tribunal_number: 'ACT 1 of 2026' },
    });

    it('reads as under way on today\'s tile once it has begun, not as "Today" on its first day', () => {
      at('2026-11-12T01:00:00Z');
      render(<MergerComingUp merger={hearing('2026-11-10T12:00:00Z', '2026-11-14T12:00:00Z')} />);
      const item = screen.getByRole('listitem');
      expect(item).toHaveTextContent('Ongoing until 14 Nov');
      expect(item).not.toHaveTextContent(/\bToday\b/);
      // The tile is today's date; the start date is still said aloud.
      expect(item).toHaveTextContent(/^12Nov/);
      expect(item).toHaveTextContent('Began 10 November 2026');
    });

    it('says when it ends on its last day', () => {
      at('2026-11-14T01:00:00Z');
      render(<MergerComingUp merger={hearing('2026-11-10T12:00:00Z', '2026-11-14T12:00:00Z')} />);
      expect(screen.getByRole('listitem')).toHaveTextContent('Ongoing, ends today');
    });

    it('gives its last day before it starts', () => {
      at('2026-11-12T01:00:00Z');
      render(<MergerComingUp merger={hearing('2026-11-17T12:00:00Z', '2026-11-19T12:00:00Z')} />);
      const item = screen.getByRole('listitem');
      expect(item).toHaveTextContent('In 5 days, until 19 Nov');
      expect(item).toHaveTextContent(/^17Nov/);
    });
  });

  it('lists two hearings on the same day as two rows', () => {
    const errors = vi.spyOn(console, 'error').mockImplementation(() => {});
    const listing = { hearing: true, date: '2099-05-04T12:00:00Z' };
    render(
      <MergerComingUp
        merger={{
          status: 'Assessment completed',
          accc_determination: 'Not approved',
          under_judicial_review: true,
          judicial_reviews: [
            { case_number: 'NSD1/2099', status: 'Current', listings: [listing] },
            { case_number: 'NSD2/2099', status: 'Current', listings: [listing] },
          ],
        }}
      />,
    );
    expect(screen.getAllByRole('listitem')).toHaveLength(2);
    // No duplicate-key warning from React.
    expect(errors.mock.calls.flat().join(' ')).not.toMatch(/same key/);
    errors.mockRestore();
  });
});
