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
