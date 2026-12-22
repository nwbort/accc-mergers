import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';
import RecentDeterminationsCards from '../RecentDeterminationsCards';

function renderCards(determinations) {
  return render(
    <MemoryRouter>
      <RecentDeterminationsCards determinations={determinations} />
    </MemoryRouter>
  );
}

const approval = {
  merger_id: 'MN-0001',
  merger_name: 'Alpha acquires Beta',
  determination: 'Approved',
  determination_date: '2026-08-11T12:00:00Z',
  determination_type: 'final',
  is_waiver: false,
  has_conditions: false,
};

describe('RecentDeterminationsCards', () => {
  it('folds conditions into the outcome line', () => {
    renderCards([{ ...approval, has_conditions: true }]);
    expect(screen.getByText('Approved')).toBeInTheDocument();
    expect(screen.getByText(/with conditions/)).toBeInTheDocument();
  });

  it('leaves an unconditional approval unflagged', () => {
    renderCards([approval]);
    expect(screen.getByText('Approved')).toBeInTheDocument();
    expect(screen.queryByText(/with conditions/)).not.toBeInTheDocument();
  });

  it('does not flag conditions on a determination that is not an approval', () => {
    // has_conditions is only meaningful alongside "Approved"; a stale flag on
    // any other outcome must not surface.
    renderCards([{ ...approval, determination: 'Not approved', has_conditions: true }]);
    expect(screen.queryByText(/with conditions/)).not.toBeInTheDocument();
  });

  it('shows the waiver badge alongside the conditions', () => {
    renderCards([{ ...approval, is_waiver: true, has_conditions: true }]);
    expect(screen.getByText('Waiver')).toBeInTheDocument();
    expect(screen.getByText(/with conditions/)).toBeInTheDocument();
  });

  it('shows one date, in the merger list format, and no stage', () => {
    renderCards([{ ...approval, determination: 'Not approved', stage: 'Phase 2 - detailed assessment' }]);
    expect(screen.getByText('Determined 11 Aug 2026')).toBeInTheDocument();
    expect(screen.queryByText(/Phase 2/)).not.toBeInTheDocument();
  });

  it('says a Tribunal decision was made on appeal', () => {
    renderCards([{
      ...approval,
      determination_type: 'tribunal',
      appeal: { status: 'concluded', outcome: 'set_aside', effective_determination: 'Approved' },
    }]);
    expect(screen.getByText('Approved')).toBeInTheDocument();
    expect(screen.getByText(/· on appeal/)).toBeInTheDocument();
  });

  it('frames only the Tribunal decision', () => {
    renderCards([
      {
        ...approval,
        merger_name: 'Gamma acquires Delta',
        determination_type: 'tribunal',
        appeal: { status: 'concluded', outcome: 'set_aside', effective_determination: 'Approved' },
      },
      approval,
    ]);
    expect(screen.getByRole('link', { name: /Gamma acquires Delta/ })).toHaveClass('border-appeal');
    expect(screen.getByRole('link', { name: /Alpha acquires Beta/ })).not.toHaveClass('border-appeal');
  });

  it('links the whole card to the matter', () => {
    renderCards([approval]);
    expect(screen.getByRole('link', { name: 'View merger details for Alpha acquires Beta' }))
      .toHaveAttribute('href', expect.stringContaining('/mergers/MN-0001'));
  });
});
