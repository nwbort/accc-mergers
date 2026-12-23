"""Enrich a raw merger record with computed fields.

``enrich_merger`` is called once per merger, up-front, by the orchestrator.
All downstream generators consume the already-enriched objects.
"""

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from scripts import document_versions, stage_determinations
from scripts.constants import judicial_review, merger_status, tribunal
from scripts.cutoff import is_waiver_merger
from scripts.date_utils import parse_iso_datetime
from scripts.normalization import normalize_determination
from scripts.detect.party_matching import build_group_lookups, match_party

from .business_days import add_business_days, subtract_business_days

# Case-insensitive phrases indicating an ACCC approval was subject to
# conditions (a s 87B undertaking, divestiture, etc.), used by
# detect_has_conditions. Not exhaustive; refine as new phrasings are seen.
_CONDITION_PHRASES = (
    'subject to conditions',
    'conditions of approval',
    's 87b',
    'section 87b',
    '87b undertaking',
)


def _collect_determination_text(merger: dict) -> str:
    """Flatten the raw determination string and parsed determination-PDF
    content (table rows, statement of reasons) into one string for phrase
    matching in detect_has_conditions."""
    parts = [merger.get('accc_determination_raw') or '']

    for event in merger.get('events', []):
        # Events like "ACCC accepted s87B undertaking" carry the signal in
        # their title rather than in any parsed PDF content.
        parts.append(str(event.get('title') or ''))

        for row in event.get('determination_table_content') or []:
            if isinstance(row, dict):
                parts.append(str(row.get('item') or ''))
                parts.append(str(row.get('details') or ''))

        for block in event.get('determination_statement_of_reasons') or []:
            if not isinstance(block, dict):
                continue
            parts.append(str(block.get('text') or ''))
            for item in block.get('items') or []:
                if isinstance(item, dict):
                    parts.append(str(item.get('text') or ''))
                else:
                    parts.append(str(item))
            for subs in block.get('sub_items') or []:
                parts.extend(str(sub) for sub in subs or [])

    return '\n'.join(parts)


def detect_has_conditions(merger: dict) -> bool:
    """Detect whether an ACCC approval was granted subject to conditions.

    Matches case-insensitive phrases against the raw (pre-normalisation)
    determination string, event titles (e.g. "ACCC accepted s87B
    undertaking"), and the parsed determination PDF content. Negated
    phrasing such as "no conditions were imposed" is not distinguished from
    a genuine match — a documented limitation rather than a bug.
    """
    text = _collect_determination_text(merger).lower()
    return any(phrase in text for phrase in _CONDITION_PHRASES)


def extract_phase_from_event(event_title: str) -> str | None:
    """Extract phase information from event title."""
    if not event_title:
        return None
    # Public benefit first: its events can name the Phase 2 determination they
    # follow ("... following the Phase 2 determination").
    if merger_status.PUBLIC_BENEFITS.lower() in event_title.lower():
        return merger_status.PUBLIC_BENEFITS
    elif merger_status.PHASE_1 in event_title:
        return merger_status.PHASE_1
    elif merger_status.PHASE_2 in event_title:
        return merger_status.PHASE_2
    elif merger_status.WAIVER in event_title or 'waiver' in event_title:
        return merger_status.WAIVER
    elif 'notified' in event_title:
        return merger_status.PHASE_1  # Notification always starts Phase 1
    return None


def is_phase_2_referral_event(event_title: str) -> bool:
    """Return True if ``event_title`` marks the Phase 1 → Phase 2 transition.

    The ACCC has used several phrasings on the public register:
      - "ACCC decided notification is subject to Phase 2 review" (2025)
      - "Decision to Proceed to a Phase 2 review" (from 2026)
      - "<name> - Phase 2 Notice" (the notice that moves a matter into Phase 2)
    """
    if not event_title:
        return False
    lower = event_title.lower()
    return (
        'subject to phase 2 review' in lower
        or 'proceed to a phase 2' in lower
        or 'proceed to phase 2' in lower
        or 'phase 2 notice' in lower
    )


def reached_phase_2(merger: dict) -> bool:
    """True for an (enriched) matter that has been through a Phase 2 review.

    Not just "the stage says Phase 2": a matter that has moved on to the public
    benefit phase after a Phase 2 determination is still a Phase 2 matter for
    every count and tracker that asks. A public benefit application can also
    follow a conditional Phase 1 clearance, which is why the public benefit
    stage alone doesn't qualify — the Phase 2 referral or determination does.
    """
    return (
        merger_status.stage_phase(merger.get('stage')) == merger_status.PHASE_2
        or bool(merger.get('phase_2_determination'))
        or merger.get('phase_1_determination') == merger_status.REFERRED_TO_PHASE_2
    )


def phase_2_outcome(merger: dict) -> tuple:
    """Return ``(determination, date)`` for a Phase 2 review that has concluded.

    A ceased assessment ends the review without a formal determination, so the
    cessation itself is treated as the outcome (mirroring how stats.py's
    "recent determinations" handles ceased assessments). Returns ``(None, None)``
    while a matter is still in Phase 2. Shared by phase2.json's completed-matter
    cards and stats.json's Phase 2 outcome counts so the two can't drift.
    """
    determination = merger.get('phase_2_determination')
    determination_date = merger.get('phase_2_determination_date')
    if not determination and merger.get('status') == merger_status.ASSESSMENT_CEASED:
        determination = merger_status.ASSESSMENT_CEASED
        determination_date = merger.get('ceased_date')
    return determination, determination_date


def strip_event_status(merger: dict) -> dict:
    """Return a copy of ``merger`` with each event's 'status' key dropped.

    The event-level 'live'/'removed' flag is backend-only: it drives dedup in
    data/processed/mergers.json (detect_duplicates / resolver) and the scraper's
    merge cleanup, but nothing downstream of the source reads it. Keeping it out
    of the generated datasets avoids churning those committed files every time a
    document link drops off the ACCC register. The input merger is left
    unmutated because the same object feeds other outputs.
    """
    events = merger.get('events')
    if not events:
        return merger
    return {
        **merger,
        'events': [
            {k: v for k, v in event.items() if k != 'status'}
            for event in events
        ],
    }


# Fields carried by an enriched merger that no page on the site reads. They
# stay in the full record (the CLI bundle, and the gitignored
# data/output/mergers.json a local run writes for offline analysis) and are
# dropped from the deployed per-merger files by :func:`slim_for_site`.
SITE_UNUSED_MERGER_FIELDS = frozenset({
    'accc_determination_raw',        # normalised into accc_determination
    'page_modified_datetime',        # register bookkeeping
    'quick_code',                    # the ACCC page's "QC 123456" search code
    stage_determinations.FIELD,      # read into the phase_*_determination fields
})

# Fields the site reads but that are empty on all but the rare matter that has
# been through the public benefit phase, so the deployed file carries them only
# when they say something.
SITE_SPARSE_MERGER_FIELDS = frozenset({
    'public_benefits_determination',
    'public_benefits_determination_date',
})

# Party fields the detail page never reads. ``canonical`` (the curated
# related-party group, attached by :func:`link_related_parties`) always equals
# the party's ``party_page`` link whenever both are present, so the deployed
# file keeps only ``party_page``, whose ``curated`` flag carries the one fact
# ``canonical`` added. It stays in the full record (the CLI bundle), and the
# list payload keeps its name for search (outputs/list.py).
SITE_PARTY_FIELDS = ('acquirers', 'targets', 'other_parties')
SITE_UNUSED_PARTY_FIELDS = frozenset({'canonical'})

SITE_UNUSED_EVENT_FIELDS = frozenset({
    'determination_commission_division',
    'phase2_notice_commission_division',
    'phase2_notice_division_checked',
    # Internal history of re-uploads; only the retired copies' served paths
    # are published, as ``retired_url_gh`` (see slim_for_site).
    document_versions.FIELD,
})

# The only determination-table rows the site renders. MergerDetail shows the
# ACCC's reasoning through DeterminationExplanationSection, which scans for a
# row whose label starts with one of these and renders its ``details``; the
# remaining rows (the parties, the acquisition, the determination itself) are
# already on the page as structured fields. The label is whitespace-collapsed
# before matching because it comes out of a PDF with layout newlines in it —
# the same normalisation findExplanationDetails applies in the browser.
RENDERED_DETERMINATION_ROWS = ('explanation for determination', 'reasons for determination')


def _is_rendered_determination_row(row) -> bool:
    if not isinstance(row, dict):
        return False
    item = row.get('item')
    if not isinstance(item, str):
        return False
    return re.sub(r'\s+', ' ', item).strip().lower().startswith(RENDERED_DETERMINATION_ROWS)


def slim_for_site(merger: dict) -> dict:
    """Return a copy of ``merger`` carrying only what the site renders.

    The deployed per-merger file is the merger detail page's payload and
    nothing else — the complete record goes to the CLI bundle
    (``scripts/generate/cli_bundle.py``), which indexes every determination row
    into its full-text search, and to the gitignored ``data/output/mergers.json``
    a local run writes for offline analysis. So the deployed
    copy drops the fields no page reads and, from each event, the
    determination-table rows the page never renders, and from each party its
    ``canonical`` link (duplicated by ``party_page``). Each event's internal
    ``previous_versions`` history is reduced to ``retired_url_gh``, the
    served paths of its deleted duplicate copies, for the PDF redirect, and
    ``previous_dates``, the dates it carried before a re-upload re-dated it,
    so a follower isn't told about it twice. The
    input merger is left unmutated because the same object feeds other
    outputs.
    """
    slim = {
        k: v for k, v in merger.items()
        if k not in SITE_UNUSED_MERGER_FIELDS
        and not (k in SITE_SPARSE_MERGER_FIELDS and not v)
    }

    for field in SITE_PARTY_FIELDS:
        party_list = slim.get(field)
        if isinstance(party_list, list):
            slim[field] = [
                {k: v for k, v in party.items() if k not in SITE_UNUSED_PARTY_FIELDS}
                if isinstance(party, dict) else party
                for party in party_list
            ]

    events = slim.get('events')
    if not events:
        return slim

    slim_events = []
    for event in events:
        slim_event = {k: v for k, v in event.items() if k not in SITE_UNUSED_EVENT_FIELDS}
        # The PDF Pages Function redirects these old links to url_gh, since
        # their byte-identical files are no longer deployed.
        retired = document_versions.retired_url_gh(event)
        if retired:
            slim_event['retired_url_gh'] = retired
        # Follow keys include the date, so a re-dated re-upload needs its old
        # dates to stay recognised as seen (trackedEvents.js, the app).
        earlier = document_versions.previous_dates(event)
        if earlier:
            slim_event['previous_dates'] = earlier
        rows = slim_event.get('determination_table_content')
        if isinstance(rows, list):
            kept = [row for row in rows if _is_rendered_determination_row(row)]
            if kept:
                slim_event['determination_table_content'] = kept
            else:
                del slim_event['determination_table_content']
        slim_events.append(slim_event)
    slim['events'] = slim_events
    return slim


# Stage label applied when we infer Phase 2 from a notice event before the
# ACCC register's own stage field has caught up. Mirrors the value the ACCC
# uses for matters it has already moved into Phase 2.
INFERRED_PHASE_2_STAGE = 'Phase 2 - detailed assessment'


def is_public_benefit_assessment_event(event_title: str) -> bool:
    """Return True if ``event_title`` is the ACCC's public benefit assessment.

    Issued by business day 20 of the public benefit phase — the public benefit
    phase's counterpart to Phase 2's notice of competition concerns.
    """
    lower = (event_title or '').lower()
    return 'public benefit' in lower and 'assessment' in lower and 'application' not in lower


def public_benefit_application_date(m: dict, after: str | None) -> str | None:
    """Date the public benefit application was made, if it has been.

    The register's own "Public benefit application date" field when it has
    one. Otherwise the earliest public benefit event dated after ``after`` (the
    determination the application follows): the register publishes details of
    the application the day after it is made, business day 1 of the phase.
    """
    if m.get('public_benefit_application_date'):
        return m['public_benefit_application_date']
    after_day = (after or '')[:10]
    dates = sorted(
        e['date'] for e in m.get('events', [])
        if e.get('date')
        and extract_phase_from_event(e.get('title', '')) == merger_status.PUBLIC_BENEFITS
        and e['date'][:10] > after_day
    )
    return dates[0] if dates else None


def _set_public_benefit_timetable(
    m: dict, phase_2_det_date: str | None, application_scraped: bool = False
) -> None:
    """Fill in the statutory dates of a public benefit phase still running.

    The register's end-of-determination date can still hold the Phase 2
    deadline when the stage moves on (it did the same at the Phase 1 → Phase 2
    transition, see the referral handling above; MN-65005's Phase 2 deadline
    fell the day after its determination). The application comes within 21
    calendar days of the determination it follows and the phase then runs 50
    business days, so a genuine deadline is well over 45 business days after
    that determination; one short of that can only be the leftover. It is
    replaced with business day 50 counted from business day 1 of the phase —
    the day after the register's application date (``application_scraped``),
    else the day the first application event was published — or dropped if no
    application has appeared yet, since a past deadline on a live matter
    would read as overdue. The register's own date supersedes the derived one
    as soon as it is published, and folds in any extension.

    The two interim milestones are then set from business day 1: the public
    benefit assessment (BD 20, until one appears among the events) and the
    parties' last day to respond or offer a remedy (BD 35). Both are counted
    from the application, not back from the deadline, because an extension
    moves only the deadline: s 51ABZZA(3) fixes the assessment at the 20th
    business day after the application, and s 51ABZZE(4) moves the BD 35
    remedy window only for extensions other than one following a remedy
    offer (MN-65005's 15-day extension left them at 10 Nov and 1 Dec 2026).
    Only with no application date to count from is business day 1 recovered
    from the deadline, the way the Phase 2 notice date is.
    """
    period_end = m.get('end_of_determination_period')
    det_dt = parse_iso_datetime(phase_2_det_date) if phase_2_det_date else None
    stale_before = (
        add_business_days(det_dt.replace(tzinfo=None), 45).strftime('%Y-%m-%d')
        if det_dt else ''
    )
    application = public_benefit_application_date(m, phase_2_det_date)
    first_day = parse_iso_datetime(application) if application else None
    if first_day is not None:
        first_day = first_day.replace(tzinfo=None)
        if application_scraped:
            # The register's field is the day the application was made, day 0;
            # the phase's business day 1 is the day after.
            first_day += timedelta(days=1)
    if not period_end or period_end[:10] < stale_before:
        if first_day is None:
            m['end_of_determination_period'] = None
            return
        end = add_business_days(first_day, merger_status.PUBLIC_BENEFIT_BUSINESS_DAYS)
        m['end_of_determination_period'] = end.strftime('%Y-%m-%dT12:00:00Z')
        m['end_of_determination_period_derived'] = True

    if first_day is None:
        end_dt = parse_iso_datetime(m['end_of_determination_period'])
        if end_dt is None:
            return
        first_day = subtract_business_days(
            end_dt.replace(tzinfo=None), merger_status.PUBLIC_BENEFIT_BUSINESS_DAYS
        )
    if not any(is_public_benefit_assessment_event(e.get('title', '')) for e in m.get('events', [])):
        assessment = add_business_days(first_day, merger_status.PUBLIC_BENEFIT_ASSESSMENT_BD)
        m['public_benefit_assessment_date'] = assessment.strftime('%Y-%m-%dT12:00:00Z')
    response = add_business_days(first_day, merger_status.PUBLIC_BENEFIT_RESPONSE_BD)
    m['public_benefit_response_date'] = response.strftime('%Y-%m-%dT12:00:00Z')


_MATERIALLY_INCOMPLETE_MARKERS = (
    'materially incomplete',
    'not to have an effective notification date',
    'not have an effective notification date',
)


def _materially_incomplete_notice_date(m: dict) -> str | None:
    """The date of the latest s 51ABZ notice on the timeline, if any."""
    dates = [
        event.get('date')
        for event in m.get('events', [])
        if event.get('date') and any(
            marker in (event.get('title') or '').lower()
            for marker in _MATERIALLY_INCOMPLETE_MARKERS
        )
    ]
    return max(dates, default=None)


def is_materially_incomplete(m: dict) -> bool:
    """Is this notification waiting on an effective notification date?

    Under s 51ABZ the ACCC can decide a notification is materially incomplete
    and so taken not to have an effective notification date (MN-30003,
    MN-95001, MN-55046). The register then blanks the effective date, but the
    end of determination period it still shows is the one computed from the
    original lodgement, which no longer means anything: the clock only starts
    once the parties supply what is missing and the ACCC publishes a new
    effective date. Until then the matter is in limbo, and this says so.

    True for an undecided notification with no effective notification date
    whose events include the s 51ABZ notice. Once an effective date appears
    (MN-30003 got one a week later) it is false again; a suspended assessment
    is told by its own status instead.
    """
    if m.get('is_waiver') or m.get('effective_notification_datetime'):
        return False
    if m.get('accc_determination') or m.get('determination_publication_date'):
        return False
    if 'suspended' in (m.get('status') or '').lower():
        return False
    return any(
        marker in (event.get('title') or '').lower()
        for event in m.get('events', [])
        for marker in _MATERIALLY_INCOMPLETE_MARKERS
    )


def assessment_recommenced_date(m: dict) -> str | None:
    """When a notification held materially incomplete got its effective date.

    The other end of :func:`is_materially_incomplete`: once the parties supply
    what was missing (s 51ABY), the ACCC publishes a new effective notification
    date and the assessment runs again from there (MN-30003, MN-95001,
    MN-55046). The effective date is the recommencement's date, so this is it,
    provided it falls on or after the latest s 51ABZ notice - an effective date
    older than the notice is the one the hold set aside, not a new one.
    """
    if m.get('is_waiver'):
        return None
    effective = m.get('effective_notification_datetime')
    held = _materially_incomplete_notice_date(m)
    if not effective or not held:
        return None
    return effective if effective[:10] >= held[:10] else None


def enrich_merger(
    merger: dict,
    commentary: dict = None,
    questionnaire_data: dict = None,
    nocc_data: dict = None,
) -> dict:
    """Add computed fields to a merger (phase determinations, etc.)."""
    m = merger.copy()

    # Normalize the determination
    m['accc_determination'] = normalize_determination(m.get('accc_determination'))

    # Flag approvals granted subject to conditions (e.g. a s 87B undertaking
    # or divestiture) — normalize_determination collapses these to a bare
    # "Approved", so surface the distinction separately.
    m['has_conditions'] = (
        m['accc_determination'] == merger_status.APPROVED and detect_has_conditions(m)
    )

    # Add is_waiver flag
    m['is_waiver'] = is_waiver_merger(merger)

    # Add user commentary if available
    merger_id = m.get('merger_id', '')
    if commentary and merger_id in commentary:
        m['comments'] = commentary[merger_id].get('comments', [])

    # Compute phase-specific determinations based on stage and events
    phase_1_det = None
    phase_1_det_date = None
    phase_2_det = None
    phase_2_det_date = None
    pb_det = None
    pb_det_date = None

    # Check events for Phase 2 review decision (indicates Phase 1 completion)
    phase_2_referral_date = None
    for event in m.get('events', []):
        if is_phase_2_referral_event(event.get('title', '')):
            phase_1_det = merger_status.REFERRED_TO_PHASE_2
            phase_1_det_date = event.get('date')
            phase_2_referral_date = event.get('date')
            break

    # Each phase's determination comes from the per-phase record rather than
    # from the current stage alone: once a matter moves on to the public
    # benefit phase, its Phase 2 determination is no longer the one the stage
    # names (see scripts/stage_determinations.py). A merger with no stage (the
    # key missing, or None when the page had no stage tag) is read as Phase 1,
    # or as a waiver if its ID says it is one.
    default_stage = merger_status.WAIVER if m['is_waiver'] else merger_status.PHASE_1
    records = stage_determinations.resolve(
        m if m.get('stage') else {**m, 'stage': default_stage}
    )
    if merger_status.PHASE_1 in records:
        phase_1_det = records[merger_status.PHASE_1]['determination']
        phase_1_det_date = records[merger_status.PHASE_1]['date']
    if merger_status.PHASE_2 in records:
        phase_2_det = records[merger_status.PHASE_2]['determination']
        phase_2_det_date = records[merger_status.PHASE_2]['date']
    if merger_status.PUBLIC_BENEFITS in records:
        pb_det = records[merger_status.PUBLIC_BENEFITS]['determination']
        pb_det_date = records[merger_status.PUBLIC_BENEFITS]['date']

    # A public benefit application reopens the matter: the ACCC has 50
    # business days to decide it, and until it does the matter is live again,
    # whatever the headline fields still say. So the headline is cleared (the
    # Phase 2 outcome stays in phase_2_determination) and a completed status is
    # read as under assessment, exactly as a matter in Phase 2 carries no
    # determination until its Phase 2 determination lands.
    in_public_benefit_phase = (
        merger_status.is_public_benefit_stage(m.get('stage')) and not pb_det
    )
    if in_public_benefit_phase:
        # Set only when true, like phase_2_inferred: every other matter reads
        # it as absent.
        m['public_benefit_in_progress'] = True
        m['accc_determination'] = None
        m['determination_publication_date'] = None
        if m.get('status') == merger_status.ASSESSMENT_COMPLETED:
            m['status'] = merger_status.UNDER_ASSESSMENT
        # has_conditions describes the determination that stands, which while
        # the application runs is the Phase 2 one.
        m['has_conditions'] = (
            phase_2_det == merger_status.APPROVED and detect_has_conditions(m)
        )

    m['phase_1_determination'] = phase_1_det
    m['phase_1_determination_date'] = phase_1_det_date
    m['phase_2_determination'] = phase_2_det
    m['phase_2_determination_date'] = phase_2_det_date
    m['public_benefits_determination'] = pb_det
    m['public_benefits_determination_date'] = pb_det_date

    # For ceased mergers, find the cessation event and treat it as a determination event.
    if m.get('status') == merger_status.ASSESSMENT_CEASED:
        for event in m.get('events', []):
            if 'ceased' in event.get('title', '').lower():
                m['ceased_date'] = event.get('date')
                event['is_determination_event'] = True
                break

    # Derive the Phase 2 end_of_determination_period after a referral.
    # The register issues the referral notice before refreshing the date
    # field, which meanwhile still holds the superseded Phase 1 deadline
    # (e.g. MN-05013), so the site would keep advertising a determination
    # due date that no longer exists. A genuine Phase 2 period ends ~90
    # business days after the referral while the leftover Phase 1 date sits
    # within days of it, so a period end before BD 45 of Phase 2 can only be
    # the stale Phase 1 date. That stale date pins down the real Phase 2
    # deadline: the Phase 2 clock runs for 90 business days counted from the
    # first business day after the Phase 1 determination was *due* — not
    # from the referral, which may land a few days early (verified against
    # MN-01072/MN-90009/MN-30002, whose published Phase 2 ends all equal
    # BD 90 from the day after their Phase 1 due dates). The derived value
    # is superseded once the register publishes its own Phase 2 date, which
    # also folds in any Phase 2 extensions.
    if phase_2_referral_date and m.get('end_of_determination_period'):
        try:
            referral_dt = parse_iso_datetime(phase_2_referral_date)
            period_end_dt = parse_iso_datetime(m['end_of_determination_period'])
            if referral_dt is not None and period_end_dt is not None:
                referral_dt = referral_dt.replace(tzinfo=None)
                period_end_dt = period_end_dt.replace(tzinfo=None)
                if period_end_dt < add_business_days(referral_dt, 45):
                    # add_business_days treats the first business day on or
                    # after its start as BD 1, so starting from the day after
                    # the Phase 1 due date lands BD 90 of Phase 2.
                    phase_2_end = add_business_days(period_end_dt + timedelta(days=1), 90)
                    m['end_of_determination_period'] = phase_2_end.strftime('%Y-%m-%dT12:00:00Z')
                    m['end_of_determination_period_derived'] = True
        except (ValueError, AttributeError):
            pass

    # Compute competition concerns notice date for Phase 2 mergers
    # The notice is due by BD 25 of Phase 2 (Phase 2 BD 1 = end_of_determination_period - 90 BDs)
    stage = m.get('stage', '')
    phase2_end = m.get('end_of_determination_period')
    notice_already_issued = any(
        'competition concern' in event.get('title', '').lower()
        for event in m.get('events', [])
    )
    if stage and merger_status.PHASE_2 in stage and phase2_end and not notice_already_issued:
        try:
            phase2_end_date = parse_iso_datetime(phase2_end)
            if phase2_end_date is None:
                raise ValueError("unparseable date")
            phase2_end_date = phase2_end_date.replace(tzinfo=None)
            phase2_start_date = subtract_business_days(phase2_end_date, 90)
            notice_date = add_business_days(phase2_start_date, 25)
            m['competition_concerns_notice_date'] = notice_date.strftime('%Y-%m-%dT12:00:00Z')
        except (ValueError, AttributeError):
            pass

    application_scraped = bool(m.get('public_benefit_application_date'))
    if merger_status.is_public_benefit_stage(m.get('stage')):
        # What the application follows: the Phase 2 determination, or a
        # conditional Phase 1 clearance.
        m['public_benefit_application_date'] = public_benefit_application_date(
            m, phase_2_det_date or phase_1_det_date
        )
    if in_public_benefit_phase:
        _set_public_benefit_timetable(
            m, phase_2_det_date or phase_1_det_date, application_scraped
        )

    # Infer Phase 2 when the ACCC register lags behind a Phase 2 notice.
    # The register sometimes issues a Phase 2 notice (or a "subject to / proceed
    # to Phase 2" decision) before updating the matter's stage field, leaving it
    # showing "Phase 1" even though the merger has moved into Phase 2. When that
    # happens, treat the merger as Phase 2 so the site reflects reality.
    #
    # Parties can still drop out before Phase 2 formally begins, so this is only
    # an inference: the pipeline opens a tracking issue whenever it applies (see
    # detect_inferred_phase_2 in extract_mergers.py), which auto-closes once the
    # register's own stage catches up. The override is done last so every
    # stage-dependent computation above uses the genuine ACCC stage.
    # A matter in the public benefit phase has already been through Phase 2 —
    # the application follows a Phase 2 determination — so its stage is not
    # lagging and must not be pulled back to Phase 2.
    if merger_status.stage_phase(m.get('stage')) not in (
        merger_status.PHASE_2, merger_status.PUBLIC_BENEFITS
    ) and any(
        is_phase_2_referral_event(event.get('title', '')) for event in m.get('events', [])
    ):
        m['phase_2_inferred'] = True
        m['stage'] = INFERRED_PHASE_2_STAGE

    if is_materially_incomplete(m):
        # Set only when true: every other matter reads it as absent. The
        # notice's date dates the milestone the posters announce.
        m['materially_incomplete'] = True
        m['materially_incomplete_date'] = _materially_incomplete_notice_date(m)
    else:
        recommenced = assessment_recommenced_date(m)
        if recommenced:
            m['assessment_recommenced_date'] = recommenced

    # Ensure anzsic_codes exists
    if 'anzsic_codes' not in m:
        m['anzsic_codes'] = []

    # Add phase to events
    if 'events' in m:
        for event in m['events']:
            if 'phase' not in event:
                event['phase'] = extract_phase_from_event(event.get('title', ''))

    # Flag whether questionnaire data exists for this merger
    if questionnaire_data and merger_id in questionnaire_data:
        q_data = questionnaire_data[merger_id]
        if q_data.get('questions'):
            m['has_questionnaire'] = True

    # Flag whether a parsed NOCC summary exists for this merger
    if nocc_data and merger_id in nocc_data:
        n_data = nocc_data[merger_id]
        if n_data.get('sections'):
            m['has_nocc'] = True

    return m


def link_similar_mergers(enriched_mergers: list, similar_map: dict) -> int:
    """Attach compact similar_mergers cards to each merger in-place.

    similar_map: {merger_id: [similar_merger_id, ...]}

    Each card carries only what the tile renders (see the "You might be
    interested in" block in MergerDetail.jsx): merger_id, merger_name, the
    names of the first 2 acquirers and targets, and one outcome label —
    accc_determination when the matter is decided, otherwise status. Party
    entries are bare name strings, not the full party dicts: identifiers and
    party_page links are never read here and each card would otherwise repeat
    them for up to 4 parties. Empty fields are omitted entirely.

    Returns the number of mergers that had at least one similar merger linked.
    """
    def _party_names(parties: list) -> list:
        return [p.get('name') for p in parties[:2] if p.get('name')]

    def _make_card(m: dict) -> dict:
        card = {
            'merger_id': m.get('merger_id'),
            'merger_name': m.get('merger_name'),
        }
        acquirers = _party_names(m.get('acquirers') or [])
        if acquirers:
            card['acquirers'] = acquirers
        targets = _party_names(m.get('targets') or [])
        if targets:
            card['targets'] = targets
        # The tile shows the determination when there is one and falls back to
        # the status, so only ever one of the two is worth carrying.
        if m.get('accc_determination'):
            card['accc_determination'] = m['accc_determination']
        elif m.get('status'):
            card['status'] = m['status']
        return card

    card_lookup = {m['merger_id']: _make_card(m) for m in enriched_mergers if m.get('merger_id')}

    linked = 0
    for merger in enriched_mergers:
        mid = merger.get('merger_id', '')
        similar_ids = similar_map.get(mid, [])
        if not similar_ids:
            continue
        # Safety net: never surface the merger's own waiver/notification partner
        # (already shown via the related_merger link).
        related_mid = (merger.get('related_merger') or {}).get('merger_id')
        cards = [
            card_lookup[sid]
            for sid in similar_ids
            if sid in card_lookup and sid != related_mid
        ]
        if cards:
            merger['similar_mergers'] = cards
            linked += 1
    return linked


def link_related_parties(enriched_mergers: list, party_groups: list) -> int:
    """Attach a ``canonical`` link to each party that belongs to a known group.

    ``party_groups`` is the list loaded from ``related_parties.json``. For every
    acquirer / target / other party whose name or ABN matches a group member, a
    ``canonical`` field ``{"id": ..., "name": ...}`` is added to the party dict
    in-place. The frontend turns this into a link to the mergers list filtered by
    the canonical name, and folds the canonical name into the search index so the
    filter surfaces every merger involving the same entity.

    Returns the number of party records that were linked.
    """
    if not party_groups:
        return 0

    by_identifier, by_name = build_group_lookups(party_groups)
    linked = 0
    for merger in enriched_mergers:
        for field in ('acquirers', 'targets', 'other_parties'):
            for party in merger.get(field) or []:
                group = match_party(party, by_identifier, by_name)
                if group:
                    party['canonical'] = {
                        'id': group.get('id'),
                        'name': group.get('canonical_name'),
                    }
                    linked += 1
    return linked


def _normalise_appeal_date(value: str | None) -> str | None:
    """Normalise a tribunal document date to the event datetime format.

    Tribunal dates are recorded as plain ``YYYY-MM-DD``; the merger event
    timeline uses ``YYYY-MM-DDT12:00:00Z``. A bare date is promoted to that
    form so appeal events sort and render alongside ACCC events; anything
    already carrying a time component is left untouched.
    """
    if not value:
        return value
    if len(value) == 10 and value[4] == '-' and value[7] == '-':
        return f"{value}T12:00:00Z"
    return value


def _normalise_appeal_filed_by(value: str | None) -> str:
    """Resolve a tribunal document's "filed by" to a display value.

    Tribunal matter pages leave the "filed by" column blank — or fill it with a
    placeholder dash — for documents the Tribunal itself issues (orders,
    directions, reasons). Those show up scraped as ``None``, an empty string or
    a lone dash. Treat any such value as filed by the Tribunal so the event
    timeline never shows a bare "–".
    """
    text = (value or '').strip()
    if not text or text.strip('-–—') == '':
        return 'Tribunal'
    return text


def _appeal_event(doc: dict, appeal: dict) -> dict:
    """Turn a tribunal appeal document into a merger timeline event."""
    base_description = doc.get('description') or 'Tribunal document'
    description = base_description
    # A hand-added ``comment`` disambiguates otherwise identical tribunal
    # descriptions ("Submissions" twice over) and is shown in parentheses,
    # e.g. "Directions (re application under s100S)". The scraper never
    # writes the key, so it survives re-scrapes (scrape_tribunal._apply_scraped).
    comment = (doc.get('comment') or '').strip()
    if comment:
        description = f"{description} ({comment})"
    return {
        'date': _normalise_appeal_date(doc.get('date')),
        'title': description,
        'display_title': f"Tribunal appeal – {description}",
        # The title as it reads without the comment. Comments are added by
        # hand, usually after followers have already been told about the
        # document, so anything that identifies an event across runs (the
        # tracked-merger notification key, the RSS entry id) keys on this
        # rather than on the display title, or adding a comment would
        # announce the same document a second time.
        'appeal_base_title': f"Tribunal appeal – {base_description}",
        'url': doc.get('url'),
        'url_gh': doc.get('url_gh'),
        # Flags the event as originating from the tribunal appeal rather than
        # the ACCC register, so the frontend can style/label it distinctly.
        'is_appeal': True,
        'appeal_filed_by': _normalise_appeal_filed_by(doc.get('filed_by')),
        'appeal_confidentiality': doc.get('confidentiality'),
        'tribunal_number': appeal.get('tribunal_number'),
        'phase': None,
    }


def _withdrawal_event(appeal: dict) -> dict | None:
    """The timeline event for an appeal withdrawn before a decision, or None.

    Made from the hand-entered record, since the Tribunal need not publish a
    document for it. The appellant is in the title because each matter can be
    withdrawn on its own, and followers' alerts are keyed by the title.
    """
    if (tribunal.is_current_appeal(appeal)
            or appeal.get('outcome') != tribunal.OUTCOME_WITHDRAWN
            or not appeal.get('concluded_date')):
        return None
    appellant = appeal.get('appellant')
    title = f"Appeal withdrawn by {appellant}" if appellant else 'Appeal withdrawn'
    return {
        'date': _normalise_appeal_date(appeal['concluded_date']),
        'title': title,
        'display_title': title,
        'appeal_base_title': title,
        'url': None,
        'url_gh': None,
        'is_appeal': True,
        'tribunal_number': appeal.get('tribunal_number'),
        'phase': None,
    }


def _appeal_record(appeal: dict, determination_date: str | None = None) -> dict:
    """One tribunal matter as published on a merger's ``appeals`` list."""
    return {
        'tribunal_number': appeal.get('tribunal_number'),
        'tribunal_url': appeal.get('tribunal_url'),
        'appeal_type': appeal.get('appeal_type'),
        'appellant': appeal.get('appellant'),
        'status': appeal.get('status', tribunal.DEFAULT_APPEAL_STATUS),
        'outcome': appeal.get('outcome'),
        # The ACCC-style determination that stands once the appeal is
        # decided — the same as the ACCC's when affirmed, the opposite when
        # set aside. Stored explicitly (never derived) and used to render an
        # appeal-aware status badge, e.g. "Approved · on appeal".
        'effective_determination': appeal.get('effective_determination'),
        # Whether the determination that stands carries conditions, when the
        # Tribunal decided that itself (true/false); ``None`` leaves the ACCC's
        # ``has_conditions`` to speak. Only matters where the Tribunal changed
        # the conditions: a conditional clearance varied to an unconditional
        # one, or a refusal set aside for a conditional clearance.
        'effective_has_conditions': appeal.get('effective_has_conditions'),
        'filed_date': appeal.get('filed_date'),
        # Scheduled tribunal hearing start date (bare 'YYYY-MM-DD', optional).
        # Surfaced as a future "Tribunal hearing" event while the appeal is
        # current — see static_data.outputs.upcoming_events and the frontend
        # TrackingContext.
        'hearing_date': appeal.get('hearing_date'),
        # Last scheduled day of a hearing that runs over several days
        # (optional). With it the hearing is one event spanning the range,
        # still "upcoming" — in fact ongoing — until that day has passed.
        'hearing_end_date': appeal.get('hearing_end_date'),
        # Further single-day sittings listed after the hearing proper, such
        # as the day a reserved decision is handed down (optional, hand-
        # entered): ``[{date, time?, livestream_url?}]``, ``date`` a bare
        # 'YYYY-MM-DD' and ``time`` 24-hour Sydney time ('14:15'). Each is
        # its own "Tribunal hearing" upcoming event, leaving ``hearing_date``
        # to name the hearing itself.
        'listings': _appeal_listings([appeal]),
        # Last day the Tribunal has to decide, worked out from the Act, and
        # the extension already counted in it (constants.tribunal).
        'decision_due_date': tribunal.decision_due_date(appeal, determination_date),
        'extension_days': appeal.get('extension_days'),
        'concluded_date': appeal.get('concluded_date'),
        'documents': appeal.get('documents', []),
    }


def _appeal_listings(records: list[dict]) -> list[dict]:
    """The dated ``listings`` of ``records``, in order, one per day and time."""
    listings = {}
    for record in records:
        for listing in record.get('listings') or []:
            if not listing.get('date'):
                continue
            key = (str(listing['date'])[:10], listing.get('time') or '')
            listings.setdefault(key, {
                'date': key[0],
                'time': listing.get('time'),
                'livestream_url': listing.get('livestream_url'),
            })
    return [listings[key] for key in sorted(listings)]


def _join_names(names: list) -> str | None:
    """``['A', 'B', 'C']`` → ``'A, B and C'``, dropping blanks and repeats."""
    unique = list(dict.fromkeys(n for n in names if n))
    if not unique:
        return None
    if len(unique) == 1:
        return unique[0]
    return f"{', '.join(unique[:-1])} and {unique[-1]}"


def _deciding_appeal(concluded: list[dict]) -> dict:
    """The concluded matter whose outcome speaks for the merger.

    Applications against the same decision are normally heard together, so
    their outcomes agree. Where they don't, a withdrawal says nothing about
    the decision itself: the latest matter the Tribunal actually decided
    wins, and only when every one was withdrawn does a withdrawal stand.
    """
    by_date = sorted(concluded, key=lambda a: a.get('concluded_date') or '')
    decided = [a for a in by_date if a.get('outcome') != tribunal.OUTCOME_WITHDRAWN]
    return (decided or by_date)[-1]


def summarise_appeals(records: list[dict]) -> dict:
    """The merger-level ``appeal`` summary of its tribunal matters.

    Everything that treats the appeal as a fact about the merger — the status
    badge, "under appeal", the digest and email rows, the dashboard card, the
    upcoming hearing — reads this, so it keeps the single-record shape those
    readers were written against. With one matter it *is* that matter's
    record, minus the documents (which live on ``appeals``). With several:

      * the merger is under appeal while any matter is current, and only once
        all have concluded does it take an outcome (see :func:`_deciding_appeal`)
        and the last ``concluded_date``;
      * ``filed_date`` is the first lodgement, ``hearing_date`` the earliest
        hearing among the matters still current (or among all, once none is),
        and ``hearing_end_date`` the last day of that same hearing;
      * ``decision_due_date`` is the last of those same matters' statutory
        deadlines, with that matter's ``extension_days``;
      * ``listings`` are every further sitting of those same matters, joined
        and in date order;
      * ``appellant`` and ``tribunal_number`` list every matter's, joined
        ("IAG and RACWA"); ``tribunal_url`` and ``appeal_type`` are the first
        matter's, since each names a single thing.
    """
    first = records[0]
    current = [a for a in records if a['status'] != tribunal.APPEAL_STATUS_CONCLUDED]
    concluded = [a for a in records if a['status'] == tribunal.APPEAL_STATUS_CONCLUDED]
    deciding = None if current else _deciding_appeal(concluded)

    filed_dates = [a['filed_date'] for a in records if a.get('filed_date')]
    hearings = [a['hearing_date'] for a in (current or records) if a.get('hearing_date')]
    hearing_date = min(hearings) if hearings else None
    # Matters heard together share a start; their run ends with the longest.
    hearing_ends = [
        a['hearing_end_date'] for a in (current or records)
        if a.get('hearing_date') == hearing_date and a.get('hearing_end_date')
    ]
    # The matters are decided together, so the last deadline is the merger's.
    latest_due = max(
        (a for a in (current or records) if a.get('decision_due_date')),
        key=lambda a: a['decision_due_date'], default={},
    )
    concluded_dates = [a['concluded_date'] for a in concluded if a.get('concluded_date')]

    return {
        'tribunal_number': _join_names([a.get('tribunal_number') for a in records]),
        'tribunal_url': first.get('tribunal_url'),
        'appeal_type': first.get('appeal_type'),
        'appellant': _join_names([a.get('appellant') for a in records]),
        'status': (
            tribunal.APPEAL_STATUS_CURRENT if current else tribunal.APPEAL_STATUS_CONCLUDED
        ),
        'outcome': deciding.get('outcome') if deciding else None,
        'effective_determination': (
            deciding.get('effective_determination') if deciding else None
        ),
        'effective_has_conditions': (
            deciding.get('effective_has_conditions') if deciding else None
        ),
        'filed_date': min(filed_dates) if filed_dates else None,
        'hearing_date': hearing_date,
        'hearing_end_date': max(hearing_ends) if hearing_date and hearing_ends else None,
        'listings': _appeal_listings(current or records),
        'decision_due_date': latest_due.get('decision_due_date'),
        'extension_days': latest_due.get('extension_days'),
        'concluded_date': (
            max(concluded_dates) if deciding and concluded_dates else None
        ),
    }


_TRIBUNAL_NUMBER_RE = re.compile(r'^(?P<prefix>.*?)\s*(?P<n>\d+) of (?P<year>\d{4})$')


def _join_tribunal_numbers(numbers: list) -> str | None:
    """``['ACT 3 of 2026', 'ACT 4 of 2026']`` → ``'ACT 3 & 4 of 2026'``.

    Numbers that don't share a prefix and year are joined whole with ``&``.
    """
    unique = list(dict.fromkeys(n for n in numbers if n))
    if len(unique) <= 1:
        return unique[0] if unique else None
    parts = [_TRIBUNAL_NUMBER_RE.match(n) for n in unique]
    if all(parts) and len({(m['prefix'], m['year']) for m in parts}) == 1:
        nums = [m['n'] for m in parts]
        joined = f"{', '.join(nums[:-1])} & {nums[-1]}"
        return f"{parts[0]['prefix']} {joined} of {parts[0]['year']}"
    return ' & '.join(unique)


def _merge_shared_appeal_events(events: list[dict]) -> list[dict]:
    """Collapse one document filed in several tribunal matters into one event.

    When applications against the same decision are case-managed together the
    Tribunal makes a single order in all of them and lists the same document
    on each matter's page ([2026] ACompT 3 in ACT 3 and ACT 4 of 2026). That is
    one event, so it is shown once, tagged with every matter it was filed in.
    Only the identical document (same url, same date) is merged: the same kind
    of filing made separately in each matter (the ACCC's notice of address for
    service, say) has its own url and stays a separate event. The first
    matter's event is kept, so its RSS id and notification key don't move.
    """
    merged: list[dict] = []
    by_key: dict[tuple, dict] = {}
    for event in events:
        key = (event.get('date'), event.get('url') or event.get('url_gh'))
        if key[1] is None:
            merged.append(event)
            continue
        kept = by_key.get(key)
        if kept is None:
            by_key[key] = event
            event['_tribunal_numbers'] = [event.get('tribunal_number')]
            merged.append(event)
        else:
            kept['_tribunal_numbers'].append(event.get('tribunal_number'))
    for event in merged:
        numbers = event.pop('_tribunal_numbers', None)
        if numbers is not None:
            event['tribunal_number'] = _join_tribunal_numbers(numbers)
    return merged


def link_tribunal_appeals(enriched_mergers: list, appeals: dict) -> int:
    """Attach Australian Competition Tribunal appeal data to mergers in-place.

    ``appeals`` is keyed by merger_id, each entry the list of tribunal matters
    filed against that merger's decision (see
    :func:`constants.tribunal.appeal_records`; a single record still counts as
    one). There is usually one, but each applicant can lodge its own — the
    acquirer and the target each did for MN-65005. For every merger with an
    entry:

      * ``appeals`` holds one full record per tribunal matter (tribunal number,
        tribunal URL, appeal type, appellant, lifecycle status, outcome, filed
        and hearing dates, documents), oldest filing first, so each matter's
        link and filings stay visible on the detail page even after it has
        finished;
      * ``appeal`` is the merger-level summary of those matters
        (:func:`summarise_appeals`) — what the badges, digest, dashboard and
        upcoming events read;
      * ``under_appeal`` is set to ``True`` only while some matter is *current*
        (see :func:`constants.tribunal.is_current_appeal`) — a concluded or
        withdrawn appeal leaves an appeal record but is not "under appeal", so
        the badge does not linger. This flag is propagated to the
        list/phase2/timeline outputs; and
      * each matter's documents are folded into the merger's event timeline so
        the filings surface alongside ACCC events, as is a withdrawal
        (:func:`_withdrawal_event`), which followers are alerted to.

    The ACCC-scraped ``status`` / ``accc_determination`` fields are left
    untouched — the appeal is layered on top rather than replacing the
    underlying outcome. Returns the number of mergers linked.
    """
    if not appeals:
        return 0

    linked = 0
    for merger in enriched_mergers:
        mid = merger.get('merger_id', '')
        raw_records = tribunal.appeal_records(appeals.get(mid))
        if not raw_records:
            continue

        # Oldest filing first; a record without a filed_date keeps its place
        # in the file after the dated ones (sorted() is stable).
        raw_records = sorted(
            raw_records, key=lambda a: (a.get('filed_date') is None, a.get('filed_date') or '')
        )
        records = [
            _appeal_record(a, merger.get('determination_publication_date'))
            for a in raw_records
        ]

        merger['under_appeal'] = any(tribunal.is_current_appeal(a) for a in records)
        merger['appeals'] = records
        merger['appeal'] = summarise_appeals(records)

        appeal_events = _merge_shared_appeal_events([
            _appeal_event(doc, record)
            for record in records
            for doc in record['documents']
        ])
        appeal_events += [
            event for record in records if (event := _withdrawal_event(record))
        ]
        if appeal_events:
            merger['events'] = list(merger.get('events') or []) + appeal_events

        linked += 1
    return linked


def _foi_event(doc: dict, disclosure: dict, merger_id: str) -> dict:
    """Turn one document released under FOI into a merger timeline event."""
    reference = disclosure.get('reference')
    title = doc.get('display_title') or doc.get('file') or 'FOI document'
    file_name = doc.get('file')
    return {
        # Dated the day the ACCC published the release on its disclosure log,
        # not the day the document was written, since that is when it became
        # public and so when it is news on the timeline.
        'date': _normalise_appeal_date(disclosure.get('published_date')),
        'title': title,
        'display_title': f"FOI release – {title}",
        'url': doc.get('url'),
        'url_gh': f"/mergers/{merger_id}/{file_name}" if file_name else None,
        # Flags the event as released under FOI rather than published on the
        # register, so the frontend can group a release's documents together.
        'is_foi': True,
        'foi_reference': reference,
        'foi_url': disclosure.get('url'),
        'foi_document_number': doc.get('document'),
        'phase': None,
    }


def link_foi_disclosures(enriched_mergers: list, disclosures: dict) -> int:
    """Fold documents released under FOI into each merger's timeline in-place.

    ``disclosures`` is keyed by merger_id (``data/processed/foi_disclosures.json``),
    each a list of FOI requests. Every released document becomes an event
    (``is_foi``) dated the day its release was published on the ACCC's
    disclosure log, and the merger gets ``foi_disclosures``: one entry per
    request with its reference, log URL and published date. Returns the
    number of mergers linked.
    """
    if not disclosures:
        return 0

    linked = 0
    for merger in enriched_mergers:
        mid = merger.get('merger_id', '')
        records = disclosures.get(mid)
        if not records:
            continue
        events = [
            _foi_event(doc, record, mid)
            for record in records
            for doc in record.get('documents') or []
        ]
        merger['foi_disclosures'] = [
            {
                'reference': record.get('reference'),
                'description': record.get('description'),
                'url': record.get('url'),
                'published_date': record.get('published_date'),
                'document_count': len(record.get('documents') or []),
            }
            for record in records
        ]
        if events:
            merger['events'] = list(merger.get('events') or []) + events
        linked += 1
    return linked


# Federal Court review events are labelled with this prefix on the timeline,
# as tribunal ones are with "Tribunal appeal –".
JUDICIAL_REVIEW_EVENT_PREFIX = 'Federal Court'

# Timeline events and the detail page carry this as ``review_forum`` on
# Federal Court events, so they can be told apart from tribunal ones (which
# share ``is_appeal``, and with it the collapsed runs and the link-based
# notification keys).
REVIEW_FORUM_FEDERAL_COURT = 'federal_court'

# "Today" for which listings have happened: the court sits in Australian time,
# so a server-local date would run a day out (as in outputs/analysis.py).
_SYDNEY = ZoneInfo('Australia/Sydney')


def _judicial_review_event(
    review: dict, title: str, date: str | None, filed_by: str | None = None,
    url: str | None = None, url_gh: str | None = None, outcome: str | None = None,
) -> dict:
    """One timeline event from a Federal Court file.

    ``filed_by`` is set only for a document filed; orders, judgments and
    listings carry the listing's ``outcome`` instead ("Adjourned - For review
    of progress"), never the judge.
    """
    display_title = f"{JUDICIAL_REVIEW_EVENT_PREFIX} – {title}"
    return {
        'date': _normalise_appeal_date(date),
        'title': title,
        'display_title': display_title,
        # What the RSS id and the follow notifications key on (see
        # _appeal_event); there is no hand comment here to keep it apart from.
        'appeal_base_title': display_title,
        'url': url,
        'url_gh': url_gh,
        'is_appeal': True,
        'review_forum': REVIEW_FORUM_FEDERAL_COURT,
        'appeal_filed_by': (filed_by or '').strip() or None,
        'court_outcome': (outcome or '').strip() or None,
        'case_number': review.get('case_number'),
        'phase': None,
    }


def _judicial_review_events(review: dict, today: date | None = None) -> list[dict]:
    """Everything that has happened on a Federal Court file, as timeline
    events: each document filed, and each court listing up to ``today``.

    Documents filed are a register only (the public can't download them), so
    those events carry no link. A listing that made orders or delivered a
    judgment is told by those documents, one event each with its link and the
    listing's outcome; orders are titled by the listing they were made at,
    except at a judgment listing, where the judgment beside them already says
    so. Any other listing is an event of its own, titled by its reason
    ("Administrative Listing"). Listings still to come are left to the
    upcoming events (outputs.upcoming_events).
    """
    today = (today or datetime.now(_SYDNEY).date()).isoformat()
    events = []
    for app in (review.get('portal') or {}).get('applications') or []:
        for doc in app.get('documents') or []:
            events.append(_judicial_review_event(
                review, doc.get('title') or 'Document filed', doc.get('date'),
                filed_by=doc.get('filed_by'), url=doc.get('url'),
            ))
        for listing in app.get('events') or []:
            if not listing.get('date') or listing['date'] > today:
                continue
            reason = (listing.get('reason') or '').strip()
            outcome = listing.get('outcome')
            orders = listing.get('orders') or []
            judgments = listing.get('judgments') or []
            if not orders and not judgments:
                events.append(_judicial_review_event(
                    review, reason or 'Court listing', listing['date'], outcome=outcome,
                ))
                continue
            named = reason and reason.lower() != 'judgment'
            for order in orders:
                events.append(_judicial_review_event(
                    review, f"Orders ({reason})" if named else 'Orders', listing['date'],
                    url=order.get('url'), url_gh=order.get('url_gh'), outcome=outcome,
                ))
            for judgment in judgments:
                citation = judgment.get('citation')
                events.append(_judicial_review_event(
                    review, f"Judgment {citation}" if citation else 'Judgment', listing['date'],
                    url=judgment.get('url'), url_gh=judgment.get('url_gh'), outcome=outcome,
                ))
    return events


def _judicial_review_listing(listing: dict) -> dict:
    """A court listing as published, for the next hearing and the upcoming
    events: no portal ids or judge, and flagged as a hearing or not so the
    site needn't know the administrative listing rule. Its orders and
    judgments are on the timeline instead."""
    return {
        'date': listing.get('date'),
        'time': listing.get('time') or None,
        'reason': listing.get('reason') or None,
        'location': listing.get('location') or None,
        'outcome': listing.get('outcome') or None,
        'hearing': judicial_review.is_hearing(listing),
    }


def _judicial_review_record(review: dict) -> dict:
    """One Federal Court file as published on a merger's ``judicial_reviews``.

    The portal's parties (and their lawyers' contact details) are kept in
    judicial_reviews.json but not published.
    """
    file = (review.get('portal') or {}).get('file') or {}
    return {
        'case_number': review.get('case_number') or file.get('number'),
        'case_url': review.get('case_url') or file.get('url'),
        'applicant': review.get('applicant'),
        'filed_date': review.get('filed_date') or file.get('filing_date'),
        'status': judicial_review.status(review),
        'outcome': judicial_review.outcome(review),
        'concluded_date': judicial_review.concluded_date(review),
        'court': file.get('court'),
        'listings': [_judicial_review_listing(e) for e in judicial_review.listings(review)],
    }


def summarise_judicial_reviews(records: list[dict]) -> dict:
    """The merger-level ``judicial_review`` summary of its Federal Court files.

    Keeps the original single-record shape (applicant, filed date, case
    number, case URL) for everything that reads one review per merger, as
    ``appeal`` does for tribunal matters: applicants and case numbers joined,
    the earliest filing date, and current while any file is.
    """
    current = [r for r in records if r['status'] == judicial_review.STATUS_CURRENT]
    concluded = sorted(
        (r for r in records if r['status'] == judicial_review.STATUS_CONCLUDED),
        key=lambda r: r.get('concluded_date') or '',
    )
    filed = sorted(r['filed_date'] for r in records if r.get('filed_date'))
    last = concluded[-1] if concluded and not current else None
    return {
        'applicant': _join_names([r.get('applicant') for r in records]),
        'filed_date': filed[0] if filed else None,
        'case_number': _join_names([r.get('case_number') for r in records]),
        'case_url': records[0].get('case_url'),
        'status': judicial_review.STATUS_CURRENT if current else judicial_review.STATUS_CONCLUDED,
        'outcome': last.get('outcome') if last else None,
        'concluded_date': last.get('concluded_date') if last else None,
    }


def link_judicial_reviews(
    enriched_mergers: list, judicial_reviews: dict, today: date | None = None
) -> int:
    """Attach Federal Court judicial review data to mergers in-place.

    ``judicial_reviews`` is keyed by merger_id, each entry the list of Federal
    Court files against that merger (see
    :func:`constants.judicial_review.review_records`). For every merger with
    one:

      * ``judicial_reviews`` holds one record per file (see
        :func:`_judicial_review_record`), its status and outcome read off the
        portal unless set by hand;
      * ``judicial_review`` is the merger-level summary
        (:func:`summarise_judicial_reviews`);
      * ``under_judicial_review`` is True while any file is current, the
        judicial review twin of ``under_appeal``; and
      * every document filed, order, judgment and past court listing is
        appended to ``events`` (see :func:`_judicial_review_events`), flagged
        ``is_appeal`` (so it collapses with the tribunal's documents and is
        keyed the same way) and ``review_forum: 'federal_court'``.

    The ACCC-scraped status and determination are never touched. Returns the
    number of mergers linked.
    """
    if not judicial_reviews:
        return 0

    linked = 0
    for merger in enriched_mergers:
        mid = merger.get('merger_id', '')
        raw_records = judicial_review.review_records(judicial_reviews.get(mid))
        if not raw_records:
            continue

        raw_records = sorted(
            raw_records, key=lambda r: (r.get('filed_date') is None, r.get('filed_date') or '')
        )
        records = [_judicial_review_record(r) for r in raw_records]
        merger['judicial_reviews'] = records
        merger['judicial_review'] = summarise_judicial_reviews(records)
        merger['under_judicial_review'] = any(
            r['status'] == judicial_review.STATUS_CURRENT for r in records
        )

        review_events = [e for r in raw_records for e in _judicial_review_events(r, today)]
        if review_events:
            merger['events'] = list(merger.get('events') or []) + review_events

        linked += 1
    return linked


def link_related_mergers(enriched_mergers: list, related_mergers: dict) -> int:
    """Attach ``related_merger`` entries to each merger in-place, with resolved names.

    Returns the number of mergers that had a relationship linked.
    """
    name_lookup = {m['merger_id']: m['merger_name'] for m in enriched_mergers if m.get('merger_id')}
    linked = 0
    for m in enriched_mergers:
        mid = m.get('merger_id', '')
        if mid in related_mergers:
            related = related_mergers[mid]
            m['related_merger'] = {
                'merger_id': related['merger_id'],
                'relationship': related['relationship'],
                'merger_name': name_lookup.get(related['merger_id'], ''),
            }
            # Hand-written link text for this side (the pair's from_label /
            # to_label), shown on the detail page in place of the generic
            # wording for the relationship.
            if related.get('label'):
                m['related_merger']['label'] = related['label']
            linked += 1
    return linked
