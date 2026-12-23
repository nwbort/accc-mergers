import { format, parseISO, differenceInDays, differenceInCalendarDays, addDays, getDay, isValid } from 'date-fns';
import actPublicHolidays from '../data/act-public-holidays.json';

// Build a Set of public holiday dates for fast lookup
const publicHolidaySet = new Set();
actPublicHolidays.holidays.forEach(yearData => {
  yearData.dates.forEach(holiday => {
    publicHolidaySet.add(holiday.date);
  });
});

/**
 * Parse the calendar-date portion of an ISO string into a Date anchored at
 * local midnight.
 *
 * ACCC register dates are effectively date-only values encoded at noon UTC
 * (e.g. "2026-07-17T12:00:00Z"). Parsing that instant with parseISO and then
 * comparing or formatting it in the viewer's local timezone shifts the day for
 * anyone far enough east of Australia — for a viewer in New Zealand (UTC+12)
 * noon UTC falls at midnight, so 17 July becomes 18 July. We only ever care
 * about the calendar day the ACCC published, so read the YYYY-MM-DD prefix
 * directly and ignore the time/zone. Both display formatting and countdown
 * maths go through this so a target date and "today" are compared on the same
 * local-calendar footing.
 * @param {string} dateString - Date in ISO format
 * @returns {Date} A local Date for the calendar day, or an Invalid Date
 */
export const parseDateOnly = (dateString) => {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(dateString);
  if (match) {
    return new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
  }
  // Fall back to full ISO parsing for any unexpected format.
  return parseISO(dateString);
};

/**
 * Serialise a Date to a plain YYYY-MM-DD string using its local calendar day.
 *
 * The counterpart to parseDateOnly: use this instead of Date.toISOString()
 * (which serialises in UTC and would shift the day back for viewers east of
 * Australia) when a derived Date needs to travel as a date-only string.
 * @param {Date} date - A Date object
 * @returns {string|null} The YYYY-MM-DD string, or null if the date is invalid
 */
export const toDateString = (date) => {
  if (!(date instanceof Date) || !isValid(date)) return null;
  // Assembled by hand rather than with date-fns' format(): isBusinessDay calls
  // this for every day it walks over.
  const year = String(date.getFullYear()).padStart(4, '0');
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
};

// The ACCC works to the Canberra (ACT) calendar. Register dates are Australian
// calendar days, so countdowns are measured against "today" in Australia rather
// than the viewer's timezone — that way a viewer in New Zealand sees the same
// days-remaining as one in Sydney, consistent with the identical dates shown.
const AUSTRALIA_TIMEZONE = 'Australia/Sydney';

// One formatter, reused: constructing it costs far more than formatting with
// it. en-CA formats as YYYY-MM-DD; Intl handles AEST/AEDT (incl. DST) for us.
const australianDayFormat = new Intl.DateTimeFormat('en-CA', {
  timeZone: AUSTRALIA_TIMEZONE,
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
});

/**
 * The current date in the ACCC's timezone, as a Date anchored at local midnight
 * so it compares cleanly against parseDateOnly values.
 * @param {Date} [now] - The instant to read the day of; the current one if omitted
 * @returns {Date} Today's Australian calendar day
 */
export const australianToday = (now = new Date()) => parseDateOnly(australianDayFormat.format(now));

/**
 * Check if a date falls in the Christmas/New Year period (23 Dec - 10 Jan)
 * As per ACCC Act: days occurring between 23 December and 10 January are not business days
 */
const isChristmasNewYearPeriod = (date) => {
  const month = date.getMonth(); // 0-11
  const day = date.getDate();

  // December 23-31
  if (month === 11 && day >= 23) return true;

  // January 1-10
  if (month === 0 && day <= 10) return true;

  return false;
};

/**
 * Check if a date is a business day according to ACCC Act
 * Business day excludes:
 * - Saturdays (day 6)
 * - Sundays (day 0)
 * - ACT public holidays
 * - Days between 23 December and 10 January (inclusive)
 */
export const isBusinessDay = (date) => {
  const dayOfWeek = getDay(date);

  // Saturday or Sunday
  if (dayOfWeek === 0 || dayOfWeek === 6) return false;

  // Christmas/New Year period (23 Dec - 10 Jan)
  if (isChristmasNewYearPeriod(date)) return false;

  // Check if it's a public holiday
  if (publicHolidaySet.has(toDateString(date))) return false;

  return true;
};

/**
 * Calculate the number of business days between two dates
 * @param {Date|string} startDate - Start date
 * @param {Date|string} endDate - End date
 * @returns {number} Number of business days
 */
export const calculateBusinessDays = (startDate, endDate) => {
  if (!startDate || !endDate) return null;

  try {
    const start = typeof startDate === 'string' ? parseDateOnly(startDate) : startDate;
    const end = typeof endDate === 'string' ? parseDateOnly(endDate) : endDate;

    if (!isValid(start) || !isValid(end)) return null;

    let businessDays = 0;
    // Start from the day after start — application date is day 0
    let currentDate = addDays(new Date(start), 1);

    while (currentDate <= end) {
      if (isBusinessDay(currentDate)) {
        businessDays++;
      }
      currentDate = addDays(currentDate, 1);
    }

    return businessDays;
  } catch {
    return null;
  }
};

/**
 * Get the number of business days remaining until a date
 * @param {string} endDate - End date in ISO format
 * @returns {number} Number of business days remaining (0 if date has passed)
 */
export const getBusinessDaysRemaining = (endDate) => {
  if (!endDate) return null;
  try {
    const end = parseDateOnly(endDate);
    if (!isValid(end)) return null;
    const today = australianToday();

    if (end <= today) return 0;

    return calculateBusinessDays(today, end);
  } catch {
    return null;
  }
};

/**
 * Add a number of business days to a date (ACCC business-day definition).
 * The start date is day 0, mirroring calculateBusinessDays.
 * @param {Date|string} startDate - Start date
 * @param {number} count - Number of business days to add
 * @returns {Date|null} The resulting date, or null if inputs are invalid
 */
export const addBusinessDays = (startDate, count) => {
  if (!startDate || count == null) return null;

  try {
    const start = typeof startDate === 'string' ? parseDateOnly(startDate) : startDate;
    if (!isValid(start)) return null;

    let added = 0;
    let currentDate = new Date(start);

    while (added < count) {
      currentDate = addDays(currentDate, 1);
      if (isBusinessDay(currentDate)) {
        added++;
      }
    }

    return currentDate;
  } catch {
    return null;
  }
};

export const formatDate = (dateString) => {
  if (!dateString) return 'N/A';
  try {
    return format(parseDateOnly(dateString), 'dd/MM/yyyy');
  } catch {
    return 'Invalid date';
  }
};

/**
 * Format a date as "DD Mmm Yyyy" (e.g. 18 May 2026).
 * @param {string} dateString - Date in ISO format
 * @returns {string} The formatted date
 */
export const formatDateMedium = (dateString) => {
  if (!dateString) return 'N/A';
  try {
    return format(parseDateOnly(dateString), 'dd MMM yyyy');
  } catch {
    return 'Invalid date';
  }
};

/**
 * Format a date as "D Month Yyyy" with the full month name (e.g. 15 July 2026).
 * @param {string} dateString - Date in ISO format
 * @returns {string} The formatted date
 */
export const formatDateLong = (dateString) => {
  if (!dateString) return 'N/A';
  try {
    return format(parseDateOnly(dateString), 'd MMMM yyyy');
  } catch {
    return 'Invalid date';
  }
};

/**
 * Format a date as a short weekday + day + month for agenda views
 * (e.g. "Mon 29 Jun").
 * @param {string} dateString - Date in ISO format
 * @returns {string} The formatted day
 */
export const formatWeekday = (dateString) => {
  if (!dateString) return 'N/A';
  try {
    return format(parseDateOnly(dateString), 'EEE d MMM');
  } catch {
    return 'Invalid date';
  }
};

/**
 * A digest's week as the page heads it: "30 November to 6 December 2026",
 * "1-7 December 2026", or one day as "6 December 2026".
 *
 * The digest stores its bounds as Sydney timestamps — the week ends at
 * 23:59:59.999 on the Sunday — so converting them to the reader's clock moved
 * the dates for anyone not in Sydney: in New Zealand that Sunday night is
 * already Monday. The days are read off the stored values instead
 * (parseDateOnly), which are the days the digest means wherever it is read.
 */
export const formatDigestRange = (startDate, endDate) => {
  if (!startDate || !endDate) return '';
  const start = parseDateOnly(startDate);
  const end = parseDateOnly(endDate);
  if (!isValid(start) || !isValid(end)) return '';
  const day = (d) => d.getDate();
  const month = (d) => format(d, 'MMMM');
  const year = end.getFullYear();
  if (start.getTime() === end.getTime()) return `${day(start)} ${month(start)} ${year}`;
  if (month(start) === month(end) && start.getFullYear() === year) {
    return `${day(start)}-${day(end)} ${month(end)} ${year}`;
  }
  return `${day(start)} ${month(start)} to ${day(end)} ${month(end)} ${year}`;
};

/**
 * Format a date range as day + month for each end (e.g. "2 Sep – 7 Sep"),
 * for agenda views that bundle several days under one heading. Collapses to
 * a single formatted date when the range starts and ends on the same day.
 * @param {string} startDate - Start date in ISO format
 * @param {string} endDate - End date in ISO format
 * @returns {string} The formatted range
 */
export const formatDateRange = (startDate, endDate) => {
  if (!startDate || !endDate) return 'N/A';
  try {
    const start = parseDateOnly(startDate);
    const end = parseDateOnly(endDate);
    if (!isValid(start) || !isValid(end)) return 'Invalid date';
    if (startDate.slice(0, 10) === endDate.slice(0, 10)) {
      return format(start, 'd MMM');
    }
    return `${format(start, 'd MMM')} – ${format(end, 'd MMM')}`;
  } catch {
    return 'Invalid date';
  }
};

export const calculateDuration = (startDate, endDate) => {
  if (!startDate || !endDate) return null;
  try {
    const start = parseDateOnly(startDate);
    const end = parseDateOnly(endDate);
    if (!isValid(start) || !isValid(end)) return null;
    return differenceInDays(end, start);
  } catch {
    return null;
  }
};

/**
 * Get the number of calendar days left until a deadline: getCalendarDaysUntil,
 * held at 0 once the date has passed.
 * @param {string} endDate - End date in ISO format
 * @returns {number|null} Calendar days remaining, or null if invalid
 */
export const getDaysRemaining = (endDate) => {
  const days = getCalendarDaysUntil(endDate);
  return days === null ? null : Math.max(days, 0);
};

/**
 * Get the number of calendar days from today until a date. Counts day-boundary
 * crossings, so an event later today is 0, tomorrow is 1, and so on regardless
 * of the time of day. Past dates return a negative value.
 * @param {string} endDate - End date in ISO format
 * @returns {number|null} Calendar days until the date, or null if invalid
 */
export const getCalendarDaysUntil = (endDate) => {
  if (!endDate) return null;
  try {
    const parsed = parseDateOnly(endDate);
    if (!isValid(parsed)) return null;
    return differenceInCalendarDays(parsed, australianToday());
  } catch {
    return null;
  }
};

/**
 * Check if a date is in the past (before the start of today in Australia)
 * @param {string} dateString - Date in ISO format
 * @param {Date} [now] - The instant to judge against; the current one if omitted
 * @returns {boolean} True if the date is before today
 */
export const isDatePast = (dateString, now = new Date()) => {
  if (!dateString) return false;
  try {
    const date = parseDateOnly(dateString);
    return date < australianToday(now);
  } catch {
    return false;
  }
};

/**
 * Whether an event is over. Most events are a single day; one that runs over
 * several (a multi-day Tribunal hearing) carries an `end_date` and is only
 * over once that last day has passed.
 * @param {{date: string, end_date?: string}} event
 * @returns {boolean}
 */
export const isEventPast = (event) => isDatePast(event.end_date || event.date);

/**
 * Whether a multi-day event is under way: it has started (its first day is
 * today or earlier) and its last day has not yet passed.
 * @param {{date: string, end_date?: string}} event
 * @returns {boolean}
 */
export const isEventOngoing = (event) => {
  if (!event.end_date || isDatePast(event.end_date)) return false;
  const untilStart = getCalendarDaysUntil(event.date);
  return untilStart !== null && untilStart <= 0;
};

/**
 * Format a "YYYY-MM" month key as a short label, e.g. "2026-08" -> "Aug 2026".
 *
 * Month keys are plain strings from the generated JSON, not dates, so they are
 * split rather than parsed: `new Date('2026-08')` is parsed as UTC midnight and
 * renders as the previous month everywhere behind UTC.
 */
export const formatMonthLabel = (yyyymm) => {
  const [year, month] = yyyymm.split('-');
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  return `${months[parseInt(month, 10) - 1]} ${year}`;
};

/** How many months the monthly charts show: this month and the twelve before it. */
export const TRAILING_MONTHS = 13;

/**
 * Cut a generated monthly block down to the trailing `count` calendar months.
 *
 * The block is `{labels: ['YYYY-MM', …], <series>: [...], …}` with labels in
 * ascending order and every series aligned index-for-index with them. The
 * window is whole months — the `count - 1` full months before the last one,
 * plus the last one, which is the month in progress — so on 2 December 2026
 * it runs from December 2025 to December 2026.
 *
 * It ends at `end` (a 'YYYY-MM' key, normally the month of the data's as_at)
 * or, without one, the block's own latest month. Anchoring on the data rather
 * than the clock keeps a stale payload from drawing an empty chart; passing
 * `end` matters for a series that only has a label when something happened,
 * which would otherwise end at its last busy month.
 *
 * The window never starts before the block's first month: a series with less
 * history than that is shown from its start, not padded out in front.
 *
 * Every month in the window gets a slot. One the block has no label for takes
 * `fill` in every aligned series (pass 0 for counts), so the axis never skips
 * a quiet month. Arrays not aligned with the labels, and every other key, are
 * passed through untouched.
 */
export const trailingMonths = (block, { count = TRAILING_MONTHS, end, fill = null } = {}) => {
  const labels = block?.labels;
  if (!Array.isArray(labels) || labels.length === 0) return block;
  const last = end && end > labels[labels.length - 1] ? end : labels[labels.length - 1];
  const [year, month] = last.split('-').map(Number);
  const lastIndex = year * 12 + (month - 1);
  const window = Array.from({ length: count }, (_, i) => {
    const m = lastIndex - (count - 1) + i;
    return `${Math.floor(m / 12)}-${String((m % 12) + 1).padStart(2, '0')}`;
  }).filter((label) => label >= labels[0]);
  const position = new Map(labels.map((label, i) => [label, i]));
  return Object.fromEntries(Object.entries(block).map(([key, value]) => {
    if (key === 'labels') return [key, window];
    if (!Array.isArray(value) || value.length !== labels.length) return [key, value];
    return [key, window.map((label) => (position.has(label) ? value[position.get(label)] : fill))];
  }));
};

/**
 * How a sitting's time of day reads: '14:15' on 2026-12-22 → "2:15 pm AEDT".
 *
 * The time is Sydney's (where the Tribunal lists its sittings), and the zone
 * is named for that day, so a winter listing reads AEST.
 *
 * @param {string} dateString - The day, 'YYYY-MM-DD'
 * @param {string} time - 24-hour 'HH:MM'
 * @returns {string|null}
 */
export const formatSittingTime = (dateString, time) => {
  const match = /^(\d{1,2}):(\d{2})$/.exec(time || '');
  if (!match) return null;
  const hours = Number(match[1]);
  const minutes = match[2];
  const clock = `${hours % 12 || 12}:${minutes} ${hours < 12 ? 'am' : 'pm'}`;
  let zone = null;
  try {
    zone = new Intl.DateTimeFormat('en-AU', {
      timeZone: 'Australia/Sydney',
      timeZoneName: 'short',
    })
      .formatToParts(new Date(`${String(dateString).slice(0, 10)}T12:00:00Z`))
      .find((part) => part.type === 'timeZoneName')?.value;
  } catch {
    zone = null;
  }
  return zone ? `${clock} ${zone}` : clock;
};
