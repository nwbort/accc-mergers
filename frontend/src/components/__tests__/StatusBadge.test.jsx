import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import StatusBadge from '../StatusBadge';

describe('StatusBadge', () => {
  it('shows the ACCC determination when there is no appeal', () => {
    render(<StatusBadge status="Assessment completed" determination="Not approved" />);
    expect(screen.getByText('Not approved')).toBeInTheDocument();
    expect(screen.queryByText(/on appeal/)).not.toBeInTheDocument();
  });

  it('appends "· with conditions" for a conditional approval', () => {
    render(<StatusBadge status="Assessment completed" determination="Approved" hasConditions />);
    expect(screen.getByText('· with conditions')).toBeInTheDocument();
  });

  it('leaves the ACCC determination untouched while an appeal is still current', () => {
    render(
      <StatusBadge
        status="Assessment completed"
        determination="Not approved"
        appeal={{ status: 'current', outcome: null, effective_determination: null }}
      />
    );
    expect(screen.getByText('Not approved')).toBeInTheDocument();
    expect(screen.queryByText(/on appeal/)).not.toBeInTheDocument();
  });

  it('shows "Not approved · confirmed on appeal" when a party loses at the tribunal', () => {
    render(
      <StatusBadge
        status="Assessment completed"
        determination="Not approved"
        appeal={{ status: 'concluded', outcome: 'affirmed', effective_determination: 'Not approved' }}
      />
    );
    expect(screen.getByText('Not approved')).toBeInTheDocument();
    expect(screen.getByText('· confirmed on appeal')).toBeInTheDocument();
  });

  it('flips to "Approved · on appeal" when a party wins its refusal appeal', () => {
    render(
      <StatusBadge
        status="Assessment completed"
        determination="Not approved"
        appeal={{ status: 'concluded', outcome: 'set_aside', effective_determination: 'Approved' }}
      />
    );
    // The effective outcome now stands ...
    expect(screen.getByText('Approved')).toBeInTheDocument();
    expect(screen.getByText('· on appeal')).toBeInTheDocument();
    // ... and the badge is colour-coded by that effective determination.
    expect(screen.getByRole('img').className).toMatch(/approved/);
  });

  it('gives the few adverse outcomes a solid badge, not the tint the clearances get', () => {
    const { container: refused } = render(
      <StatusBadge status="Assessment completed" determination="Not approved" />
    );
    expect(refused.querySelector('[role="img"]').className).toMatch(/bg-refused\b/);
    expect(refused.querySelector('[role="img"]').className).toMatch(/text-on-refused\b/);

    const { container: ceased } = render(<StatusBadge status="Assessment ceased" />);
    expect(ceased.querySelector('[role="img"]').className).toMatch(/bg-ceased\b/);
  });

  it('leaves a clearance on the tint, since nine in ten matters are one', () => {
    const { container } = render(
      <StatusBadge status="Assessment completed" determination="Approved" />
    );
    expect(container.querySelector('[role="img"]').className).toMatch(/bg-approved-container/);
  });

  it('fills every outcome when asked for the solid form, clearances included', () => {
    const { container: cleared } = render(
      <StatusBadge status="Assessment completed" determination="Approved" solid />
    );
    expect(cleared.querySelector('[role="img"]').className).toMatch(/bg-approved\b/);

    const { container: live } = render(<StatusBadge status="Under assessment" solid />);
    expect(live.querySelector('[role="img"]').className).toMatch(/bg-primary/);
  });

  it('keeps the conditions suffix readable inside the small-caps solid badge', () => {
    render(
      <StatusBadge status="Assessment completed" determination="Approved" hasConditions solid />
    );
    // The outcome is set in small caps; the qualifier that follows is not.
    expect(screen.getByText('· with conditions').className).toMatch(/normal-case/);
    expect(screen.getByRole('img')).toHaveAccessibleName(
      'Determination: Approved, with conditions'
    );
  });

  it('marks a decided outcome with a glyph, so colour is not the only signal', () => {
    const { container } = render(
      <StatusBadge status="Assessment completed" determination="Approved" />
    );
    const icon = container.querySelector('svg');
    expect(icon).not.toBeNull();
    // Decorative: the badge's own aria-label already reads the outcome out.
    expect(icon).toHaveAttribute('aria-hidden', 'true');
    expect(screen.getByRole('img')).toHaveAccessibleName('Determination: Approved');
  });

  it('gives a live matter no glyph, having no result to symbolise', () => {
    const { container } = render(<StatusBadge status="Under assessment" />);
    expect(container.querySelector('svg')).toBeNull();
  });

  it('flips a cleared merger to "Not approved · on appeal" on a third-party turnaround', () => {
    render(
      <StatusBadge
        status="Assessment completed"
        determination="Approved"
        appeal={{ status: 'concluded', outcome: 'set_aside', effective_determination: 'Not approved' }}
      />
    );
    expect(screen.getByText('Not approved')).toBeInTheDocument();
    expect(screen.getByText('· on appeal')).toBeInTheDocument();
    expect(screen.getByRole('img').className).toMatch(/bg-refused\b/);
  });

  describe('glyph form', () => {
    const glyph = (props) => {
      render(<StatusBadge glyph {...props} />);
      return screen.getByRole('img');
    };

    it('shows a tick for a clearance, conditions or not, and keeps the words in its name and tooltip', () => {
      const badge = glyph({ status: 'Assessment completed', determination: 'Approved', hasConditions: true });
      expect(badge).toHaveAccessibleName('Determination: Approved, with conditions');
      expect(badge).toHaveAttribute('title', 'Approved · with conditions');
      expect(badge.querySelector('svg')).not.toBeNull();
      expect(badge).not.toHaveTextContent(/approved/i);
    });

    it('fills every outcome in its solid colour', () => {
      expect(glyph({ status: 'Assessment completed', determination: 'Approved' })).toHaveClass('bg-approved');
    });

    it('gives a live matter a symbol too, since there is no text beside it', () => {
      const badge = glyph({ status: 'Under assessment' });
      expect(badge).toHaveAccessibleName('Status: Under assessment');
      expect(badge.querySelector('svg')).not.toBeNull();
    });

    it('shows a Phase 2 referral as the clock, in amber', () => {
      const badge = glyph({ status: 'Under assessment', determination: 'Referred to phase 2' });
      expect(badge.querySelector('svg')).not.toBeNull();
      expect(badge).toHaveClass('bg-referral-fixed-dim');
      expect(badge).toHaveAccessibleName('Determination: Referred to phase 2');
    });

    it('keeps a concluded appeal in the tooltip', () => {
      const badge = glyph({
        status: 'Assessment completed',
        determination: 'Not approved',
        appeal: { status: 'concluded', outcome: 'affirmed', effective_determination: 'Not approved' },
      });
      expect(badge.getAttribute('title')).toMatch(/^Not approved · /);
    });
  });
});
