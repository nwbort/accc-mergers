"""Business-day and calendar-day arithmetic against ACT public holidays.

The ACCC Act defines "business day" as a weekday that is not a public holiday
and is not within the Christmas/New Year shutdown (23 Dec - 10 Jan inclusive).
"""

import json
from bisect import bisect_left, bisect_right
from datetime import date, datetime, timedelta

from scripts.date_utils import parse_iso_datetime
from scripts.paths import REPO_ROOT

HOLIDAYS_JSON = REPO_ROOT / "frontend" / "src" / "data" / "act-public-holidays.json"

PUBLIC_HOLIDAYS = None  # Loaded lazily

# Derived caches invalidated whenever PUBLIC_HOLIDAYS is replaced or mutated.
_HOLIDAY_CACHE_SOURCE = None
_HOLIDAY_CACHE_LEN = -1
_WEEKDAY_HOLIDAY_ORDINALS: tuple[int, ...] = ()
_BUSINESS_DAYS_CACHE: dict[tuple[str, str], int | None] = {}


def load_public_holidays() -> set:
    """Load ACT public holidays from JSON file."""
    with open(HOLIDAYS_JSON, 'r') as f:
        data = json.load(f)

    holidays = set()
    for year_data in data['holidays']:
        for holiday in year_data['dates']:
            holidays.add(holiday['date'])

    return holidays


def _ensure_holidays_loaded() -> set:
    global PUBLIC_HOLIDAYS
    if PUBLIC_HOLIDAYS is None:
        PUBLIC_HOLIDAYS = load_public_holidays()
    return PUBLIC_HOLIDAYS


def _weekday_holiday_ordinals() -> tuple[int, ...]:
    """Sorted ordinals of weekday public holidays outside the Christmas/New Year shutdown."""
    global _HOLIDAY_CACHE_SOURCE, _HOLIDAY_CACHE_LEN, _WEEKDAY_HOLIDAY_ORDINALS
    holidays = _ensure_holidays_loaded()
    if holidays is not _HOLIDAY_CACHE_SOURCE or len(holidays) != _HOLIDAY_CACHE_LEN:
        ordinals = []
        for holiday_str in holidays:
            d = date.fromisoformat(holiday_str)
            if d.weekday() < 5 and not is_christmas_new_year_period(d):
                ordinals.append(d.toordinal())
        ordinals.sort()
        _WEEKDAY_HOLIDAY_ORDINALS = tuple(ordinals)
        _HOLIDAY_CACHE_SOURCE = holidays
        _HOLIDAY_CACHE_LEN = len(holidays)
        _BUSINESS_DAYS_CACHE.clear()
    return _WEEKDAY_HOLIDAY_ORDINALS


def get_latest_holiday_year() -> int:
    """Return the latest year covered by the ACT public holiday calendar."""
    with open(HOLIDAYS_JSON, 'r') as f:
        data = json.load(f)
    return max(year_data['year'] for year_data in data['holidays'])


def check_holiday_horizon(today: date | None = None, horizon_months: int = 15) -> str | None:
    """Warn when the holiday calendar doesn't extend far enough into the future.

    Returns a human-readable warning message if the calendar's latest covered
    year ends before `horizon_months` from today, else None. 15 months covers
    the longest computed horizon (a Phase 2 end of determination period is
    roughly 120 business days / 6 months, plus slack).
    """
    today = today or date.today()
    latest_year = get_latest_holiday_year()

    total_months = today.month - 1 + horizon_months
    horizon_year = today.year + total_months // 12

    if latest_year < horizon_year:
        return (
            f"ACT public holiday calendar only covers through {latest_year}, "
            f"which is less than {horizon_months} months ahead of {today.isoformat()}. "
            f"Business-day calculations beyond {latest_year} will silently treat holidays "
            f"as workdays. Add holiday entries to {HOLIDAYS_JSON} for the missing year(s)."
        )
    return None


def is_christmas_new_year_period(date: datetime) -> bool:
    """Check if date falls in Christmas/New Year period (23 Dec - 10 Jan)."""
    month = date.month
    day = date.day

    if month == 12 and day >= 23:
        return True
    if month == 1 and day <= 10:
        return True

    return False


def is_business_day(date: datetime) -> bool:
    """Check if a date is a business day according to ACCC Act."""
    holidays = _ensure_holidays_loaded()

    # Saturday (5) or Sunday (6)
    if date.weekday() in (5, 6):
        return False

    # Christmas/New Year period
    if is_christmas_new_year_period(date):
        return False

    # Public holiday
    date_string = f"{date.year:04d}-{date.month:02d}-{date.day:02d}"
    if date_string in holidays:
        return False

    return True


def _count_weekdays_in_range(start: datetime | date, end: datetime | date) -> int:
    """Count weekdays (Mon-Fri) from start to end inclusive using arithmetic."""
    if start > end:
        return 0
    total_days = (end - start).days + 1
    full_weeks, remainder = divmod(total_days, 7)
    weekdays = full_weeks * 5
    start_weekday = start.weekday()  # 0=Mon, 6=Sun
    for i in range(remainder):
        if (start_weekday + i) % 7 < 5:
            weekdays += 1
    return weekdays


def _count_weekdays_ordinals(start_ord: int, end_ord: int) -> int:
    """Count weekdays (Mon-Fri) between two date ordinals inclusive."""
    if start_ord > end_ord:
        return 0
    total_days = end_ord - start_ord + 1
    full_weeks, remainder = divmod(total_days, 7)
    weekdays = full_weeks * 5
    # Python date ordinals have Monday == 0 for (ordinal - 1) % 7.
    start_weekday = (start_ord - 1) % 7
    for i in range(remainder):
        if (start_weekday + i) % 7 < 5:
            weekdays += 1
    return weekdays


def calculate_business_days(start_date_str: str, end_date_str: str) -> int | None:
    """Calculate business days between two ISO date strings (exclusive of start, inclusive of end).

    The start date (notification date) is day 0; counting begins the following day,
    matching the ACCC convention where BD 1 is the day after notification.

    Uses arithmetic weekday counting and subtracts holidays/Christmas periods
    instead of iterating day-by-day.
    """
    if not start_date_str or not end_date_str:
        return None

    holiday_ordinals = _weekday_holiday_ordinals()
    cache_key = (start_date_str, end_date_str)
    if cache_key in _BUSINESS_DAYS_CACHE:
        return _BUSINESS_DAYS_CACHE[cache_key]

    try:
        start_dt = parse_iso_datetime(start_date_str)
        end_dt = parse_iso_datetime(end_date_str)
        if start_dt is None or end_dt is None:
            _BUSINESS_DAYS_CACHE[cache_key] = None
            return None

        # BD 1 is the day after notification, so exclude the start date itself
        start_ord = start_dt.toordinal() + 1
        end_ord = end_dt.toordinal()

        if start_ord > end_ord:
            _BUSINESS_DAYS_CACHE[cache_key] = 0
            return 0

        # Step 1: Count all weekdays (Mon-Fri) arithmetically
        business_days = _count_weekdays_ordinals(start_ord, end_ord)

        # Step 2: Subtract weekdays that fall in Christmas/New Year periods (Dec 23 - Jan 10)
        start_year = date.fromordinal(start_ord).year
        end_year = end_dt.year
        for year in range(start_year - 1, end_year + 1):
            xmas_start = date(year, 12, 23).toordinal()
            xmas_end = date(year + 1, 1, 10).toordinal()

            overlap_start = xmas_start if xmas_start > start_ord else start_ord
            overlap_end = xmas_end if xmas_end < end_ord else end_ord

            if overlap_start <= overlap_end:
                business_days -= _count_weekdays_ordinals(overlap_start, overlap_end)

        # Step 3: Subtract public holidays that fall on weekdays outside Christmas/New Year
        lo = bisect_left(holiday_ordinals, start_ord)
        hi = bisect_right(holiday_ordinals, end_ord)
        business_days -= hi - lo

        result = max(business_days, 0)
        _BUSINESS_DAYS_CACHE[cache_key] = result
        return result
    except (ValueError, AttributeError):
        return None


def add_business_days(start_date: datetime, n: int) -> datetime:
    """Return the date that is the nth business day from start_date (counting start_date as day 1)."""
    _ensure_holidays_loaded()

    current = start_date
    count = 0
    while True:
        if is_business_day(current):
            count += 1
        if count == n:
            return current
        current += timedelta(days=1)


def subtract_business_days(end_date: datetime, n: int) -> datetime:
    """Return the date that is the nth business day counting backward from end_date (counting end_date as day 1)."""
    _ensure_holidays_loaded()

    current = end_date
    count = 0
    while True:
        if is_business_day(current):
            count += 1
        if count == n:
            return current
        current -= timedelta(days=1)


def calculate_calendar_days(start_date_str: str, end_date_str: str) -> int | None:
    """Calendar days between the days two ISO date strings name.

    Counts dates, not 24-hour periods, so the times of day (and whether either
    string carries a timezone) make no difference.
    """
    if not start_date_str or not end_date_str:
        return None

    try:
        start = parse_iso_datetime(start_date_str)
        end = parse_iso_datetime(end_date_str)
        if start is None or end is None:
            return None
        return end.toordinal() - start.toordinal()
    except (ValueError, AttributeError):
        return None
