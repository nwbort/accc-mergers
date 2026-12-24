"""Upcoming events feed — ``upcoming-events.json``.

Surfaces future consultation deadlines, competition concern notices, and
determination period ends within ``days_ahead`` days. Excludes waivers and
suspended mergers using :func:`static_data.filters.exclude_for_public_output`.
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from scripts.constants import judicial_review, merger_status  # noqa: F401  (merger_status kept for parity)

from ..business_days import add_business_days, subtract_business_days
from ..filters import exclude_for_public_output
from scripts.date_utils import parse_iso_datetime

# The Tribunal sits in Australia, so whether a hearing day has passed is
# judged on the Sydney calendar, not UTC's.
_SYDNEY = ZoneInfo('Australia/Sydney')


def _calendar_day(value) -> date | None:
    """The calendar day an ISO date or datetime string names, or None."""
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _sydney_day(value: datetime) -> date:
    """The Sydney calendar day a parsed ACCC datetime falls on.

    A naive value is taken as already being a local (Sydney) date/time, which
    is how the ACCC's deadline fields are written.
    """
    if value.tzinfo is not None:
        value = value.astimezone(_SYDNEY)
    return value.date()


def generate(mergers: list, days_ahead: int = 60) -> dict:
    """Return the upcoming-events.json payload."""
    # ACCC deadlines are judged on the Sydney calendar day, like the Tribunal
    # and Federal Court entries below. Comparing a naive UTC "now" against the
    # deadline instant dropped a deadline from the feed partway through its own
    # day (a bare "2026-12-24" vanished at 11am Sydney on the 24th) while it
    # was still open.
    sydney_today = datetime.now(_SYDNEY).date()
    sydney_last = sydney_today + timedelta(days=days_ahead)

    def in_window(value: datetime) -> bool:
        return sydney_today <= _sydney_day(value) <= sydney_last

    events = []

    # Skip waivers + suspended assessments and already-determined mergers.
    # Check both determination_publication_date and accc_determination: the
    # ACCC sometimes publishes the determination outcome before the date field
    # is scraped (e.g. an early Phase 2 determination), so relying solely on
    # determination_publication_date can leave stale "due" events on the board.
    candidate_mergers = [
        m for m in exclude_for_public_output(mergers)
        if not m.get('determination_publication_date')
        and not m.get('accc_determination')
    ]

    for m in candidate_mergers:
        merger_id = m['merger_id']
        merger_name = m['merger_name']
        status = m.get('status')
        stage = m.get('stage')
        notification_date = m.get('effective_notification_datetime')

        # Consultation response due
        consultation_due = m.get('consultation_response_due_date')
        if consultation_due:
            try:
                due_date = parse_iso_datetime(consultation_due)
                if due_date is None:
                    raise ValueError("unparseable date")
                if in_window(due_date):
                    events.append({
                        "type": "consultation_due",
                        "event_type_display": "Consultation responses due",
                        "date": consultation_due,
                        "merger_id": merger_id,
                        "merger_name": merger_name,
                        "status": status,
                        "stage": stage,
                        "effective_notification_datetime": notification_date,
                    })
            except (ValueError, AttributeError):
                pass

        # Phase 2 - Notice of competition concerns (issued by business day 25 of Phase 2)
        # Phase 2 BD 1 is derived by subtracting 89 BDs from end_of_determination_period
        # (BD 90 of Phase 2), not from the date the referral notice was issued.
        if stage and merger_status.PHASE_2 in stage:
            notice_already_issued = any(
                'competition concern' in event.get('title', '').lower()
                for event in m.get('events', [])
            )
            phase2_end = m.get('end_of_determination_period')
            if phase2_end and not notice_already_issued:
                try:
                    phase2_end_date = parse_iso_datetime(phase2_end)
                    if phase2_end_date is None:
                        raise ValueError("unparseable date")
                    phase2_end_date = phase2_end_date.replace(tzinfo=None)
                    phase2_start_date = subtract_business_days(phase2_end_date, 90)  # BD 1 of Phase 2
                    notice_date = add_business_days(phase2_start_date, 25)
                    notice_date_str = notice_date.strftime('%Y-%m-%dT12:00:00Z')
                    if in_window(notice_date):
                        events.append({
                            "type": "notice_of_competition_concerns",
                            "event_type_display": "Notice of competition concerns",
                            "date": notice_date_str,
                            "merger_id": merger_id,
                            "merger_name": merger_name,
                            "status": status,
                            "stage": stage,
                            "effective_notification_datetime": notification_date,
                        })
                except (ValueError, AttributeError):
                    pass

        # Public benefit phase milestones, computed by enrichment from the
        # phase's deadline: the ACCC's public benefit assessment (BD 20, only
        # until it is published) and the parties' last day to respond to it or
        # offer a remedy (BD 35).
        for field, event_type, display in (
            ('public_benefit_assessment_date', 'public_benefit_assessment',
             'Public benefit assessment'),
            ('public_benefit_response_date', 'public_benefit_response_due',
             'Public benefit responses due'),
        ):
            milestone = m.get(field)
            parsed = parse_iso_datetime(milestone) if milestone else None
            if parsed is None:
                continue
            if in_window(parsed):
                events.append({
                    "type": event_type,
                    "event_type_display": display,
                    "date": milestone,
                    "merger_id": merger_id,
                    "merger_name": merger_name,
                    "status": status,
                    "stage": stage,
                    "effective_notification_datetime": notification_date,
                })

        # Determination period end
        determination_due = m.get('end_of_determination_period')
        if determination_due:
            try:
                due_date = parse_iso_datetime(determination_due)
                if due_date is None:
                    raise ValueError("unparseable date")
                if in_window(due_date):
                    events.append({
                        "type": "determination_due",
                        "event_type_display": (
                            "Public benefit determination due"
                            if m.get('public_benefit_in_progress') else "Determination due"
                        ),
                        "date": determination_due,
                        "merger_id": merger_id,
                        "merger_name": merger_name,
                        "status": status,
                        "stage": stage,
                        "effective_notification_datetime": notification_date,
                    })
            except (ValueError, AttributeError):
                pass

    # Tribunal hearings. A matter under a *current* Australian Competition
    # Tribunal appeal can have a scheduled hearing start date
    # (data/processed/tribunal_appeals.json → appeal.hearing_date), and, for a
    # hearing that sits over several days, the last scheduled day
    # (appeal.hearing_end_date). These are surfaced regardless of the
    # days_ahead window: a hearing is listed months in advance, is rare, and
    # is worth flagging as soon as it is known. A multi-day hearing stays in
    # the feed until its last day has passed (in Sydney, where it sits), so
    # it reads as ongoing rather than dropping off on its first morning. The
    # matter is already ACCC-determined by this stage, so it is handled
    # separately from the not-yet-determined candidate list above (waivers
    # and suspended assessments are still excluded).
    # A further sitting listed after the hearing (appeal.listings, e.g. the
    # day a reserved decision is handed down) is an event of its own, on its
    # own day, until that day has passed.
    for m in exclude_for_public_output(mergers):
        appeal = m.get('appeal')
        if not appeal or not m.get('under_appeal'):
            continue
        base = {
            "type": "tribunal_hearing",
            "event_type_display": "Tribunal hearing",
            "merger_id": m['merger_id'],
            "merger_name": m['merger_name'],
            "status": m.get('status'),
            "stage": m.get('stage'),
            "effective_notification_datetime": m.get('effective_notification_datetime'),
            "tribunal_number": appeal.get('tribunal_number'),
        }
        start = _calendar_day(appeal.get('hearing_date'))
        if start is not None:
            end = _calendar_day(appeal.get('hearing_end_date'))
            if end is not None and end <= start:
                end = None
            if (end or start) >= sydney_today:
                event = {**base, "date": f"{start.isoformat()}T12:00:00Z"}
                if end is not None:
                    event["end_date"] = f"{end.isoformat()}T12:00:00Z"
                events.append(event)
        for listing in appeal.get('listings') or []:
            day = _calendar_day(listing.get('date'))
            if day is None or day < sydney_today or day == start:
                continue
            event = {**base, "date": f"{day.isoformat()}T12:00:00Z"}
            if listing.get('time'):
                event["time"] = listing['time']
            if listing.get('livestream_url'):
                event["livestream_url"] = listing['livestream_url']
            events.append(event)
        # The last day the Tribunal has to decide (constants.tribunal
        # .decision_due_date). A statutory deadline like the ACCC's own
        # "Determination due", so it keeps to the same days_ahead window.
        due = _calendar_day(appeal.get('decision_due_date'))
        if due is not None and sydney_today <= due <= sydney_today + timedelta(days=days_ahead):
            events.append({
                **base,
                "type": "tribunal_decision_due",
                "event_type_display": "Tribunal decision due",
                "date": f"{due.isoformat()}T12:00:00Z",
            })

    # Federal Court hearings on a live judicial review, read off the court's
    # own listings (data/processed/judicial_reviews.json, scraped from the
    # Commonwealth Courts Portal) rather than entered by hand, and like the
    # tribunal's not limited to the days_ahead window. Only listings someone
    # attends count: the judge's administrative listings in chambers don't
    # (constants.judicial_review.is_hearing, published as ``hearing``).
    for m in exclude_for_public_output(mergers):
        if not m.get('under_judicial_review'):
            continue
        for review in m.get('judicial_reviews') or []:
            if review.get('status') != judicial_review.STATUS_CURRENT:
                continue
            for listing in review.get('listings') or []:
                if not listing.get('hearing'):
                    continue
                day = _calendar_day(listing.get('date'))
                if day is None or day < sydney_today:
                    continue
                events.append({
                    "type": "federal_court_hearing",
                    "event_type_display": "Federal Court hearing",
                    "date": f"{day.isoformat()}T12:00:00Z",
                    "merger_id": m['merger_id'],
                    "merger_name": m['merger_name'],
                    "status": m.get('status'),
                    "stage": m.get('stage'),
                    "effective_notification_datetime": m.get('effective_notification_datetime'),
                    "case_number": review.get('case_number'),
                    "hearing_reason": listing.get('reason'),
                })

    events.sort(key=lambda x: x['date'])

    return {
        "events": events,
        "count": len(events),
        "days_ahead": days_ahead,
    }
