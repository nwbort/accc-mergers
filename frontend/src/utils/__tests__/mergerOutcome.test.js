import { describe, expect, it } from 'vitest';
import {
  getDecidedOutcome,
  getHeaderStatus,
  getDeterminationDocUrl,
  getOutcomeText,
  getPhaseStatus,
} from '../mergerOutcome';
import { resolveStatusDisplay } from '../statusDisplay';

const approved = {
  status: 'Assessment completed',
  accc_determination: 'Approved',
  stage: 'Phase 1 - initial assessment',
  effective_notification_datetime: '2026-06-01T12:00:00Z',
  determination_publication_date: '2026-07-01T12:00:00Z',
};

describe('getDecidedOutcome', () => {
  it('reports the determination once the assessment is completed', () => {
    expect(getDecidedOutcome(approved)).toEqual({
      outcome: 'Approved',
      appealSuffix: null,
      ceased: false,
    });
  });

  it('reports nothing while the matter is still under assessment', () => {
    expect(
      getDecidedOutcome({ status: 'Under assessment', accc_determination: null })
    ).toBeNull();
  });

  it('reports nothing for a suspended assessment', () => {
    expect(
      getDecidedOutcome({ status: 'Assessment suspended', accc_determination: null })
    ).toBeNull();
  });

  it('treats a ceased assessment as an outcome even though it has no determination', () => {
    expect(
      getDecidedOutcome({ status: 'Assessment ceased', accc_determination: null })
    ).toEqual({ outcome: 'Assessment ceased', appealSuffix: null, ceased: true });
  });

  it('leaves the ACCC determination in place while an appeal is still current', () => {
    const outcome = getDecidedOutcome({
      ...approved,
      accc_determination: 'Not approved',
      appeal: { status: 'current', outcome: null, effective_determination: null },
    });
    expect(outcome).toEqual({
      outcome: 'Not approved',
      appealSuffix: null,
      ceased: false,
    });
  });

  it('takes the outcome the tribunal left standing once an appeal has concluded', () => {
    const outcome = getDecidedOutcome({
      ...approved,
      accc_determination: 'Not approved',
      appeal: {
        status: 'concluded',
        outcome: 'set_aside',
        effective_determination: 'Approved',
      },
    });
    expect(outcome).toEqual({
      outcome: 'Approved',
      appealSuffix: 'on appeal',
      ceased: false,
    });
  });

  it('handles a missing merger', () => {
    expect(getDecidedOutcome(null)).toBeNull();
  });
});

describe('getHeaderStatus', () => {
  it('reports the outcome of a decided matter, and that it is decided', () => {
    expect(getHeaderStatus(approved)).toEqual({
      label: 'Approved',
      appealSuffix: null,
      decided: true,
    });
  });

  it('reports the live status of a matter that has not finished', () => {
    expect(
      getHeaderStatus({ status: 'Under assessment', accc_determination: null })
    ).toEqual({ label: 'Under assessment', appealSuffix: null, decided: false });
  });

  it('prefers a determination that has not ended the matter over its status', () => {
    // Mirrors StatusBadge, which the header took over from: a phase 2 referral
    // on a running matter is what the corner badge used to show, so the header
    // has to show it too rather than falling back to "Under assessment".
    expect(
      getHeaderStatus({ status: 'Under assessment', accc_determination: 'Referred to phase 2' })
    ).toEqual({ label: 'Referred to phase 2', appealSuffix: null, decided: false });
  });

  it('carries the concluded-appeal suffix through for a decided matter', () => {
    expect(
      getHeaderStatus({
        ...approved,
        accc_determination: 'Not approved',
        appeal: { status: 'concluded', outcome: 'set_aside', effective_determination: 'Approved' },
      })
    ).toEqual({ label: 'Approved', appealSuffix: 'on appeal', decided: true });
  });

  it('reports nothing for a record carrying neither a status nor a determination', () => {
    expect(getHeaderStatus({})).toBeNull();
    expect(getHeaderStatus(null)).toBeNull();
  });
});

describe('getDeterminationDocUrl', () => {
  it('links the determination document for a Phase 1 matter', () => {
    expect(
      getDeterminationDocUrl({
        events: [
          { title: 'Questionnaire', url_gh: '/q.pdf' },
          { title: 'Determination', is_determination_event: true, url_gh: '/d.pdf' },
        ],
      })
    ).toBe('/d.pdf');
  });

  it('prefers the statement of reasons where a Phase 2 matter publishes one', () => {
    expect(
      getDeterminationDocUrl({
        phase_2_determination: 'Not approved',
        events: [
          { title: 'Determination', is_determination_event: true, url_gh: '/d.pdf' },
          { title: 'Statement of reasons', url_gh: '/sor.pdf' },
        ],
      })
    ).toBe('/sor.pdf');
  });

  it('falls back to the determination when a Phase 2 matter has no statement yet', () => {
    expect(
      getDeterminationDocUrl({
        phase_2_determination: 'Not approved',
        events: [{ title: 'Determination', is_determination_event: true, url_gh: '/d.pdf' }],
      })
    ).toBe('/d.pdf');
  });

  it('returns null when no document is attached', () => {
    expect(getDeterminationDocUrl({ events: [] })).toBeNull();
    expect(getDeterminationDocUrl({})).toBeNull();
  });
});

describe('getPhaseStatus', () => {
  it('puts the phase before the outcome', () => {
    expect(getPhaseStatus(approved)).toBe('Phase 1 approved');
  });

  it('carries conditions, as the status line does', () => {
    expect(getPhaseStatus({ ...approved, has_conditions: true })).toBe('Phase 1 approved with conditions');
  });

  it('states a live status and phase', () => {
    expect(getPhaseStatus({
      status: 'Under assessment',
      stage: 'Phase 2 - detailed assessment',
    })).toBe('Phase 2 under assessment');
  });

  it('adds a live appeal as a second status', () => {
    expect(getPhaseStatus({ ...approved, under_appeal: true })).toBe('Phase 1 approved · Under appeal');
  });

  it('adds a live judicial review the same way, after any appeal', () => {
    expect(getPhaseStatus({ ...approved, under_judicial_review: true }))
      .toBe('Phase 1 approved · Under judicial review');
    expect(getPhaseStatus({ ...approved, under_appeal: true, under_judicial_review: true }))
      .toBe('Phase 1 approved · Under appeal · Under judicial review');
  });

  it('calls a waiver a waiver, which has no phase', () => {
    expect(getPhaseStatus({ ...approved, is_waiver: true, stage: 'Waiver' })).toBe('Waiver approved');
  });

  it('is null when there is nothing to say', () => {
    expect(getPhaseStatus({})).toBeNull();
  });
});

describe('a concluded Tribunal review that settled the conditions itself', () => {
  const kalgoorlie = {
    status: 'Assessment completed',
    accc_determination: 'Not approved',
    stage: 'Phase 2 - detailed assessment',
    has_conditions: false,
  };
  const concluded = (appeal) => ({
    ...kalgoorlie,
    appeal: { status: 'concluded', concluded_date: '2026-12-22', ...appeal },
  });

  it('reads a refusal left standing as confirmed', () => {
    expect(getOutcomeText(concluded({ outcome: 'affirmed', effective_determination: 'Not approved' })))
      .toBe('Not approved · confirmed on appeal');
  });

  it('reads a refusal set aside for a clearance as approved on appeal', () => {
    expect(getOutcomeText(concluded({ outcome: 'set_aside', effective_determination: 'Approved' })))
      .toBe('Approved · on appeal');
  });

  it('says "with conditions" when the Tribunal imposed them', () => {
    expect(getOutcomeText(concluded({
      outcome: 'set_aside', effective_determination: 'Approved', effective_has_conditions: true,
    }))).toBe('Approved with conditions · on appeal');
    const display = resolveStatusDisplay({
      status: 'Assessment completed',
      determination: 'Not approved',
      hasConditions: false,
      appeal: { status: 'concluded', outcome: 'set_aside', effective_determination: 'Approved', effective_has_conditions: true },
    });
    expect(display.showConditions).toBe(true);
  });

  it('drops the ACCC\'s conditions when the Tribunal varied them away', () => {
    const conditional = { ...kalgoorlie, accc_determination: 'Approved', has_conditions: true };
    const varied = {
      ...conditional,
      appeal: { status: 'concluded', outcome: 'varied', effective_determination: 'Approved', effective_has_conditions: false },
    };
    expect(getOutcomeText(conditional)).toBe('Approved with conditions');
    expect(getOutcomeText(varied)).toBe('Approved · varied on appeal');
  });
});
