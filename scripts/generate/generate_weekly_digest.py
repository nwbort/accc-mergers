#!/usr/bin/env python3
"""
Generate a weekly digest of ACCC merger activity.

This script creates a summary showing:
- New deals notified (but not yet determined) in the last week
- Deals cleared in the last week
- Deals referred to phase 2 in the last week
- Deals declined/not approved in the last week
- Deals appealed to the Australian Competition Tribunal in the last week
- Deals whose tribunal appeal concluded in the last week
- Ongoing phase 1 deals
- Ongoing phase 2 deals
- Deals currently under appeal at the Australian Competition Tribunal

To account for the discrepancy between when a decision is "made" and when it
appears on the ACCC's acquisitions register (a decision dated Friday often
doesn't appear on the site until the following Monday afternoon, after the
Sunday-morning digest has already been generated), the three time-scoped
buckets are built from a two-week window and then deduplicated against the
previous week's digest. Anything that was already surfaced last week is
removed; anything newly-visible in the last two weeks is included.

The "previous week's digest" is loaded from a dated archive snapshot written
by the last scheduled run, falling back to the current digest.json only when
the archive is unavailable. That isolation means a mid-week manual re-run of
this script won't spoil the dedup baseline for next week's scheduled run.

A digest covers everything since the last one that was emailed, not just
the latest week. Each production send is recorded in
data/digest-archive/sent.json (``--record-sent``, run by
send-weekly-email.yml), and when the last one sent ended before this week
began, the period reaches back to the Monday after it: the first digest after
the summer shutdown (23 Dec - 10 Jan, during which none is sent) covers the
whole break, whichever week it goes out in, with no dates to maintain. The
same goes for any other week that goes unsent. Dedup is then against the
digest that was sent, rather than an unsent one generated in between.

Outputs:
- digest.json in the frontend public data directory (the live digest)
- data/digest-archive/digest-<YYYY-MM-DD>.json (dated snapshot, keyed by the
  Monday of the period it covers; a catch-up period keeps the same Monday
  week after week, so its snapshot is rewritten until one is sent)
"""

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Dict, Any, Optional, Set
from scripts.constants import merger_status, tribunal
from scripts.date_utils import parse_iso_datetime
from scripts.merger_filters import filter_active, load_mergers
from scripts.generate.static_data.enrichment import enrich_merger, link_tribunal_appeals
from scripts.generate.static_data.loaders import load_tribunal_appeals
from scripts.paths import REPO_ROOT


OUTPUT_PATH = (
    REPO_ROOT
    / 'frontend' / 'public' / 'data' / 'digest.json'
)

# Dated snapshots of each week's digest. Reading last week's snapshot from
# here (rather than the current digest.json) means that an ad-hoc mid-week
# re-run — for example, to pick up a decision that only appeared on the
# ACCC register after Sunday's scheduled run — won't corrupt the dedup
# baseline for the next scheduled run.
DIGEST_ARCHIVE_DIR = REPO_ROOT / 'data' / 'digest-archive'

# The digests that actually went out, one entry per production send:
# {"period_start", "period_end", "sent_at"}. Appended by send-weekly-email.yml
# (record_sent below). A digest covers everything since the last one sent, so
# a week or a whole holiday that goes unsent is caught up on by the next send
# (see digest_period).
SENT_LOG_PATH = DIGEST_ARCHIVE_DIR / 'sent.json'

# How far back a catch-up digest may reach. Past this the last send is taken
# to be stale (the log stopped being kept, say) and the digest is one week, as
# if nothing had been recorded. The summer shutdown is three weeks; the first
# digest after it covers at most four or five.
MAX_CATCH_UP_WEEKS = 8

# How far back to look for items that should appear in this digest.
# Two weeks means: the prior Mon-Sun week plus the current Mon-Sun week.
# Items from the prior week that already appeared in last week's digest are
# deduplicated out.
LOOKBACK_WEEKS = 2


def get_last_week_range() -> tuple[datetime, datetime]:
    """
    Get the Monday-Sunday date range for the most recent completed week in Australian time.

    Returns:
        tuple: (period_start, period_end) where:
            - period_start is Monday 00:00:00 AEST/AEDT
            - period_end is Sunday 23:59:59.999999 AEST/AEDT
    """
    sydney_tz = ZoneInfo('Australia/Sydney')
    now_sydney = datetime.now(sydney_tz)

    # Calculate days since last Monday
    # Monday = 0, Sunday = 6
    days_since_monday = now_sydney.weekday()

    # If it's currently Sunday (weekday = 6) and after midnight,
    # we want the current week (this Monday to today)
    # Otherwise, we want the previous complete week
    if now_sydney.weekday() == 6:  # Sunday
        # Current week: this Monday to this Sunday
        days_to_subtract = days_since_monday
    else:
        # Previous complete week: last Monday to last Sunday
        days_to_subtract = days_since_monday + 7

    # Calculate Monday at 00:00:00
    monday = (now_sydney - timedelta(days=days_to_subtract)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    # Calculate Sunday at 23:59:59.999999
    sunday = monday + timedelta(days=6, hours=23, minutes=59, seconds=59, microseconds=999999)

    return monday, sunday


def load_sent_log(path: Optional[Path] = None) -> list:
    """The production sends recorded so far, oldest first; [] if none."""
    if path is None:
        path = SENT_LOG_PATH
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (json.JSONDecodeError, OSError):
        return []
    sends = data.get('sent') if isinstance(data, dict) else None
    return [e for e in sends or [] if isinstance(e, dict) and e.get('period_start') and e.get('period_end')]


def last_sent_before(sent_log: list, week_start: datetime) -> Optional[Dict[str, Any]]:
    """The latest send whose period ended before this week began.

    A send of this week's own digest (a re-run after sending) is not "the
    last one": the period is still measured from the one before it, so a
    re-run reproduces the digest that went out.
    """
    earlier = [
        e for e in sent_log
        if datetime.fromisoformat(e['period_end']) < week_start
    ]
    return max(earlier, key=lambda e: e['period_end'], default=None)


def digest_period(
    sent_log: list,
    week: Optional[tuple[datetime, datetime]] = None,
) -> tuple[datetime, datetime, Optional[Dict[str, Any]]]:
    """The period this digest covers, and the send it follows on from.

    Ordinarily the latest Monday-Sunday week. If the last digest sent ended
    before that week began (a week went unsent, or the summer shutdown), the
    period starts the Monday after it instead, so the next send catches up on
    everything readers haven't had. Within MAX_CATCH_UP_WEEKS only; with no
    usable send on record it is the week alone.
    """
    week_start, week_end = week or get_last_week_range()
    last = last_sent_before(sent_log, week_start)
    if last is None:
        return week_start, week_end, None
    sydney_tz = ZoneInfo('Australia/Sydney')
    after = datetime.fromisoformat(last['period_end']).astimezone(sydney_tz)
    start = (after + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    if start > week_start or week_start - start > timedelta(weeks=MAX_CATCH_UP_WEEKS):
        return week_start, week_end, None
    return start, week_end, last


def record_sent(digest: Dict[str, Any], path: Optional[Path] = None, sent_at: Optional[datetime] = None) -> bool:
    """Append a production send of ``digest`` to the sent log.

    Returns False (and changes nothing) if that period is already recorded,
    so a re-run of the send job doesn't log it twice.
    """
    if path is None:
        path = SENT_LOG_PATH
    sends = load_sent_log(path)
    key = (digest['period_start'], digest['period_end'])
    if any((e['period_start'], e['period_end']) == key for e in sends):
        return False
    sent_at = sent_at or datetime.now(ZoneInfo('Australia/Sydney'))
    sends.append({
        'period_start': digest['period_start'],
        'period_end': digest['period_end'],
        'sent_at': sent_at.isoformat(timespec='seconds'),
    })
    _write_json(path, {'sent': sends})
    return True


def is_in_week_range(date_str: str, period_start: datetime, period_end: datetime) -> bool:
    """Check if a date falls within the specified week range."""
    if not date_str:
        return False

    dt = parse_iso_datetime(date_str)
    if not dt:
        return False

    # Convert to Sydney timezone for comparison
    sydney_tz = ZoneInfo('Australia/Sydney')
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=sydney_tz)
    else:
        dt = dt.astimezone(sydney_tz)

    return period_start <= dt <= period_end


def archive_path_for(period_start: datetime, archive_dir: Optional[Path] = None) -> Path:
    """The dated archive path for a digest whose period starts on ``period_start``.

    ``archive_dir`` defaults to the module-level :data:`DIGEST_ARCHIVE_DIR`
    *at call time*, so tests can monkeypatch that constant to redirect writes.
    """
    if archive_dir is None:
        archive_dir = DIGEST_ARCHIVE_DIR
    return archive_dir / f'digest-{period_start.date().isoformat()}.json'


def resolve_previous_digest_path(
    period_start: datetime,
    archive_dir: Optional[Path] = None,
    fallback: Optional[Path] = None,
) -> Optional[Path]:
    """Pick the path to load as last week's digest for dedup purposes.

    Resolution order:

    1. The dated archive snapshot for the immediately preceding Monday
       (``<archive_dir>/digest-<last_week_monday>.json``). This is the
       authoritative record of what last Sunday's scheduled run committed
       and emailed, unaffected by any mid-week manual reruns of the
       generator.
    2. The current ``digest.json`` on disk, as a fallback for cases where
       the dated archive isn't available (most notably the first run after
       this archive mechanism is introduced).
    3. ``None`` — treated as "no previous digest".

    ``archive_dir`` / ``fallback`` default to the module-level constants
    *at call time*.
    """
    if archive_dir is None:
        archive_dir = DIGEST_ARCHIVE_DIR
    if fallback is None:
        fallback = OUTPUT_PATH
    last_week_start = period_start - timedelta(days=7)
    archived = archive_path_for(last_week_start, archive_dir)
    if archived.exists():
        return archived
    if fallback.exists():
        return fallback
    return None


def load_previous_digest(path: Optional[Path]) -> Dict[str, Any]:
    """Load a digest JSON file, or return an empty dict.

    Used to deduplicate the time-scoped buckets: anything that was already
    surfaced in last week's digest is not repeated this week, even if its
    primary date falls inside the widened lookback window.
    """
    if path is None or not path.exists():
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def bucket_ids(digest: Dict[str, Any], bucket: str) -> Set[str]:
    """Return the set of merger IDs in a given bucket of a digest."""
    items = digest.get(bucket) or []
    return {m.get('merger_id') for m in items if m.get('merger_id')}


def get_first_paragraph(description: str) -> str:
    """Extract the first paragraph from a description."""
    if not description:
        return ''

    paragraphs = description.split('\n\n')
    paragraphs = [p.strip() for p in paragraphs if p.strip()]

    for para in paragraphs:
        # Remove markdown formatting for word count
        plain_text = para.replace('**', '').replace('*', '').strip()
        word_count = len(plain_text.split())

        # Only return paragraphs with more than 1 word
        if word_count > 1:
            return para

    # Fallback to first paragraph if no substantial one found
    return paragraphs[0] if paragraphs else ''


def determination_pdf_events(merger: Dict[str, Any]) -> list:
    """Return the trimmed determination events the digest needs.

    The digest links each decided matter straight to its determination PDF.
    Digest.jsx picks that link out by scanning for a determination event with
    a ``url_gh``, newest first, so only those events are carried and only the
    three fields that scan uses. The full event list would otherwise drag the
    whole ``determination_table_content`` blob into the digest (and into every
    weekly archive snapshot) for nothing.
    """
    return [
        {
            'date': event.get('date'),
            'display_title': event.get('display_title'),
            'url_gh': event.get('url_gh'),
        }
        for event in merger.get('events') or []
        if event.get('url_gh') and 'determination' in (event.get('display_title') or '').lower()
    ]


def create_merger_summary(merger: Dict[str, Any]) -> Dict[str, Any]:
    """Create a lightweight summary of a merger for the digest.

    Only the fields the two consumers read are carried: the digest page
    (frontend/src/pages/Digest.jsx) and the weekly email
    (scripts/send_weekly_email.py).
    """
    # Truncate description to first paragraph to reduce payload size
    full_description = merger.get('merger_description', '')
    truncated_description = get_first_paragraph(full_description)

    return {
        'merger_id': merger.get('merger_id'),
        'merger_name': merger.get('merger_name'),
        'effective_notification_datetime': merger.get('effective_notification_datetime'),
        'determination_publication_date': merger.get('determination_publication_date'),
        'end_of_determination_period': merger.get('end_of_determination_period'),
        'accc_determination': merger.get('accc_determination'),
        # Set by enrichment.detect_has_conditions: the register publishes a
        # conditional clearance as a plain "Approved", so the flag is the only
        # thing that tells the weekly email a clearance came with conditions.
        'has_conditions': merger.get('has_conditions', False),
        'stage': merger.get('stage'),
        'is_waiver': merger.get('is_waiver', False),
        'phase_1_determination': merger.get('phase_1_determination'),
        'phase_1_determination_date': merger.get('phase_1_determination_date'),
        'phase_2_determination': merger.get('phase_2_determination'),
        'phase_2_determination_date': merger.get('phase_2_determination_date'),
        'public_benefit_in_progress': merger.get('public_benefit_in_progress', False),
        'public_benefits_determination': merger.get('public_benefits_determination'),
        'public_benefits_determination_date': merger.get('public_benefits_determination_date'),
        'public_benefit_application_date': merger.get('public_benefit_application_date'),
        'ceased_date': merger.get('ceased_date'),
        'merger_description': truncated_description,
        'events': determination_pdf_events(merger),
        'appeal': merger.get('appeal'),
    }


def generate_weekly_digest(
    previous_digest: Optional[Dict[str, Any]] = None,
    sent_log: Optional[list] = None,
) -> Dict[str, Any]:
    """Generate the weekly digest data.

    Applies :func:`merger_filters.filter_active`, which excludes suspended
    assessments but *includes* waivers. Waiver grants and denials count as
    substantive ACCC activity and belong in the weekly summary; suspended
    mergers are paused and are not meaningful week-to-week activity.

    Args:
        previous_digest: The previously generated digest, used to deduplicate
            the time-scoped buckets so mergers already surfaced in last
            week's digest are not repeated. Defaults to reading the
            currently-on-disk digest.json.
        sent_log: The production sends so far (see :func:`digest_period`).
            Defaults to reading SENT_LOG_PATH.
    """
    enriched = [enrich_merger(m) for m in load_mergers()]
    # Layer on Australian Competition Tribunal appeal data so the digest can
    # surface deals appealed to the tribunal (sets each merger's `appeal`
    # record and `under_appeal` flag; leaves the ACCC-scraped fields intact).
    link_tribunal_appeals(enriched, load_tribunal_appeals())
    mergers = filter_active(enriched)

    # The period in Australian time (for display): the latest Monday-Sunday
    # week, reaching back to the last send when weeks went unsent. Then the
    # widened lookback window that actually drives inclusion.
    if sent_log is None:
        sent_log = load_sent_log()
    period_start, period_end, last_sent = digest_period(sent_log)
    lookback_start = period_start - timedelta(days=7 * (LOOKBACK_WEEKS - 1))

    if previous_digest is None:
        # Dedup against what readers last received: the digest that was sent,
        # not an unsent one generated in between.
        if last_sent is not None:
            sent_start = datetime.fromisoformat(last_sent['period_start'])
            path = archive_path_for(sent_start)
            previous_digest = load_previous_digest(path if path.exists() else None)
        else:
            previous_digest = load_previous_digest(resolve_previous_digest_path(period_start))
    already_notified = bucket_ids(previous_digest, 'new_deals_notified')
    already_cleared = bucket_ids(previous_digest, 'deals_cleared')
    already_referred = bucket_ids(previous_digest, 'deals_referred_to_phase_2')
    already_to_public_benefit = bucket_ids(previous_digest, 'deals_to_public_benefit')
    already_declined = bucket_ids(previous_digest, 'deals_declined')
    already_ceased = bucket_ids(previous_digest, 'deals_assessment_ceased')
    already_appealed = bucket_ids(previous_digest, 'deals_appealed_to_tribunal')
    already_tribunal_decided = bucket_ids(previous_digest, 'deals_decided_by_tribunal')

    sydney_tz = ZoneInfo('Australia/Sydney')
    now_sydney = datetime.now(sydney_tz)

    digest = {
        'generated_at': now_sydney.isoformat(),
        'period_start': period_start.isoformat(),
        'period_end': period_end.isoformat(),
        'new_deals_notified': [],
        'deals_cleared': [],
        'deals_referred_to_phase_2': [],
        'deals_to_public_benefit': [],
        'deals_declined': [],
        'deals_assessment_ceased': [],
        'deals_appealed_to_tribunal': [],
        'deals_decided_by_tribunal': [],
        'ongoing_phase_1': [],
        'ongoing_phase_2': [],
        'ongoing_public_benefit': [],
        'ongoing_tribunal_appeals': [],
    }

    for merger in mergers:
        status = merger.get('status')
        stage = merger.get('stage', '')
        notification_date = merger.get('effective_notification_datetime')
        determination_date = merger.get('determination_publication_date')
        accc_determination = merger.get('accc_determination')
        phase_1_determination = merger.get('phase_1_determination')
        phase_2_determination = merger.get('phase_2_determination')
        merger_id = merger.get('merger_id')

        # New deals notified within the lookback window, minus anything already
        # surfaced in last week's digest.
        if (is_in_week_range(notification_date, lookback_start, period_end) and
            status == merger_status.UNDER_ASSESSMENT and
            merger_id not in already_notified):
            digest['new_deals_notified'].append(create_merger_summary(merger))

        # Deals cleared / declined within the lookback window, minus anything
        # already surfaced in last week's digest. This is how a Friday
        # determination that only appeared on the register the following
        # Monday — too late for last week's digest — gets caught here.
        # A Phase 2 determination is followed by a public benefit application
        # within 21 days, which clears the headline determination (the matter
        # is live again), so a Phase 2 outcome is also caught on its own date.
        determinations = None
        if is_in_week_range(determination_date, lookback_start, period_end):
            determinations = {accc_determination, phase_1_determination, phase_2_determination}
        elif is_in_week_range(merger.get('phase_2_determination_date'), lookback_start, period_end):
            determinations = {phase_2_determination}
        if determinations:
            if determinations & merger_status.CLEARED_DETERMINATIONS:
                if merger_id not in already_cleared:
                    digest['deals_cleared'].append(create_merger_summary(merger))
            elif determinations & merger_status.BLOCKED_DETERMINATIONS:
                if merger_id not in already_declined:
                    digest['deals_declined'].append(create_merger_summary(merger))

        phase_1_determination_date = merger.get('phase_1_determination_date')
        if (phase_1_determination == merger_status.REFERRED_TO_PHASE_2 and
            is_in_week_range(phase_1_determination_date, lookback_start, period_end) and
            merger_id not in already_referred):
            digest['deals_referred_to_phase_2'].append(create_merger_summary(merger))

        # Deals whose parties applied for a public benefit determination within
        # the lookback window, keyed on the application date enrichment
        # settles (the register's own field, else the first public benefit
        # event), minus anything already surfaced in last week's digest.
        if (is_in_week_range(merger.get('public_benefit_application_date'), lookback_start, period_end) and
            merger_id not in already_to_public_benefit):
            digest['deals_to_public_benefit'].append(create_merger_summary(merger))

        # A waiver application is granted or refused; there is no ACCC
        # process for "ceasing" one the way a notification review can be
        # abandoned before determination. This never fires against real
        # register data (a waiver's status never reaches Assessment ceased),
        # but the check documents that invariant rather than relying on it.
        ceased_date = merger.get('ceased_date')
        if (status == merger_status.ASSESSMENT_CEASED and
            not merger.get('is_waiver') and
            is_in_week_range(ceased_date, lookback_start, period_end) and
            merger_id not in already_ceased):
            digest['deals_assessment_ceased'].append(create_merger_summary(merger))

        # Deals for which an Australian Competition Tribunal appeal was lodged
        # within the lookback window, keyed on the appeal's filed date, minus
        # anything already surfaced in last week's digest. A late-appearing
        # tribunal filing is caught here the same way a late determination is.
        # Every tribunal matter counts, not just the first: a second applicant
        # lodging its own application is news even if the first was not.
        appeal = merger.get('appeal')
        if appeal:
            filed_dates = [
                a.get('filed_date') for a in merger.get('appeals') or [appeal]
            ]
            if (any(is_in_week_range(d, lookback_start, period_end) for d in filed_dates) and
                merger_id not in already_appealed):
                digest['deals_appealed_to_tribunal'].append(create_merger_summary(merger))

            # Deals whose appeal the tribunal concluded within the lookback
            # window, keyed on the concluded date, minus anything already
            # surfaced in last week's digest.
            if (appeal.get('status') == tribunal.APPEAL_STATUS_CONCLUDED and
                is_in_week_range(appeal.get('concluded_date'), lookback_start, period_end) and
                merger_id not in already_tribunal_decided):
                digest['deals_decided_by_tribunal'].append(create_merger_summary(merger))

        # Ongoing phase 1/2 lists are always a current snapshot, not a
        # week-scoped activity list, so dedup does not apply.
        if (status == merger_status.UNDER_ASSESSMENT and
            stage == 'Phase 1 - initial assessment'):
            digest['ongoing_phase_1'].append(create_merger_summary(merger))

        if (status == merger_status.UNDER_ASSESSMENT and
            stage == 'Phase 2 - detailed assessment'):
            digest['ongoing_phase_2'].append(create_merger_summary(merger))

        if merger.get('public_benefit_in_progress') and status == merger_status.UNDER_ASSESSMENT:
            digest['ongoing_public_benefit'].append(create_merger_summary(merger))

        # Deals with a *current* Australian Competition Tribunal appeal. Like
        # the ongoing phase lists, this is a live snapshot (not week-scoped),
        # so no dedup applies — a matter stays here until the appeal concludes.
        if merger.get('under_appeal'):
            digest['ongoing_tribunal_appeals'].append(create_merger_summary(merger))

    # Sort new deals by notification date (ascending)
    digest['new_deals_notified'].sort(
        key=lambda x: x.get('effective_notification_datetime') or ''
    )

    # Sort cleared, referred, and declined by determination date (ascending)
    # A Phase 2 outcome caught on its own date (the matter has since moved on
    # to the public benefit phase) has no headline date to sort by.
    def decided_on(x):
        return x.get('determination_publication_date') or x.get('phase_2_determination_date') or ''

    digest['deals_cleared'].sort(key=decided_on)
    digest['deals_referred_to_phase_2'].sort(
        key=lambda x: x.get('phase_1_determination_date') or ''
    )
    digest['deals_to_public_benefit'].sort(
        key=lambda x: x.get('public_benefit_application_date') or ''
    )
    digest['deals_declined'].sort(key=decided_on)

    # Sort ceased by cessation date (ascending)
    digest['deals_assessment_ceased'].sort(
        key=lambda x: x.get('ceased_date') or ''
    )

    # Sort tribunal appeals by the date the appeal was filed (ascending)
    digest['deals_appealed_to_tribunal'].sort(
        key=lambda x: (x.get('appeal') or {}).get('filed_date') or ''
    )

    # Sort tribunal decisions by the date the appeal concluded (ascending)
    digest['deals_decided_by_tribunal'].sort(
        key=lambda x: (x.get('appeal') or {}).get('concluded_date') or ''
    )

    # Sort ongoing deals by notification date (ascending)
    digest['ongoing_phase_1'].sort(
        key=lambda x: x.get('effective_notification_datetime') or ''
    )
    digest['ongoing_phase_2'].sort(
        key=lambda x: x.get('effective_notification_datetime') or ''
    )
    digest['ongoing_public_benefit'].sort(
        key=lambda x: x.get('effective_notification_datetime') or ''
    )

    # Sort ongoing tribunal appeals by the date the appeal was filed (ascending)
    digest['ongoing_tribunal_appeals'].sort(
        key=lambda x: (x.get('appeal') or {}).get('filed_date') or ''
    )

    return digest


def _write_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def main():
    """Main entry point. ``--record-sent [LOG]`` logs digest.json as sent to
    LOG (default SENT_LOG_PATH) instead of generating a digest:
    send-weekly-email.yml runs it after a production send, writing into a
    checkout of main."""
    import sys
    args = sys.argv[1:]
    if args[:1] == ['--record-sent']:
        log_path = Path(args[1]) if len(args) > 1 else SENT_LOG_PATH
        digest = json.loads(OUTPUT_PATH.read_text(encoding='utf-8'))
        if record_sent(digest, log_path):
            print(f"Recorded the {digest['period_start'][:10]} to {digest['period_end'][:10]} digest as sent")
        else:
            print("That digest was already recorded as sent")
        return

    print("Generating weekly digest...")

    digest = generate_weekly_digest()

    _write_json(OUTPUT_PATH, digest)

    # Also write a dated snapshot keyed by the Monday of the period. Next
    # week's run will dedup against this archived copy rather than the
    # live digest.json, so an ad-hoc mid-week re-run doesn't silently
    # spoil the next scheduled digest.
    period_start = datetime.fromisoformat(digest['period_start'])
    archive_path = archive_path_for(period_start)
    _write_json(archive_path, digest)

    print(f"Digest generated: {OUTPUT_PATH}")
    print(f"Period: {digest['period_start'][:10]} to {digest['period_end'][:10]}")
    print(f"Archive snapshot: {archive_path}")
    print("\nSummary:")
    print(f"  New deals notified (last week): {len(digest['new_deals_notified'])}")
    print(f"  Deals cleared (last week): {len(digest['deals_cleared'])}")
    print(f"  Deals referred to phase 2 (last week): {len(digest['deals_referred_to_phase_2'])}")
    print(f"  Deals to public benefit phase (last week): {len(digest['deals_to_public_benefit'])}")
    print(f"  Deals declined (last week): {len(digest['deals_declined'])}")
    print(f"  Assessment ceased (last week): {len(digest['deals_assessment_ceased'])}")
    print(f"  Appealed to tribunal (last week): {len(digest['deals_appealed_to_tribunal'])}")
    print(f"  Ongoing phase 1 deals: {len(digest['ongoing_phase_1'])}")
    print(f"  Ongoing phase 2 deals: {len(digest['ongoing_phase_2'])}")
    print(f"  Ongoing tribunal appeals: {len(digest['ongoing_tribunal_appeals'])}")


if __name__ == '__main__':
    main()
