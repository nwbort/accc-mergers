import { describe, expect, it } from 'vitest';
import {
  getDecidedOutcome,
  getHeaderStatus,
  getDeterminationDocUrl,
  getMergerTribunalDecisionDocUrl,
  getPhase2DeterminationDocUrl,
  getTribunalDecisionDocUrl,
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

  it("never takes the Tribunal's reasons for the ACCC's", () => {
    expect(
      getDeterminationDocUrl({
        phase_2_determination: 'Not approved',
        events: [
          { date: '2026-12-22', title: 'Statement of reasons', is_appeal: true, url_gh: '/tribunal.pdf' },
          { date: '2026-06-30', title: 'Statement of reasons', url_gh: '/accc.pdf' },
        ],
      })
    ).toBe('/accc.pdf');
  });
});

describe('getPhase2DeterminationDocUrl', () => {
  it('stays on the Phase 2 document after a public benefit determination', () => {
    const events = [
      { date: '2026-09-22T12:00:00Z', title: 'Statement of reasons', phase: 'Phase 2', url_gh: '/p2.pdf' },
      { date: '2026-12-14T12:00:00Z', title: 'Statement of reasons', phase: 'Public benefit', url_gh: '/pb.pdf' },
      { date: '2026-12-14T12:00:00Z', title: 'Statement of reasons', phase: null, url_gh: '/pb2.pdf' },
    ];
    expect(getPhase2DeterminationDocUrl({
      phase_2_determination: 'Not approved',
      public_benefit_application_date: '2026-10-05T12:00:00Z',
      events,
    })).toBe('/p2.pdf');
    expect(getPhase2DeterminationDocUrl({ events })).toBeNull();
  });
});

describe('getTribunalDecisionDocUrl', () => {
  const doc = (date, description, url_gh, filed_by = '-') => ({ date, description, url_gh, filed_by });
  // MN-01068: interlocutory rulings are titled "Determination" too.
  const early = [
    doc('2026-09-24', 'Determination', '/interlocutory.pdf'),
    doc('2026-07-15', 'Application for review', '/application.pdf', 'Coles Supermarkets'),
  ];
  const summary = doc('2026-12-22', 'Summary of Determination', '/summary.pdf');
  const decided = (documents, extra) => ({
    status: 'concluded', outcome: 'set_aside', concluded_date: '2026-12-22', documents, ...extra,
  });

  it('links the summary until the full reasons are published', () => {
    expect(getTribunalDecisionDocUrl(decided([summary, ...early]))).toBe('/summary.pdf');
  });

  it.each([
    ['Reasons for Determination', '2027-01-15'],
    ['Reasons for Judgment', '2027-01-15'],
  ])('then links the full one (%s, %s)', (description, date) => {
    expect(getTribunalDecisionDocUrl(decided([summary, doc(date, description, '/full.pdf'), ...early])))
      .toBe('/full.pdf');
  });

  it('prefers the summary to the bare determination, which is only the orders', () => {
    const orders = doc('2026-12-22', 'Determination', '/orders.pdf');
    expect(getTribunalDecisionDocUrl(decided([orders, summary, ...early]))).toBe('/summary.pdf');
    expect(getTribunalDecisionDocUrl(decided([orders, ...early]))).toBe('/orders.pdf');
  });

  it('prefers the reasons to the bare determination, and the first to a later ruling', () => {
    expect(getTribunalDecisionDocUrl(decided([
      doc('2027-02-10', 'Reasons for determination', '/costs.pdf'),
      doc('2026-12-22', 'Reasons for determination', '/reasons.pdf'),
      doc('2026-12-22', 'Determination', '/determination.pdf'),
    ]))).toBe('/reasons.pdf');
  });

  it("ignores directions, a party's documents and earlier rulings", () => {
    expect(getTribunalDecisionDocUrl(decided([
      doc('2026-12-23', 'Directions', '/directions.pdf'),
      doc('2026-12-23', 'Submissions on the determination', '/party.pdf', 'Coles Supermarkets'),
      ...early,
    ]))).toBeNull();
  });

  it('has nothing for a live or withdrawn matter', () => {
    expect(getTribunalDecisionDocUrl(decided([summary], { status: 'current' }))).toBeNull();
    expect(getTribunalDecisionDocUrl(decided([summary], { outcome: 'withdrawn' }))).toBeNull();
    expect(getTribunalDecisionDocUrl(null)).toBeNull();
  });

  it('reads the merger-level document from a matter that reached its outcome', () => {
    const appeals = [
      decided([summary], { outcome: 'dismissed' }),
      decided([doc('2026-12-22', 'Determination', '/deciding.pdf')]),
    ];
    const appeal = { status: 'concluded', outcome: 'set_aside', effective_determination: 'Approved' };
    expect(getMergerTribunalDecisionDocUrl({ appeal, appeals })).toBe('/deciding.pdf');
    expect(getMergerTribunalDecisionDocUrl({ appeal: { status: 'current' }, appeals })).toBeNull();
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
