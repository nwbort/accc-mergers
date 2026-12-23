import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { getEventKey, upcomingEventsFromMerger } from '../trackedEvents';

describe('tribunal decision due', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date('2026-12-22T06:00:00Z'));
  });
  afterEach(() => vi.useRealTimers());

  const due = (appeal, merger) => upcomingEventsFromMerger({
    merger_id: 'MN-0001',
    merger_name: 'A – B',
    status: 'Assessment completed',
    accc_determination: 'Not approved',
    determination_publication_date: '2026-07-01T12:00:00Z',
    under_appeal: true,
    appeal: { status: 'current', decision_due_date: '2027-01-11', ...appeal },
    ...merger,
  }).filter((e) => e.type === 'tribunal_decision_due');

  it('is a coming event while the review is live', () => {
    expect(due()).toEqual([
      expect.objectContaining({ date: '2027-01-11', display_title: 'Tribunal decision due' }),
    ]);
  });

  it('is news again when an extension moves it', () => {
    const [before] = due();
    const [after] = due({ decision_due_date: '2027-04-11' });
    expect(getEventKey(after)).not.toBe(getEventKey(before));
  });

  it('is never announced once the Tribunal has decided, even before the deadline', () => {
    expect(due({ status: 'concluded', outcome: 'set_aside' }, { under_appeal: false })).toEqual([]);
  });

  it('is dropped once past, and without a date', () => {
    expect(due({ decision_due_date: '2026-12-21' })).toEqual([]);
    expect(due({ decision_due_date: null })).toEqual([]);
  });
});

describe('same-day Australian calendar cutoffs', () => {
  it('keeps a Federal Court hearing upcoming throughout the hearing day in Australia', () => {
    // 2026-07-21 04:00 UTC == 2026-07-21 14:00 AEST (after UTC midnight)
    const now = new Date('2026-07-21T04:00:00Z');
    const events = upcomingEventsFromMerger({
      merger_id: 'MN-01068',
      merger_name: 'A – B',
      status: 'Assessment completed',
      accc_determination: 'Not approved',
      determination_publication_date: '2026-06-01T12:00:00Z',
      under_judicial_review: true,
      judicial_reviews: [{
        case_number: 'NSD1310/2026',
        status: 'current',
        listings: [{ date: '2026-07-21', hearing: true, reason: 'Hearing' }],
      }],
    }, now);
    expect(events.map((e) => e.type)).toContain('federal_court_hearing');
  });

  it('keeps same-day ACCC deadlines upcoming until midnight in Australia', () => {
    // 2026-07-21 13:30 UTC == 2026-07-21 23:30 AEST (after 12:00Z noon-UTC stamp)
    const now = new Date('2026-07-21T13:30:00Z');
    const events = upcomingEventsFromMerger({
      merger_id: 'MN-0002',
      merger_name: 'C – D',
      status: 'Under assessment',
      end_of_determination_period: '2026-07-21T12:00:00Z',
      consultation_response_due_date: '2026-07-21T12:00:00Z',
    }, now);
    expect(events.map((e) => e.type)).toEqual(['determination_due', 'consultation_due']);
  });
});
