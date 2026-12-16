import { describe, expect, it } from 'vitest';
import { DEFAULT_OUTCOME_RAIL, getOutcomeRail } from '../outcomeRail';

describe('getOutcomeRail', () => {
  it('colours a cleared matter in the approval role', () => {
    expect(
      getOutcomeRail({ status: 'Assessment completed', determination: 'Approved' })
    ).toBe('bg-approved');
  });

  it('colours a refused matter in the refusal role', () => {
    expect(
      getOutcomeRail({ status: 'Assessment completed', determination: 'Not approved' })
    ).toBe('bg-refused');
  });

  it('colours a ceased assessment in the cessation role, where there is no determination to read', () => {
    expect(getOutcomeRail({ status: 'Assessment ceased', determination: null })).toBe(
      'bg-ceased'
    );
  });

  it('gives a live matter a rail of its own, so a rail is never the signal', () => {
    const rail = getOutcomeRail({ status: 'Under assessment', determination: null });
    expect(rail).toBe('bg-primary');
    expect(rail).not.toBe(DEFAULT_OUTCOME_RAIL);
  });

  it('prefers the determination over the status', () => {
    // Both are styled; the determination is the one that describes the result.
    expect(
      getOutcomeRail({ status: 'Assessment ceased', determination: 'Approved' })
    ).toBe('bg-approved');
  });

  it('follows a concluded appeal, so the rail and the badge cannot disagree', () => {
    expect(
      getOutcomeRail({
        status: 'Assessment completed',
        determination: 'Not approved',
        appeal: { status: 'concluded', outcome: 'set_aside', effective_determination: 'Approved' },
      })
    ).toBe('bg-approved');
  });

  it('leaves the rail on the ACCC determination while an appeal is still current', () => {
    expect(
      getOutcomeRail({
        status: 'Assessment completed',
        determination: 'Not approved',
        appeal: { status: 'current', outcome: null, effective_determination: null },
      })
    ).toBe('bg-refused');
  });

  it('falls back rather than borrowing another outcome\'s colour', () => {
    expect(getOutcomeRail({ status: 'Assessment completed', determination: null })).toBe(
      DEFAULT_OUTCOME_RAIL
    );
    expect(getOutcomeRail()).toBe(DEFAULT_OUTCOME_RAIL);
  });
});
