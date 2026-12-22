import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  calculateBusinessDays,
  calculateDuration,
  formatDate,
  formatDigestRange,
  formatSittingTime,
  getBusinessDaysRemaining,
  getCalendarDaysUntil,
  getDaysRemaining,
  isBusinessDay,
  isDatePast,
  isEventOngoing,
  isEventPast,
  toDateString,
  trailingMonths,
} from '../dates';

// Build a local Date constructor for YYYY-MM-DD so that tests are not
// affected by the runner's timezone.
const d = (isoDate) => {
  const [y, m, day] = isoDate.split('-').map(Number);
  return new Date(y, m - 1, day);
};

describe('toDateString', () => {
  it('pads the month and day', () => {
    expect(toDateString(d('2026-01-05'))).toBe('2026-01-05');
    expect(toDateString(d('2026-12-31'))).toBe('2026-12-31');
  });

  it('returns null for anything but a valid Date', () => {
    expect(toDateString(new Date(NaN))).toBeNull();
    expect(toDateString('2026-01-05')).toBeNull();
  });
});

describe('isBusinessDay', () => {
  it('returns true for a regular Tuesday', () => {
    // 2025-06-10 is a Tuesday.
    expect(isBusinessDay(d('2025-06-10'))).toBe(true);
  });

  it('returns false for Saturday', () => {
    // 2025-06-14 is a Saturday.
    expect(isBusinessDay(d('2025-06-14'))).toBe(false);
  });

  it('returns false for Sunday', () => {
    // 2025-06-15 is a Sunday.
    expect(isBusinessDay(d('2025-06-15'))).toBe(false);
  });

  it('returns false for an ACT public holiday (ANZAC Day 2025)', () => {
    expect(isBusinessDay(d('2025-04-25'))).toBe(false);
  });

  it('returns false for Canberra Day (ACT holiday)', () => {
    expect(isBusinessDay(d('2025-03-10'))).toBe(false);
  });

  it('returns false for ANZAC Day observed Monday 2026 (27 April)', () => {
    expect(isBusinessDay(d('2026-04-27'))).toBe(false);
  });

  describe('Christmas / New Year period (23 Dec – 10 Jan)', () => {
    it('returns false on 23 December', () => {
      expect(isBusinessDay(d('2025-12-23'))).toBe(false);
    });

    it('returns true on 22 December (boundary just before)', () => {
      // 2025-12-22 is a Monday.
      expect(isBusinessDay(d('2025-12-22'))).toBe(true);
    });

    it('returns false on 31 December', () => {
      // 2025-12-31 is a Wednesday; still within the shutdown window.
      expect(isBusinessDay(d('2025-12-31'))).toBe(false);
    });

    it('returns false on 1 January', () => {
      expect(isBusinessDay(d('2026-01-01'))).toBe(false);
    });

    it('returns false on 10 January', () => {
      expect(isBusinessDay(d('2026-01-10'))).toBe(false);
    });

    it('returns true on 11 January (boundary just after)', () => {
      // 2026-01-11 is a Sunday — not a business day by virtue of being a weekend.
      // Check 12 Jan 2026 (Monday) instead: outside the shutdown, so business day.
      expect(isBusinessDay(d('2026-01-12'))).toBe(true);
    });
  });
});

describe('calculateBusinessDays', () => {
  it('returns 0 when start and end are the same day', () => {
    // The implementation starts counting from the day AFTER start, so
    // same-day returns 0.
    expect(calculateBusinessDays(d('2025-06-10'), d('2025-06-10'))).toBe(0);
  });

  it('counts a simple Monday → Friday range as 4 business days', () => {
    // 2025-06-09 (Mon) through 2025-06-13 (Fri). Day after Monday is Tuesday,
    // so we count Tue, Wed, Thu, Fri = 4.
    expect(calculateBusinessDays(d('2025-06-09'), d('2025-06-13'))).toBe(4);
  });

  it('excludes weekends', () => {
    // 2025-06-09 (Mon) through 2025-06-16 (Mon): Tue, Wed, Thu, Fri, Mon = 5.
    expect(calculateBusinessDays(d('2025-06-09'), d('2025-06-16'))).toBe(5);
  });

  it('excludes public holidays', () => {
    // 2025-04-22 (Tue) through 2025-04-28 (Mon).
    // Days after start (Tue): Wed 23, Thu 24, Fri 25 (ANZAC Day), Sat 26,
    // Sun 27, Mon 28 → Wed + Thu + Mon = 3 business days.
    expect(calculateBusinessDays(d('2025-04-22'), d('2025-04-28'))).toBe(3);
  });

  it('excludes the Christmas/New Year shutdown', () => {
    // 2025-12-22 (Mon) through 2026-01-12 (Mon).
    // Day after start is Tue 23 Dec → shutdown runs 23 Dec–10 Jan inclusive.
    // Business days: Mon 12 Jan = 1.
    // (Sun 11 Jan is a weekend.)
    expect(calculateBusinessDays(d('2025-12-22'), d('2026-01-12'))).toBe(1);
  });

  it('accepts ISO date strings as well as Date objects', () => {
    expect(calculateBusinessDays('2025-06-09', '2025-06-13')).toBe(4);
  });

  it('returns null if either argument is missing', () => {
    expect(calculateBusinessDays(null, d('2025-06-13'))).toBeNull();
    expect(calculateBusinessDays(d('2025-06-09'), null)).toBeNull();
    expect(calculateBusinessDays(undefined, undefined)).toBeNull();
  });

  it('returns null for unparseable strings', () => {
    expect(calculateBusinessDays('not a date', '2025-06-13')).toBeNull();
  });
});

describe('getBusinessDaysRemaining', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    // Pin "today" to a known weekday so the expected counts are stable.
    // 2025-06-10 is a Tuesday; use a fixed instant (noon AEST) so the
    // Australian calendar day is 10 Jun regardless of the runner's timezone.
    vi.setSystemTime(new Date('2025-06-10T02:00:00Z'));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('returns 0 when the target date is today', () => {
    expect(getBusinessDaysRemaining('2025-06-10')).toBe(0);
  });

  it('returns 0 when the target date is in the past', () => {
    expect(getBusinessDaysRemaining('2025-06-01')).toBe(0);
  });

  it('counts business days between today and the target date', () => {
    // Today = Tue 10 Jun 2025. Target = Mon 16 Jun 2025.
    // Business days: Wed 11, Thu 12, Fri 13, Mon 16 = 4.
    expect(getBusinessDaysRemaining('2025-06-16')).toBe(4);
  });

  it('returns null when no date is provided', () => {
    expect(getBusinessDaysRemaining(null)).toBeNull();
    expect(getBusinessDaysRemaining(undefined)).toBeNull();
    expect(getBusinessDaysRemaining('')).toBeNull();
  });

  it('returns null for an unparseable date string', () => {
    expect(getBusinessDaysRemaining('garbage')).toBeNull();
  });
});

describe('formatDate', () => {
  it('formats an ISO date as DD/MM/YYYY', () => {
    expect(formatDate('2025-06-10')).toBe('10/06/2025');
  });

  it('formats an ISO datetime as DD/MM/YYYY', () => {
    expect(formatDate('2025-06-10T12:34:56Z')).toBe('10/06/2025');
  });

  it('keeps the ACCC calendar day for a noon-UTC datetime', () => {
    // ACCC dates are encoded at noon UTC. Rendering the instant in a viewer's
    // local timezone must not slip the calendar day. MN-01109's notification
    // date is 2026-07-17T12:00:00Z, which the register shows as 17 July.
    expect(formatDate('2026-07-17T12:00:00Z')).toBe('17/07/2026');
  });

  it('returns "N/A" when the input is missing', () => {
    expect(formatDate(null)).toBe('N/A');
    expect(formatDate(undefined)).toBe('N/A');
    expect(formatDate('')).toBe('N/A');
  });

  it('returns "Invalid date" for an unparseable string', () => {
    expect(formatDate('not a date')).toBe('Invalid date');
  });
});

describe('calculateDuration', () => {
  it('returns the number of whole calendar days between two ISO dates', () => {
    expect(calculateDuration('2025-06-10', '2025-06-20')).toBe(10);
  });

  it('returns 0 for the same date', () => {
    expect(calculateDuration('2025-06-10', '2025-06-10')).toBe(0);
  });

  it('returns a negative number when end is before start', () => {
    expect(calculateDuration('2025-06-20', '2025-06-10')).toBe(-10);
  });

  it('returns null when either input is missing', () => {
    expect(calculateDuration(null, '2025-06-20')).toBeNull();
    expect(calculateDuration('2025-06-10', null)).toBeNull();
  });

  it('returns null for an unparseable input', () => {
    expect(calculateDuration('nope', '2025-06-20')).toBeNull();
  });
});

describe('getDaysRemaining', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    // 10 Jun 2025, noon AEST.
    vi.setSystemTime(new Date('2025-06-10T02:00:00Z'));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('returns the number of calendar days between now and the target', () => {
    expect(getDaysRemaining('2025-06-20')).toBe(10);
  });

  it('tells a deadline tomorrow from one today, at any time of day', () => {
    // 00:30 and 23:30 on 10 June in Sydney.
    for (const now of ['2025-06-09T14:30:00Z', '2025-06-10T13:30:00Z']) {
      vi.setSystemTime(new Date(now));
      expect(getDaysRemaining('2025-06-10T12:00:00Z')).toBe(0);
      expect(getDaysRemaining('2025-06-11T12:00:00Z')).toBe(1);
    }
  });

  it('returns 0 when the target date has already passed', () => {
    expect(getDaysRemaining('2025-06-01')).toBe(0);
  });

  it('returns null when no date is provided', () => {
    expect(getDaysRemaining(null)).toBeNull();
  });

  it('returns null for an unparseable string', () => {
    expect(getDaysRemaining('nonsense')).toBeNull();
  });
});

describe('countdown functions with noon-UTC (ACCC) inputs', () => {
  // ACCC dates are encoded at noon UTC. The countdown/comparison functions must
  // treat them as the published calendar day, not the local-timezone instant,
  // so a viewer east of Australia gets the same answer as one in Australia.
  beforeEach(() => {
    vi.useFakeTimers();
    // "Today" = 15 Jul 2026, pinned via a fixed instant (noon AEST) so the
    // Australian calendar day is the same on any runner timezone.
    vi.setSystemTime(new Date('2026-07-15T02:00:00Z'));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('getCalendarDaysUntil treats noon-UTC as the published day', () => {
    // 2026-07-17T12:00:00Z is 17 July. From 15 July that is 2 calendar days,
    // regardless of the viewer's timezone.
    expect(getCalendarDaysUntil('2026-07-17T12:00:00Z')).toBe(2);
  });

  it('isDatePast does not count the published day as past', () => {
    // "Today" is 17 Jul; the 17 July notification date must not read as past.
    vi.setSystemTime(new Date('2026-07-17T02:00:00Z'));
    expect(isDatePast('2026-07-17T12:00:00Z')).toBe(false);
  });

  it('getBusinessDaysRemaining treats noon-UTC as the published day', () => {
    // Today = Wed 15 Jul 2026. Target = Fri 17 Jul 2026.
    // Business days after today: Thu 16, Fri 17 = 2.
    expect(getBusinessDaysRemaining('2026-07-17T12:00:00Z')).toBe(2);
  });
});

describe('isDatePast', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    // 10 Jun 2025, pinned via a fixed instant (noon AEST) so the Australian
    // calendar day is stable across runner timezones.
    vi.setSystemTime(new Date('2025-06-10T02:00:00Z'));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('returns true for a date earlier than today', () => {
    expect(isDatePast('2025-06-09')).toBe(true);
  });

  it('returns false for today (start-of-day boundary)', () => {
    expect(isDatePast('2025-06-10')).toBe(false);
  });

  it('returns false for a future date', () => {
    expect(isDatePast('2025-06-11')).toBe(false);
  });

  it('returns false when no date is provided', () => {
    expect(isDatePast(null)).toBe(false);
    expect(isDatePast(undefined)).toBe(false);
    expect(isDatePast('')).toBe(false);
  });

  it('returns false for an unparseable input', () => {
    expect(isDatePast('not a date')).toBe(false);
  });
});

describe('multi-day events (isEventPast / isEventOngoing)', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    // Tuesday 10 Nov 2026 in Sydney.
    vi.setSystemTime(new Date('2026-11-10T01:00:00Z'));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  const hearing = { date: '2026-11-09', end_date: '2026-11-19' };

  it('is not past, and is ongoing, between its first and last day', () => {
    expect(isEventPast(hearing)).toBe(false);
    expect(isEventOngoing(hearing)).toBe(true);
  });

  it('is ongoing on its last day, and past the day after', () => {
    vi.setSystemTime(new Date('2026-11-19T05:00:00Z'));
    expect(isEventOngoing(hearing)).toBe(true);
    vi.setSystemTime(new Date('2026-11-20T05:00:00Z'));
    expect(isEventPast(hearing)).toBe(true);
    expect(isEventOngoing(hearing)).toBe(false);
  });

  it('is not ongoing before it begins', () => {
    expect(isEventOngoing({ date: '2026-11-16', end_date: '2026-11-19' })).toBe(false);
  });

  it('reads a single-day event by its date alone', () => {
    expect(isEventPast({ date: '2026-11-09' })).toBe(true);
    expect(isEventPast({ date: '2026-11-10' })).toBe(false);
    expect(isEventOngoing({ date: '2026-11-09' })).toBe(false);
  });
});

describe('trailingMonths', () => {
  const labels = ['2025-10', '2025-11', '2025-12', '2026-01', '2026-02', '2026-03', '2026-04',
    '2026-05', '2026-06', '2026-07', '2026-08', '2026-09', '2026-10', '2026-11'];

  it('keeps the latest month and the twelve full months before it, slicing aligned series', () => {
    const block = { labels, counts: labels.map((_, i) => i), as_at: '2026-11-30', other: [1, 2] };
    const cut = trailingMonths(block);
    expect(cut.labels).toEqual(labels.slice(1));
    expect(cut.counts).toEqual(block.counts.slice(1));
    expect(cut.as_at).toBe('2026-11-30');
    expect(cut.other).toEqual([1, 2]);
  });

  it('runs from December last year on 2 December, ending at the as-at month', () => {
    const block = { labels, n: labels.map(() => 1) };
    const cut = trailingMonths(block, { end: '2026-12', fill: 0 });
    expect(cut.labels[0]).toBe('2025-12');
    expect(cut.labels.at(-1)).toBe('2026-12');
    expect(cut.labels).toHaveLength(13);
    expect(cut.n.at(-1)).toBe(0);
  });

  it('gives a month with no label its own slot, filled', () => {
    const block = { labels: ['2025-08', '2025-12', '2026-01', '2026-12'], n: [1, 2, 3, 4] };
    const cut = trailingMonths(block, { fill: 0 });
    expect(cut.labels).toHaveLength(13);
    expect(cut.labels[0]).toBe('2025-12');
    expect(cut.n).toEqual([2, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 4]);
  });

  it('starts a short series at its first month rather than padding it', () => {
    const block = { labels: ['2026-10', '2026-11'], n: [1, 2] };
    expect(trailingMonths(block)).toEqual(block);
    expect(trailingMonths(block, { end: '2026-12', fill: 0 }))
      .toEqual({ labels: ['2026-10', '2026-11', '2026-12'], n: [1, 2, 0] });
    expect(trailingMonths(undefined)).toBeUndefined();
  });
});

describe('formatDigestRange', () => {
  const START = '2026-11-30T00:00:00+11:00';
  const END = '2026-12-06T23:59:59.999999+11:00';
  // vi.stubEnv sets process.env.TZ, which Node honours from the next Date.
  afterEach(() => vi.unstubAllEnvs());

  it('reads the week off the stored days', () => {
    expect(formatDigestRange(START, END)).toBe('30 November to 6 December 2026');
    expect(formatDigestRange('2026-12-07T00:00:00+11:00', '2026-12-13T23:59:59+11:00'))
      .toBe('7-13 December 2026');
    expect(formatDigestRange('2026-12-28T00:00:00+11:00', '2027-01-03T23:59:59+11:00'))
      .toBe('28 December to 3 January 2027');
    expect(formatDigestRange(END, END)).toBe('6 December 2026');
  });

  it("is the same week in New Zealand, where Sydney's Sunday night is Monday", () => {
    vi.stubEnv('TZ', 'Pacific/Auckland');
    // What the page used to do: the reader's clock, a day late.
    expect(new Date(END).getDate()).toBe(7);
    expect(formatDigestRange(START, END)).toBe('30 November to 6 December 2026');
  });

  it('and west of Sydney, where Monday midnight is still Sunday', () => {
    vi.stubEnv('TZ', 'Australia/Perth');
    expect(new Date(START).getDate()).toBe(29);
    expect(formatDigestRange(START, END)).toBe('30 November to 6 December 2026');
  });

  it('says nothing rather than a wrong date', () => {
    expect(formatDigestRange(null, END)).toBe('');
    expect(formatDigestRange('nonsense', END)).toBe('');
  });
});

describe('formatSittingTime', () => {
  it('reads a 24-hour Sydney time on the clock, naming the zone for that day', () => {
    expect(formatSittingTime('2026-12-22', '14:15')).toBe('2:15 pm AEDT');
    expect(formatSittingTime('2026-07-01', '09:30')).toBe('9:30 am AEST');
    expect(formatSittingTime('2026-07-01', '12:00')).toBe('12:00 pm AEST');
    expect(formatSittingTime('2026-07-01', '00:05')).toBe('12:05 am AEST');
  });

  it('reads nothing for a missing or malformed time', () => {
    expect(formatSittingTime('2026-12-22', undefined)).toBeNull();
    expect(formatSittingTime('2026-12-22', '2.15pm')).toBeNull();
  });
});
