"""Phase 1 review duration helpers shared across the static-data outputs.

Phase 1 duration measures the time from notification to the *Phase 1* outcome.
The subtlety is mergers that get referred to Phase 2: their published
``determination_publication_date`` is the eventual Phase 2 determination, weeks
or months later. Measuring to that date would fold the Phase 2 clock into the
Phase 1 figure and badly inflate it (e.g. an industry average jumping to ~84
business days off a single referred matter).

Enrichment already records when Phase 1 actually concluded in
``phase_1_determination_date`` — the referral date for referred matters, the
determination date for matters resolved within Phase 1 — so every duration
output measures to that field via :func:`phase_1_end_date`.
"""

from statistics import median

from .business_days import calculate_business_days, calculate_calendar_days
from .filters import filter_notifications, filter_waivers

def median_or_none(values: list):
    """True median of ``values`` (``statistics.median``), or ``None`` if empty.

    Every duration output must use this rather than ``sorted(v)[len(v) // 2]``:
    the upper-middle shortcut is biased high for even-length samples, and the
    per-subject figures (industry/party/refiled) are charted directly against
    the stats.json baselines, so the two conventions must not mix. See the
    stats-vs-analysis regression test in test_static_data_outputs.py.
    """
    return median(values) if values else None


def _average_or_none(values: list):
    """Arithmetic mean of ``values``, or ``None`` if empty."""
    return sum(values) / len(values) if values else None


def duration_stats(calendar_days: list, business_days: list) -> dict | None:
    """The average/median duration block published for a subject, or ``None``.

    Every per-subject duration payload — industry, party, refiled-notification
    set — is this same five-key shape, and the frontend charts them directly
    against each other and against the stats.json baselines
    (``PhaseDurationComparison``), so the keys and the averaging convention
    must not diverge between callers. This is that single definition; the
    callers differ only in which durations they collect.

    ``completed_count`` counts the *business*-day sample, which is the figure
    the comparison chart reads.

    Returns ``None`` when the subject has no completed reviews at all, so a
    caller can omit the block entirely rather than publish empty stats.
    """
    if not calendar_days and not business_days:
        return None

    return {
        'average_days': _average_or_none(calendar_days),
        'median_days': median_or_none(calendar_days),
        'average_business_days': _average_or_none(business_days),
        'median_business_days': median_or_none(business_days),
        'completed_count': len(business_days),
    }


def phase_1_duration_stats(mergers: list) -> dict | None:
    """Phase 1 :func:`duration_stats` for ``mergers``, or ``None`` if none completed.

    Measures notification → Phase 1 end for completed notification (non-waiver)
    mergers, with matters referred to Phase 2 measured to the referral date so
    the Phase 2 clock never inflates the figures (see :func:`phase_1_end_date`).
    """
    return duration_stats(*collect_phase_1_durations(mergers))


def waiver_duration_stats(mergers: list) -> dict | None:
    """Waiver :func:`duration_stats` for ``mergers``, or ``None`` if none completed.

    Measures notification → determination publication for completed waivers,
    which have no Phase 1 clock of their own.
    """
    return duration_stats(*collect_waiver_durations(mergers))


def phase_1_end_date(m: dict) -> str | None:
    """ISO date Phase 1 concluded for ``m``, or ``None`` if it hasn't.

    For matters referred to Phase 2 this is the referral date (so the Phase 2
    clock never inflates Phase 1 durations); for matters resolved within Phase
    1 it is the determination publication date. Returns ``None`` while Phase 1
    is still open.
    """
    return m.get('phase_1_determination_date')


def collect_phase_1_durations(mergers: list) -> tuple[list, list]:
    """Return ``(calendar_days, business_days)`` for completed Phase 1 reviews.

    Only notification (non-waiver) mergers whose Phase 1 has concluded are
    counted, measuring notification → Phase 1 end (see :func:`phase_1_end_date`).
    """
    calendar_days = []
    business_days = []

    for m in filter_notifications(mergers):
        start = m.get('effective_notification_datetime')
        end = phase_1_end_date(m)
        if not (start and end):
            continue
        cal_days = calculate_calendar_days(start, end)
        if cal_days is not None:
            calendar_days.append(cal_days)
        bus_days = calculate_business_days(start, end)
        if bus_days is not None:
            business_days.append(bus_days)

    return calendar_days, business_days


def collect_waiver_durations(mergers: list) -> tuple[list, list]:
    """Return ``(calendar_days, business_days)`` for completed waiver reviews.

    Only waiver mergers with a published determination are counted, measuring
    notification → determination publication. Waivers have no Phase 1 clock, so
    they are measured end-to-end rather than to :func:`phase_1_end_date`.
    """
    calendar_days = []
    business_days = []

    for m in filter_waivers(mergers):
        start = m.get('effective_notification_datetime')
        end = m.get('determination_publication_date')
        if not (start and end):
            continue
        cal_days = calculate_calendar_days(start, end)
        if cal_days is not None:
            calendar_days.append(cal_days)
        bus_days = calculate_business_days(start, end)
        if bus_days is not None:
            business_days.append(bus_days)

    return calendar_days, business_days
