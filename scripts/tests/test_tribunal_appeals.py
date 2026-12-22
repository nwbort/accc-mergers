"""Tests for the Australian Competition Tribunal appeal overlay.

Covers loading tribunal_appeals.json, linking appeals onto enriched mergers
(the ``under_appeal`` flag, the ``appeal`` record and the appeal documents
folded into the event timeline), and propagation of ``under_appeal`` to the
lightweight list and Phase 2 outputs.
"""

import json
import sys
import unittest.mock
from pathlib import Path

# Mock heavy transitive imports before importing modules that need them
sys.modules.setdefault('pdfplumber', unittest.mock.MagicMock())
sys.modules.setdefault('markdownify', unittest.mock.MagicMock())
sys.modules.setdefault('requests', unittest.mock.MagicMock())

import pytest

from scripts.constants import tribunal
from scripts.generate.static_data import loaders
from scripts.generate.static_data.enrichment import (
    _join_tribunal_numbers,
    enrich_merger,
    link_tribunal_appeals,
)
from scripts.generate.static_data.outputs import list as list_out, phase2, stats


def _phase2_not_approved(merger_id='MN-0001'):
    return {
        'merger_id': merger_id,
        'merger_name': f'{merger_id} deal',
        'status': 'Assessment completed',
        'stage': 'Phase 2 - detailed assessment',
        'accc_determination': 'Not approved',
        'determination_publication_date': '2026-07-01T12:00:00Z',
        'end_of_determination_period': '2026-07-02T12:00:00Z',
        'effective_notification_datetime': '2025-11-27T12:00:00Z',
        'events': [
            {'title': 'Merger notified to ACCC', 'date': '2025-11-27T12:00:00Z'},
            {'title': 'ACCC decided notification is subject to Phase 2 review', 'date': '2026-01-29T12:00:00Z'},
        ],
    }


def _appeal(merger_id='MN-0001'):
    return {
        merger_id: {
            'tribunal_number': 'ACT 1 of 2026',
            'tribunal_url': 'https://www.competitiontribunal.gov.au/current-matters/act-1-of-2026',
            'appeal_type': tribunal.PARTY_DENIAL,
            'appellant': 'Coles',
            'filed_date': '2026-07-15',
            'documents': [
                {
                    'date': '2026-07-15',
                    'filed_by': 'Coles',
                    'description': 'Application for Review',
                    'confidentiality': 'Non-confidential',
                    'url': 'https://www.competitiontribunal.gov.au/x/Application-for-Review.pdf',
                    'url_gh': '/mergers/MN-0001/Application-for-Review.pdf',
                },
            ],
        }
    }


def _concluded_appeal(merger_id='MN-0001', outcome=None, effective_determination='Not approved'):
    outcome = outcome or tribunal.OUTCOME_AFFIRMED
    appeal = _appeal(merger_id)
    appeal[merger_id]['status'] = tribunal.APPEAL_STATUS_CONCLUDED
    appeal[merger_id]['outcome'] = outcome
    appeal[merger_id]['effective_determination'] = effective_determination
    appeal[merger_id]['concluded_date'] = '2026-11-01'
    return appeal


class TestLinkTribunalAppeals:
    def test_sets_flag_and_record(self):
        mergers = [enrich_merger(_phase2_not_approved())]
        linked = link_tribunal_appeals(mergers, _appeal())
        assert linked == 1
        m = mergers[0]
        assert m['under_appeal'] is True
        assert m['appeal']['tribunal_number'] == 'ACT 1 of 2026'
        assert m['appeal']['appeal_type'] == tribunal.PARTY_DENIAL
        assert m['appeal']['appellant'] == 'Coles'
        assert m['appeal']['status'] == tribunal.APPEAL_STATUS_CURRENT
        # Documents live on the per-matter records, not the summary.
        assert 'documents' not in m['appeal']
        assert len(m['appeals']) == 1
        assert m['appeals'][0]['tribunal_number'] == 'ACT 1 of 2026'
        assert len(m['appeals'][0]['documents']) == 1

    def test_hearing_date_propagated(self):
        # An optional scheduled hearing start date is carried through onto the
        # merger's appeal record so it can drive a "Tribunal hearing" event.
        appeal = _appeal()
        appeal['MN-0001']['hearing_date'] = '2026-11-09'
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, appeal)
        assert mergers[0]['appeal']['hearing_date'] == '2026-11-09'

    def test_hearing_date_absent_is_none(self):
        # The fixture has no hearing_date → the key is present but null, never
        # missing, so downstream consumers can read it unconditionally.
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, _appeal())
        assert mergers[0]['appeal']['hearing_date'] is None
        assert mergers[0]['appeal']['hearing_end_date'] is None

    def test_hearing_end_date_propagated(self):
        # A hearing sitting over several days carries its last day through,
        # on the summary and on the matter itself.
        appeal = _appeal()
        appeal['MN-0001']['hearing_date'] = '2026-11-09'
        appeal['MN-0001']['hearing_end_date'] = '2026-11-19'
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, appeal)
        assert mergers[0]['appeal']['hearing_end_date'] == '2026-11-19'
        assert mergers[0]['appeals'][0]['hearing_end_date'] == '2026-11-19'

    def test_missing_status_defaults_to_current(self):
        # The fixture has no explicit status → treated as a live appeal.
        appeal = _appeal()
        appeal['MN-0001'].pop('status', None)
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, appeal)
        assert mergers[0]['under_appeal'] is True
        assert mergers[0]['appeal']['status'] == tribunal.APPEAL_STATUS_CURRENT

    def test_concluded_appeal_is_not_under_appeal(self):
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, _concluded_appeal())
        m = mergers[0]
        # No longer live → badge suppressed everywhere ...
        assert m['under_appeal'] is False
        # ... but the appeal record + documents remain for the detail page.
        assert m['appeal']['status'] == tribunal.APPEAL_STATUS_CONCLUDED
        assert m['appeal']['outcome'] == tribunal.OUTCOME_AFFIRMED
        assert m['appeal']['concluded_date'] == '2026-11-01'
        assert any(e.get('is_appeal') for e in m['events'])

    def test_effective_determination_carried_through(self):
        # Party wins its refusal appeal → the merger effectively becomes Approved.
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(
            mergers,
            _concluded_appeal(outcome=tribunal.OUTCOME_SET_ASIDE, effective_determination='Approved'),
        )
        m = mergers[0]
        assert m['appeal']['effective_determination'] == 'Approved'
        # The ACCC's own determination is never rewritten.
        assert m['accc_determination'] == 'Not approved'

    def test_concluded_flag_not_propagated_to_outputs(self):
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, _concluded_appeal())
        assert list_out._lightweight(mergers[0])['under_appeal'] is False
        assert phase2.generate(mergers)['completed'][0]['under_appeal'] is False

    def test_preserves_accc_outcome(self):
        # The appeal layers on top of — never replaces — the ACCC outcome.
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, _appeal())
        assert mergers[0]['status'] == 'Assessment completed'
        assert mergers[0]['accc_determination'] == 'Not approved'

    def test_appeal_document_folded_into_events(self):
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, _appeal())
        appeal_events = [e for e in mergers[0]['events'] if e.get('is_appeal')]
        assert len(appeal_events) == 1
        ev = appeal_events[0]
        # Bare YYYY-MM-DD is promoted to the event datetime format.
        assert ev['date'] == '2026-07-15T12:00:00Z'
        assert ev['url_gh'] == '/mergers/MN-0001/Application-for-Review.pdf'
        assert ev['appeal_filed_by'] == 'Coles'
        assert ev['appeal_confidentiality'] == 'Non-confidential'
        assert ev['tribunal_number'] == 'ACT 1 of 2026'
        assert 'Application for Review' in ev['display_title']

    def test_comment_appended_to_title_in_parentheses(self):
        appeal = _appeal()
        appeal['MN-0001']['documents'][0]['comment'] = '  re application under s100S '
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, appeal)
        ev = next(e for e in mergers[0]['events'] if e.get('is_appeal'))
        assert ev['title'] == 'Application for Review (re application under s100S)'
        assert ev['display_title'] == (
            'Tribunal appeal – Application for Review (re application under s100S)'
        )
        # The uncommented title rides along so notification keys and feed ids
        # don't change when a comment is added.
        assert ev['appeal_base_title'] == 'Tribunal appeal – Application for Review'

    def test_blank_comment_leaves_title_alone(self):
        appeal = _appeal()
        appeal['MN-0001']['documents'][0]['comment'] = '   '
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, appeal)
        ev = next(e for e in mergers[0]['events'] if e.get('is_appeal'))
        assert ev['title'] == 'Application for Review'

    def test_blank_filed_by_defaults_to_tribunal(self):
        # A tribunal-issued document (order/direction/reasons) has no filing
        # party; the matter page leaves the column blank or shows a lone dash.
        # Each such value should surface as "Tribunal" in the event timeline.
        for placeholder in (None, '', '  ', '-', '–', '—', ' - '):
            appeal = _appeal()
            appeal['MN-0001']['documents'][0]['filed_by'] = placeholder
            mergers = [enrich_merger(_phase2_not_approved())]
            link_tribunal_appeals(mergers, appeal)
            ev = next(e for e in mergers[0]['events'] if e.get('is_appeal'))
            assert ev['appeal_filed_by'] == 'Tribunal', repr(placeholder)

    def test_real_filed_by_preserved(self):
        appeal = _appeal()
        appeal['MN-0001']['documents'][0]['filed_by'] = '  Coles  '
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, appeal)
        ev = next(e for e in mergers[0]['events'] if e.get('is_appeal'))
        assert ev['appeal_filed_by'] == 'Coles'

    def test_no_appeal_leaves_merger_untouched(self):
        mergers = [enrich_merger(_phase2_not_approved('MN-9999'))]
        original_event_count = len(mergers[0]['events'])
        linked = link_tribunal_appeals(mergers, _appeal('MN-0001'))
        assert linked == 0
        assert 'under_appeal' not in mergers[0]
        assert 'appeal' not in mergers[0]
        assert len(mergers[0]['events']) == original_event_count

    def test_empty_appeals_is_noop(self):
        mergers = [enrich_merger(_phase2_not_approved())]
        assert link_tribunal_appeals(mergers, {}) == 0
        assert 'under_appeal' not in mergers[0]

    def test_output_is_json_serialisable(self):
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, _appeal())
        json.dumps(mergers[0])


class TestUnderAppealPropagation:
    def test_lightweight_list_carries_flag(self):
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, _appeal())
        entry = list_out._lightweight(mergers[0])
        assert entry['under_appeal'] is True

    def test_lightweight_defaults_false(self):
        entry = list_out._lightweight(enrich_merger(_phase2_not_approved()))
        assert entry['under_appeal'] is False
        # No appeal → no appeal summary key at all (keeps list payload lean).
        assert 'appeal' not in entry

    def test_lightweight_carries_appeal_summary(self):
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(
            mergers,
            _concluded_appeal(outcome=tribunal.OUTCOME_SET_ASIDE, effective_determination='Approved'),
        )
        entry = list_out._lightweight(mergers[0])
        assert entry['appeal'] == {
            'status': tribunal.APPEAL_STATUS_CONCLUDED,
            'outcome': tribunal.OUTCOME_SET_ASIDE,
            'effective_determination': 'Approved',
        }

    def test_lightweight_carries_latest_event_date(self):
        merger = enrich_merger(_phase2_not_approved())
        # Scramble event order to pin that this is a max over dates, not
        # whichever event happens to come last in the list.
        merger['events'] = list(reversed(merger['events']))
        entry = list_out._lightweight(merger)
        assert entry['latest_event_date'] == '2026-01-29T12:00:00Z'

    def test_lightweight_latest_event_date_none_without_events(self):
        merger = enrich_merger(_phase2_not_approved())
        merger['events'] = []
        entry = list_out._lightweight(merger)
        assert entry['latest_event_date'] is None

    def test_phase2_entry_carries_flag(self):
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, _appeal())
        payload = phase2.generate(mergers)
        completed = payload['completed'][0]
        assert completed['under_appeal'] is True


class TestDashboardRecentActivity:
    def test_appeal_surfaces_as_recent_card(self):
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, _appeal())
        payload = stats.generate(mergers)
        appeal_cards = [c for c in payload['recent_mergers'] if c.get('is_appeal')]
        assert len(appeal_cards) == 1
        card = appeal_cards[0]
        assert card['merger_id'] == 'MN-0001'
        assert card['under_appeal'] is True
        assert card['tribunal_number'] == 'ACT 1 of 2026'
        # A bare filing date is promoted so it sorts against ISO datetimes.
        assert card['appeal_date'] == '2026-07-15T12:00:00Z'

    def test_appeal_date_stays_the_filing_date(self):
        # Later documents must not shift the "Appeal filed" date shown on the
        # card, nor refloat the card to the top of the dashboard: the card is
        # ranked by when the appeal was lodged, so it ages off like any other.
        appeal = _appeal()
        appeal['MN-0001']['documents'].append({
            'date': '2026-07-28',
            'filed_by': 'Australian Competition and Consumer Commission',
            'description': 'Documentary Index',
            'confidentiality': 'Non-confidential',
            'url': 'https://www.competitiontribunal.gov.au/x/Documentary-Index.pdf',
        })
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, appeal)
        card = [c for c in stats.generate(mergers)['recent_mergers'] if c.get('is_appeal')][0]
        assert card['appeal_date'] == '2026-07-15T12:00:00Z'
        assert card['effective_notification_datetime'] == '2026-07-15T12:00:00Z'

    def test_appeal_date_falls_back_to_earliest_document(self):
        # No recorded filing date → the first document stands in for it.
        appeal = _appeal()
        del appeal['MN-0001']['filed_date']
        appeal['MN-0001']['documents'].append({
            'date': '2026-07-28',
            'filed_by': 'Australian Competition and Consumer Commission',
            'description': 'Documentary Index',
            'confidentiality': 'Non-confidential',
            'url': 'https://www.competitiontribunal.gov.au/x/Documentary-Index.pdf',
        })
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, appeal)
        card = [c for c in stats.generate(mergers)['recent_mergers'] if c.get('is_appeal')][0]
        assert card['appeal_date'] == '2026-07-15T12:00:00Z'

    def test_no_appeal_means_no_appeal_card(self):
        mergers = [enrich_merger(_phase2_not_approved())]
        payload = stats.generate(mergers)
        assert not any(c.get('is_appeal') for c in payload['recent_mergers'])

    def test_appeal_card_survives_after_conclusion(self):
        # A concluded appeal is still recent activity worth surfacing.
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, _concluded_appeal())
        payload = stats.generate(mergers)
        appeal_cards = [c for c in payload['recent_mergers'] if c.get('is_appeal')]
        assert len(appeal_cards) == 1
        assert appeal_cards[0]['under_appeal'] is False


def _matter(number, appellant, filed_date, **extra):
    n = number.split()[1]
    record = {
        'tribunal_number': number,
        'tribunal_url': f'https://www.competitiontribunal.gov.au/current-matters/act-{n}-of-2026',
        'appeal_type': tribunal.PARTY_DENIAL,
        'appellant': appellant,
        'filed_date': filed_date,
        'documents': [
            {
                'date': filed_date,
                'filed_by': appellant,
                'description': 'Application for Review',
                'confidentiality': 'Non-confidential',
                'url': f'https://www.competitiontribunal.gov.au/x/{n}/Application.pdf',
            },
        ],
    }
    record.update(extra)
    return record


def _concluded(record, outcome, effective, concluded_date):
    record.update(
        status=tribunal.APPEAL_STATUS_CONCLUDED,
        outcome=outcome,
        effective_determination=effective,
        concluded_date=concluded_date,
    )
    return record


class TestAppealRecords:
    def test_list_is_returned_as_is(self):
        records = [{'tribunal_number': 'ACT 3 of 2026'}]
        assert tribunal.appeal_records(records) == records

    def test_bare_record_is_a_list_of_one(self):
        record = {'tribunal_number': 'ACT 1 of 2026'}
        assert tribunal.appeal_records(record) == [record]
        # The same object, so a caller can update it in place.
        assert tribunal.appeal_records(record)[0] is record

    def test_missing_entry_is_no_matters(self):
        assert tribunal.appeal_records(None) == []
        assert tribunal.appeal_records({}) == []
        assert tribunal.appeal_records([None, 'x', {}]) == []


class TestMultipleTribunalMatters:
    """One ACCC decision taken to the Tribunal by two applicants (MN-65005)."""

    def _link(self, *records):
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, {'MN-0001': list(records)})
        return mergers[0]

    def test_each_matter_is_kept_oldest_filing_first(self):
        m = self._link(
            _matter('ACT 4 of 2026', 'RACWA', '2026-10-05'),
            _matter('ACT 3 of 2026', 'IAG', '2026-10-01'),
        )
        assert [a['tribunal_number'] for a in m['appeals']] == [
            'ACT 3 of 2026', 'ACT 4 of 2026'
        ]
        assert all(len(a['documents']) == 1 for a in m['appeals'])

    def test_summary_joins_the_matters(self):
        m = self._link(
            _matter('ACT 3 of 2026', 'IAG', '2026-10-01'),
            _matter('ACT 4 of 2026', 'RACWA', '2026-10-05'),
        )
        assert m['under_appeal'] is True
        assert m['appeal']['appellant'] == 'IAG and RACWA'
        assert m['appeal']['tribunal_number'] == 'ACT 3 of 2026 and ACT 4 of 2026'
        assert m['appeal']['tribunal_url'].endswith('act-3-of-2026')
        assert m['appeal']['filed_date'] == '2026-10-01'
        assert m['appeal']['status'] == tribunal.APPEAL_STATUS_CURRENT

    def test_the_same_appellant_is_named_once(self):
        m = self._link(
            _matter('ACT 3 of 2026', 'IAG', '2026-10-01'),
            _matter('ACT 4 of 2026', 'IAG', '2026-10-05'),
        )
        assert m['appeal']['appellant'] == 'IAG'

    def test_every_matters_documents_reach_the_timeline(self):
        m = self._link(
            _matter('ACT 3 of 2026', 'IAG', '2026-10-01'),
            _matter('ACT 4 of 2026', 'RACWA', '2026-10-05'),
        )
        appeal_events = [e for e in m['events'] if e.get('is_appeal')]
        assert [e['tribunal_number'] for e in appeal_events] == [
            'ACT 3 of 2026', 'ACT 4 of 2026'
        ]

    def test_a_document_filed_in_both_matters_is_one_event(self):
        # One set of directions made in both matters ([2026] ACompT 3) is
        # listed on each matter's page: one timeline row, tagged with both.
        directions = {
            'date': '2026-10-09',
            'filed_by': '-',
            'description': 'Directions',
            'confidentiality': 'Non-confidential',
            'url': 'https://www.competitiontribunal.gov.au/x/2026ACOMPT0003',
            'url_gh': '/mergers/MN-0001/2026ACOMPT0003.pdf',
        }
        first = _matter('ACT 3 of 2026', 'IAG', '2026-10-01')
        second = _matter('ACT 4 of 2026', 'RACWA', '2026-10-05')
        first['documents'].append(dict(directions))
        second['documents'].append(dict(directions))
        m = self._link(first, second)
        appeal_events = [e for e in m['events'] if e.get('is_appeal')]
        assert [e['tribunal_number'] for e in appeal_events] == [
            'ACT 3 of 2026', 'ACT 3 & 4 of 2026', 'ACT 4 of 2026'
        ]
        # Each matter's own record still lists the document.
        assert all(len(a['documents']) == 2 for a in m['appeals'])

    def test_the_same_filing_made_separately_stays_two_events(self):
        # Same description and date, different documents: not merged.
        m = self._link(
            _matter('ACT 3 of 2026', 'IAG', '2026-10-05'),
            _matter('ACT 4 of 2026', 'RACWA', '2026-10-05'),
        )
        appeal_events = [e for e in m['events'] if e.get('is_appeal')]
        assert len(appeal_events) == 2

    def test_under_appeal_while_any_matter_is_current(self):
        m = self._link(
            _concluded(
                _matter('ACT 3 of 2026', 'IAG', '2026-10-01'),
                tribunal.OUTCOME_WITHDRAWN, 'Not approved', '2026-11-01',
            ),
            _matter('ACT 4 of 2026', 'RACWA', '2026-10-05'),
        )
        assert m['under_appeal'] is True
        assert m['appeal']['status'] == tribunal.APPEAL_STATUS_CURRENT
        # No outcome until every matter has concluded.
        assert m['appeal']['outcome'] is None
        assert m['appeal']['effective_determination'] is None
        assert m['appeal']['concluded_date'] is None

    def test_a_decided_matter_outranks_a_withdrawn_one(self):
        m = self._link(
            _concluded(
                _matter('ACT 3 of 2026', 'IAG', '2026-10-01'),
                tribunal.OUTCOME_SET_ASIDE, 'Approved', '2027-02-01',
            ),
            _concluded(
                _matter('ACT 4 of 2026', 'RACWA', '2026-10-05'),
                tribunal.OUTCOME_WITHDRAWN, 'Not approved', '2027-03-01',
            ),
        )
        assert m['under_appeal'] is False
        assert m['appeal']['status'] == tribunal.APPEAL_STATUS_CONCLUDED
        assert m['appeal']['outcome'] == tribunal.OUTCOME_SET_ASIDE
        assert m['appeal']['effective_determination'] == 'Approved'
        assert m['appeal']['concluded_date'] == '2027-03-01'

    def test_all_withdrawn_reads_as_withdrawn(self):
        m = self._link(
            _concluded(
                _matter('ACT 3 of 2026', 'IAG', '2026-10-01'),
                tribunal.OUTCOME_WITHDRAWN, 'Not approved', '2026-11-01',
            ),
            _concluded(
                _matter('ACT 4 of 2026', 'RACWA', '2026-10-05'),
                tribunal.OUTCOME_WITHDRAWN, 'Not approved', '2026-11-08',
            ),
        )
        assert m['appeal']['outcome'] == tribunal.OUTCOME_WITHDRAWN

    def test_hearing_is_the_earliest_among_current_matters(self):
        m = self._link(
            _concluded(
                _matter('ACT 3 of 2026', 'IAG', '2026-10-01', hearing_date='2026-11-01'),
                tribunal.OUTCOME_WITHDRAWN, 'Not approved', '2026-10-20',
            ),
            _matter('ACT 4 of 2026', 'RACWA', '2026-10-05', hearing_date='2027-02-01'),
        )
        assert m['appeal']['hearing_date'] == '2027-02-01'

    def test_hearing_end_belongs_to_the_chosen_hearing(self):
        # The end date comes from the hearing whose start was picked, not
        # from some other matter's later run.
        early = _matter('ACT 3 of 2026', 'IAG', '2026-10-01', hearing_date='2027-02-01')
        early['hearing_end_date'] = '2027-02-05'
        late = _matter('ACT 4 of 2026', 'RACWA', '2026-10-05', hearing_date='2027-03-01')
        late['hearing_end_date'] = '2027-03-10'
        m = self._link(early, late)
        assert m['appeal']['hearing_date'] == '2027-02-01'
        assert m['appeal']['hearing_end_date'] == '2027-02-05'

    def test_dashboard_card_dates_from_the_first_lodgement(self):
        first = _matter('ACT 3 of 2026', 'IAG', '2026-10-01')
        second = _matter('ACT 4 of 2026', 'RACWA', '2026-10-05')
        first['filed_date'] = second['filed_date'] = None
        m = self._link(first, second)
        card = stats._appeal_card(m)
        assert card['appeal_date'] == '2026-10-01T12:00:00Z'


class TestJoinTribunalNumbers:
    def test_shared_prefix_and_year_collapse(self):
        assert _join_tribunal_numbers(['ACT 3 of 2026', 'ACT 4 of 2026']) == 'ACT 3 & 4 of 2026'
        assert _join_tribunal_numbers(
            ['ACT 3 of 2026', 'ACT 4 of 2026', 'ACT 5 of 2026']
        ) == 'ACT 3, 4 & 5 of 2026'

    def test_different_years_are_joined_whole(self):
        assert _join_tribunal_numbers(['ACT 9 of 2026', 'ACT 1 of 2027']) == (
            'ACT 9 of 2026 & ACT 1 of 2027'
        )

    def test_one_or_none(self):
        assert _join_tribunal_numbers(['ACT 3 of 2026', 'ACT 3 of 2026']) == 'ACT 3 of 2026'
        assert _join_tribunal_numbers([None]) is None


class TestLoader:
    def test_strips_metadata_keys(self, tmp_path, monkeypatch):
        path = tmp_path / 'tribunal_appeals.json'
        path.write_text(json.dumps({'_comment': 'x', 'MN-0001': _appeal()['MN-0001']}))
        monkeypatch.setattr(loaders, 'TRIBUNAL_APPEALS_JSON', path)
        data = loaders.load_tribunal_appeals()
        assert set(data.keys()) == {'MN-0001'}

    def test_entries_are_lists(self, tmp_path, monkeypatch):
        path = tmp_path / 'tribunal_appeals.json'
        bare = _appeal()['MN-0001']
        listed = [_matter('ACT 3 of 2026', 'IAG', '2026-10-01')]
        path.write_text(json.dumps({'MN-0001': bare, 'MN-0002': listed}))
        monkeypatch.setattr(loaders, 'TRIBUNAL_APPEALS_JSON', path)
        data = loaders.load_tribunal_appeals()
        assert data == {'MN-0001': [bare], 'MN-0002': listed}

    def test_missing_file_returns_empty(self, tmp_path, monkeypatch):
        monkeypatch.setattr(loaders, 'TRIBUNAL_APPEALS_JSON', tmp_path / 'nope.json')
        assert loaders.load_tribunal_appeals() == {}


class TestRealDataFile:
    def test_committed_file_is_valid(self):
        """The checked-in overlay parses and every appeal_type is recognised."""
        repo_root = Path(__file__).resolve().parent.parent.parent
        path = repo_root / 'data' / 'processed' / 'tribunal_appeals.json'
        data = json.loads(path.read_text())
        entries = {k: v for k, v in data.items() if not k.startswith('_')}
        assert entries, 'expected at least one tribunal appeal'
        for merger_id, entry in entries.items():
            # Written as lists, one record per tribunal matter.
            assert isinstance(entry, list) and entry, merger_id
            numbers = [appeal['tribunal_number'] for appeal in entry]
            assert len(set(numbers)) == len(numbers), f'{merger_id} repeats a matter'
            for appeal in entry:
                assert appeal['tribunal_number']
                assert appeal['tribunal_url'].startswith('https://')
                assert appeal['appeal_type'] in tribunal.APPEAL_TYPES
                status = appeal.get('status', tribunal.DEFAULT_APPEAL_STATUS)
                assert status in tribunal.APPEAL_STATUSES
                if status == tribunal.APPEAL_STATUS_CONCLUDED:
                    # A concluded appeal must record what the tribunal decided.
                    assert appeal.get('outcome') in tribunal.APPEAL_OUTCOMES
                    assert appeal.get('effective_determination')
                for doc in appeal.get('documents', []):
                    assert doc['date']
                    assert doc['description']


class TestDecisionDueDate:
    """The Tribunal's statutory deadline (s 100P)."""

    COLES = {'tribunal_number': 'ACT 1 of 2026', 'filed_date': '2026-07-15'}

    def test_ninety_days_from_the_last_day_for_the_concise_statement(self):
        # The Tribunal's directions of 21 July 2026 put that at 14 August.
        assert tribunal.decision_due_date(self.COLES, '2026-07-01T12:00:00Z') == '2026-11-12'

    def test_extension_is_added(self):
        appeal = {**self.COLES, 'extension_days': 60}
        assert tribunal.decision_due_date(appeal, '2026-07-01T12:00:00Z') == '2027-01-11'

    def test_known_statement_date_counts_only_past_the_application_window(self):
        early = {**self.COLES, 'filed_date': '2026-07-02', 'concise_statement_date': '2026-07-02'}
        assert tribunal.decision_due_date(early, '2026-07-01') == '2026-10-13'
        later = {**self.COLES, 'concise_statement_date': '2026-07-20'}
        assert tribunal.decision_due_date(later, '2026-07-01') == '2026-10-18'

    def test_none_without_a_determination_the_application_follows(self):
        assert tribunal.decision_due_date(self.COLES, None) is None
        assert tribunal.decision_due_date(self.COLES, '2026-08-01') is None

    def test_an_extension_the_act_does_not_allow_is_refused(self):
        with pytest.raises(ValueError):
            tribunal.decision_due_date({**self.COLES, 'extension_days': 30}, '2026-07-01')

    def test_published_on_the_matter_and_the_latest_on_the_summary(self):
        first = {**_appeal()['MN-0001'], 'extension_days': 60}
        second = {**first, 'tribunal_number': 'ACT 2 of 2026', 'filed_date': '2026-07-10'}
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, {'MN-0001': [first, second]})
        assert [a['decision_due_date'] for a in mergers[0]['appeals']] == ['2027-01-06', '2027-01-11']
        assert mergers[0]['appeal']['decision_due_date'] == '2027-01-11'
        assert mergers[0]['appeal']['extension_days'] == 60


class TestWithdrawalEvent:
    def _events(self, *records):
        mergers = [enrich_merger(_phase2_not_approved())]
        link_tribunal_appeals(mergers, {'MN-0001': list(records)})
        return mergers[0], [e for e in mergers[0]['events'] if 'withdrawn' in e['title']]

    def test_each_withdrawn_matter_is_an_event(self):
        withdrawn = _concluded_appeal(outcome=tribunal.OUTCOME_WITHDRAWN)['MN-0001']
        other = {**_appeal()['MN-0001'], 'appellant': 'IGA'}
        merger, [event] = self._events(withdrawn, other)
        assert event['title'] == 'Appeal withdrawn by Coles'
        assert event['date'] == '2026-11-01T12:00:00Z'
        assert event['is_appeal'] is True
        # The other matter goes on.
        assert merger['under_appeal'] is True

    def test_no_event_for_a_decision_or_a_live_appeal(self):
        assert self._events(_concluded_appeal()['MN-0001'])[1] == []
        assert self._events(_appeal()['MN-0001'])[1] == []

    def test_reads_as_a_tribunal_event_in_the_feeds(self):
        from scripts.generate.static_data.outputs import recent_events
        _, [event] = self._events(_concluded_appeal(outcome=tribunal.OUTCOME_WITHDRAWN)['MN-0001'])
        assert recent_events.classify(event) == 'tribunal'
