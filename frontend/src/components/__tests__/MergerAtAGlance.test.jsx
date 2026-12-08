import { describe, expect, it } from 'vitest';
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
    expect(within(row('Phase 2 determination')).getByText('Not approved · 23 Sep 2026')).toBeInTheDocument();
    // Notified once, so no separate first-notified row.
    expect(screen.queryByText('First notified')).toBeNull();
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
    expect(within(row('Typical phase 1')).getByText('20 business days (16–26)')).toBeInTheDocument();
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
});
