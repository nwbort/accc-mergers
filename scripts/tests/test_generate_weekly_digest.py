"""Tests for generate_weekly_digest.

Focuses on the inclusion criteria used to build digest buckets — in
particular the two-week lookback window combined with dedup against
the previous week's digest. That combination is what surfaces
determinations dated on a Friday but only published on the ACCC's
acquisitions register the following Monday, without re-surfacing
items every time ACCC edits an old page.
"""

import sys
import unittest.mock
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

# Mock heavy transitive imports before importing modules that need them
sys.modules.setdefault('pdfplumber', unittest.mock.MagicMock())
sys.modules.setdefault('markdownify', unittest.mock.MagicMock())
sys.modules.setdefault('requests', unittest.mock.MagicMock())

from scripts.generate import generate_weekly_digest as gwd
from scripts.constants import merger_status


SYDNEY = ZoneInfo('Australia/Sydney')


def _period(monday_iso: str):
    """Build a (Mon 00:00, Sun 23:59:59.999999) range from a Monday date."""
    monday = datetime.fromisoformat(monday_iso).replace(tzinfo=SYDNEY)
    sunday = monday + timedelta(days=6, hours=23, minutes=59, seconds=59, microseconds=999999)
    return monday, sunday


class TestLoadPreviousDigest:
    def test_returns_empty_dict_when_path_is_none(self):
        assert gwd.load_previous_digest(None) == {}

    def test_returns_empty_dict_when_file_missing(self, tmp_path):
        missing = tmp_path / 'nope.json'
        assert gwd.load_previous_digest(missing) == {}

    def test_returns_empty_dict_on_corrupt_json(self, tmp_path):
        corrupt = tmp_path / 'digest.json'
        corrupt.write_text('{not valid json', encoding='utf-8')
        assert gwd.load_previous_digest(corrupt) == {}

    def test_returns_parsed_digest(self, tmp_path):
        import json
        path = tmp_path / 'digest.json'
        path.write_text(
            json.dumps({'deals_cleared': [{'merger_id': 'MN-1'}]}),
            encoding='utf-8',
        )
        result = gwd.load_previous_digest(path)
        assert result == {'deals_cleared': [{'merger_id': 'MN-1'}]}


class TestResolvePreviousDigestPath:
    def test_prefers_dated_archive_for_last_week(self, tmp_path):
        archive_dir = tmp_path / 'archive'
        archive_dir.mkdir()
        fallback = tmp_path / 'digest.json'
        fallback.write_text('{}', encoding='utf-8')

        this_monday, _ = _period('2025-04-14')
        last_monday_iso = '2025-04-07'
        archived = archive_dir / f'digest-{last_monday_iso}.json'
        archived.write_text('{}', encoding='utf-8')

        resolved = gwd.resolve_previous_digest_path(this_monday, archive_dir, fallback)
        assert resolved == archived

    def test_falls_back_to_live_digest_when_archive_missing(self, tmp_path):
        archive_dir = tmp_path / 'archive'
        archive_dir.mkdir()
        fallback = tmp_path / 'digest.json'
        fallback.write_text('{}', encoding='utf-8')

        this_monday, _ = _period('2025-04-14')
        resolved = gwd.resolve_previous_digest_path(this_monday, archive_dir, fallback)
        assert resolved == fallback

    def test_returns_none_when_neither_exists(self, tmp_path):
        archive_dir = tmp_path / 'archive'
        archive_dir.mkdir()
        fallback = tmp_path / 'digest.json'  # does not exist

        this_monday, _ = _period('2025-04-14')
        resolved = gwd.resolve_previous_digest_path(this_monday, archive_dir, fallback)
        assert resolved is None

    def test_does_not_pick_up_wrong_weeks_archive(self, tmp_path):
        """An archive keyed by a different Monday must be ignored — resolver
        must look for *exactly* last week's archive, not just any archive."""
        archive_dir = tmp_path / 'archive'
        archive_dir.mkdir()
        fallback = tmp_path / 'digest.json'
        fallback.write_text('{}', encoding='utf-8')

        # Archive from three weeks ago, not last week.
        (archive_dir / 'digest-2025-03-24.json').write_text('{}', encoding='utf-8')

        this_monday, _ = _period('2025-04-14')
        resolved = gwd.resolve_previous_digest_path(this_monday, archive_dir, fallback)
        assert resolved == fallback


class TestBucketIds:
    def test_empty_digest_returns_empty_set(self):
        assert gwd.bucket_ids({}, 'deals_cleared') == set()

    def test_bucket_absent_returns_empty_set(self):
        assert gwd.bucket_ids({'other_bucket': []}, 'deals_cleared') == set()

    def test_extracts_merger_ids(self):
        digest = {
            'deals_cleared': [
                {'merger_id': 'MN-1'},
                {'merger_id': 'MN-2'},
            ],
        }
        assert gwd.bucket_ids(digest, 'deals_cleared') == {'MN-1', 'MN-2'}

    def test_ignores_entries_without_merger_id(self):
        digest = {'deals_cleared': [{'merger_id': 'MN-1'}, {}]}
        assert gwd.bucket_ids(digest, 'deals_cleared') == {'MN-1'}


class TestWeeklyDigestBuckets:
    """Drive generate_weekly_digest end-to-end via monkeypatched dependencies."""

    def _run(self, mergers, monkeypatch, previous_digest=None, this_monday='2025-04-14'):
        start, end = _period(this_monday)
        monkeypatch.setattr(gwd, 'load_mergers', lambda: mergers)
        monkeypatch.setattr(gwd, 'filter_active', lambda ms: ms)
        monkeypatch.setattr(gwd, 'get_last_week_range', lambda: (start, end))
        # Isolate from the real tribunal_appeals.json: any appeal data the test
        # cares about is injected directly onto the mergers passed in.
        monkeypatch.setattr(gwd, 'load_tribunal_appeals', lambda: {})
        monkeypatch.setattr(gwd, 'link_tribunal_appeals', lambda ms, appeals: 0)
        return gwd.generate_weekly_digest(previous_digest=previous_digest or {}, sent_log=[])

    # -----------------------------------------------------------------
    # Normal (same-week) behaviour
    # -----------------------------------------------------------------

    def test_same_week_clearance_is_included(self, monkeypatch):
        merger = {
            'merger_id': 'MN-1',
            'merger_name': 'Mid-week clearance',
            'status': merger_status.ASSESSMENT_COMPLETED,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-03-20T00:00:00Z',
            'determination_publication_date': '2025-04-16T12:00:00Z',  # Wed in period
            'accc_determination': merger_status.APPROVED,
            'events': [],
        }
        digest = self._run([merger], monkeypatch)
        assert [m['merger_id'] for m in digest['deals_cleared']] == ['MN-1']

    def test_same_week_declined_is_included(self, monkeypatch):
        merger = {
            'merger_id': 'MN-2',
            'merger_name': 'Mid-week decline',
            'status': merger_status.ASSESSMENT_COMPLETED,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-03-20T00:00:00Z',
            'determination_publication_date': '2025-04-16T12:00:00Z',
            'accc_determination': merger_status.NOT_APPROVED,
            'events': [],
        }
        digest = self._run([merger], monkeypatch)
        assert [m['merger_id'] for m in digest['deals_declined']] == ['MN-2']

    def test_not_opposed_counts_as_cleared(self, monkeypatch):
        # 'Not opposed' is a clearance (see merger_status.CLEARED_DETERMINATIONS);
        # it must land in deals_cleared, not vanish from both buckets.
        merger = {
            'merger_id': 'MN-10',
            'merger_name': 'Not opposed clearance',
            'status': merger_status.ASSESSMENT_COMPLETED,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-03-20T00:00:00Z',
            'determination_publication_date': '2025-04-16T12:00:00Z',
            'accc_determination': merger_status.NOT_OPPOSED,
            'events': [],
        }
        digest = self._run([merger], monkeypatch)
        assert [m['merger_id'] for m in digest['deals_cleared']] == ['MN-10']
        assert digest['deals_declined'] == []

    def test_declined_counts_as_declined(self, monkeypatch):
        merger = {
            'merger_id': 'MN-11',
            'merger_name': 'Declined outcome',
            'status': merger_status.ASSESSMENT_COMPLETED,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-03-20T00:00:00Z',
            'determination_publication_date': '2025-04-16T12:00:00Z',
            'accc_determination': merger_status.DECLINED,
            'events': [],
        }
        digest = self._run([merger], monkeypatch)
        assert [m['merger_id'] for m in digest['deals_declined']] == ['MN-11']
        assert digest['deals_cleared'] == []

    def test_same_week_new_notification_is_included(self, monkeypatch):
        merger = {
            'merger_id': 'MN-3',
            'merger_name': 'Mid-week notification',
            'status': merger_status.UNDER_ASSESSMENT,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-04-16T12:00:00Z',
            'events': [],
        }
        digest = self._run([merger], monkeypatch)
        assert [m['merger_id'] for m in digest['new_deals_notified']] == ['MN-3']

    # -----------------------------------------------------------------
    # Late-arrival catch-up
    # -----------------------------------------------------------------

    def test_friday_clearance_caught_in_following_week(self, monkeypatch):
        """A decision dated last Friday that the previous digest missed is
        included here, because it's in the 2-week window and wasn't in last
        week's digest."""
        merger = {
            'merger_id': 'MN-100',
            'merger_name': 'Friday clearance',
            'status': merger_status.ASSESSMENT_COMPLETED,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-03-01T00:00:00Z',
            'determination_publication_date': '2025-04-11T00:00:00Z',  # prior Friday
            'accc_determination': merger_status.APPROVED,
            'events': [],
        }
        previous_digest = {
            'new_deals_notified': [],
            'deals_cleared': [],
            'deals_declined': [],
        }
        digest = self._run([merger], monkeypatch, previous_digest=previous_digest)
        assert [m['merger_id'] for m in digest['deals_cleared']] == ['MN-100']

    def test_friday_decline_caught_in_following_week(self, monkeypatch):
        merger = {
            'merger_id': 'MN-101',
            'merger_name': 'Friday decline',
            'status': merger_status.ASSESSMENT_COMPLETED,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-03-01T00:00:00Z',
            'determination_publication_date': '2025-04-11T00:00:00Z',
            'accc_determination': merger_status.NOT_APPROVED,
            'events': [],
        }
        digest = self._run([merger], monkeypatch, previous_digest={})
        assert [m['merger_id'] for m in digest['deals_declined']] == ['MN-101']

    def test_late_notification_caught_in_following_week(self, monkeypatch):
        merger = {
            'merger_id': 'MN-102',
            'merger_name': 'Late notification',
            'status': merger_status.UNDER_ASSESSMENT,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-04-11T00:00:00Z',  # prior Friday
            'events': [],
        }
        digest = self._run([merger], monkeypatch, previous_digest={})
        assert [m['merger_id'] for m in digest['new_deals_notified']] == ['MN-102']

    # -----------------------------------------------------------------
    # Deduplication against last week's digest
    # -----------------------------------------------------------------

    def test_merger_already_in_previous_cleared_is_not_repeated(self, monkeypatch):
        """If last week's digest already surfaced this determination (even with
        a prior-week determination date), this week's digest must not repeat it,
        regardless of any ACCC page edits since then."""
        merger = {
            'merger_id': 'MN-200',
            'merger_name': 'Already digested',
            'status': merger_status.ASSESSMENT_COMPLETED,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-03-01T00:00:00Z',
            'determination_publication_date': '2025-04-09T00:00:00Z',  # prior Wed
            'accc_determination': merger_status.APPROVED,
            'events': [],
        }
        previous_digest = {
            'deals_cleared': [{'merger_id': 'MN-200'}],
        }
        digest = self._run([merger], monkeypatch, previous_digest=previous_digest)
        assert digest['deals_cleared'] == []

    def test_merger_already_in_previous_notifications_is_not_repeated(self, monkeypatch):
        merger = {
            'merger_id': 'MN-201',
            'merger_name': 'Already notified last week',
            'status': merger_status.UNDER_ASSESSMENT,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-04-09T00:00:00Z',
            'events': [],
        }
        previous_digest = {
            'new_deals_notified': [{'merger_id': 'MN-201'}],
        }
        digest = self._run([merger], monkeypatch, previous_digest=previous_digest)
        assert digest['new_deals_notified'] == []

    def test_merger_already_in_previous_declined_is_not_repeated(self, monkeypatch):
        merger = {
            'merger_id': 'MN-202',
            'merger_name': 'Already declined last week',
            'status': merger_status.ASSESSMENT_COMPLETED,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-03-01T00:00:00Z',
            'determination_publication_date': '2025-04-09T00:00:00Z',
            'accc_determination': merger_status.NOT_APPROVED,
            'events': [],
        }
        previous_digest = {
            'deals_declined': [{'merger_id': 'MN-202'}],
        }
        digest = self._run([merger], monkeypatch, previous_digest=previous_digest)
        assert digest['deals_declined'] == []

    def test_dedup_is_per_bucket(self, monkeypatch):
        """A merger that appeared last week as 'new notification' and has since
        been cleared should still show up in this week's cleared bucket —
        dedup must be per-bucket, not global by merger_id."""
        merger = {
            'merger_id': 'MN-203',
            'merger_name': 'Notified last week, cleared this week',
            'status': merger_status.ASSESSMENT_COMPLETED,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-04-09T00:00:00Z',
            'determination_publication_date': '2025-04-16T12:00:00Z',  # this week
            'accc_determination': merger_status.APPROVED,
            'events': [],
        }
        previous_digest = {
            'new_deals_notified': [{'merger_id': 'MN-203'}],
            'deals_cleared': [],
        }
        digest = self._run([merger], monkeypatch, previous_digest=previous_digest)
        assert [m['merger_id'] for m in digest['deals_cleared']] == ['MN-203']

    # -----------------------------------------------------------------
    # Lookback window boundary
    # -----------------------------------------------------------------

    def test_determination_older_than_two_weeks_is_not_included(self, monkeypatch):
        """Items outside the 2-week lookback window are not surfaced, even if
        they somehow missed every prior digest."""
        merger = {
            'merger_id': 'MN-300',
            'merger_name': 'Old determination',
            'status': merger_status.ASSESSMENT_COMPLETED,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-02-01T00:00:00Z',
            'determination_publication_date': '2025-03-28T00:00:00Z',  # >2 weeks old
            'accc_determination': merger_status.APPROVED,
            'events': [],
        }
        digest = self._run([merger], monkeypatch, previous_digest={})
        assert digest['deals_cleared'] == []

    def test_period_metadata_reflects_single_week_not_lookback(self, monkeypatch):
        """The period_start/period_end labels must continue to describe the
        current Mon-Sun week; the email and UI rely on that label. The
        widened lookback window is an internal implementation detail."""
        start, end = _period('2025-04-14')
        digest = self._run([], monkeypatch)
        assert digest['period_start'] == start.isoformat()
        assert digest['period_end'] == end.isoformat()

    # -----------------------------------------------------------------
    # Ongoing buckets are current snapshots
    # -----------------------------------------------------------------

    # -----------------------------------------------------------------
    # Assessment ceased bucket
    # -----------------------------------------------------------------

    def _public_benefit_merger(self, merger_id, applied):
        return {
            'merger_id': merger_id,
            'merger_name': 'Public benefit application',
            'status': merger_status.UNDER_ASSESSMENT,
            'stage': 'Public benefit phase',
            'effective_notification_datetime': '2025-01-10T00:00:00Z',
            'public_benefit_application_date': applied,
            'events': [],
        }

    def test_public_benefit_application_in_window_is_included(self, monkeypatch):
        merger = self._public_benefit_merger('MN-40001', '2025-04-15T12:00:00Z')
        digest = self._run([merger], monkeypatch)
        assert [m['merger_id'] for m in digest['deals_to_public_benefit']] == ['MN-40001']
        assert digest['deals_to_public_benefit'][0]['public_benefit_application_date'] == '2025-04-15T12:00:00Z'

    def test_public_benefit_application_outside_window_is_excluded(self, monkeypatch):
        merger = self._public_benefit_merger('MN-40002', '2025-03-20T12:00:00Z')
        digest = self._run([merger], monkeypatch)
        assert digest['deals_to_public_benefit'] == []

    def test_public_benefit_application_in_previous_digest_is_not_repeated(self, monkeypatch):
        merger = self._public_benefit_merger('MN-40003', '2025-04-10T12:00:00Z')
        previous = {'deals_to_public_benefit': [{'merger_id': 'MN-40003'}]}
        digest = self._run([merger], monkeypatch, previous_digest=previous)
        assert digest['deals_to_public_benefit'] == []

    def test_ceased_in_window_is_included(self, monkeypatch):
        merger = {
            'merger_id': 'MN-30002',
            'merger_name': 'Ceased this week',
            'status': merger_status.ASSESSMENT_CEASED,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-03-20T00:00:00Z',
            'ceased_date': '2025-04-16',  # within period
            'events': [],
        }
        digest = self._run([merger], monkeypatch)
        assert [m['merger_id'] for m in digest['deals_assessment_ceased']] == ['MN-30002']

    def test_ceased_outside_window_is_excluded(self, monkeypatch):
        merger = {
            'merger_id': 'MN-30003',
            'merger_name': 'Old cessation',
            'status': merger_status.ASSESSMENT_CEASED,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-01-10T00:00:00Z',
            'ceased_date': '2025-03-28',  # > 2 weeks before period
            'events': [],
        }
        digest = self._run([merger], monkeypatch)
        assert digest['deals_assessment_ceased'] == []

    def test_ceased_already_in_previous_digest_is_not_repeated(self, monkeypatch):
        merger = {
            'merger_id': 'MN-30004',
            'merger_name': 'Ceased last week',
            'status': merger_status.ASSESSMENT_CEASED,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-03-01T00:00:00Z',
            'ceased_date': '2025-04-11',  # prior Friday, in 2-week window
            'events': [],
        }
        previous_digest = {'deals_assessment_ceased': [{'merger_id': 'MN-30004'}]}
        digest = self._run([merger], monkeypatch, previous_digest=previous_digest)
        assert digest['deals_assessment_ceased'] == []

    def test_ceased_excludes_waiver_applications(self, monkeypatch):
        # Waivers are granted or refused, never ceased — this should not be
        # reachable against real data, but the generator guards it anyway.
        merger = {
            'merger_id': 'WA-30002',
            'merger_name': 'Waiver marked ceased',
            'status': merger_status.ASSESSMENT_CEASED,
            'stage': 'Waiver',
            'is_waiver': True,
            'effective_notification_datetime': '2025-03-20T00:00:00Z',
            'ceased_date': '2025-04-16',  # within period
            'events': [],
        }
        digest = self._run([merger], monkeypatch)
        assert digest['deals_assessment_ceased'] == []

    def test_ceased_summary_included_in_merger_summary(self, monkeypatch):
        merger = {
            'merger_id': 'MN-30005',
            'merger_name': 'Ceased with date',
            'status': merger_status.ASSESSMENT_CEASED,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-03-20T00:00:00Z',
            'ceased_date': '2025-04-16',
            'events': [],
        }
        digest = self._run([merger], monkeypatch)
        summary = digest['deals_assessment_ceased'][0]
        assert summary['ceased_date'] == '2025-04-16'
        assert summary['stage'] == 'Phase 1 - initial assessment'

    # -----------------------------------------------------------------
    # Tribunal appeals
    # -----------------------------------------------------------------

    def _appealed_merger(self, merger_id, filed_date, **overrides):
        merger = {
            'merger_id': merger_id,
            'merger_name': f'Appealed {merger_id}',
            'status': merger_status.ASSESSMENT_COMPLETED,
            'stage': 'Phase 2 - detailed assessment',
            'effective_notification_datetime': '2025-01-10T00:00:00Z',
            'determination_publication_date': '2025-02-01T12:00:00Z',
            'accc_determination': merger_status.NOT_APPROVED,
            'under_appeal': True,
            'appeal': {
                'tribunal_number': 'ACT 1 of 2025',
                'appeal_type': 'party_denial',
                'appellant': 'Acquirer Co',
                'status': 'current',
                'filed_date': filed_date,
            },
            'events': [],
        }
        merger.update(overrides)
        return merger

    def test_appeal_filed_in_window_is_included(self, monkeypatch):
        merger = self._appealed_merger('MN-40001', '2025-04-16')  # Wed in period
        digest = self._run([merger], monkeypatch)
        assert [m['merger_id'] for m in digest['deals_appealed_to_tribunal']] == ['MN-40001']

    def test_appeal_filed_outside_window_is_excluded(self, monkeypatch):
        merger = self._appealed_merger('MN-40002', '2025-03-28')  # > 2 weeks before
        digest = self._run([merger], monkeypatch)
        assert digest['deals_appealed_to_tribunal'] == []

    def test_a_second_matter_filed_in_window_is_included(self, monkeypatch):
        # The first application predates the window; a second applicant's
        # own application inside it is still news.
        merger = self._appealed_merger(
            'MN-40005', '2025-03-28',
            appeals=[
                {'tribunal_number': 'ACT 1 of 2025', 'filed_date': '2025-03-28'},
                {'tribunal_number': 'ACT 2 of 2025', 'filed_date': '2025-04-16'},
            ],
        )
        digest = self._run([merger], monkeypatch)
        assert [m['merger_id'] for m in digest['deals_appealed_to_tribunal']] == ['MN-40005']

    def test_appeal_already_in_previous_digest_is_not_repeated(self, monkeypatch):
        merger = self._appealed_merger('MN-40003', '2025-04-11')  # prior Fri, in window
        previous_digest = {'deals_appealed_to_tribunal': [{'merger_id': 'MN-40003'}]}
        digest = self._run([merger], monkeypatch, previous_digest=previous_digest)
        assert digest['deals_appealed_to_tribunal'] == []

    def test_appeal_summary_carries_appeal_record(self, monkeypatch):
        merger = self._appealed_merger('MN-40004', '2025-04-16')
        digest = self._run([merger], monkeypatch)
        summary = digest['deals_appealed_to_tribunal'][0]
        # The bucket already says the matter is under appeal, so the summary
        # carries the appeal record itself and not the under_appeal flag.
        assert 'under_appeal' not in summary
        assert summary['appeal']['tribunal_number'] == 'ACT 1 of 2025'
        assert summary['appeal']['filed_date'] == '2025-04-16'

    def _concluded_appeal(self, merger_id, concluded_date):
        merger = self._appealed_merger(merger_id, '2025-03-01', under_appeal=False)
        merger['appeal'].update({
            'status': 'concluded',
            'outcome': 'affirmed',
            'effective_determination': merger_status.NOT_APPROVED,
            'concluded_date': concluded_date,
        })
        return merger

    def test_appeal_concluded_in_window_is_a_tribunal_decision(self, monkeypatch):
        merger = self._concluded_appeal('MN-40006', '2025-04-16')
        digest = self._run([merger], monkeypatch)
        assert [m['merger_id'] for m in digest['deals_decided_by_tribunal']] == ['MN-40006']

    def test_appeal_concluded_outside_window_is_excluded(self, monkeypatch):
        merger = self._concluded_appeal('MN-40007', '2025-03-28')
        digest = self._run([merger], monkeypatch)
        assert digest['deals_decided_by_tribunal'] == []

    def test_tribunal_decision_in_previous_digest_is_not_repeated(self, monkeypatch):
        merger = self._concluded_appeal('MN-40008', '2025-04-11')
        previous_digest = {'deals_decided_by_tribunal': [{'merger_id': 'MN-40008'}]}
        digest = self._run([merger], monkeypatch, previous_digest=previous_digest)
        assert digest['deals_decided_by_tribunal'] == []

    def test_current_appeal_is_not_a_tribunal_decision(self, monkeypatch):
        merger = self._appealed_merger('MN-40009', '2025-04-16')
        digest = self._run([merger], monkeypatch)
        assert digest['deals_decided_by_tribunal'] == []

    def test_merger_without_appeal_is_absent_from_bucket(self, monkeypatch):
        merger = {
            'merger_id': 'MN-40005',
            'merger_name': 'No appeal',
            'status': merger_status.ASSESSMENT_COMPLETED,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-03-20T00:00:00Z',
            'determination_publication_date': '2025-04-16T12:00:00Z',
            'accc_determination': merger_status.APPROVED,
            'events': [],
        }
        digest = self._run([merger], monkeypatch)
        assert digest['deals_appealed_to_tribunal'] == []

    def test_ongoing_phase1_not_deduplicated(self, monkeypatch):
        """Ongoing phase 1/2 lists reflect the current state of open reviews
        and should not be affected by what last week's digest listed."""
        merger = {
            'merger_id': 'MN-400',
            'merger_name': 'Still under phase 1',
            'status': merger_status.UNDER_ASSESSMENT,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-03-20T00:00:00Z',
            'events': [],
        }
        previous_digest = {'ongoing_phase_1': [{'merger_id': 'MN-400'}]}
        digest = self._run([merger], monkeypatch, previous_digest=previous_digest)
        assert [m['merger_id'] for m in digest['ongoing_phase_1']] == ['MN-400']

    # -----------------------------------------------------------------
    # Ongoing tribunal appeals (current snapshot, not week-scoped)
    # -----------------------------------------------------------------

    def test_current_appeal_is_in_ongoing_snapshot(self, monkeypatch):
        # An old filing date must not exclude a still-current appeal from the
        # ongoing snapshot; unlike the week-scoped bucket, it is not time-scoped.
        merger = self._appealed_merger('MN-40010', '2025-01-05')
        digest = self._run([merger], monkeypatch)
        assert [m['merger_id'] for m in digest['ongoing_tribunal_appeals']] == ['MN-40010']

    def test_concluded_appeal_absent_from_ongoing_snapshot(self, monkeypatch):
        # `under_appeal` is False for concluded matters, so they drop out of the
        # ongoing snapshot even though the appeal record lingers.
        merger = self._appealed_merger('MN-40011', '2025-01-05', under_appeal=False)
        digest = self._run([merger], monkeypatch)
        assert digest['ongoing_tribunal_appeals'] == []

    def test_merger_without_appeal_absent_from_ongoing_snapshot(self, monkeypatch):
        merger = {
            'merger_id': 'MN-40012',
            'merger_name': 'No appeal',
            'status': merger_status.UNDER_ASSESSMENT,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-03-20T00:00:00Z',
            'events': [],
        }
        digest = self._run([merger], monkeypatch)
        assert digest['ongoing_tribunal_appeals'] == []

    def test_ongoing_appeals_not_deduplicated(self, monkeypatch):
        # Like the ongoing phase lists, the appeal snapshot reflects current
        # state and ignores what last week's digest listed.
        merger = self._appealed_merger('MN-40013', '2025-04-11')
        previous_digest = {'ongoing_tribunal_appeals': [{'merger_id': 'MN-40013'}]}
        digest = self._run([merger], monkeypatch, previous_digest=previous_digest)
        assert [m['merger_id'] for m in digest['ongoing_tribunal_appeals']] == ['MN-40013']


class TestMergerSummary:
    """The digest entry is the payload for the digest page and the weekly email.

    Both are narrow readers: Digest.jsx uses the events only to find a
    determination PDF link, and send_weekly_email.py never looks at them at
    all. Carrying whole events dragged determination_table_content into
    digest.json and into every weekly archive snapshot.
    """

    def _merger(self, **overrides):
        merger = {
            'merger_id': 'MN-0001',
            'merger_name': 'MN-0001 deal',
            'merger_description': 'A one-paragraph description of the deal.',
            'url': 'https://www.accc.gov.au/some-matter',
            'status': 'Assessment completed',
            'under_appeal': False,
            'acquirers': [{'name': 'Buyer One', 'identifier': '12 345 678 901'}],
            'targets': [{'name': 'Target One', 'identifier': '98 765 432 109'}],
            'accc_determination': 'Approved',
            'events': [
                {
                    'title': 'Merger notified to ACCC',
                    'display_title': 'Merger notified to ACCC',
                    'date': '2026-01-05T00:00:00Z',
                    'url_gh': None,
                    'status': 'live',
                },
                {
                    'title': 'Determination',
                    'display_title': 'Phase 1 - initial assessment determination: Approved',
                    'date': '2026-03-01T00:00:00Z',
                    'url_gh': 'https://mergers.fyi/doc.pdf',
                    'status': 'live',
                    'determination_table_content': [
                        {'item': 'Explanation for determination', 'details': 'Long text.'},
                    ],
                },
            ],
        }
        merger.update(overrides)
        return merger

    def test_only_determination_events_with_a_document_are_carried(self):
        events = gwd.create_merger_summary(self._merger())['events']

        assert [e['display_title'] for e in events] == [
            'Phase 1 - initial assessment determination: Approved'
        ]
        assert set(events[0]) == {'date', 'display_title', 'url_gh'}

    def test_determination_event_without_a_document_is_dropped(self):
        merger = self._merger()
        merger['events'][1]['url_gh'] = None

        assert gwd.create_merger_summary(merger)['events'] == []

    def test_summary_carries_the_conditions_flag(self):
        # A conditional clearance is published as a plain "Approved", so the
        # weekly email can only mark one if the flag rides along.
        summary = gwd.create_merger_summary(self._merger(has_conditions=True))
        assert summary['has_conditions'] is True

    def test_summary_conditions_flag_defaults_to_false(self):
        assert gwd.create_merger_summary(self._merger())['has_conditions'] is False

    def test_summary_carries_no_fields_neither_consumer_reads(self):
        summary = gwd.create_merger_summary(self._merger())

        for field in ('acquirers', 'targets', 'url', 'status', 'under_appeal'):
            assert field not in summary
        # ...while the fields the page and the email do read stay put.
        assert summary['merger_id'] == 'MN-0001'
        assert summary['accc_determination'] == 'Approved'
        assert summary['merger_description'].startswith('A one-paragraph')


class TestMainWritesArchive:
    """main() should write both the live digest and a dated archive snapshot,
    and subsequent runs should dedup against the archive (not the live file)."""

    def _setup(self, monkeypatch, tmp_path, mergers, this_monday='2025-04-14'):
        start, end = _period(this_monday)
        output = tmp_path / 'digest.json'
        archive_dir = tmp_path / 'digest-archive'
        monkeypatch.setattr(gwd, 'OUTPUT_PATH', output)
        monkeypatch.setattr(gwd, 'DIGEST_ARCHIVE_DIR', archive_dir)
        monkeypatch.setattr(gwd, 'load_mergers', lambda: mergers)
        monkeypatch.setattr(gwd, 'filter_active', lambda ms: ms)
        monkeypatch.setattr(gwd, 'get_last_week_range', lambda: (start, end))
        return output, archive_dir, start

    def test_writes_both_live_and_archived_copies(self, monkeypatch, tmp_path):
        merger = {
            'merger_id': 'MN-500',
            'merger_name': 'Clearance',
            'status': merger_status.ASSESSMENT_COMPLETED,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-03-20T00:00:00Z',
            'determination_publication_date': '2025-04-16T12:00:00Z',
            'accc_determination': merger_status.APPROVED,
            'events': [],
        }
        output, archive_dir, start = self._setup(monkeypatch, tmp_path, [merger])

        gwd.main()

        assert output.exists()
        archived = archive_dir / f'digest-{start.date().isoformat()}.json'
        assert archived.exists()

        import json
        live = json.loads(output.read_text(encoding='utf-8'))
        snapshot = json.loads(archived.read_text(encoding='utf-8'))
        assert [m['merger_id'] for m in live['deals_cleared']] == ['MN-500']
        assert live == snapshot

    def test_next_week_dedups_against_archive_not_live_file(self, monkeypatch, tmp_path):
        """Simulate: week 1 runs, live digest.json is then overwritten by a
        mid-week re-run, but the dated archive from week 1 is preserved.
        When week 2's scheduled run happens, it must use the week-1 archive
        as the dedup baseline, not the (corrupted-from-its-POV) live file."""
        import json

        # Set up: a week-1 archive containing MN-600 in deals_cleared.
        week1_start, _ = _period('2025-04-07')
        archive_dir = tmp_path / 'digest-archive'
        archive_dir.mkdir()
        week1_archive = archive_dir / f'digest-{week1_start.date().isoformat()}.json'
        week1_archive.write_text(
            json.dumps({'deals_cleared': [{'merger_id': 'MN-600'}]}),
            encoding='utf-8',
        )

        # Simulate a corrupted live digest.json (e.g. left over from an
        # unrelated mid-week rerun that produced a different set).
        output = tmp_path / 'digest.json'
        output.write_text(
            json.dumps({'deals_cleared': []}),  # pretend MN-600 isn't in it
            encoding='utf-8',
        )

        # Now set up the week-2 run.
        week2_start, week2_end = _period('2025-04-14')
        monkeypatch.setattr(gwd, 'OUTPUT_PATH', output)
        monkeypatch.setattr(gwd, 'DIGEST_ARCHIVE_DIR', archive_dir)
        monkeypatch.setattr(gwd, 'get_last_week_range', lambda: (week2_start, week2_end))

        # MN-600 had a prior-week determination; without the archive dedup,
        # the 2-week lookback window would pull it back in.
        merger = {
            'merger_id': 'MN-600',
            'merger_name': 'Already emailed last week',
            'status': merger_status.ASSESSMENT_COMPLETED,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2025-03-01T00:00:00Z',
            'determination_publication_date': '2025-04-11T00:00:00Z',
            'accc_determination': merger_status.APPROVED,
            'events': [],
        }
        monkeypatch.setattr(gwd, 'load_mergers', lambda: [merger])
        monkeypatch.setattr(gwd, 'filter_active', lambda ms: ms)

        gwd.main()

        live = json.loads(output.read_text(encoding='utf-8'))
        assert live['deals_cleared'] == [], (
            "MN-600 was emailed last week (present in the archive) and must not "
            "be re-included this week even though the live digest.json was "
            "clobbered by a mid-week rerun"
        )


def _sent(monday_iso: str) -> dict:
    start, end = _period(monday_iso)
    return {'period_start': start.isoformat(), 'period_end': end.isoformat(), 'sent_at': 'x'}


class TestDigestPeriod:
    """The period reaches back to the Monday after the last digest sent."""

    def test_no_sends_on_record_is_the_week(self):
        week = _period('2027-01-11')
        assert gwd.digest_period([], week) == (*week, None)

    def test_last_week_sent_is_the_week(self):
        week = _period('2027-01-11')
        last = _sent('2027-01-04')
        assert gwd.digest_period([last], week) == (*week, last)

    def test_summer_break_is_caught_up_whichever_week_it_goes_out(self):
        last = _sent('2026-12-14')
        start, _ = _period('2026-12-21')
        for monday in ('2027-01-04', '2027-01-11'):  # sent 11 Jan, or 18 Jan
            week = _period(monday)
            assert gwd.digest_period([last], week) == (start, week[1], last)

    def test_a_rerun_after_sending_reproduces_the_digest_sent(self):
        before = _sent('2026-12-14')
        catch_up = {**_sent('2026-12-21'), 'period_end': _period('2027-01-04')[1].isoformat()}
        week = _period('2027-01-04')
        start, _ = _period('2026-12-21')
        assert gwd.digest_period([before, catch_up], week) == (start, week[1], before)

    def test_the_week_after_a_catch_up_is_a_week(self):
        catch_up = {**_sent('2026-12-21'), 'period_end': _period('2027-01-04')[1].isoformat()}
        week = _period('2027-01-11')
        assert gwd.digest_period([catch_up], week) == (*week, catch_up)

    def test_a_stale_log_is_ignored(self):
        week = _period('2027-06-07')
        assert gwd.digest_period([_sent('2026-12-14')], week) == (*week, None)

    def test_dedups_against_the_digest_that_was_sent(self, monkeypatch, tmp_path):
        """Not the unsent snapshot of the week before."""
        import json
        monkeypatch.setattr(gwd, 'DIGEST_ARCHIVE_DIR', tmp_path)
        (tmp_path / 'digest-2026-12-14.json').write_text(
            json.dumps({'deals_cleared': [{'merger_id': 'MN-1'}]}), encoding='utf-8')
        monkeypatch.setattr(gwd, 'load_mergers', lambda: [{
            'merger_id': 'MN-1', 'merger_name': 'Seen', 'status': merger_status.APPROVED,
            'accc_determination': merger_status.APPROVED,
            'determination_publication_date': '2026-12-18T12:00:00Z', 'events': [],
        }])
        monkeypatch.setattr(gwd, 'filter_active', lambda ms: ms)
        monkeypatch.setattr(gwd, 'get_last_week_range', lambda: _period('2027-01-11'))
        monkeypatch.setattr(gwd, 'load_tribunal_appeals', lambda: {})
        monkeypatch.setattr(gwd, 'link_tribunal_appeals', lambda ms, appeals: 0)
        digest = gwd.generate_weekly_digest(sent_log=[_sent('2026-12-14')])
        assert digest['period_start'] == _period('2026-12-21')[0].isoformat()
        assert digest['deals_cleared'] == []


class TestRecordSent:
    def test_appends_once(self, tmp_path):
        import json
        path = tmp_path / 'sent.json'
        digest = _sent('2026-12-14')
        assert gwd.record_sent(digest, path) is True
        assert gwd.record_sent(digest, path) is False
        sends = json.loads(path.read_text())['sent']
        assert [(e['period_start'], e['period_end']) for e in sends] == [
            (digest['period_start'], digest['period_end'])
        ]
