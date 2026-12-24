"""Smoke tests for scripts/generate/static_data/outputs/*.

Each generator is fed a small enriched fixture and asserted to produce
valid, schema-correct JSON.
"""

import json
import re
import sys
import unittest.mock
from datetime import date

# Mock heavy transitive imports
sys.modules.setdefault('pdfplumber', unittest.mock.MagicMock())
sys.modules.setdefault('markdownify', unittest.mock.MagicMock())
sys.modules.setdefault('requests', unittest.mock.MagicMock())

import pytest

from scripts.constants import merger_status
from scripts import industry_division
from scripts.shard import SHARD_COUNT, party_shard, party_shard_name
from scripts.generate.static_data import anzsic, durations
from scripts.generate.static_data.enrichment import enrich_merger
from scripts.generate.static_data.outputs import (
    analysis,
    commentary as commentary_out,
    extensions,
    individual,
    industries,
    list as list_out,
    parties,
    phase2,
    questionnaires,
    stats,
    theories_of_harm,
    upcoming_events,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _raw_fixture():
    """Four mergers: determined notification, in-progress notification, waiver, suspended."""
    return [
        {
            'merger_id': 'MN-0001',
            'merger_name': 'Alpha acquires Beta',
            'status': 'Determined',
            'accc_determination': 'Approved',
            'stage': 'Phase 1 - preliminary assessment',
            'effective_notification_datetime': '2025-01-06T09:00:00Z',
            'determination_publication_date': '2025-02-05T12:00:00Z',
            'end_of_determination_period': '2025-02-20T12:00:00Z',
            'page_modified_datetime': '2025-02-05T12:30:00Z',
            'anzsic_codes': [{'code': '0600', 'name': 'Mining'}],
            'acquirers': ['Alpha Corp'],
            'targets': ['Beta Ltd'],
            'other_parties': [],
            'url': 'https://example.com/MN-0001',
            'events': [
                {'title': 'Merger notified to ACCC', 'date': '2025-01-06T09:00:00Z', 'url': 'e1'},
                {'title': 'Phase 1 - Determination', 'date': '2025-02-05T12:00:00Z', 'url': 'e2'},
            ],
        },
        {
            'merger_id': 'MN-0002',
            'merger_name': 'Gamma buys Delta',
            'status': 'Under assessment',
            'accc_determination': None,
            'stage': 'Phase 1 - preliminary assessment',
            'effective_notification_datetime': '2025-03-15T09:00:00Z',
            'determination_publication_date': None,
            'end_of_determination_period': '2026-05-01T12:00:00Z',
            'consultation_response_due_date': '2026-04-20T12:00:00Z',
            'page_modified_datetime': '2025-03-15T09:30:00Z',
            'anzsic_codes': [{'code': '0600', 'name': 'Mining'}],
            'acquirers': ['Gamma Inc'],
            'targets': ['Delta Pty'],
            'other_parties': [],
            'url': 'https://example.com/MN-0002',
            'events': [
                {'title': 'Merger notified to ACCC', 'date': '2025-03-15T09:00:00Z', 'url': 'e3'},
            ],
        },
        {
            'merger_id': 'WA-0003',
            'merger_name': 'Epsilon waiver',
            'status': 'Determined',
            'accc_determination': 'Waiver granted',
            'stage': 'Waiver',
            'effective_notification_datetime': '2025-02-01T09:00:00Z',
            'determination_publication_date': '2025-02-10T12:00:00Z',
            'page_modified_datetime': '2025-02-10T12:30:00Z',
            'anzsic_codes': [{'code': '5400', 'name': 'Transport'}],
            'acquirers': ['Epsilon Ltd'],
            'targets': ['Zeta Co'],
            'other_parties': [],
            'url': 'https://example.com/WA-0003',
            'events': [
                {'title': 'Waiver application received', 'date': '2025-02-01T09:00:00Z', 'url': 'e4'},
            ],
        },
        {
            'merger_id': 'MN-0004',
            'merger_name': 'Eta suspended',
            'status': merger_status.ASSESSMENT_SUSPENDED,
            'accc_determination': None,
            'stage': 'Phase 1 - preliminary assessment',
            'effective_notification_datetime': '2025-02-15T09:00:00Z',
            'determination_publication_date': None,
            'page_modified_datetime': '2025-02-15T09:30:00Z',
            'anzsic_codes': [],
            'acquirers': ['Eta'],
            'targets': ['Theta'],
            'other_parties': [],
            'url': 'https://example.com/MN-0004',
            'events': [
                {'title': 'Merger notified to ACCC', 'date': '2025-02-15T09:00:00Z', 'url': 'e5'},
            ],
        },
    ]


def _enriched_fixture():
    return [enrich_merger(m) for m in _raw_fixture()]


# ---------------------------------------------------------------------------
# stats
# ---------------------------------------------------------------------------

class TestStatsGenerate:
    def test_returns_valid_shape(self):
        payload = stats.generate(_enriched_fixture())
        # JSON-serialisable
        json.dumps(payload)
        # Key shape
        assert set(payload.keys()) >= {
            'total_mergers', 'total_waivers', 'by_status', 'by_determination',
            'by_waiver_determination', 'clearance_rate', 'phase_duration', 'waiver_duration',
            'top_industries', 'recent_mergers', 'recent_determinations',
        }

    def test_clearance_rate_only_counts_determined_notifications(self):
        payload = stats.generate(_enriched_fixture())
        # Of the 3 notifications (MN-0001 approved, MN-0002 in-progress,
        # MN-0004 suspended/undetermined), only MN-0001 has a published
        # determination, and it's a clearance.
        assert payload['clearance_rate'] == {'cleared': 1, 'not_cleared': 0, 'total': 1, 'rate': 1.0}

    def test_waiver_duration_baseline(self):
        payload = stats.generate(_enriched_fixture())
        # WA-0003: notified 2025-02-01 → determined 2025-02-10 (9 calendar,
        # 6 business days). It's the only completed waiver in the fixture.
        assert payload['waiver_duration']['average_days'] == 9
        assert payload['waiver_duration']['average_business_days'] == 6
        assert payload['waiver_duration']['median_business_days'] == 6

    def test_counts_split_waivers_correctly(self):
        payload = stats.generate(_enriched_fixture())
        assert payload['total_waivers'] == 1
        assert payload['total_mergers'] == 3  # 3 notifications (1 determined + 1 live + 1 suspended)

    def test_top_industries_includes_all_mergers(self):
        payload = stats.generate(_enriched_fixture())
        names = {i['name'] for i in payload['top_industries']}
        # Mining appears twice (MN-0001, MN-0002), Transport once (WA-0003)
        assert names == {'Mining', 'Transport'}
        mining = next(i for i in payload['top_industries'] if i['name'] == 'Mining')
        assert mining['count'] == 2

    def test_recent_mergers_flags_refiled_notifications(self):
        mergers = _raw_fixture()
        mergers[1]['related_merger'] = {
            'merger_id': 'WA-0003',
            'relationship': 'refiled_from',
            'merger_name': 'Epsilon waiver',
        }
        enriched = [enrich_merger(m) for m in mergers]
        payload = stats.generate(enriched)
        by_id = {m['merger_id']: m for m in payload['recent_mergers']}
        assert by_id['MN-0002']['is_refiled'] is True
        assert by_id['MN-0001']['is_refiled'] is False

    def test_recent_mergers_break_same_day_ties_by_register_timestamp(self):
        # Two notifications on the same (nominal-midday) day. The one that
        # actually landed on the register later — higher page_modified_datetime —
        # must sort above the earlier one, rather than by insertion/name order.
        mergers = _raw_fixture()
        for m in mergers:
            m['effective_notification_datetime'] = '2026-05-01T12:00:00Z'
        early = next(m for m in mergers if m['merger_id'] == 'MN-0001')
        late = next(m for m in mergers if m['merger_id'] == 'MN-0002')
        early['page_modified_datetime'] = '2026-05-01T09:00:00+10:00'
        late['page_modified_datetime'] = '2026-05-01T16:30:00+10:00'
        enriched = [enrich_merger(m) for m in mergers]
        payload = stats.generate(enriched)
        order = [m['merger_id'] for m in payload['recent_mergers']]
        assert order.index('MN-0002') < order.index('MN-0001')

    def test_recent_determinations_flag_conditional_approvals(self):
        # A conditional clearance is published as a plain "Approved"; the card
        # grid needs has_conditions to tell the two apart.
        mergers = _raw_fixture()
        conditional = next(m for m in mergers if m['merger_id'] == 'MN-0001')
        conditional['accc_determination_raw'] = 'Approved subject to conditions'
        enriched = [enrich_merger(m) for m in mergers]
        payload = stats.generate(enriched)
        by_id = {
            d['merger_id']: d for d in payload['recent_determinations']
            if d['determination_type'] == 'final'
        }
        assert by_id['MN-0001']['determination'] == merger_status.APPROVED
        assert by_id['MN-0001']['has_conditions'] is True
        assert by_id['WA-0003']['has_conditions'] is False

    def test_by_determination_splits_conditional_phase_1_approvals(self):
        # Mirrors the Phase 2 chart: a Phase 1 clearance granted subject to
        # conditions counts apart from an unconditional "Approved", instead of
        # being folded into the same doughnut segment.
        mergers = _raw_fixture()
        conditional = next(m for m in mergers if m['merger_id'] == 'MN-0001')
        conditional['accc_determination_raw'] = 'Approved subject to conditions'
        enriched = [enrich_merger(m) for m in mergers]
        payload = stats.generate(enriched)
        assert payload['by_determination'][merger_status.APPROVED_WITH_CONDITIONS] == 1
        assert merger_status.APPROVED_WITH_CONDITIONS not in payload.get(
            'by_phase_2_determination', {}
        )

    def test_recent_determinations_includes_ceased_assessments(self):
        mergers = _raw_fixture()
        mergers.append({
            'merger_id': 'MN-0006',
            'merger_name': 'Lambda ceased',
            'status': merger_status.ASSESSMENT_CEASED,
            'accc_determination': None,
            'stage': 'Phase 1 - preliminary assessment',
            'effective_notification_datetime': '2026-01-10T09:00:00Z',
            'determination_publication_date': None,
            'end_of_determination_period': '2026-03-01T12:00:00Z',
            'page_modified_datetime': '2026-02-15T12:30:00Z',
            'anzsic_codes': [],
            'acquirers': ['Lambda'],
            'targets': ['Mu'],
            'other_parties': [],
            'url': 'https://example.com/MN-0006',
            'events': [
                {'title': 'Merger notified to ACCC', 'date': '2026-01-10T09:00:00Z'},
                {'title': 'Consideration of Notification ceased', 'date': '2026-02-15T12:00:00Z'},
            ],
        })
        enriched = [enrich_merger(m) for m in mergers]
        payload = stats.generate(enriched)
        ceased = [
            d for d in payload['recent_determinations']
            if d.get('determination_type') == 'ceased'
        ]
        assert any(d['merger_id'] == 'MN-0006' for d in ceased)
        entry = next(d for d in ceased if d['merger_id'] == 'MN-0006')
        assert entry['determination'] == merger_status.ASSESSMENT_CEASED
        assert entry['determination_date'] == '2026-02-15T12:00:00Z'

    @staticmethod
    def _determinations_with_appeal(**appeal):
        enriched = [enrich_merger(m) for m in _raw_fixture()]
        merger = next(m for m in enriched if m['merger_id'] == 'MN-0001')
        merger['accc_determination'] = merger_status.NOT_APPROVED
        # Decided the same day as another matter's determination, which the
        # register touched later.
        other = next(m for m in enriched if m['merger_id'] == 'WA-0003')
        other['determination_publication_date'] = '2026-12-22T12:00:00Z'
        other['page_modified_datetime'] = '2026-12-22T17:00:00+11:00'
        merger['appeal'] = {'status': 'concluded', 'concluded_date': '2026-12-22', **appeal}
        return stats.generate(enriched)['recent_determinations']

    def test_recent_determinations_includes_tribunal_decisions(self):
        cards = self._determinations_with_appeal(
            outcome='set_aside', effective_determination='Approved',
        )
        assert cards[0]['merger_id'] == 'MN-0001'
        assert cards[0]['determination_type'] == 'tribunal'
        assert cards[0]['determination'] == merger_status.APPROVED
        assert cards[0]['determination_date'] == '2026-12-22T12:00:00Z'
        assert cards[0]['appeal']['outcome'] == 'set_aside'
        # The ACCC's own determination keeps its card, unchanged.
        original = next(
            c for c in cards
            if c['merger_id'] == 'MN-0001' and c['determination_type'] == 'final'
        )
        assert original['determination'] == merger_status.NOT_APPROVED

    def test_recent_determinations_leaves_out_undecided_appeals(self):
        for appeal in (
            {'status': 'current', 'concluded_date': None, 'outcome': None},
            {'outcome': 'withdrawn', 'effective_determination': 'Not approved'},
        ):
            cards = self._determinations_with_appeal(**appeal)
            assert not [c for c in cards if c['determination_type'] == 'tribunal']

    def test_recent_determinations_includes_phase_2_referrals(self):
        mergers = _raw_fixture()
        mergers.append({
            'merger_id': 'MN-0005',
            'merger_name': 'Iota proceeds to phase 2',
            'status': merger_status.UNDER_ASSESSMENT,
            'accc_determination': None,
            'stage': 'Phase 2 - detailed assessment',
            'effective_notification_datetime': '2026-03-03T09:00:00Z',
            'determination_publication_date': None,
            'end_of_determination_period': '2026-08-01T12:00:00Z',
            'page_modified_datetime': '2026-04-16T12:30:00Z',
            'anzsic_codes': [],
            'acquirers': ['Iota'],
            'targets': ['Kappa'],
            'other_parties': [],
            'url': 'https://example.com/MN-0005',
            'events': [
                {'title': 'Merger notified to ACCC', 'date': '2026-03-03T09:00:00Z', 'url': 'e6'},
                {'title': 'Decision to Proceed to a Phase 2 review', 'date': '2026-04-16T12:00:00Z', 'url': 'e7'},
            ],
        })
        enriched = [enrich_merger(m) for m in mergers]
        payload = stats.generate(enriched)
        phase_transitions = [
            d for d in payload['recent_determinations']
            if d.get('determination_type') == 'phase_transition'
        ]
        assert any(d['merger_id'] == 'MN-0005' for d in phase_transitions)
        phase_2 = next(d for d in phase_transitions if d['merger_id'] == 'MN-0005')
        assert phase_2['determination'] == merger_status.REFERRED_TO_PHASE_2
        assert phase_2['determination_date'] == '2026-04-16T12:00:00Z'


def _phase_2_fixture():
    """Four Phase 2 matters: two determined, one ceased, one still running."""
    return _raw_fixture() + [
        {
            'merger_id': 'MN-0007',
            'merger_name': 'Nu not approved in phase 2',
            'status': merger_status.ASSESSMENT_COMPLETED,
            'accc_determination': merger_status.NOT_APPROVED,
            'stage': 'Phase 2 - detailed assessment',
            'effective_notification_datetime': '2026-01-05T09:00:00Z',
            'determination_publication_date': '2026-06-10T12:00:00Z',
            'page_modified_datetime': '2026-06-10T12:30:00Z',
            'anzsic_codes': [],
            'acquirers': ['Nu'],
            'targets': ['Xi'],
            'other_parties': [],
            'url': 'https://example.com/MN-0007',
            'events': [
                {'title': 'Merger notified to ACCC', 'date': '2026-01-05T09:00:00Z'},
                {'title': 'Decision to Proceed to a Phase 2 review', 'date': '2026-03-02T12:00:00Z'},
            ],
        },
        {
            'merger_id': 'MN-0008',
            'merger_name': 'Omicron withdrew from phase 2',
            'status': merger_status.ASSESSMENT_CEASED,
            'accc_determination': None,
            'stage': 'Phase 2 - detailed assessment',
            'effective_notification_datetime': '2026-01-20T09:00:00Z',
            'determination_publication_date': None,
            'page_modified_datetime': '2026-07-01T12:30:00Z',
            'anzsic_codes': [],
            'acquirers': ['Omicron'],
            'targets': ['Pi'],
            'other_parties': [],
            'url': 'https://example.com/MN-0008',
            'events': [
                {'title': 'Merger notified to ACCC', 'date': '2026-01-20T09:00:00Z'},
                {'title': 'Decision to Proceed to a Phase 2 review', 'date': '2026-03-16T12:00:00Z'},
                {'title': 'Consideration of Notification ceased', 'date': '2026-07-01T12:00:00Z'},
            ],
        },
        {
            'merger_id': 'MN-0009',
            'merger_name': 'Rho still in phase 2',
            'status': merger_status.UNDER_ASSESSMENT,
            'accc_determination': None,
            'stage': 'Phase 2 - detailed assessment',
            'effective_notification_datetime': '2026-04-01T09:00:00Z',
            'determination_publication_date': None,
            'end_of_determination_period': '2026-11-02T12:00:00Z',
            'page_modified_datetime': '2026-06-01T12:30:00Z',
            'anzsic_codes': [],
            'acquirers': ['Rho'],
            'targets': ['Sigma'],
            'other_parties': [],
            'url': 'https://example.com/MN-0009',
            'events': [
                {'title': 'Merger notified to ACCC', 'date': '2026-04-01T09:00:00Z'},
                {'title': 'Decision to Proceed to a Phase 2 review', 'date': '2026-05-20T12:00:00Z'},
            ],
        },
        {
            'merger_id': 'MN-0010',
            'merger_name': 'Mu approved in phase 2 on undertakings',
            'status': merger_status.ASSESSMENT_COMPLETED,
            'accc_determination': merger_status.APPROVED,
            'stage': 'Phase 2 - detailed assessment',
            'effective_notification_datetime': '2025-12-01T09:00:00Z',
            'determination_publication_date': '2026-05-11T12:00:00Z',
            'page_modified_datetime': '2026-05-11T12:30:00Z',
            'anzsic_codes': [],
            'acquirers': ['Mu'],
            'targets': ['Tau'],
            'other_parties': [],
            'url': 'https://example.com/MN-0010',
            'events': [
                {'title': 'Merger notified to ACCC', 'date': '2025-12-01T09:00:00Z'},
                {'title': 'Decision to Proceed to a Phase 2 review', 'date': '2026-02-02T12:00:00Z'},
                {'title': 'ACCC accepted s 87B undertaking', 'date': '2026-05-11T12:00:00Z'},
            ],
        },
    ]


class TestStatsPhase2Determinations:
    """by_phase_2_determination: the dashboard's Phase 2 outcome doughnut."""

    def test_counts_determinations_and_withdrawals(self):
        payload = stats.generate([enrich_merger(m) for m in _phase_2_fixture()])
        # MN-0010's approval came with a s 87B undertaking, so it counts apart
        # from an unconditional clearance. The ceased matter is charted as its
        # own outcome — a Phase 2 review the parties dropped out of, never
        # determined — while MN-0009, still in Phase 2, has none to count yet.
        assert payload['by_phase_2_determination'] == {
            merger_status.APPROVED_WITH_CONDITIONS: 1,
            merger_status.NOT_APPROVED: 1,
            merger_status.ASSESSMENT_CEASED: 1,
        }

    def test_unconditional_approval_keeps_the_plain_label(self):
        mergers = _phase_2_fixture()
        conditional = next(m for m in mergers if m['merger_id'] == 'MN-0010')
        conditional['events'] = [
            e for e in conditional['events'] if '87B' not in e['title']
        ]
        payload = stats.generate([enrich_merger(m) for m in mergers])
        assert payload['by_phase_2_determination'][merger_status.APPROVED] == 1
        assert merger_status.APPROVED_WITH_CONDITIONS not in payload['by_phase_2_determination']

    def test_phase_1_determinations_stay_separate(self):
        payload = stats.generate([enrich_merger(m) for m in _phase_2_fixture()])
        # A Phase 2 outcome must not leak into the Phase 1 chart: all four
        # referred matters count once there, as "Referred to phase 2".
        assert payload['by_determination'][merger_status.REFERRED_TO_PHASE_2] == 4
        assert merger_status.ASSESSMENT_CEASED not in payload['by_determination']

    def test_reconciles_with_phase_2_tracker(self):
        enriched = [enrich_merger(m) for m in _phase_2_fixture()]
        payload = stats.generate(enriched)
        tracker = phase2.generate(enriched)
        assert sum(payload['by_phase_2_determination'].values()) == tracker['count']['completed']


class TestStatsMedianMatchesAnalysis:
    """stats.py and analysis.py must agree on 'median Phase 1 duration'.

    Regression test for the two modules previously disagreeing on
    even-length duration lists: stats.py took the upper-middle element
    while analysis.py used statistics.median (average of the two middle
    values).
    """

    def test_even_length_duration_list_medians_agree(self):
        mergers = [
            {
                'merger_id': f'MN-800{i}',
                'merger_name': f'Merger {i}',
                'status': 'Determined',
                'accc_determination': 'Approved',
                'stage': 'Phase 1 - preliminary assessment',
                'effective_notification_datetime': notified,
                'determination_publication_date': determined,
                'end_of_determination_period': determined,
                'page_modified_datetime': determined,
                'anzsic_codes': [],
                'acquirers': [f'Acquirer {i}'],
                'targets': [f'Target {i}'],
                'other_parties': [],
                'url': f'https://example.com/MN-800{i}',
                'events': [
                    {'title': 'Merger notified to ACCC', 'date': notified},
                    {'title': 'Phase 1 - Determination', 'date': determined},
                ],
            }
            for i, (notified, determined) in enumerate([
                ('2025-01-06T09:00:00Z', '2025-01-15T12:00:00Z'),
                ('2025-02-03T09:00:00Z', '2025-02-19T12:00:00Z'),
                ('2025-03-03T09:00:00Z', '2025-03-25T12:00:00Z'),
                ('2025-04-07T09:00:00Z', '2025-05-06T12:00:00Z'),
            ])
        ]
        enriched = [enrich_merger(m) for m in mergers]

        stats_payload = stats.generate(enriched)
        analysis_payload = analysis.generate(enriched)

        assert stats_payload['phase_duration']['median_business_days'] == (
            analysis_payload['phase1_duration']['stats']['median']
        )
        assert stats_payload['phase_duration']['median_days'] == (
            analysis_payload['phase1_duration']['calendar_stats']['median']
        )


class TestSubjectMediansUseTrueMedian:
    """Per-subject medians (industry / party / refiled, all of which come from
    durations.duration_stats) must use the same true-median convention as the
    stats.json baselines they are charted directly against
    (PhaseDurationComparison), not the upper-middle element.
    """

    def test_even_length_duration_list_averages_the_middle_pair(self):
        # Four completed Phase 1 reviews with calendar durations 4/6/8/10 days:
        # true median is 7; the old sorted[len//2] convention gave 8.
        mergers = [
            {
                'merger_id': f'MN-810{i}',
                'is_waiver': False,
                'effective_notification_datetime': start,
                'phase_1_determination_date': end,
            }
            for i, (start, end) in enumerate([
                ('2025-06-02', '2025-06-06'),
                ('2025-06-02', '2025-06-08'),
                ('2025-06-02', '2025-06-10'),
                ('2025-06-02', '2025-06-12'),
            ])
        ]
        assert durations.phase_1_duration_stats(mergers)['median_days'] == 7

    def test_duration_stats_returns_none_without_completed_reviews(self):
        # Every subject omits the block rather than publishing empty stats.
        assert durations.duration_stats([], []) is None


# ---------------------------------------------------------------------------
# industries
# ---------------------------------------------------------------------------

class TestIndustriesGenerateIndex:
    def test_returns_valid_shape(self):
        payload = industries.generate_index(_enriched_fixture())
        json.dumps(payload)
        assert 'industries' in payload
        assert all('code' in i and 'name' in i and 'merger_count' in i for i in payload['industries'])

    def test_sorts_by_count_desc(self):
        payload = industries.generate_index(_enriched_fixture())
        counts = [i['merger_count'] for i in payload['industries']]
        assert counts == sorted(counts, reverse=True)

    def test_total_mergers_counts_unique_mergers(self):
        # MN-0001, MN-0002 (Mining) + WA-0003 (Transport); MN-0004 has no codes.
        # A merger tagged to multiple industries must only count once.
        payload = industries.generate_index(_enriched_fixture())
        assert payload['total_mergers'] == 3
        assert payload['total_industries'] == 2

    def test_splits_counts_into_notifications_and_waivers(self):
        payload = industries.generate_index(_enriched_fixture())
        assert payload['total_notifications'] == 2
        assert payload['total_waivers'] == 1
        for i in payload['industries']:
            assert i['notification_count'] + i['waiver_count'] == i['merger_count']


def _division_file(tmp_path, stem):
    with open(tmp_path / 'industries' / f'{stem}.json') as f:
        return json.load(f)


def _node(tmp_path, stem, code):
    """One node out of its division file, with merger ids re-expanded.

    The Python side never needs to rehydrate a node in anger — the frontend does
    that in ``frontend/src/utils/industryNode.js`` — so this is deliberately a
    thin local helper rather than a second implementation to keep in step.
    """
    payload = _division_file(tmp_path, stem)
    node = dict(payload['nodes'][code])
    node['mergers'] = [payload['mergers'][i] for i in node['mergers']]
    return node


class TestIndustriesDetailFiles:
    # The fixture tags MN-0001/MN-0002 to ANZSIC class 0600 (Coal Mining, a real
    # node under division B) and WA-0003 to 5400 — an "orphan": not a real
    # ANZSIC node, but a code whose division is still derivable (subdivision 54
    # is under J), so that is where it has to be filed.

    def test_writes_one_file_per_division_plus_orphans(self, tmp_path):
        n = industries.generate_detail_files(_enriched_fixture(), tmp_path)
        assert n == len(industry_division.all_file_names())
        written = {p.name for p in (tmp_path / 'industries').glob('*.json')}
        assert written == set(industry_division.all_file_names())

    def test_every_anzsic_node_has_an_entry(self, tmp_path):
        """Packing the files changed the layout, not the coverage: every node in
        the tree is still an addressable page."""
        industries.generate_detail_files(_enriched_fixture(), tmp_path)
        seen = set()
        for name in industry_division.all_file_names():
            seen |= set(_division_file(tmp_path, name[:-len('.json')])['nodes'])
        assert seen == set(anzsic.hierarchy()) | {'5400'}

    def test_nodes_are_filed_under_their_own_division(self, tmp_path):
        industries.generate_detail_files(_enriched_fixture(), tmp_path)
        for name in industry_division.all_file_names():
            payload = _division_file(tmp_path, name[:-len('.json')])
            for code in payload['nodes']:
                assert industry_division.division_file_name(code) == name

    def test_class_node_contents(self, tmp_path):
        industries.generate_detail_files(_enriched_fixture(), tmp_path)
        data = _node(tmp_path, 'B', '0600')
        # Name and level come from the official ANZSIC tree, not the merger tag.
        assert data['name'] == 'Coal Mining'
        assert data['level'] == 'class'
        # Parent and children are bare codes — the reader looks the rest up in
        # the same file rather than the generator repeating every name.
        assert data['parent'] == '060'
        assert data['children'] == []  # classes are leaves
        assert data['count'] == 2
        # _latest_date should have been stripped
        assert all('_latest_date' not in m for m in data['mergers'])
        # Per-merger phase + aggregate stat breakdown are present
        assert all(m['phase'] in ('Phase 1', 'Phase 2', 'Waiver') for m in data['mergers'])
        assert data['phase_1_count'] == 2
        assert data['phase_2_count'] == 0
        assert data['waiver_count'] == 0
        assert data['active_count'] == 1

    def test_no_ancestors_stored_on_the_node(self, tmp_path):
        """The breadcrumb is walked from the parent chain by the reader. Storing
        it would repeat the same division name on every node in the file."""
        industries.generate_detail_files(_enriched_fixture(), tmp_path)
        payload = _division_file(tmp_path, 'B')
        assert 'ancestors' not in payload['nodes']['0600']
        # …but the chain it's walked from is intact.
        assert payload['nodes']['060']['parent'] == '06'
        assert payload['nodes']['06']['parent'] == 'B'
        assert payload['nodes']['B']['parent'] is None

    def test_merger_summaries_are_stored_once_per_file(self, tmp_path):
        """The whole point of the layout: a merger tagged at a class rolls up
        onto its group, subdivision and division, and used to have its summary
        written out four times over."""
        industries.generate_detail_files(_enriched_fixture(), tmp_path)
        payload = _division_file(tmp_path, 'B')
        assert sorted(payload['mergers']) == ['MN-0001', 'MN-0002']
        for code in ('0600', '060', '06', 'B'):
            assert payload['nodes'][code]['mergers'] == ['MN-0001', 'MN-0002'] or set(
                payload['nodes'][code]['mergers']
            ) == {'MN-0001', 'MN-0002'}

    def test_summary_carries_follow_notification_dates(self, tmp_path):
        # The per-merger summary exposes the filing + determination dates that
        # drive industry-follow notifications on the frontend.
        industries.generate_detail_files(_enriched_fixture(), tmp_path)
        by_id = _division_file(tmp_path, 'B')['mergers']
        # Determined notification: both dates present.
        assert by_id['MN-0001']['notification_date'] == '2025-01-06T09:00:00Z'
        assert by_id['MN-0001']['determination_date'] == '2025-02-05T12:00:00Z'
        # In-progress notification: filed but no determination yet.
        assert by_id['MN-0002']['notification_date'] == '2025-03-15T09:00:00Z'
        assert by_id['MN-0002']['determination_date'] is None

    def test_mergers_roll_up_to_ancestors(self, tmp_path):
        industries.generate_detail_files(_enriched_fixture(), tmp_path)
        # The group/subdivision/division above 0600 aggregate its mergers,
        # deduped by merger_id.
        for code in ('060', '06', 'B'):
            node = _node(tmp_path, 'B', code)
            ids = {m['merger_id'] for m in node['mergers']}
            assert ids == {'MN-0001', 'MN-0002'}
            assert node['count'] == 2
        # A child's merger count isn't stored — the reader takes it off the
        # child's own entry in the same file.
        payload = _division_file(tmp_path, 'B')
        assert payload['nodes']['060']['children'] == ['0600']
        assert payload['nodes']['0600']['count'] == 2
        assert payload['nodes']['060']['level'] == 'group'

    def test_empty_divisions_still_get_a_file(self, tmp_path):
        """Every node in the tree is a real page; an empty one says so rather
        than 404ing."""
        industries.generate_detail_files(_enriched_fixture(), tmp_path)
        payload = _division_file(tmp_path, 'P')  # Education and Training
        assert payload['division'] == 'P'
        assert payload['mergers'] == {}
        assert payload['nodes']['P']['count'] == 0
        assert payload['nodes']['P']['mergers'] == []

    def test_orphan_code_is_filed_where_the_frontend_will_look(self, tmp_path):
        """An orphan is placed by the same rule as a real node, because that
        rule is all the frontend has to go on. 5400 isn't an ANZSIC node, but
        its division is derivable — parking it in _orphans.json would put it
        somewhere the SPA would never ask for."""
        industries.generate_detail_files(_enriched_fixture(), tmp_path)
        assert industry_division.division_file_name('5400') == 'J.json'
        assert '5400' not in _division_file(
            tmp_path, industry_division.ORPHAN_FILE_STEM
        )['nodes']
        data = _node(tmp_path, 'J', '5400')
        assert data['name'] is None
        assert data['level'] is None
        assert data['parent'] is None
        assert data['children'] == []
        assert data['count'] == 1

    def test_orphan_with_no_derivable_division_falls_to_the_orphan_file(self, tmp_path):
        mergers = _enriched_fixture()
        mergers[-1]['anzsic_codes'] = [{'code': '06/10', 'name': 'Mistyped tag'}]
        industries.generate_detail_files(mergers, tmp_path)
        payload = _division_file(tmp_path, industry_division.ORPHAN_FILE_STEM)
        assert payload['division'] is None
        assert payload['nodes']['06/10']['count'] == 1

    def test_orphan_file_is_written_even_when_empty(self, tmp_path):
        """The frontend falls back to this file for any code it can't place, so
        it has to exist rather than 404 into the SPA's index.html. Nothing in
        the fixture lands there."""
        industries.generate_detail_files(_enriched_fixture(), tmp_path)
        payload = _division_file(tmp_path, industry_division.ORPHAN_FILE_STEM)
        assert payload['nodes'] == {}
        assert payload['mergers'] == {}

    def test_includes_phase_duration(self, tmp_path):
        industries.generate_detail_files(_enriched_fixture(), tmp_path)
        mining = _node(tmp_path, 'B', '0600')
        # MN-0001 completed (notified 2025-01-06 → determined 2025-02-05).
        assert mining['phase_duration']['average_days'] == 30
        assert mining['phase_duration']['completed_count'] == 1
        # Mining is notifications only — no waiver duration. An absent duration
        # is omitted rather than written as null on all 825 nodes.
        assert 'waiver_duration' not in mining
        # The orphan code is a single waiver — no Phase 1 duration, but it does
        # have a waiver duration (notified 2025-02-01 → determined 2025-02-10).
        transport = _node(tmp_path, 'J', '5400')
        assert 'phase_duration' not in transport
        assert transport['waiver_duration']['average_days'] == 9
        assert transport['waiver_duration']['average_business_days'] == 6
        assert transport['waiver_duration']['completed_count'] == 1

    def test_prunes_the_per_node_files_it_replaced(self, tmp_path):
        """The 825 one-file-per-node payloads this layout retired have to go, or
        Pages keeps serving them against the 20,000-file cap."""
        (tmp_path / 'industries').mkdir(parents=True)
        (tmp_path / 'industries' / '0600.json').write_text('{"stale": true}')
        industries.generate_detail_files(_enriched_fixture(), tmp_path)
        assert not (tmp_path / 'industries' / '0600.json').exists()


# ---------------------------------------------------------------------------
# Phase 1 duration (shared across stats / industries / analysis)
# ---------------------------------------------------------------------------

def _referred_then_completed_phase_2_raw():
    """A matter referred to Phase 2 whose Phase 2 has since concluded.

    Its published determination is the *Phase 2* outcome months after
    notification; Phase 1 ended at the referral on 2026-01-20.
    """
    return {
        'merger_id': 'MN-7000',
        'merger_name': 'Referred then approved at Phase 2',
        'status': 'Assessment completed',
        'accc_determination': 'Approved',
        'stage': 'Phase 2 - detailed assessment',
        'effective_notification_datetime': '2025-10-10T12:00:00Z',
        'determination_publication_date': '2026-06-02T12:00:00Z',
        'page_modified_datetime': '2026-06-02T12:30:00Z',
        'anzsic_codes': [{'code': '0600', 'name': 'Mining'}],
        'acquirers': ['Nu'],
        'targets': ['Xi'],
        'other_parties': [],
        'url': 'https://example.com/MN-7000',
        'events': [
            {'title': 'Merger notified to ACCC', 'date': '2025-10-10T12:00:00Z'},
            {'title': 'Decision to Proceed to a Phase 2 review', 'date': '2026-01-20T12:00:00Z'},
            {'title': 'Phase 2 - Determination', 'date': '2026-06-02T12:00:00Z'},
        ],
    }


def _referred_still_in_phase_2_raw():
    """A matter referred to Phase 2 whose Phase 2 is still open.

    Phase 1 concluded at the referral (2026-01-20) so it is a *completed* Phase
    1 review, but no final determination has been published yet
    (``determination_publication_date`` is ``None``). This is the case the
    analysis overall figures used to silently drop.
    """
    return {
        'merger_id': 'MN-7001',
        'merger_name': 'Referred, Phase 2 still running',
        'status': 'Under assessment',
        'accc_determination': None,
        'stage': 'Phase 2 - detailed assessment',
        'effective_notification_datetime': '2025-10-10T12:00:00Z',
        'determination_publication_date': None,
        'page_modified_datetime': '2026-01-20T12:30:00Z',
        'anzsic_codes': [{'code': '0600', 'name': 'Mining'}],
        'acquirers': ['Nu'],
        'targets': ['Xi'],
        'other_parties': [],
        'url': 'https://example.com/MN-7001',
        'events': [
            {'title': 'Merger notified to ACCC', 'date': '2025-10-10T12:00:00Z'},
            {'title': 'Decision to Proceed to a Phase 2 review', 'date': '2026-01-20T12:00:00Z'},
        ],
    }


class TestAnalysisOverallMatchesStatsPopulation:
    """The analysis overall Phase 1 figures must cover the same population as
    stats.json and the analysis per-industry bars.

    Regression test for the overall bar being computed only over matters with a
    published ``determination_publication_date``, which dropped matters referred
    to Phase 2 that were still in Phase 2 — even though their Phase 1 had
    concluded (at referral) and every other Phase 1 duration figure on the site
    counted them. The result was an overall average that didn't line up with the
    "All industries" baseline on the industry pages (stats.json) or with the
    chart's own per-industry bars.
    """

    def test_referred_still_open_matter_is_counted_in_overall(self):
        enriched = enrich_merger(_referred_still_in_phase_2_raw())
        payload = analysis.generate([enriched])
        # Its Phase 1 concluded at referral, so it counts as one completed review.
        assert payload['phase1_duration']['stats']['count'] == 1
        assert payload['phase1_duration']['stats']['average'] is not None

    def test_overall_matches_stats_and_industry_bars(self):
        # A mix: one cleared-in-Phase-1 matter, one referred-then-concluded, and
        # one referred-still-open. All three are completed Phase 1 reviews.
        raws = [
            _referred_then_completed_phase_2_raw(),
            _referred_still_in_phase_2_raw(),
            {
                'merger_id': 'MN-7002',
                'merger_name': 'Cleared in Phase 1',
                'status': 'Assessment completed',
                'accc_determination': 'Approved',
                'stage': 'Phase 1 - preliminary assessment',
                'effective_notification_datetime': '2025-11-03T12:00:00Z',
                'determination_publication_date': '2025-11-20T12:00:00Z',
                'page_modified_datetime': '2025-11-20T12:30:00Z',
                'anzsic_codes': [{'code': '0600', 'name': 'Mining'}],
                'acquirers': ['Al'],
                'targets': ['Be'],
                'other_parties': [],
                'url': 'https://example.com/MN-7002',
                'events': [
                    {'title': 'Merger notified to ACCC', 'date': '2025-11-03T12:00:00Z'},
                    {'title': 'Phase 1 - Determination', 'date': '2025-11-20T12:00:00Z'},
                ],
            },
        ]
        enriched = [enrich_merger(r) for r in raws]

        analysis_payload = analysis.generate(enriched)
        stats_payload = stats.generate(enriched)

        overall = analysis_payload['phase1_duration']['stats']
        # All three matters are completed Phase 1 reviews, so the count and
        # average must match the stats.json baseline exactly.
        assert overall['count'] == 3
        assert overall['average'] == round(
            stats_payload['phase_duration']['average_business_days'], 1
        )
        assert overall['median'] == stats_payload['phase_duration']['median_business_days']

        # And the single ANZSIC division present must agree with the overall bar,
        # since every matter is tagged to Mining (0600 → division B).
        industry_bars = analysis_payload['industry_phase1_duration']
        assert len(industry_bars) == 1
        assert industry_bars[0]['count'] == overall['count']
        assert industry_bars[0]['average_business_days'] == overall['average']


class TestPhase1DurationExcludesPhase2Clock:
    """A Phase-2-referred matter must be measured to the referral date, never
    to the later Phase 2 determination, which would inflate Phase 1 durations.
    """

    def test_collect_uses_referral_date_not_phase_2_determination(self):
        from scripts.generate.static_data.business_days import (
            calculate_business_days,
            calculate_calendar_days,
        )
        from scripts.generate.static_data.durations import collect_phase_1_durations

        enriched = enrich_merger(_referred_then_completed_phase_2_raw())
        cal, bus = collect_phase_1_durations([enriched])

        # Phase 1 ran notification → referral (2025-10-10 → 2026-01-20), not
        # notification → Phase 2 determination (→ 2026-06-02).
        assert bus == [calculate_business_days('2025-10-10T12:00:00Z', '2026-01-20T12:00:00Z')]
        assert cal == [calculate_calendar_days('2025-10-10T12:00:00Z', '2026-01-20T12:00:00Z')]

    def test_stats_phase_duration_not_inflated(self):
        enriched = enrich_merger(_referred_then_completed_phase_2_raw())
        payload = stats.generate([enriched])
        # The full notification → Phase 2 span is ~165 business days; Phase 1
        # alone is well under the 30-business-day statutory window plus the
        # Christmas shutdown — comfortably below 80.
        assert payload['phase_duration']['average_business_days'] < 80

    def test_industries_phase_duration_counts_referred_matter(self, tmp_path):
        industries.generate_detail_files([enrich_merger(_referred_then_completed_phase_2_raw())], tmp_path)
        mining = _node(tmp_path, 'B', '0600')
        # The referred matter has a concluded Phase 1, so it is counted...
        assert mining['phase_duration']['completed_count'] == 1
        # ...but at its Phase 1 length, not the Phase 2 span.
        assert mining['phase_duration']['average_business_days'] < 80

    def test_untouched_node_has_empty_payload(self, tmp_path):
        industries.generate_detail_files(_enriched_fixture(), tmp_path)
        # 0801 (Iron Ore Mining) has no mergers but still gets a browsable page.
        data = _node(tmp_path, 'B', '0801')
        assert data['count'] == 0
        assert data['mergers'] == []
        assert data['name'] == 'Iron Ore Mining'

    def test_active_mergers_sort_first(self, tmp_path):
        industries.generate_detail_files(_enriched_fixture(), tmp_path)
        data = _node(tmp_path, 'B', '0600')
        # MN-0002 is under assessment, so it leads MN-0001 (completed).
        assert [m['merger_id'] for m in data['mergers']] == ['MN-0002', 'MN-0001']


# ---------------------------------------------------------------------------
# commentary
# ---------------------------------------------------------------------------

class TestCommentaryGenerate:
    def test_returns_valid_shape(self):
        commentary = {'MN-0001': {'comments': [{'text': 'Hi', 'date': '2025-02-06'}]}}
        payload = commentary_out.generate(_enriched_fixture(), commentary)
        json.dumps(payload)
        assert payload['count'] == 1
        assert payload['items'][0]['merger_id'] == 'MN-0001'

    def test_empty_commentary(self):
        payload = commentary_out.generate(_enriched_fixture(), {})
        assert payload == {'items': [], 'count': 0}


# ---------------------------------------------------------------------------
# analysis
# ---------------------------------------------------------------------------

def _histogram_total(histogram: dict) -> int:
    """Number of reviews counted in a nested duration histogram."""
    return sum(count for by_calendar in histogram.values() for count in by_calendar.values())


class TestAnalysisGenerate:
    def test_returns_valid_shape(self):
        payload = analysis.generate(_enriched_fixture())
        json.dumps(payload)
        assert set(payload.keys()) == {
            'phase1_duration', 'waiver_duration', 'monthly_volume', 'industry_phase1_duration',
            'by_commission_division', 'waiver_by_commission_division',
            'deadline_utilisation', 'notification_restarts', 'restart_rate',
            'outcomes_by_division', 'referrals_by_quarter', 'open_caseload',
            'current_status',
        }
        assert 'duration_histogram' in payload['phase1_duration']
        assert 'duration_histogram' in payload['waiver_duration']
        assert 'labels' in payload['monthly_volume']

    def test_phase1_durations_only_notifications_with_an_end_date(self):
        payload = analysis.generate(_enriched_fixture())
        histogram = payload['phase1_duration']['duration_histogram']
        # Only MN-0001 has notification + determination (MN-0002 has no determination,
        # MN-0004 is suspended with no determination either), so it's the only one
        # with a Phase 1 end date to measure to.
        assert _histogram_total(histogram) == 1

    def test_waiver_durations_only_waivers(self):
        payload = analysis.generate(_enriched_fixture())
        assert _histogram_total(payload['waiver_duration']['duration_histogram']) == 1

    def test_duration_histogram_totals_match_the_published_stats(self):
        # The histogram is the same population the stats block summarises, just
        # counted rather than listed, so the two must never drift apart.
        payload = analysis.generate(_enriched_fixture())
        for block in ('phase1_duration', 'waiver_duration'):
            histogram = payload[block]['duration_histogram']
            assert _histogram_total(histogram) == payload[block]['stats']['count']
            assert _histogram_total(histogram) == payload[block]['calendar_stats']['count']

    def test_duration_histogram_pairs_business_and_calendar_days(self):
        # Each count sits at the (business days, calendar days) pair it was
        # measured at, so the joint distribution survives the collapse — not
        # just the two marginals.
        payload = analysis.generate(_enriched_fixture())
        histogram = payload['phase1_duration']['duration_histogram']
        assert histogram == {
            payload['phase1_duration']['stats']['min']: {
                payload['phase1_duration']['calendar_stats']['min']: 1,
            },
        }

    def test_industry_phase1_duration_rolls_up_to_division(self):
        payload = analysis.generate(_enriched_fixture())
        divisions = payload['industry_phase1_duration']
        # MN-0001 (code 0600, Coal Mining) has a completed Phase 1 and rolls up
        # to division B (Mining). MN-0002 shares the code but is in progress,
        # so it doesn't add a second completed review. WA-0003's code (5400)
        # is an orphan outside the ANZSIC tree, so Transport contributes nothing.
        assert [d['code'] for d in divisions] == ['B']
        mining = divisions[0]
        assert mining['name'] == 'Mining'
        assert mining['count'] == 1


class TestOpenCaseload:
    """Stock of live matters at each month end, as opposed to monthly inflow."""

    def _notification(self, merger_id, opened, closed=None, ceased=None):
        return enrich_merger({
            'merger_id': merger_id,
            'merger_name': merger_id,
            'status': 'Assessment completed' if (closed or ceased) else 'Under assessment',
            'accc_determination': 'Approved' if closed else None,
            'stage': 'Phase 1 - preliminary assessment',
            'original_notification_datetime': opened,
            'effective_notification_datetime': opened,
            'determination_publication_date': closed,
            'ceased_date': ceased,
            'page_modified_datetime': opened,
            'anzsic_codes': [],
            'acquirers': ['A'],
            'targets': ['B'],
            'other_parties': [],
            'url': f'https://example.com/{merger_id}',
            'events': [],
        })

    def test_counts_matters_open_at_each_month_end(self):
        mergers = [
            # Open across Jan and Feb, determined 5 Mar.
            self._notification('MN-1', '2026-01-10T12:00:00Z', closed='2026-03-05T12:00:00Z'),
            # Filed and determined inside February — never open at a month end.
            self._notification('MN-2', '2026-02-03T12:00:00Z', closed='2026-02-20T12:00:00Z'),
            # Filed in February, still running.
            self._notification('MN-3', '2026-02-25T12:00:00Z'),
        ]
        payload = analysis.open_caseload(mergers, as_at=date(2026, 3, 31))

        assert payload['labels'] == ['2026-01', '2026-02', '2026-03']
        assert payload['notifications'] == [1, 2, 1]
        assert payload['as_at'] == '2026-03-31'

    def test_matter_determined_on_the_month_end_is_already_closed(self):
        mergers = [self._notification('MN-1', '2026-01-10T12:00:00Z', closed='2026-01-31T12:00:00Z')]
        payload = analysis.open_caseload(mergers, as_at=date(2026, 1, 31))

        assert payload['notifications'] == [0]

    def test_ceased_matter_leaves_the_caseload(self):
        mergers = [self._notification('MN-1', '2026-01-10T12:00:00Z', ceased='2026-02-10T12:00:00Z')]
        payload = analysis.open_caseload(mergers, as_at=date(2026, 2, 28))

        assert payload['notifications'] == [1, 0]

    def test_final_point_is_cut_off_at_as_at_not_the_month_end(self):
        # Determined on 20 Feb: still open as at 10 Feb, so the part-month point
        # must count it rather than jumping ahead to the 28th.
        mergers = [self._notification('MN-1', '2026-01-10T12:00:00Z', closed='2026-02-20T12:00:00Z')]
        payload = analysis.open_caseload(mergers, as_at=date(2026, 2, 10))

        assert payload['labels'] == ['2026-01', '2026-02']
        assert payload['notifications'] == [1, 1]

    def test_counts_decided_waivers_separately_from_notifications(self):
        # A waiver open across the January month end, decided in February:
        # counted in hindsight in its own series, never as a notification.
        waiver = {
            **self._notification('WA-1', '2026-01-20T12:00:00Z', closed='2026-02-06T12:00:00Z'),
            'merger_id': 'WA-1',
            'is_waiver': True,
        }
        mergers = [self._notification('MN-1', '2026-01-10T12:00:00Z'), waiver]
        payload = analysis.open_caseload(mergers, as_at=date(2026, 2, 28))

        assert payload['notifications'] == [1, 1]
        assert payload['waivers'] == [1, 0]
        assert len(payload['waivers_pending_estimate']) == len(payload['labels'])

    def test_pending_waiver_estimate_accumulates_to_the_nowcast_total(self):
        # The waivers still undecided at as_at were open at every earlier month
        # end they had been filed by, so the final point carries the whole
        # nowcast and earlier points only what had been filed by then.
        as_at = date(2026, 6, 12)
        waivers = TestPendingWaiversEstimate()._steady_stream(as_at)
        mergers = [self._notification('MN-1', '2026-03-02T12:00:00Z'), *waivers]

        payload = analysis.open_caseload(mergers, as_at=as_at)
        by_month = dict(zip(payload['labels'], payload['waivers_pending_estimate']))
        per_filing_month = analysis.pending_waivers_estimate(mergers, as_at=as_at)

        assert by_month['2026-06'] == sum(per_filing_month.values()) == 10
        assert by_month['2026-05'] == per_filing_month['2026-05']
        assert by_month['2026-03'] == 0
        # The counted series falls away at the present edge, which is exactly
        # what the estimate is there to fill.
        assert dict(zip(payload['labels'], payload['waivers']))['2026-06'] == 0

    def test_suspended_matter_falls_back_to_its_original_filing_date(self):
        # A suspended matter has no effective notification date, but it is still
        # on the ACCC's books from when it was first filed.
        suspended = enrich_merger({
            'merger_id': 'MN-9',
            'merger_name': 'Suspended',
            'status': 'Assessment suspended',
            'accc_determination': None,
            'stage': 'Phase 1 - preliminary assessment',
            'original_notification_datetime': '2026-01-10T12:00:00Z',
            'effective_notification_datetime': None,
            'determination_publication_date': None,
            'page_modified_datetime': '2026-01-10T12:00:00Z',
            'anzsic_codes': [],
            'acquirers': ['A'],
            'targets': ['B'],
            'other_parties': [],
            'url': 'https://example.com/MN-9',
            'events': [],
        })
        payload = analysis.open_caseload([suspended], as_at=date(2026, 2, 28))

        assert payload['notifications'] == [1, 1]

    def test_empty_input(self):
        payload = analysis.open_caseload([], as_at=date(2026, 2, 28))
        assert payload == {
            'labels': [], 'notifications': [], 'waivers': [],
            'waivers_pending_estimate': [], 'as_at': '2026-02-28',
        }


class TestPendingWaiversEstimate:
    """Waivers filed but not yet on the register, estimated per filing month."""

    @staticmethod
    def _business_days(start, end):
        from datetime import datetime, timedelta
        from scripts.generate.static_data.business_days import is_business_day
        days, day = [], start
        while day <= end:
            if is_business_day(datetime(day.year, day.month, day.day)):
                days.append(day.isoformat())
            day += timedelta(days=1)
        return days

    def _steady_stream(self, as_at, review_bd=10):
        # One waiver filed every business day, each decided exactly review_bd
        # business days later; only those decided by as_at are on the register.
        days = self._business_days(date(2026, 3, 2), date(2026, 8, 31))
        return [
            {
                'merger_id': f'WA-{i}',
                'is_waiver': True,
                'effective_notification_datetime': f'{filed}T12:00:00Z',
                'determination_publication_date': f'{days[i + review_bd]}T12:00:00Z',
            }
            for i, filed in enumerate(days[:-review_bd])
            if days[i + review_bd] <= as_at.isoformat()
        ]

    def test_recovers_the_applications_still_under_review(self):
        # With every review taking 10 business days, exactly the last 10
        # business days' filings are still pending, and they straddle the
        # May/June boundary, so the split by filing month is checked too.
        as_at = date(2026, 6, 12)
        mergers = self._steady_stream(as_at)
        pending_days = self._business_days(date(2026, 5, 1), as_at)[-10:]

        estimate = analysis.pending_waivers_estimate(mergers, as_at=as_at)

        expected = {}
        for day in pending_days:
            expected[day[:7]] = expected.get(day[:7], 0) + 1
        assert estimate == expected
        assert sum(estimate.values()) == 10

    def test_no_recent_decisions_means_no_estimate(self):
        mergers = self._steady_stream(date(2026, 4, 30))
        assert analysis.pending_waivers_estimate(mergers, as_at=date(2026, 8, 31)) == {}

    def test_ignores_notifications(self):
        as_at = date(2026, 6, 12)
        waivers = self._steady_stream(as_at)
        notifications = [{**m, 'merger_id': f'MN-{i}', 'is_waiver': False} for i, m in enumerate(waivers)]
        assert analysis.pending_waivers_estimate(notifications, as_at=as_at) == {}

    def test_monthly_volume_carries_the_estimate_aligned_with_its_labels(self):
        payload = analysis.generate(_enriched_fixture())
        volume = payload['monthly_volume']
        assert len(volume['waivers_pending_estimate']) == len(volume['labels'])


class TestCurrentStatus:
    """Recent decision times vs the all-time baseline, and against caseload."""

    def _decided(self, merger_id, opened, decided, waiver=False):
        return enrich_merger({
            'merger_id': merger_id,
            'merger_name': merger_id,
            'status': 'Assessment completed',
            'accc_determination': 'Approved',
            'stage': 'Phase 1 - preliminary assessment',
            'is_waiver': waiver,
            'original_notification_datetime': opened,
            'effective_notification_datetime': opened,
            'determination_publication_date': decided,
            'page_modified_datetime': decided,
            'anzsic_codes': [],
            'acquirers': ['A'],
            'targets': ['B'],
            'other_parties': [],
            'url': f'https://example.com/{merger_id}',
            'events': [],
        })

    def test_windows_cover_only_matters_decided_inside_them(self):
        mergers = [
            # Decided 1 Mar — inside the 30-day window ending 15 Mar.
            self._decided('MN-1', '2026-02-02T00:00:00Z', '2026-03-01T00:00:00Z'),
            # Decided 5 Jan — outside 30 days, inside 90.
            self._decided('MN-2', '2026-01-02T00:00:00Z', '2026-01-05T00:00:00Z'),
        ]
        payload = analysis.current_status(mergers, as_at=date(2026, 3, 15))

        by_days = {w['days']: w for w in payload['windows']}
        assert by_days[30]['notifications']['count'] == 1
        assert by_days[90]['notifications']['count'] == 2
        assert payload['as_at'] == '2026-03-15'

    def test_buckets_by_decision_date_not_filing_date(self):
        # Filed well outside the window, decided inside it: the matter counts,
        # because the window measures what the ACCC is turning around now.
        mergers = [self._decided('MN-1', '2025-06-02T00:00:00Z', '2026-03-10T00:00:00Z')]
        payload = analysis.current_status(mergers, as_at=date(2026, 3, 15))

        assert {w['days']: w['notifications']['count'] for w in payload['windows']} == {30: 1, 90: 1}

    def test_median_delta_is_measured_against_the_all_time_median(self):
        # Three quick waivers long ago, one slow one recently: the all-time
        # median sits at the quick end, so the recent window reads as slower.
        mergers = [
            self._decided('WA-1', '2026-01-02T00:00:00Z', '2026-01-05T00:00:00Z', waiver=True),
            self._decided('WA-2', '2026-01-02T00:00:00Z', '2026-01-05T00:00:00Z', waiver=True),
            self._decided('WA-3', '2026-01-02T00:00:00Z', '2026-01-05T00:00:00Z', waiver=True),
            self._decided('WA-4', '2026-03-02T00:00:00Z', '2026-03-10T00:00:00Z', waiver=True),
        ]
        payload = analysis.current_status(mergers, as_at=date(2026, 3, 15))

        all_time_median = payload['all_time']['waivers']['median']
        recent = {w['days']: w['waivers'] for w in payload['windows']}[30]
        assert recent['count'] == 1
        assert recent['median_delta'] == recent['median'] - all_time_median
        assert recent['median_delta'] > 0

    def test_waivers_and_notifications_are_reported_separately(self):
        mergers = [
            self._decided('MN-1', '2026-03-02T00:00:00Z', '2026-03-10T00:00:00Z'),
            self._decided('WA-1', '2026-03-02T00:00:00Z', '2026-03-10T00:00:00Z', waiver=True),
        ]
        payload = analysis.current_status(mergers, as_at=date(2026, 3, 15))

        window = {w['days']: w for w in payload['windows']}[30]
        assert window['notifications']['count'] == 1
        assert window['waivers']['count'] == 1

    def test_monthly_series_aligns_with_the_open_caseload_labels(self):
        mergers = [self._decided(f'MN-{i}', '2026-01-02T00:00:00Z', '2026-02-10T00:00:00Z')
                   for i in range(4)]
        payload = analysis.current_status(mergers, as_at=date(2026, 3, 15))
        monthly = payload['monthly']
        caseload = analysis.open_caseload(mergers, as_at=date(2026, 3, 15))

        assert monthly['labels'] == caseload['labels']
        assert monthly['open_caseload'] == caseload['notifications']
        assert len(monthly['notifications']) == len(monthly['labels'])
        assert len(monthly['waivers']) == len(monthly['labels'])

    def test_thin_month_reports_its_count_but_no_median(self):
        # Two decisions in a month is below MIN_MONTHLY_TURNAROUND_SAMPLE, so
        # the median is withheld rather than plotted off a single matter.
        mergers = [
            self._decided('MN-1', '2026-01-02T00:00:00Z', '2026-02-10T00:00:00Z'),
            self._decided('MN-2', '2026-01-02T00:00:00Z', '2026-02-11T00:00:00Z'),
        ]
        payload = analysis.current_status(mergers, as_at=date(2026, 2, 28))
        february = dict(zip(payload['monthly']['labels'], payload['monthly']['notifications']))['2026-02']

        assert february['count'] == 2
        assert february['median'] is None
        assert february['average'] is None

    def test_p90_is_an_observed_duration_and_ignores_a_lone_outlier(self):
        # Nine matters decided quickly and one slow one: the p90 lands on the
        # ninth-fastest (a real, quotable duration) rather than being dragged
        # up to the outlier, which is what separates it from the max.
        mergers = [self._decided(f'MN-{i}', '2026-03-02T00:00:00Z', '2026-03-10T00:00:00Z')
                   for i in range(9)]
        mergers.append(self._decided('MN-slow', '2026-03-02T00:00:00Z', '2026-03-13T00:00:00Z'))
        payload = analysis.current_status(mergers, as_at=date(2026, 3, 15))
        stats = {w['days']: w['notifications'] for w in payload['windows']}[30]

        assert stats['count'] == 10
        assert stats['p90'] == stats['median']  # the fast group spans both
        assert stats['p90'] < stats['max']

    def test_p90_rises_once_the_slow_tail_is_more_than_a_tenth(self):
        # Two slow matters in ten is over the 90th percentile, so p90 now has
        # to report the slower duration rather than the fast group's.
        mergers = [self._decided(f'MN-{i}', '2026-03-02T00:00:00Z', '2026-03-10T00:00:00Z')
                   for i in range(8)]
        mergers += [self._decided(f'MN-slow-{i}', '2026-03-02T00:00:00Z', '2026-03-13T00:00:00Z')
                    for i in range(2)]
        payload = analysis.current_status(mergers, as_at=date(2026, 3, 15))
        stats = {w['days']: w['notifications'] for w in payload['windows']}[30]

        assert stats['p90'] == stats['max']
        assert stats['median'] < stats['p90']

    def test_counts_notifications_filed_in_each_window(self):
        mergers = [
            # Filed inside the 30-day window ending 15 Mar.
            self._decided('MN-1', '2026-03-01T00:00:00Z', '2026-03-12T00:00:00Z'),
            # Filed in January: inside 90 days, outside 30.
            self._decided('MN-2', '2026-01-05T00:00:00Z', '2026-01-20T00:00:00Z'),
        ]
        payload = analysis.current_status(mergers, as_at=date(2026, 3, 15))

        assert {w['days']: w['notifications_filed'] for w in payload['windows']} == {30: 1, 90: 2}

    def test_inflow_ignores_waivers_entirely(self):
        # A waiver only reaches the register once decided, so counting waiver
        # "filings" in a recent window would miss every one still in front of
        # the ACCC. No waiver inflow is published at all.
        mergers = [self._decided('WA-1', '2026-03-01T00:00:00Z', '2026-03-12T00:00:00Z', waiver=True)]
        payload = analysis.current_status(mergers, as_at=date(2026, 3, 15))

        assert all(w['notifications_filed'] == 0 for w in payload['windows'])
        assert all('waivers_filed' not in w for w in payload['windows'])

    def test_windows_break_down_outcomes_and_phase_1_speed(self):
        mergers = [
            # Decided inside the 30-day window ending 15 Mar.
            self._decided('MN-1', '2026-03-02T00:00:00Z', '2026-03-10T00:00:00Z'),
            {**self._decided('WA-1', '2026-03-02T00:00:00Z', '2026-03-10T00:00:00Z', waiver=True),
             'accc_determination': 'Not approved'},
            # Decided in January: inside 90 days, outside 30.
            self._decided('MN-2', '2026-01-02T00:00:00Z', '2026-02-10T00:00:00Z'),
        ]
        payload = analysis.current_status(mergers, as_at=date(2026, 3, 15))
        by_days = {w['days']: w for w in payload['windows']}

        assert by_days[30]['determinations'] == {
            'phase_1': {'Approved': 1},
            'phase_2': {},
            'waivers': {'Not approved': 1},
        }
        assert by_days[90]['determinations']['phase_1'] == {'Approved': 2}
        # MN-1 took 6 business days, MN-2 over 20: the same shape as
        # stats.json's phase_duration.percentiles, over the window's reviews.
        assert by_days[30]['phase_1_speed']['day15'] == {'count': 1, 'percentage': 100.0}
        assert by_days[90]['phase_1_speed']['day15'] == {'count': 1, 'percentage': 50.0}

    def test_a_window_with_no_phase_1_decisions_has_no_speed(self):
        mergers = [self._decided('MN-1', '2026-01-02T00:00:00Z', '2026-01-05T00:00:00Z')]
        payload = analysis.current_status(mergers, as_at=date(2026, 3, 15))
        by_days = {w['days']: w for w in payload['windows']}

        assert by_days[30]['phase_1_speed'] is None
        assert by_days[30]['determinations']['phase_1'] == {}

    def _with_pre_notification(self, merger_id, filed, decided, days):
        merger = self._decided(merger_id, filed, decided)
        merger['pre_notification'] = {'estimated_days': days, 'basis': 'bracketed'}
        return merger

    def test_pre_notification_is_keyed_by_filing_date(self):
        mergers = [
            # Filed inside the 30-day window ending 15 Mar.
            self._with_pre_notification('MN-1', '2026-03-02T00:00:00Z', '2026-03-12T00:00:00Z', 10),
            # Filed in January: inside 90 days, outside 30.
            self._with_pre_notification('MN-2', '2026-01-05T00:00:00Z', '2026-01-20T00:00:00Z', 40),
        ]
        payload = analysis.current_status(mergers, as_at=date(2026, 3, 15))
        by_days = {w['days']: w for w in payload['pre_notification']['windows']}

        assert by_days[30]['count'] == 1
        # 10 calendar days back from Mon 2 Mar is Fri 20 Feb; 6 business days.
        assert by_days[30]['median'] == 6
        assert by_days[90]['count'] == 2
        assert payload['pre_notification']['all_time']['count'] == 2

    def test_pre_notification_is_reported_in_business_days(self):
        # The estimate itself is a calendar-day figure, but this page reports
        # every duration in business days, so it is converted rather than
        # published raw: 14 calendar days back from Mon 27 Jul is Mon 13 Jul,
        # and the holiday-free fortnight between them is 10 business days.
        mergers = [
            self._with_pre_notification('MN-1', '2026-07-27T00:00:00Z', '2026-08-06T00:00:00Z', 14),
        ]
        payload = analysis.current_status(mergers, as_at=date(2026, 7, 31))

        assert payload['pre_notification']['all_time']['median'] == 10

    def test_pre_notification_delta_is_against_the_all_time_median(self):
        mergers = [
            self._with_pre_notification('MN-1', '2026-01-05T00:00:00Z', '2026-01-20T00:00:00Z', 10),
            self._with_pre_notification('MN-2', '2026-01-06T00:00:00Z', '2026-01-21T00:00:00Z', 10),
            self._with_pre_notification('MN-3', '2026-01-07T00:00:00Z', '2026-01-22T00:00:00Z', 10),
            self._with_pre_notification('MN-4', '2026-03-02T00:00:00Z', '2026-03-12T00:00:00Z', 30),
        ]
        payload = analysis.current_status(mergers, as_at=date(2026, 3, 15))
        recent = {w['days']: w for w in payload['pre_notification']['windows']}[30]

        assert recent['median_delta'] == recent['median'] - payload['pre_notification']['all_time']['median']
        assert recent['median_delta'] > 0

    def test_pre_notification_excludes_voluntary_period_matters(self):
        # Filed before the regime became mandatory: the counter had no waiver
        # applications to date it against, so the estimate does not carry over.
        mergers = [
            self._with_pre_notification('MN-1', '2025-09-01T00:00:00Z', '2025-10-01T00:00:00Z', 50),
            self._with_pre_notification('MN-2', '2026-03-02T00:00:00Z', '2026-03-12T00:00:00Z', 10),
        ]
        payload = analysis.current_status(mergers, as_at=date(2026, 3, 15))

        assert payload['pre_notification']['all_time']['count'] == 1
        assert payload['pre_notification']['all_time']['median'] == 6

    def test_pre_notification_keeps_a_zero_day_estimate(self):
        # Zero dates the case number to the filing day itself — a matter with no
        # pre-notification stage, not a missing measurement.
        mergers = [
            self._with_pre_notification('MN-1', '2026-03-02T00:00:00Z', '2026-03-12T00:00:00Z', 0),
            self._with_pre_notification('MN-2', '2026-03-03T00:00:00Z', '2026-03-13T00:00:00Z', 10),
        ]
        payload = analysis.current_status(mergers, as_at=date(2026, 3, 15))

        assert payload['pre_notification']['all_time']['count'] == 2
        assert payload['pre_notification']['all_time']['min'] == 0

    def test_pre_notification_skips_waivers_and_matters_without_an_estimate(self):
        mergers = [
            # A waiver is lodged the day its case opens: no pre-notification stage.
            self._decided('WA-1', '2026-03-02T00:00:00Z', '2026-03-12T00:00:00Z', waiver=True),
            # A notification the counter could not bound.
            self._decided('MN-1', '2026-03-02T00:00:00Z', '2026-03-12T00:00:00Z'),
        ]
        payload = analysis.current_status(mergers, as_at=date(2026, 3, 15))

        assert payload['pre_notification']['all_time']['count'] == 0

    def test_each_window_carries_the_distribution_behind_its_median(self):
        # Three notifications decided inside the 30-day window, two of them in
        # the same number of business days, plus one older matter that belongs
        # to the 90-day window only.
        mergers = [
            self._decided('MN-1', '2026-03-02T00:00:00Z', '2026-03-09T00:00:00Z'),
            self._decided('MN-2', '2026-03-02T00:00:00Z', '2026-03-09T00:00:00Z'),
            self._decided('MN-3', '2026-03-02T00:00:00Z', '2026-03-11T00:00:00Z'),
            self._decided('MN-4', '2026-01-02T00:00:00Z', '2026-01-09T00:00:00Z'),
        ]
        payload = analysis.current_status(mergers, as_at=date(2026, 3, 15))
        by_days = {w['days']: w['notifications'] for w in payload['windows']}

        histogram = by_days[30]['duration_histogram']
        # Keys are business-day counts as strings, values how many matters took
        # exactly that long — the repeated duration arrives as a count of 2.
        # (Canberra Day falls on 9 March 2026, so the spans are a day shorter
        # than the weekdays they cover.)
        assert sum(histogram.values()) == by_days[30]['count'] == 3
        assert histogram == {'4': 2, '6': 1}
        # The 90-day window sees the older matter too, so it is the wider one.
        assert sum(by_days[90]['duration_histogram'].values()) == 4

    def test_histogram_is_cut_to_the_window_like_every_other_figure(self):
        # Decided outside even the 90-day window: it sets the all-time
        # baseline, but must not appear in either window's distribution.
        mergers = [self._decided('WA-1', '2025-09-01T00:00:00Z', '2025-09-10T00:00:00Z', waiver=True)]
        payload = analysis.current_status(mergers, as_at=date(2026, 3, 15))

        assert payload['all_time']['waivers']['count'] == 1
        assert all(w['waivers']['duration_histogram'] == {} for w in payload['windows'])

    def test_empty_input(self):
        payload = analysis.current_status([], as_at=date(2026, 3, 15))

        assert all(w[k]['duration_histogram'] == {}
                   for w in payload['windows'] for k in ('notifications', 'waivers'))
        assert payload['all_time']['notifications']['count'] == 0
        assert payload['all_time']['notifications']['median'] is None
        assert all(w[k]['median_delta'] is None
                   for w in payload['windows'] for k in ('notifications', 'waivers'))
        assert payload['monthly']['labels'] == []
        assert payload['pre_notification']['all_time']['count'] == 0


class TestNotificationRestarts:
    """Spec 14: original_notification_datetime vs effective_notification_datetime."""

    def _restarted_notification_raw(self):
        return {
            'merger_id': 'MN-9001',
            'merger_name': 'Restarted notification',
            'status': 'Under assessment',
            'accc_determination': None,
            'stage': 'Phase 1 - preliminary assessment',
            'original_notification_datetime': '2026-02-06T12:00:00Z',
            'effective_notification_datetime': '2026-02-20T12:00:00Z',
            'determination_publication_date': None,
            'page_modified_datetime': '2026-02-20T12:30:00Z',
            'anzsic_codes': [],
            'acquirers': ['Omicron'],
            'targets': ['Pi'],
            'other_parties': [],
            'url': 'https://example.com/MN-9001',
            'events': [
                {'title': 'Merger notified to ACCC', 'date': '2026-02-20T12:00:00Z'},
            ],
        }

    def _restarted_waiver_raw(self):
        # Same original/effective mismatch, but a waiver — must not count as
        # a notification restart, since waivers have no Phase 1 clock.
        return {
            'merger_id': 'WA-9002',
            'merger_name': 'Restarted waiver (excluded)',
            'status': 'Determined',
            'accc_determination': 'Waiver granted',
            'stage': 'Waiver',
            'original_notification_datetime': '2026-03-01T12:00:00Z',
            'effective_notification_datetime': '2026-03-10T12:00:00Z',
            'determination_publication_date': '2026-03-20T12:00:00Z',
            'page_modified_datetime': '2026-03-20T12:30:00Z',
            'anzsic_codes': [],
            'acquirers': ['Rho'],
            'targets': ['Sigma'],
            'other_parties': [],
            'url': 'https://example.com/WA-9002',
            'events': [
                {'title': 'Waiver application received', 'date': '2026-03-10T12:00:00Z'},
            ],
        }

    def test_finds_restarted_notification(self):
        enriched = [enrich_merger(self._restarted_notification_raw())]
        restarts = analysis.notification_restarts(enriched)
        assert len(restarts) == 1
        entry = restarts[0]
        assert entry['merger_id'] == 'MN-9001'
        assert entry['original_date'] == '2026-02-06'
        assert entry['effective_date'] == '2026-02-20'
        assert entry['delta_calendar_days'] == 14

    def test_excludes_waivers(self):
        enriched = [enrich_merger(self._restarted_waiver_raw())]
        assert analysis.notification_restarts(enriched) == []

    def test_excludes_unchanged_dates(self):
        # The base fixture's mergers all have matching original/effective dates.
        assert analysis.notification_restarts(_enriched_fixture()) == []

    def test_sorted_by_delta_descending(self):
        small_delta = self._restarted_notification_raw()
        small_delta['merger_id'] = 'MN-9003'
        small_delta['effective_notification_datetime'] = '2026-02-08T12:00:00Z'
        enriched = [
            enrich_merger(small_delta),
            enrich_merger(self._restarted_notification_raw()),
        ]
        restarts = analysis.notification_restarts(enriched)
        assert [r['merger_id'] for r in restarts] == ['MN-9001', 'MN-9003']
        assert restarts[0]['delta_calendar_days'] > restarts[1]['delta_calendar_days']

    def test_restart_rate_in_generate_payload(self):
        mergers = _raw_fixture() + [self._restarted_notification_raw(), self._restarted_waiver_raw()]
        enriched = [enrich_merger(m) for m in mergers]
        payload = analysis.generate(enriched)
        assert len(payload['notification_restarts']) == 1
        notification_count = sum(1 for m in enriched if not m.get('is_waiver'))
        assert payload['restart_rate'] == round(1 / notification_count, 4)


# ---------------------------------------------------------------------------
# deadline_utilisation
# ---------------------------------------------------------------------------

def _deadline_merger(merger_id, det_date, deadline=None, determination='Approved'):
    """A notification merger notified 2025-06-02T09:00:00Z (a Monday).

    ``det_date`` and ``deadline`` are ISO datetimes for the Phase 1
    determination and ``end_of_determination_period`` respectively.
    """
    return {
        'merger_id': merger_id,
        'merger_name': f'{merger_id} merger',
        'status': 'Determined' if determination != merger_status.REFERRED_TO_PHASE_2 else 'Assessment completed',
        'accc_determination': determination if determination != merger_status.REFERRED_TO_PHASE_2 else None,
        'stage': 'Phase 1 - preliminary assessment',
        'effective_notification_datetime': '2025-06-02T09:00:00Z',
        'determination_publication_date': det_date if determination != merger_status.REFERRED_TO_PHASE_2 else None,
        'end_of_determination_period': deadline,
        'page_modified_datetime': det_date,
        'anzsic_codes': [],
        'acquirers': ['Acquirer'],
        'targets': ['Target'],
        'other_parties': [],
        'url': f'https://example.com/{merger_id}',
        'events': (
            [{'title': 'Decision to Proceed to a Phase 2 review', 'date': det_date}]
            if determination == merger_status.REFERRED_TO_PHASE_2 else []
        ),
    }


def _deadline_utilisation_fixture():
    """Notification 2025-06-02T09:00:00Z; a standard 30-BD window (deadline
    2025-07-15). Determinations land at used_bd 30, 28, 26, 24 (slack 0, 2, 4,
    6 respectively), plus an extended matter (45-BD window, used_bd 40) and a
    Phase 2 referral (excluded entirely).
    """
    deadline = '2025-07-15T12:00:00Z'
    return [
        _deadline_merger('MN-1000', '2025-07-15T12:00:00Z', deadline),  # slack 0
        _deadline_merger('MN-1001', '2025-07-11T12:00:00Z', deadline),  # slack 2
        _deadline_merger('MN-1002', '2025-07-09T12:00:00Z', deadline),  # slack 4
        _deadline_merger('MN-1003', '2025-07-07T12:00:00Z', deadline),  # slack 6
        _deadline_merger('MN-1004', '2025-07-29T12:00:00Z', '2025-08-05T12:00:00Z'),  # extended
        _deadline_merger('MN-1005', '2025-08-01T12:00:00Z', determination=merger_status.REFERRED_TO_PHASE_2),
    ]


class TestDeadlineUtilisationGenerate:
    def test_histogram_buckets_used_bd_excludes_extended_and_referred(self):
        enriched = [enrich_merger(m) for m in _deadline_utilisation_fixture()]
        payload = analysis.deadline_utilisation(enriched)
        assert payload['histogram'] == {'24': 1, '26': 1, '28': 1, '30': 1}

    def test_last_5_bd_counts_keyed_by_slack_remaining(self):
        enriched = [enrich_merger(m) for m in _deadline_utilisation_fixture()]
        payload = analysis.deadline_utilisation(enriched)
        # slack 0, 2 and 4 fall in the last-5-BD window; slack 6 does not.
        assert payload['last_5_bd_counts'] == {'0': 1, '2': 1, '4': 1}

    def test_extended_matter_counted_separately(self):
        enriched = [enrich_merger(m) for m in _deadline_utilisation_fixture()]
        payload = analysis.deadline_utilisation(enriched)
        assert payload['extended_count'] == 1

    def test_referral_excluded_entirely(self):
        enriched = [enrich_merger(m) for m in _deadline_utilisation_fixture()]
        payload = analysis.deadline_utilisation(enriched)
        assert payload['stats']['count'] == 4
        assert payload['extended_count'] == 1  # not 2 — the referral isn't counted here either

    def test_stats_mean_median_and_final_3_pct(self):
        enriched = [enrich_merger(m) for m in _deadline_utilisation_fixture()]
        payload = analysis.deadline_utilisation(enriched)
        stats = payload['stats']
        assert stats['mean_used_bd'] == 27.0
        assert stats['median_used_bd'] == 27
        # 2 of the 4 standard matters (slack 0 and 2) landed in the final 3 BDs.
        assert stats['pct_decided_final_3_bd'] == 50.0

    def test_empty_input_returns_zeroed_shape(self):
        payload = analysis.deadline_utilisation([])
        assert payload == {
            'histogram': {},
            'last_5_bd_counts': {},
            'stats': {},
            'extended_count': 0,
        }


# ---------------------------------------------------------------------------
# outcomes_by_division / referrals_by_quarter (spec 15)
# ---------------------------------------------------------------------------

def _outcomes_fixture_raw():
    """Notifications spanning every Phase 1 outcome, plus a referral, for spec 15.

    - MN-9101: approved, division B (Mining) via code 0600, notified Q1 2025.
    - MN-9102: not approved, division B via code 0600, notified Q1 2025.
    - MN-9103: referred to Phase 2, division B via code 0600, notified Q2 2025.
    - MN-9104: in progress (no determination yet), division B via code 0600,
      notified Q2 2025.
    - MN-9105: approved, tagged with two codes (0600 and 0801) that both roll
      up to division B — must be deduped, not double-counted.
    - WA-9106: a waiver (excluded from notification-based aggregates entirely).
    """
    return [
        {
            'merger_id': 'MN-9101',
            'merger_name': 'Outcome approved',
            'status': 'Determined',
            'accc_determination': 'Approved',
            'stage': 'Phase 1 - preliminary assessment',
            'effective_notification_datetime': '2025-01-10T09:00:00Z',
            'determination_publication_date': '2025-02-10T12:00:00Z',
            'page_modified_datetime': '2025-02-10T12:30:00Z',
            'anzsic_codes': [{'code': '0600', 'name': 'Coal Mining'}],
            'acquirers': ['A'], 'targets': ['B'], 'other_parties': [],
            'url': 'https://example.com/MN-9101',
            'events': [
                {'title': 'Merger notified to ACCC', 'date': '2025-01-10T09:00:00Z'},
                {'title': 'Phase 1 - Determination', 'date': '2025-02-10T12:00:00Z'},
            ],
        },
        {
            'merger_id': 'MN-9102',
            'merger_name': 'Outcome not approved',
            'status': 'Determined',
            'accc_determination': 'Not approved',
            'stage': 'Phase 1 - preliminary assessment',
            'effective_notification_datetime': '2025-01-20T09:00:00Z',
            'determination_publication_date': '2025-02-20T12:00:00Z',
            'page_modified_datetime': '2025-02-20T12:30:00Z',
            'anzsic_codes': [{'code': '0600', 'name': 'Coal Mining'}],
            'acquirers': ['C'], 'targets': ['D'], 'other_parties': [],
            'url': 'https://example.com/MN-9102',
            'events': [
                {'title': 'Merger notified to ACCC', 'date': '2025-01-20T09:00:00Z'},
                {'title': 'Phase 1 - Determination', 'date': '2025-02-20T12:00:00Z'},
            ],
        },
        {
            'merger_id': 'MN-9103',
            'merger_name': 'Outcome referred',
            'status': 'Under assessment',
            'accc_determination': None,
            'stage': 'Phase 2 - detailed assessment',
            'effective_notification_datetime': '2025-04-05T09:00:00Z',
            'determination_publication_date': None,
            'page_modified_datetime': '2025-06-01T12:30:00Z',
            'anzsic_codes': [{'code': '0600', 'name': 'Coal Mining'}],
            'acquirers': ['E'], 'targets': ['F'], 'other_parties': [],
            'url': 'https://example.com/MN-9103',
            'events': [
                {'title': 'Merger notified to ACCC', 'date': '2025-04-05T09:00:00Z'},
                {'title': 'Decision to Proceed to a Phase 2 review', 'date': '2025-06-01T12:00:00Z'},
            ],
        },
        {
            'merger_id': 'MN-9104',
            'merger_name': 'Outcome in progress',
            'status': 'Under assessment',
            'accc_determination': None,
            'stage': 'Phase 1 - preliminary assessment',
            'effective_notification_datetime': '2025-05-15T09:00:00Z',
            'determination_publication_date': None,
            'page_modified_datetime': '2025-05-15T09:30:00Z',
            'anzsic_codes': [{'code': '0600', 'name': 'Coal Mining'}],
            'acquirers': ['G'], 'targets': ['H'], 'other_parties': [],
            'url': 'https://example.com/MN-9104',
            'events': [
                {'title': 'Merger notified to ACCC', 'date': '2025-05-15T09:00:00Z'},
            ],
        },
        {
            'merger_id': 'MN-9105',
            'merger_name': 'Outcome approved, dual-tagged same division',
            'status': 'Determined',
            'accc_determination': 'Approved',
            'stage': 'Phase 1 - preliminary assessment',
            'effective_notification_datetime': '2025-01-25T09:00:00Z',
            'determination_publication_date': '2025-02-25T12:00:00Z',
            'page_modified_datetime': '2025-02-25T12:30:00Z',
            'anzsic_codes': [
                {'code': '0600', 'name': 'Coal Mining'},
                {'code': '0801', 'name': 'Iron Ore Mining'},
            ],
            'acquirers': ['I'], 'targets': ['J'], 'other_parties': [],
            'url': 'https://example.com/MN-9105',
            'events': [
                {'title': 'Merger notified to ACCC', 'date': '2025-01-25T09:00:00Z'},
                {'title': 'Phase 1 - Determination', 'date': '2025-02-25T12:00:00Z'},
            ],
        },
        {
            'merger_id': 'WA-9106',
            'merger_name': 'Excluded waiver',
            'status': 'Determined',
            'accc_determination': 'Waiver granted',
            'stage': 'Waiver',
            'effective_notification_datetime': '2025-01-01T09:00:00Z',
            'determination_publication_date': '2025-01-15T12:00:00Z',
            'page_modified_datetime': '2025-01-15T12:30:00Z',
            'anzsic_codes': [{'code': '0600', 'name': 'Coal Mining'}],
            'acquirers': ['K'], 'targets': ['L'], 'other_parties': [],
            'url': 'https://example.com/WA-9106',
            'events': [
                {'title': 'Waiver application received', 'date': '2025-01-01T09:00:00Z'},
            ],
        },
    ]


def _outcomes_enriched_fixture():
    return [enrich_merger(m) for m in _outcomes_fixture_raw()]


class TestOutcomesByDivision:
    def test_counts_and_referral_rate(self):
        payload = analysis.generate(_outcomes_enriched_fixture())
        divisions = payload['outcomes_by_division']
        assert [d['code'] for d in divisions] == ['B']
        mining = divisions[0]
        # MN-9101 + MN-9105 approved, MN-9102 not approved, MN-9103 referred,
        # MN-9104 in progress. WA-9106 is a waiver, excluded entirely.
        assert mining['approved'] == 2
        assert mining['not_approved'] == 1
        assert mining['referred'] == 1
        assert mining['in_progress'] == 1
        # referred / (approved + not_approved + referred) = 1 / 4
        assert mining['phase2_referral_rate'] == 0.25

    def test_dual_tagged_merger_deduped_within_division(self):
        # MN-9105 is tagged with two codes (0600, 0801) that both roll up to
        # division B — it must be counted once, not twice.
        payload = analysis.generate(_outcomes_enriched_fixture())
        mining = next(d for d in payload['outcomes_by_division'] if d['code'] == 'B')
        assert mining['approved'] + mining['not_approved'] + mining['referred'] + mining['in_progress'] == 5

    def test_reconciles_with_stats_by_determination(self):
        enriched = _outcomes_enriched_fixture()
        analysis_payload = analysis.generate(enriched)
        stats_payload = stats.generate(enriched)

        mining = next(d for d in analysis_payload['outcomes_by_division'] if d['code'] == 'B')
        by_det = stats_payload['by_determination']
        assert mining['approved'] == by_det.get(merger_status.APPROVED, 0)
        assert mining['not_approved'] == by_det.get(merger_status.NOT_APPROVED, 0)
        assert mining['referred'] == by_det.get(merger_status.REFERRED_TO_PHASE_2, 0)


class TestReferralsByQuarter:
    def test_buckets_by_notification_quarter(self):
        payload = analysis.generate(_outcomes_enriched_fixture())
        by_quarter = {q['quarter']: q for q in payload['referrals_by_quarter']}
        # MN-9101, MN-9102, MN-9105 notified in Q1 2025; MN-9103, MN-9104 in Q2.
        assert by_quarter['2025-Q1']['notifications'] == 3
        assert by_quarter['2025-Q1']['referred'] == 0
        assert by_quarter['2025-Q2']['notifications'] == 2
        # MN-9103 was referred (notified Q2, referral event also lands in Q2,
        # but bucketing follows the notification date regardless).
        assert by_quarter['2025-Q2']['referred'] == 1

    def test_sorted_ascending_by_quarter(self):
        payload = analysis.generate(_outcomes_enriched_fixture())
        quarters = [q['quarter'] for q in payload['referrals_by_quarter']]
        assert quarters == sorted(quarters)

    def test_totals_reconcile_with_stats(self):
        enriched = _outcomes_enriched_fixture()
        analysis_payload = analysis.generate(enriched)
        stats_payload = stats.generate(enriched)

        total_notifications = sum(q['notifications'] for q in analysis_payload['referrals_by_quarter'])
        total_referred = sum(q['referred'] for q in analysis_payload['referrals_by_quarter'])

        assert total_notifications == stats_payload['total_mergers']
        assert total_referred == stats_payload['by_determination'].get(merger_status.REFERRED_TO_PHASE_2, 0)


# ---------------------------------------------------------------------------
# analysis.by_commission_division
# ---------------------------------------------------------------------------

def _commission_division_fixture():
    """Five mergers exercising the by_commission_division normalisation: the
    same delegate spelled two ways (with/without a first name, plus
    whitespace/case noise), a corrupted over-length extraction, a
    determination with no division parsed, and a waiver decided by a delegate
    who otherwise only appears on notifications."""
    raw = [
        {
            'merger_id': 'MN-1001',
            'merger_name': 'Iota acquires Kappa',
            'status': 'Determined',
            'accc_determination': 'Approved',
            'stage': 'Phase 1 - preliminary assessment',
            'effective_notification_datetime': '2025-01-06T09:00:00Z',
            'determination_publication_date': '2025-02-05T12:00:00Z',
            'page_modified_datetime': '2025-02-05T12:30:00Z',
            'anzsic_codes': [],
            'acquirers': [], 'targets': [], 'other_parties': [],
            'url': 'https://example.com/MN-1001',
            'events': [{
                'title': 'Phase 1 - Determination',
                'date': '2025-02-05T12:00:00Z',
                'url': 'e1',
                'determination_commission_division': (
                    'Determination made by Commissioner  Philip Williams pursuant to a\n'
                    'delegation under section 25(1) of the Act'
                ),
            }],
        },
        {
            'merger_id': 'MN-1002',
            'merger_name': 'Lambda acquires Mu',
            'status': 'Determined',
            'accc_determination': 'Not opposed',
            'stage': 'Phase 1 - preliminary assessment',
            'effective_notification_datetime': '2025-02-10T09:00:00Z',
            'determination_publication_date': '2025-03-12T12:00:00Z',
            'page_modified_datetime': '2025-03-12T12:30:00Z',
            'anzsic_codes': [],
            'acquirers': [], 'targets': [], 'other_parties': [],
            'url': 'https://example.com/MN-1002',
            'events': [{
                'title': 'Phase 1 - Determination',
                'date': '2025-03-12T12:00:00Z',
                'url': 'e2',
                # Same delegate as MN-1001's, but without the first name, and
                # differing in case/whitespace too.
                'determination_commission_division': (
                    'determination made by commissioner williams pursuant to a '
                    'delegation under section 25(1) of the act'
                ),
            }],
        },
        {
            'merger_id': 'MN-1003',
            'merger_name': 'Nu acquires Xi',
            'status': 'Determined',
            'accc_determination': 'Approved',
            'stage': 'Phase 1 - preliminary assessment',
            'effective_notification_datetime': '2025-01-20T09:00:00Z',
            'determination_publication_date': '2025-02-19T12:00:00Z',
            'page_modified_datetime': '2025-02-19T12:30:00Z',
            'anzsic_codes': [],
            'acquirers': [], 'targets': [], 'other_parties': [],
            'url': 'https://example.com/MN-1003',
            'events': [{
                'title': 'Phase 1 - Determination',
                'date': '2025-02-19T12:00:00Z',
                'url': 'e3',
                # A corrupted extraction (no "of the Act" marker nearby) that
                # captured far more than the division sentence.
                'determination_commission_division': 'Determination made by the Commission ' + 'x' * 300,
            }],
        },
        {
            'merger_id': 'MN-1004',
            'merger_name': 'Omicron acquires Pi',
            'status': 'Determined',
            'accc_determination': 'Approved',
            'stage': 'Phase 1 - preliminary assessment',
            'effective_notification_datetime': '2025-03-01T09:00:00Z',
            'determination_publication_date': '2025-03-31T12:00:00Z',
            'page_modified_datetime': '2025-03-31T12:30:00Z',
            'anzsic_codes': [],
            'acquirers': [], 'targets': [], 'other_parties': [],
            'url': 'https://example.com/MN-1004',
            'events': [
                # No determination_commission_division parsed at all.
                {'title': 'Phase 1 - Determination', 'date': '2025-03-31T12:00:00Z', 'url': 'e4'},
            ],
        },
        {
            'merger_id': 'WA-1005',
            'merger_name': 'Rho waiver',
            'status': 'Determined',
            'accc_determination': 'Approved',
            'stage': 'Waiver',
            'effective_notification_datetime': '2025-04-01T09:00:00Z',
            'determination_publication_date': '2025-04-15T12:00:00Z',
            'page_modified_datetime': '2025-04-15T12:30:00Z',
            'anzsic_codes': [],
            'acquirers': [], 'targets': [], 'other_parties': [],
            'url': 'https://example.com/WA-1005',
            'events': [{
                'title': 'Waiver determination',
                'date': '2025-04-15T12:00:00Z',
                'url': 'e5',
                # Same delegate as MN-1001/MN-1002, but this merger is a
                # waiver, so it has no Phase 1 review to measure.
                'determination_commission_division': (
                    'Determination made by Commissioner Williams pursuant to a '
                    'delegation under section 25(1) of the Act'
                ),
            }],
        },
    ]
    return [enrich_merger(m) for m in raw]


class TestByCommissionDivision:
    def test_collapses_delegate_name_variants(self):
        divisions = analysis.generate(_commission_division_fixture())['by_commission_division']
        williams = next(d for d in divisions if 'Williams' in d['division'])
        # MN-1001 ("Philip Williams") and MN-1002 ("Williams", different
        # case/whitespace) collapse to one delegate. WA-1005 is a waiver, so
        # it is charted separately (see test_waivers_are_reported_separately).
        assert williams['count'] == 2
        # Display label is canonicalised to "<title> <surname>", not the raw sentence.
        assert williams['division'] == 'Commissioner Williams'
        assert williams['outcome_mix'] == {'Approved': 1, 'Not opposed': 1}

    def test_waivers_are_reported_separately(self):
        payload = analysis.generate(_commission_division_fixture())
        waivers = payload['waiver_by_commission_division']
        assert [(d['division'], d['count']) for d in waivers] == [('Commissioner Williams', 1)]
        # Measured notification to determination: 1 Apr -> 15 Apr 2025.
        assert waivers[0]['median_business_days'] == 10
        assert all('WA-' not in d['division'] for d in payload['by_commission_division'])

    def test_corrupted_and_missing_values_fold_into_unknown(self):
        divisions = analysis.generate(_commission_division_fixture())['by_commission_division']
        unknown = next(d for d in divisions if d['division'] == 'Unknown')
        assert unknown['count'] == 2

    def test_still_under_assessment_is_separated_from_unknown(self):
        # A merger with no division parsed because it simply hasn't been
        # determined yet shouldn't be lumped in with genuine data gaps
        # (corrupted/missing extraction on an already-determined merger).
        raw = [{
            'merger_id': 'MN-4001',
            'merger_name': 'Alpha Two acquires Beta Two',
            'status': 'Under assessment',
            'accc_determination': None,
            'stage': 'Phase 1 - preliminary assessment',
            'effective_notification_datetime': '2025-08-01T09:00:00Z',
            'determination_publication_date': None,
            'anzsic_codes': [],
            'acquirers': [], 'targets': [], 'other_parties': [],
            'url': 'https://example.com/MN-4001',
            'events': [{'title': 'Merger notified to ACCC', 'date': '2025-08-01T09:00:00Z', 'url': 'e11'}],
        }]
        fixture = _commission_division_fixture() + [enrich_merger(m) for m in raw]
        divisions = analysis.generate(fixture)['by_commission_division']

        pending = next(d for d in divisions if d['division'] == 'Not yet determined')
        assert pending['count'] == 1
        # The genuinely corrupted/missing-extraction cases from the base
        # fixture (both already "Determined") stay in "Unknown", unaffected.
        unknown = next(d for d in divisions if d['division'] == 'Unknown')
        assert unknown['count'] == 2

    def test_median_business_days_uses_the_subset(self):
        divisions = analysis.generate(_commission_division_fixture())['by_commission_division']
        williams = next(d for d in divisions if 'Williams' in d['division'])
        assert williams['median_business_days'] is not None

    def test_waiver_division_median_is_end_to_end(self):
        # Waivers have no Phase 1 clock, so their median is measured
        # notification -> determination (1 May -> 15 May 2025).
        raw = [{
            'merger_id': 'WA-2001',
            'merger_name': 'Sigma waiver',
            'status': 'Determined',
            'accc_determination': 'Approved',
            'stage': 'Waiver',
            'effective_notification_datetime': '2025-05-01T09:00:00Z',
            'determination_publication_date': '2025-05-15T12:00:00Z',
            'page_modified_datetime': '2025-05-15T12:30:00Z',
            'anzsic_codes': [],
            'acquirers': [], 'targets': [], 'other_parties': [],
            'url': 'https://example.com/WA-2001',
            'events': [{
                'title': 'Waiver determination',
                'date': '2025-05-15T12:00:00Z',
                'url': 'e6',
                'determination_commission_division': (
                    'Determination made by Chair Cass-Gottlieb pursuant to a '
                    'delegation under section 25(1) of the Act'
                ),
            }],
        }]
        divisions = analysis.generate([enrich_merger(m) for m in raw])['waiver_by_commission_division']
        assert divisions[0]['division'] == 'Chair Cass-Gottlieb'
        assert divisions[0]['median_business_days'] == 10

    def test_phase_2_matters_are_counted_by_their_referral(self):
        # The chart covers Phase 1 decisions only. A matter that went to Phase 2
        # is counted by its referral, attributed by the Phase 2 Notice and
        # reported as "Referred to phase 2" whatever happened next. The final
        # Phase 2 determination (here a different decision-maker) is ignored.
        def matter(mid, stage, status, determination, event):
            return {
                'merger_id': mid,
                'merger_name': f'{mid} deal',
                'status': status,
                'accc_determination': determination,
                'stage': stage,
                'effective_notification_datetime': '2025-06-05T09:00:00Z',
                'determination_publication_date': '2025-07-30T12:00:00Z' if determination else None,
                'page_modified_datetime': '2025-07-30T12:30:00Z',
                'anzsic_codes': [],
                'acquirers': [], 'targets': [], 'other_parties': [],
                'url': f'https://example.com/{mid}',
                'events': [event],
            }

        s19 = (
            'Determination made by a division of the Commission constituted by a '
            'direction issued pursuant to a section 19 of the Act'
        )
        raw = [
            matter('MN-3001', 'Phase 1 - preliminary assessment', 'Determined', 'Approved', {
                'title': 'Phase 1 - Determination', 'date': '2025-07-30T12:00:00Z', 'url': 'e7',
                'determination_commission_division': s19,
            }),
            matter('MN-3002', 'Phase 2 - detailed assessment', 'Assessment ceased', None, {
                'title': 'Phi - Chi - Phase 2 Notice', 'date': '2025-07-01T09:00:00Z', 'url': 'e8',
                'phase2_notice_matters_to_investigate': [],
                'phase2_notice_commission_division': s19,
            }),
            matter('MN-3003', 'Phase 2 - detailed assessment', 'Determined', 'Approved', {
                'title': 'Phase 2 - Determination', 'date': '2025-09-01T12:00:00Z', 'url': 'e10',
                'determination_commission_division': (
                    'Determination made by Commissioner Woodward pursuant to a '
                    'delegation under section 25(1) of the Act'
                ),
                'phase2_notice_commission_division': s19,
            }),
            matter('MN-3004', 'Phase 1 - preliminary assessment', 'Assessment ceased', None, {
                'title': 'Consideration of Notification ceased', 'date': '2025-06-20T09:00:00Z', 'url': 'e11',
            }),
        ]
        divisions = analysis.generate([enrich_merger(m) for m in raw])['by_commission_division']
        assert [(d['division'], d['count'], d['outcome_mix']) for d in divisions] == [
            ('A division of the Commission (s19 direction)', 3, {'Approved': 1, 'Referred to phase 2': 2}),
        ]


# ---------------------------------------------------------------------------
# individual
# ---------------------------------------------------------------------------

class TestIndividualGenerate:
    def test_writes_one_file_per_merger(self, tmp_path):
        n = individual.generate(_enriched_fixture(), tmp_path)
        assert n == 4
        assert (tmp_path / 'mergers' / 'MN-0001.json').exists()
        assert (tmp_path / 'mergers' / 'WA-0003.json').exists()

    def test_content_matches_merger(self, tmp_path):
        individual.generate(_enriched_fixture(), tmp_path)
        with open(tmp_path / 'mergers' / 'MN-0001.json') as f:
            data = json.load(f)
        assert data['merger_id'] == 'MN-0001'
        assert data['is_waiver'] is False

    def test_prunes_detail_file_for_a_merger_that_is_gone(self, tmp_path):
        # A merger deduped away (or dropped from the register) shouldn't keep
        # being served from a previous run's file.
        mergers_dir = tmp_path / 'mergers'
        mergers_dir.mkdir(parents=True)
        (mergers_dir / 'MN-9999.json').write_text('{"merger_id": "MN-9999"}')
        individual.generate(_enriched_fixture(), tmp_path)
        assert not (mergers_dir / 'MN-9999.json').exists()
        assert (mergers_dir / 'MN-0001.json').exists()

    def test_does_not_prune_the_list(self, tmp_path):
        # mergers/ is shared with the list generator; those files aren't ours.
        list_out.generate(_enriched_fixture(), tmp_path)
        individual.generate(_enriched_fixture(), tmp_path)
        assert (tmp_path / 'mergers' / 'list.json').exists()


# ---------------------------------------------------------------------------
# list
# ---------------------------------------------------------------------------

def _read_list(tmp_path):
    with open(tmp_path / 'mergers' / 'list.json') as f:
        return json.load(f)['mergers']


class TestListGenerate:
    def test_writes_every_merger_to_one_file(self, tmp_path):
        assert list_out.generate(_enriched_fixture(), tmp_path) == 4
        assert len(_read_list(tmp_path)) == 4

    def test_one_merger_per_line(self, tmp_path):
        # Keeps a pipeline commit's diff to the matters that changed.
        list_out.generate(_enriched_fixture(), tmp_path)
        lines = (tmp_path / 'mergers' / 'list.json').read_text().splitlines()
        assert lines[0] == '{"mergers":['
        assert lines[-1] == ']}'
        assert len(lines) == 4 + 2
        assert all(json.loads(line.rstrip(','))['merger_id'] for line in lines[1:-1])

    def test_sorted_ascending_by_notification(self, tmp_path):
        list_out.generate(_enriched_fixture(), tmp_path)
        dates = [m['effective_notification_datetime'] for m in _read_list(tmp_path)]
        assert dates == sorted(dates)

    def test_flags_the_earlier_matter_as_refiled(self, tmp_path):
        # MN-0001 was later refiled as WA-0003 — the earlier matter (MN-0001)
        # gets is_refiled: True; the later, refiling matter does not.
        mergers = _raw_fixture()
        mergers[0]['related_merger'] = {
            'merger_id': 'WA-0003',
            'relationship': 'suspended_refiled_as',
            'merger_name': 'Epsilon waiver',
        }
        enriched = [enrich_merger(m) for m in mergers]
        list_out.generate(enriched, tmp_path)
        by_id = {m['merger_id']: m for m in _read_list(tmp_path)}
        assert by_id['MN-0001']['is_refiled'] is True
        assert by_id['WA-0003']['is_refiled'] is False

    def test_flags_the_later_matter_as_refiling(self, tmp_path):
        # The re-filed notification carries is_refiling (only while true), so
        # the list can show the dashboard's Refiled pill on it.
        mergers = _raw_fixture()
        mergers[0]['related_merger'] = {
            'merger_id': 'WA-0003',
            'relationship': 'refiled_from',
            'merger_name': 'Epsilon waiver',
        }
        enriched = [enrich_merger(m) for m in mergers]
        list_out.generate(enriched, tmp_path)
        by_id = {m['merger_id']: m for m in _read_list(tmp_path)}
        assert by_id['MN-0001']['is_refiling'] is True
        assert by_id['MN-0001']['is_refiled'] is False
        assert 'is_refiling' not in by_id['WA-0003']

    def test_prunes_the_retired_paginated_files(self, tmp_path):
        mergers_dir = tmp_path / 'mergers'
        mergers_dir.mkdir(parents=True)
        for name in ('list-page-1.json', 'list-page-2.json', 'list-meta.json'):
            (mergers_dir / name).write_text('{}')
        list_out.generate(_enriched_fixture(), tmp_path)
        assert sorted(p.name for p in mergers_dir.glob('list*.json')) == ['list.json']

    def test_does_not_prune_individual_merger_files(self, tmp_path):
        individual.generate(_enriched_fixture(), tmp_path)
        list_out.generate(_enriched_fixture(), tmp_path)
        assert (tmp_path / 'mergers' / 'MN-0001.json').exists()


# ---------------------------------------------------------------------------
# upcoming_events
# ---------------------------------------------------------------------------

class TestUpcomingEventsGenerate:
    def test_returns_valid_shape(self):
        payload = upcoming_events.generate(_enriched_fixture(), days_ahead=60)
        json.dumps(payload)
        assert set(payload.keys()) == {'events', 'count', 'days_ahead'}
        assert payload['days_ahead'] == 60

    def test_excludes_waivers_and_suspended(self):
        # Any event produced should not belong to waiver or suspended merger
        payload = upcoming_events.generate(_enriched_fixture(), days_ahead=60)
        excluded_ids = {'WA-0003', 'MN-0004'}
        assert not any(e['merger_id'] in excluded_ids for e in payload['events'])

    def test_excludes_early_determination_missing_pub_date(self):
        # A Phase 2 merger where accc_determination is set but
        # determination_publication_date is None (early determination, date not
        # yet scraped) must not produce a "determination due" event.
        from datetime import datetime, timedelta, timezone
        future = (datetime.now(timezone.utc) + timedelta(days=30)).strftime('%Y-%m-%dT12:00:00Z')
        merger = {
            'merger_id': 'MN-9999',
            'merger_name': 'Early Phase 2 determination',
            'status': 'Assessment completed',
            'accc_determination': 'Approved',
            'stage': 'Phase 2 - detailed assessment',
            'effective_notification_datetime': '2025-01-01T12:00:00Z',
            'determination_publication_date': None,
            'end_of_determination_period': future,
            'page_modified_datetime': '2026-01-01T12:00:00Z',
            'anzsic_codes': [],
            'acquirers': [],
            'targets': [],
            'other_parties': [],
            'url': 'https://example.com/MN-9999',
            'events': [{'title': 'Phase 2 determination', 'date': '2026-01-01T12:00:00Z'}],
        }
        enriched = [enrich_merger(merger)]
        payload = upcoming_events.generate(enriched, days_ahead=60)
        assert not any(e['merger_id'] == 'MN-9999' for e in payload['events']), (
            "Merger with accc_determination set should be excluded even if "
            "determination_publication_date is missing"
        )

    def test_replaces_stale_determination_due_after_phase_2_referral(self):
        # MN-05013: the ACCC issued a Phase 2 notice while
        # end_of_determination_period still held the Phase 1 deadline a few
        # days out. The dashboard must not show a "determination due" event
        # for the superseded Phase 1 date — instead the deadline is derived
        # as 90 business days after the Phase 1 due date, which also yields
        # a NOCC due event at BD 25 of Phase 2.
        from datetime import datetime, timedelta, timezone
        now = datetime.now(timezone.utc)
        referral = now.strftime('%Y-%m-%dT12:00:00Z')
        stale_phase_1_end = (now + timedelta(days=6)).strftime('%Y-%m-%dT12:00:00Z')
        merger = {
            'merger_id': 'MN-9998',
            'merger_name': 'Referred to Phase 2 with stale Phase 1 deadline',
            'status': 'Under assessment',
            'accc_determination': None,
            'stage': 'Phase 1 - initial assessment',
            'effective_notification_datetime': '2026-05-12T12:00:00Z',
            'determination_publication_date': None,
            'end_of_determination_period': stale_phase_1_end,
            'page_modified_datetime': '2026-01-01T12:00:00Z',
            'anzsic_codes': [],
            'acquirers': [],
            'targets': [],
            'other_parties': [],
            'url': 'https://example.com/MN-9998',
            'events': [{'title': 'Some Merger - Phase 2 Notice', 'date': referral}],
        }
        enriched = [enrich_merger(merger)]
        assert enriched[0]['end_of_determination_period_derived'] is True
        derived_end = enriched[0]['end_of_determination_period']
        assert derived_end != stale_phase_1_end

        # days_ahead wide enough to always cover BD 90 (~4.5-6 months out).
        payload = upcoming_events.generate(enriched, days_ahead=250)
        det_dates = [
            e['date'] for e in payload['events']
            if e['merger_id'] == 'MN-9998' and e['type'] == 'determination_due'
        ]
        assert det_dates == [derived_end], (
            "Determination due should use the derived Phase 2 deadline, not "
            "the superseded Phase 1 date"
        )
        nocc_events = [
            e for e in payload['events']
            if e['merger_id'] == 'MN-9998' and e['type'] == 'notice_of_competition_concerns'
        ]
        assert len(nocc_events) == 1

    def _appealed_merger(self, hearing_date, status='current', hearing_end_date=None,
                         listings=None):
        # A Phase 2 refusal now under (or past) tribunal appeal, with a
        # scheduled hearing. Built through the real link step so under_appeal /
        # appeal.hearing_date are populated the way the pipeline sets them.
        from scripts.generate.static_data.enrichment import link_tribunal_appeals
        merger = {
            'merger_id': 'MN-7777',
            'merger_name': 'Appealed refusal',
            'status': 'Assessment completed',
            'accc_determination': 'Not approved',
            'stage': 'Phase 2 - detailed assessment',
            'effective_notification_datetime': '2025-11-27T12:00:00Z',
            'determination_publication_date': '2026-07-01T12:00:00Z',
            'end_of_determination_period': '2026-07-02T12:00:00Z',
            'page_modified_datetime': '2026-01-01T12:00:00Z',
            'anzsic_codes': [],
            'acquirers': [],
            'targets': [],
            'other_parties': [],
            'url': 'https://example.com/MN-7777',
            'events': [{'title': 'Phase 2 determination', 'date': '2026-07-01T12:00:00Z'}],
        }
        enriched = [enrich_merger(merger)]
        link_tribunal_appeals(enriched, {
            'MN-7777': {
                'tribunal_number': 'ACT 1 of 2026',
                'tribunal_url': 'https://www.competitiontribunal.gov.au/current-matters/act-1-of-2026',
                'appeal_type': 'party_denial',
                'appellant': 'Coles',
                'status': status,
                'outcome': 'affirmed' if status == 'concluded' else None,
                'effective_determination': 'Not approved' if status == 'concluded' else None,
                'filed_date': '2026-07-15',
                'hearing_date': hearing_date,
                'hearing_end_date': hearing_end_date,
                **({'listings': listings} if listings is not None else {}),
                'documents': [],
            }
        })
        return enriched

    def test_tribunal_hearing_surfaces_beyond_window(self):
        # A hearing months out (past the days_ahead window) must still appear —
        # hearings are listed far in advance and are worth flagging immediately.
        from datetime import datetime, timedelta, timezone
        far = (datetime.now(timezone.utc) + timedelta(days=180)).strftime('%Y-%m-%d')
        payload = upcoming_events.generate(self._appealed_merger(far), days_ahead=60)
        hearings = [e for e in payload['events'] if e['type'] == 'tribunal_hearing']
        assert len(hearings) == 1
        ev = hearings[0]
        assert ev['merger_id'] == 'MN-7777'
        assert ev['event_type_display'] == 'Tribunal hearing'
        assert ev['tribunal_number'] == 'ACT 1 of 2026'
        # Bare date is stamped at noon Z so it groups/sorts like other events.
        assert ev['date'] == f'{far}T12:00:00Z'

    def _decision_due(self, due, **kwargs):
        from scripts.generate.static_data.outputs import upcoming_events
        enriched = self._appealed_merger(None, **kwargs)
        enriched[0]['appeal']['decision_due_date'] = due
        payload = upcoming_events.generate(enriched, days_ahead=60)
        return [e for e in payload['events'] if e['type'] == 'tribunal_decision_due']

    def test_tribunal_decision_due_surfaces_inside_the_window(self):
        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo
        today = datetime.now(ZoneInfo('Australia/Sydney')).date()
        soon = (today + timedelta(days=20)).isoformat()
        [event] = self._decision_due(soon)
        assert event['date'] == f'{soon}T12:00:00Z'
        assert event['event_type_display'] == 'Tribunal decision due'
        assert self._decision_due((today + timedelta(days=90)).isoformat()) == []
        assert self._decision_due((today - timedelta(days=1)).isoformat()) == []
        assert self._decision_due(None) == []

    def test_tribunal_decision_due_excluded_once_decided(self):
        # MN-01068 was decided on 22 December, before its 11 January deadline.
        from datetime import datetime, timedelta, timezone
        soon = (datetime.now(timezone.utc) + timedelta(days=20)).strftime('%Y-%m-%d')
        assert self._decision_due(soon, status='concluded') == []

    def test_tribunal_hearing_excluded_when_concluded(self):
        # A concluded appeal is no longer "under appeal" → no hearing event.
        from datetime import datetime, timedelta, timezone
        far = (datetime.now(timezone.utc) + timedelta(days=180)).strftime('%Y-%m-%d')
        payload = upcoming_events.generate(
            self._appealed_merger(far, status='concluded'), days_ahead=60
        )
        assert not any(e['type'] == 'tribunal_hearing' for e in payload['events'])

    def test_tribunal_hearing_excluded_when_past(self):
        from datetime import datetime, timedelta, timezone
        past = (datetime.now(timezone.utc) - timedelta(days=5)).strftime('%Y-%m-%d')
        payload = upcoming_events.generate(self._appealed_merger(past), days_ahead=60)
        assert not any(e['type'] == 'tribunal_hearing' for e in payload['events'])

    def _sydney_day(self, offset):
        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo
        today = datetime.now(ZoneInfo('Australia/Sydney')).date()
        return (today + timedelta(days=offset)).isoformat()

    def test_multi_day_hearing_carries_its_end_date(self):
        start, end = self._sydney_day(30), self._sydney_day(40)
        payload = upcoming_events.generate(
            self._appealed_merger(start, hearing_end_date=end), days_ahead=60
        )
        [ev] = [e for e in payload['events'] if e['type'] == 'tribunal_hearing']
        assert ev['date'] == f'{start}T12:00:00Z'
        assert ev['end_date'] == f'{end}T12:00:00Z'

    def test_multi_day_hearing_stays_while_ongoing(self):
        # Started yesterday, sits until the end of the week: still in the feed.
        payload = upcoming_events.generate(
            self._appealed_merger(self._sydney_day(-1), hearing_end_date=self._sydney_day(3)),
            days_ahead=60,
        )
        assert any(e['type'] == 'tribunal_hearing' for e in payload['events'])

    def test_hearing_stays_through_its_last_day(self):
        # The last (or only) day is today in Sydney: not yet past.
        today = self._sydney_day(0)
        for end in (today, None):
            start = self._sydney_day(-3) if end else today
            payload = upcoming_events.generate(
                self._appealed_merger(start, hearing_end_date=end), days_ahead=60
            )
            assert any(e['type'] == 'tribunal_hearing' for e in payload['events'])

    def test_multi_day_hearing_drops_once_finished(self):
        payload = upcoming_events.generate(
            self._appealed_merger(self._sydney_day(-10), hearing_end_date=self._sydney_day(-1)),
            days_ahead=60,
        )
        assert not any(e['type'] == 'tribunal_hearing' for e in payload['events'])

    def test_no_hearing_date_means_no_hearing_event(self):
        payload = upcoming_events.generate(self._appealed_merger(None), days_ahead=60)
        assert not any(e['type'] == 'tribunal_hearing' for e in payload['events'])

    def test_further_listing_is_its_own_hearing_event(self):
        # The hearing is over; a later sitting (a decision handed down, say)
        # still shows, on its own day, with its time and livestream.
        day = self._sydney_day(2)
        payload = upcoming_events.generate(
            self._appealed_merger(
                self._sydney_day(-30), hearing_end_date=self._sydney_day(-20),
                listings=[{'date': day, 'time': '14:15',
                           'livestream_url': 'https://www.youtube.com/watch?v=x'}],
            ),
            days_ahead=60,
        )
        [ev] = [e for e in payload['events'] if e['type'] == 'tribunal_hearing']
        assert ev['date'] == f'{day}T12:00:00Z'
        assert 'end_date' not in ev
        assert ev['time'] == '14:15'
        assert ev['livestream_url'] == 'https://www.youtube.com/watch?v=x'
        assert ev['tribunal_number'] == 'ACT 1 of 2026'

    def test_further_listing_stays_through_its_day_and_drops_after(self):
        for offset, shown in ((0, True), (-1, False)):
            payload = upcoming_events.generate(
                self._appealed_merger(
                    self._sydney_day(-30),
                    listings=[{'date': self._sydney_day(offset)}],
                ),
                days_ahead=60,
            )
            hearings = [e for e in payload['events'] if e['type'] == 'tribunal_hearing']
            assert bool(hearings) is shown

    def test_further_listing_alongside_an_upcoming_hearing(self):
        start, later = self._sydney_day(5), self._sydney_day(40)
        payload = upcoming_events.generate(
            self._appealed_merger(start, listings=[{'date': later}, {'date': start}]),
            days_ahead=60,
        )
        dates = [e['date'][:10] for e in payload['events'] if e['type'] == 'tribunal_hearing']
        # The listing on the hearing's own first day isn't counted twice.
        assert dates == [start, later]

    def test_no_further_listing_once_concluded(self):
        payload = upcoming_events.generate(
            self._appealed_merger(
                self._sydney_day(-30), status='concluded',
                listings=[{'date': self._sydney_day(2)}],
            ),
            days_ahead=60,
        )
        assert not any(e['type'] == 'tribunal_hearing' for e in payload['events'])


# ---------------------------------------------------------------------------
# questionnaires
# ---------------------------------------------------------------------------

class TestQuestionnairesGenerate:
    def test_writes_files(self, tmp_path):
        q_data = {
            'MN-0001': {
                'deadline': '25 Aug 2025',
                'deadline_iso': '2025-08-25',
                'file_name': 'Q.pdf',
                'questions': [{'number': 1, 'text': 'Q?'}],
                'questions_count': 1,
            },
        }
        n = questionnaires.generate(q_data, tmp_path)
        assert n == 1
        assert (tmp_path / 'questionnaires' / 'MN-0001.json').exists()

    def test_prunes_file_for_a_matter_with_no_questionnaire_left(self, tmp_path):
        q_dir = tmp_path / 'questionnaires'
        q_dir.mkdir(parents=True)
        (q_dir / 'MN-9999.json').write_text('{}')
        q_data = {
            'MN-0001': {
                'deadline_iso': '2025-08-25',
                'file_name': 'Q.pdf',
                'questions': [{'number': 1, 'text': 'Q?'}],
                'questions_count': 1,
            },
        }
        questionnaires.generate(q_data, tmp_path)
        assert not (q_dir / 'MN-9999.json').exists()
        assert (q_dir / 'MN-0001.json').exists()

    def test_skips_empty_questions(self, tmp_path):
        q_data = {
            'MN-0001': {'questions': [], 'questions_count': 0},
        }
        n = questionnaires.generate(q_data, tmp_path)
        assert n == 0

    def test_filters_all_questionnaires_to_active_events(self, tmp_path):
        q_data = {
            'MN-0001': {
                'deadline': '26 Jun 2026',
                'deadline_iso': '2026-06-26',
                'file_name': 'Q_0.pdf',
                'questions': [{'number': 1, 'text': 'Q?'}],
                'questions_count': 1,
                'all_questionnaires': [
                    {
                        'deadline': '26 Jun 2026',
                        'deadline_iso': '2026-06-26',
                        'file_name': 'Q_0.pdf',
                        'questions': [{'number': 1, 'text': 'Q?'}],
                        'questions_count': 1,
                    },
                    {
                        'deadline': '25 Jun 2026',
                        'deadline_iso': '2026-06-25',
                        'file_name': 'Q.pdf',
                        'questions': [{'number': 1, 'text': 'Q?'}],
                        'questions_count': 1,
                    },
                ],
            },
        }
        mergers = [
            {
                'merger_id': 'MN-0001',
                'events': [
                    {
                        'title': 'Questionnaire',
                        'url_gh': '/mergers/MN-0001/Q_0.pdf',
                    },
                ],
            }
        ]
        questionnaires.generate(q_data, tmp_path, mergers=mergers)
        with open(tmp_path / 'questionnaires' / 'MN-0001.json') as f:
            data = json.load(f)
        assert 'all_questionnaires' not in data, "Removed event's questionnaire should be filtered out"

    def test_resuffixed_version_kept_by_normalized_match(self, tmp_path):
        """MN-90008: a Remedy questionnaire whose file the scraper saved as
        "…_0.pdf" still matches its active event pointing at "…_2.pdf" (via
        normalised name), so it is shown alongside the main questionnaire."""
        q_data = {
            'MN-0003': {
                'deadline_iso': '2026-07-17',
                'file_name': 'Remedy_0.pdf',
                'questions': [{'number': 1, 'text': 'R?'}],
                'questions_count': 1,
                'all_questionnaires': [
                    {'deadline_iso': '2026-07-17', 'file_name': 'Remedy_0.pdf',
                     'questions': [{'number': 1, 'text': 'R?'}], 'questions_count': 1},
                    {'deadline_iso': '2026-06-05', 'file_name': 'Main.pdf',
                     'questions': [{'number': i, 'text': f'M{i}?'} for i in range(1, 13)],
                     'questions_count': 12},
                ],
            },
        }
        mergers = [{
            'merger_id': 'MN-0003',
            'events': [
                {'title': 'Remedy Offer Questionnaire', 'url_gh': '/mergers/MN-0003/Remedy_2.pdf'},
                {'title': 'Questionnaire', 'url_gh': '/mergers/MN-0003/Main.pdf'},
            ],
        }]
        questionnaires.generate(q_data, tmp_path, mergers=mergers)
        with open(tmp_path / 'questionnaires' / 'MN-0003.json') as f:
            data = json.load(f)
        # Both questionnaires survive; primary is the latest deadline (Remedy).
        assert data['file_name'] == 'Remedy_0.pdf'
        versions = {v['file_name']: v['questions_count'] for v in data['all_questionnaires']}
        assert versions == {'Remedy_0.pdf': 1, 'Main.pdf': 12}

    def test_event_flagged_as_questionnaire_counts_as_active(self, tmp_path):
        """The ACCC's structured consultation section titles a questionnaire
        with the consultation header, which does not always say
        "questionnaire" (MN-45024: "OEConnection-Epyx - Phase 1 consultation").
        The scraper's is_questionnaire_event flag identifies those events."""
        q_data = {
            'MN-0004': {
                'deadline_iso': '2026-08-24',
                'file_name': 'Q_0.pdf',
                'questions': [{'number': 1, 'text': 'Q?'}],
                'questions_count': 1,
                'all_questionnaires': [
                    {'deadline_iso': '2026-08-24', 'file_name': 'Q_0.pdf',
                     'questions': [{'number': 1, 'text': 'Q?'}], 'questions_count': 1},
                    {'deadline_iso': '2026-06-25', 'file_name': 'Superseded.pdf',
                     'questions': [{'number': 1, 'text': 'S?'}], 'questions_count': 1},
                ],
            },
        }
        mergers = [{
            'merger_id': 'MN-0004',
            'events': [{
                'title': 'OEConnection-Epyx - Phase 1 consultation',
                'url_gh': '/mergers/MN-0004/Q_0.pdf',
                'is_questionnaire_event': True,
            }],
        }]
        questionnaires.generate(q_data, tmp_path, mergers=mergers)
        with open(tmp_path / 'questionnaires' / 'MN-0004.json') as f:
            data = json.load(f)
        assert data['file_name'] == 'Q_0.pdf'
        assert 'all_questionnaires' not in data, \
            "the superseded version has no active event and should be dropped"


# ---------------------------------------------------------------------------
# theories_of_harm
# ---------------------------------------------------------------------------
#
# Fixtures below are real "matters the ACCC intends to investigate" and NOCC
# excerpts from the live dataset (Ampol/EG Australia MN-01019, Coles/Kalgoorlie
# MN-01068, Kegstar/Konvoy MN-30003, IAG/RACI MN-65005, calibration services
# MN-90009), trimmed to the sentences that exercise each category.

def _phase2_matters_fixture():
    return [
        {
            'merger_id': 'MN-90009',
            'merger_name': 'Calibration Co acquires Rival Labs',
            'events': [
                {
                    'title': 'Phase 2 Notice',
                    'phase2_notice_matters_to_investigate': [
                        {
                            'heading': 'Competition effects in the supply of calibration services in certain testing domains',
                            'items': [
                                'The extent to which alternative suppliers would meaningfully constrain the merged entity post-Acquisition in the supply of calibration services in certain testing domains, taking into account factors such as their scope of accreditation, breadth of service offering, price and turnaround times, particularly in relation to the following testing domains: electrical, radiofrequency, torque and force.',
                                'The likelihood of timely new entry and expansion to constrain the merged entity in the electrical, radiofrequency, torque and force testing domains.',
                            ],
                        },
                        {
                            'heading': 'Competition effects in the supply of calibration services to customers that require multiple calibration services across a range of testing domains',
                            'items': [
                                'The extent to which multiple suppliers could enter into arrangements that enable a single supplier from the group to offer all of their calibration services, across the range of their testing domains, to customers.',
                            ],
                        },
                    ],
                },
            ],
        },
        {
            'merger_id': 'MN-65005',
            'merger_name': 'IAG acquires RACI',
            'events': [
                {
                    'title': 'Phase 2 Notice',
                    'phase2_notice_matters_to_investigate': [
                        {
                            'heading': 'Competitive effects in the retail supply of home and contents insurance in Western Australia',
                            'items': [
                                'The extent to which IAG and RACI compete closely in Western Australia, including in relation to price, coverage and other terms of the insurance product offering, customer service, claims handling and renewals.',
                                'The competitive significance of RACI in Western Australia, and the likely future competitiveness of RACI absent the Acquisition (taking into account RACI’s position as a state-based organisation, capital adequacy requirements, and RACI’s ability to raise capital).',
                                'The extent to which IAG would be in an enhanced position to foreclose or frustrate competing insurers’ access to repairers post-Acquisition.',
                            ],
                        },
                    ],
                },
            ],
        },
        {
            'merger_id': 'MN-30003',
            'merger_name': 'MicroStar acquires Konvoy',
            'events': [
                {
                    'title': 'Phase 2 Notice',
                    'phase2_notice_matters_to_investigate': [
                        {
                            'heading': 'Competition effects in the supply of keg pooling services',
                            'items': [
                                'The extent to which customer countervailing power would provide a competitive constraint on MicroStar after the Acquisition. The likelihood of timely new entry if the Acquisition proceeds.',
                            ],
                        },
                    ],
                },
            ],
        },
        {
            'merger_id': 'MN-01019',
            'merger_name': 'Ampol acquires EG Australia',
            'events': [
                {
                    'title': 'Phase 2 Notice',
                    'phase2_notice_matters_to_investigate': [
                        {
                            'heading': 'Relevant areas of competition',
                            'items': [
                                'The factors taken into account by fuel retailers when setting prices at retail sites, including the extent to which metropolitan-wide pricing movements are considered.',
                                'The appropriate geographic dimensions of competition, including traffic routes and natural barriers in specific local areas and the extent to which consumers travel to purchase fuel.',
                            ],
                        },
                    ],
                },
            ],
        },
    ]


def _nocc_fixture():
    return {
        'MN-01019': {
            'sections': [
                {
                    'number': '5',
                    'title': 'Summary of preliminary competition concerns',
                    'blocks': [
                        {
                            'number': '5.9',
                            'type': 'paragraph',
                            'text': (
                                'In Canberra, which does not have petrol price cycles, the Acquisition '
                                'would remove a direct competitor to Ampol and lead to Ampol becoming the '
                                'largest fuel retailer in that metropolitan market. The ACCC’s preliminary '
                                'assessment is that the Acquisition would have the effect, or likely effect, '
                                'of substantially lessening competition in the retail supply of fuel in '
                                'Canberra from coordinated effects becoming more likely, more complete '
                                'and/or more sustainable across the remaining retailers. The ACCC is '
                                'continuing to consider the potential for the Acquisition to give rise to '
                                'unilateral effects in Canberra.'
                            ),
                        },
                    ],
                },
            ],
        },
        'MN-65005': {
            'sections': [
                {
                    'number': '5',
                    'title': 'Summary of preliminary competition assessment',
                    'blocks': [
                        {
                            'number': '5.35',
                            'type': 'paragraph',
                            'text': (
                                'Barriers to entry and/or expansion applicable to the supply of motor '
                                'insurance include significant capital requirements, high sunk costs, '
                                'licensing timeframes, strict regulatory obligations, brand loyalty, and '
                                'limited access to repair services networks and skilled employees.'
                            ),
                        },
                        {
                            'number': '5.48',
                            'type': 'paragraph',
                            'text': (
                                'As such, the Acquisition could result in IAG gaining monopsony power in '
                                'the acquisition of smash repair services in Western Australia and/or '
                                'certain regions in Western Australia.'
                            ),
                        },
                        {
                            'type': 'bullet_list',
                            'items': [
                                'IAG is a strong and effective competitor in Western Australia.',
                            ],
                        },
                    ],
                },
            ],
        },
    }


class TestTheoriesOfHarmGenerate:
    def test_returns_all_seven_categories(self):
        payload = theories_of_harm.generate(_phase2_matters_fixture(), _nocc_fixture())
        json.dumps(payload)
        assert set(payload['categories']) == {
            'horizontal_unilateral_effects', 'coordinated_effects', 'vertical_foreclosure',
            'conglomerate_bundling', 'potential_nascent_competition', 'buyer_power', 'entry_barriers',
        }

    def test_horizontal_unilateral_effects_from_real_excerpts(self):
        payload = theories_of_harm.generate(_phase2_matters_fixture(), {})
        excerpts = {m['excerpt'] for m in payload['categories']['horizontal_unilateral_effects']['matters']}
        assert any('meaningfully constrain the merged entity' in e for e in excerpts)
        assert any('compete closely in Western Australia' in e for e in excerpts)

    def test_item_with_sub_items_is_classified_on_its_flattened_text(self):
        mergers = [{
            'merger_id': 'MN-20040',
            'merger_name': 'Tabcorp - BetMakers',
            'events': [{
                'phase2_notice_matters_to_investigate': [{
                    'heading': 'Relevant areas of competition',
                    'items': [{
                        'text': 'The extent to which racing and sports wagering are substitutes, including:',
                        'sub_items': ['whether new entry and expansion is likely, and'],
                    }],
                }],
            }],
        }]
        payload = theories_of_harm.generate(mergers, {})
        excerpts = [m['excerpt'] for m in payload['categories']['entry_barriers']['matters']]
        assert excerpts == [
            'The extent to which racing and sports wagering are substitutes, including:'
            ' whether new entry and expansion is likely, and'
        ]

    def test_coordinated_effects_from_real_nocc_excerpt(self):
        payload = theories_of_harm.generate([], _nocc_fixture())
        matters = payload['categories']['coordinated_effects']['matters']
        assert len(matters) == 1
        assert matters[0]['merger_id'] == 'MN-01019'
        assert matters[0]['source'] == 'nocc'
        assert 'coordinated effects' in matters[0]['excerpt'].lower()

    def test_vertical_foreclosure_from_real_excerpts(self):
        payload = theories_of_harm.generate(_phase2_matters_fixture(), {})
        matters = payload['categories']['vertical_foreclosure']['matters']
        assert any(m['merger_id'] == 'MN-65005' for m in matters)

    def test_conglomerate_bundling_from_real_excerpt(self):
        payload = theories_of_harm.generate(_phase2_matters_fixture(), {})
        matters = payload['categories']['conglomerate_bundling']['matters']
        assert len(matters) == 1
        assert matters[0]['merger_id'] == 'MN-90009'
        assert matters[0]['matched_phrase'] == 'single supplier'

    def test_potential_nascent_competition_from_real_excerpt(self):
        payload = theories_of_harm.generate(_phase2_matters_fixture(), {})
        matters = payload['categories']['potential_nascent_competition']['matters']
        assert any('future competitiveness of RACI' in m['excerpt'] for m in matters)

    def test_buyer_power_from_real_excerpts(self):
        payload = theories_of_harm.generate(_phase2_matters_fixture(), _nocc_fixture())
        matters = payload['categories']['buyer_power']['matters']
        merger_ids = {m['merger_id'] for m in matters}
        assert 'MN-30003' in merger_ids  # "customer countervailing power" (phase2 matter)
        assert 'MN-65005' in merger_ids  # "monopsony power" (NOCC)

    def test_entry_barriers_from_real_excerpts(self):
        payload = theories_of_harm.generate(_phase2_matters_fixture(), _nocc_fixture())
        matters = payload['categories']['entry_barriers']['matters']
        merger_ids = {m['merger_id'] for m in matters}
        assert 'MN-90009' in merger_ids  # "timely new entry" (phase2 matter)
        assert 'MN-65005' in merger_ids  # "Barriers to entry" (NOCC)

    def test_unmatched_matter_goes_to_unclassified(self):
        payload = theories_of_harm.generate(_phase2_matters_fixture(), {})
        excerpts = {m['excerpt'] for m in payload['unclassified']['matters']}
        assert any('metropolitan-wide pricing movements' in e for e in excerpts)

    def test_natural_barriers_is_not_misclassified_as_entry_barrier(self):
        # Guards against an overly-broad "barrier" keyword: this excerpt is
        # about geographic/demand-side market definition, not barriers to
        # entry for rival suppliers, so it must not land in entry_barriers.
        payload = theories_of_harm.generate(_phase2_matters_fixture(), {})
        entry_excerpts = {m['excerpt'] for m in payload['categories']['entry_barriers']['matters']}
        assert not any('natural barriers' in e for e in entry_excerpts)
        unclassified_excerpts = {m['excerpt'] for m in payload['unclassified']['matters']}
        assert any('natural barriers' in e for e in unclassified_excerpts)

    def test_every_matter_to_investigate_item_is_classified_or_unclassified(self):
        mergers = _phase2_matters_fixture()
        payload = theories_of_harm.generate(mergers, {})
        raw_items = [
            item
            for m in mergers
            for event in m['events']
            for box in event['phase2_notice_matters_to_investigate']
            for item in box['items']
        ]
        classified_excerpts = {
            m['excerpt']
            for cat in payload['categories'].values()
            for m in cat['matters']
        }
        unclassified_excerpts = {m['excerpt'] for m in payload['unclassified']['matters']}
        assert not (classified_excerpts & unclassified_excerpts)
        for item in raw_items:
            assert item in classified_excerpts or item in unclassified_excerpts

    def test_nocc_text_with_no_keyword_match_is_simply_omitted(self):
        # Unlike phase2 matters, NOCC prose has no enumerable "one entry per
        # matter" structure, so non-matching text isn't tracked anywhere
        # (there's no NOCC-side unclassified bucket).
        payload = theories_of_harm.generate([], _nocc_fixture())
        all_excerpts = {
            m['excerpt']
            for cat in payload['categories'].values()
            for m in cat['matters']
        }
        assert not any('strong and effective competitor' in e for e in all_excerpts)
        assert payload['unclassified']['matters'] == []


# ---------------------------------------------------------------------------
# parties
# ---------------------------------------------------------------------------

def _party_mergers_fixture():
    """Three mergers: two share a canonical-group member (Coles), one has an
    unlisted acquirer that recurs under the same name/ABN across two mergers,
    and one has an unlisted target that only appears once."""
    return [
        {
            'merger_id': 'MN-1001',
            'merger_name': 'Coles buys Corner Store',
            'status': 'Determined',
            'is_waiver': False,
            'stage': 'Phase 1 - preliminary assessment',
            'effective_notification_datetime': '2025-01-06T09:00:00Z',
            'determination_publication_date': '2025-02-05T12:00:00Z',
            'phase_1_determination_date': '2025-02-05T12:00:00Z',
            'page_modified_datetime': '2025-02-05T12:30:00Z',
            'acquirers': [{'name': 'COLES GROUP LIMITED', 'identifier': '11 004 089 936', 'identifier_type': 'ABN'}],
            'targets': [{'name': 'CORNER STORE PTY LTD', 'identifier': '', 'identifier_type': ''}],
            'other_parties': [],
        },
        {
            'merger_id': 'MN-1002',
            'merger_name': 'Coles Supermarkets buys Depot',
            'status': 'Under assessment',
            'is_waiver': False,
            'stage': 'Phase 2 - in-depth assessment',
            'effective_notification_datetime': '2025-03-15T09:00:00Z',
            'determination_publication_date': None,
            'phase_1_determination_date': None,
            'page_modified_datetime': '2025-03-15T09:30:00Z',
            'acquirers': [{'name': 'COLES SUPERMARKETS AUSTRALIA PTY LTD', 'identifier': '45 004 189 708', 'identifier_type': 'ABN'}],
            'targets': [{'name': 'DEPOT HOLDINGS PTY LTD', 'identifier': '99 111 222 333', 'identifier_type': 'ABN'}],
            'other_parties': [],
        },
        {
            'merger_id': 'MN-1003',
            'merger_name': 'Depot Holdings buys Warehouse',
            'status': 'Determined',
            'is_waiver': False,
            'stage': 'Phase 1 - preliminary assessment',
            'effective_notification_datetime': '2025-04-01T09:00:00Z',
            'determination_publication_date': '2025-04-30T12:00:00Z',
            'phase_1_determination_date': '2025-04-30T12:00:00Z',
            'page_modified_datetime': '2025-04-30T12:30:00Z',
            'acquirers': [{'name': 'DEPOT HOLDINGS PTY LTD', 'identifier': '99 111 222 333', 'identifier_type': 'ABN'}],
            'targets': [{'name': 'WAREHOUSE CO', 'identifier': '', 'identifier_type': ''}],
            'other_parties': [],
        },
    ]


_COLES_GROUP = {
    'id': 'coles',
    'canonical_name': 'Coles Group',
    'members': [
        {'name': 'COLES GROUP LIMITED', 'identifier': '11 004 089 936'},
        {'name': 'COLES SUPERMARKETS AUSTRALIA PTY LTD', 'identifier': '45 004 189 708'},
    ],
}


class TestBuildPartyPages:
    def test_canonical_group_parties_share_one_page(self):
        groups = parties.build_party_pages(_party_mergers_fixture(), [_COLES_GROUP])
        coles = next(g for g in groups if g['id'] == 'coles')
        assert coles['canonical_name'] == 'Coles Group'
        member_names = {m['name'] for m in coles['members']}
        assert member_names == {'COLES GROUP LIMITED', 'COLES SUPERMARKETS AUSTRALIA PTY LTD'}
        assert set(coles['mergers_by_role']['acquirer'].keys()) == {'MN-1001', 'MN-1002'}

    def test_description_reaches_the_record_and_unknown_ids_are_reported(self):
        groups = parties.build_party_pages(_party_mergers_fixture(), [_COLES_GROUP])
        unknown = parties.attach_descriptions(groups, {'coles': ' A retailer. ', 'gone': 'Nobody.'})
        assert unknown == ['gone']
        records = {pid: r for b in parties.build_shards(groups).values() for pid, r in b.items()}
        assert records['coles']['description'] == 'A retailer.'
        assert all('description' not in r for pid, r in records.items() if pid != 'coles')

    def test_busy_parties_without_a_description_are_flagged(self):
        groups = parties.build_party_pages(_party_mergers_fixture(), [_COLES_GROUP])
        flagged = parties.missing_descriptions(groups, threshold=2)
        coles = next(i for i in flagged['open'] if i['merger_id'] == 'coles')
        # The action matches issues on the "(id)" ending the title.
        assert coles['title'] == 'Missing party description: Coles Group (coles)'
        assert '/mergers/MN-1001' in coles['body']
        assert all('WAREHOUSE' not in i['title'].upper() for i in flagged['open'])

        parties.attach_descriptions(groups, {'coles': 'A retailer.'})
        flagged = parties.missing_descriptions(groups, threshold=2)
        assert flagged['resolved'] == ['coles']
        assert 'coles' not in [i['merger_id'] for i in flagged['open']]

    def test_party_listed_in_two_roles_on_same_merger_only_counted_once(self):
        # ACCC's own register sometimes lists the same entity as both an
        # applicant and an "other party" on one matter. The party page
        # should show that merger once, under the higher-priority role
        # (acquirer/target), not duplicated under "other" too.
        mergers = _party_mergers_fixture()
        mergers[0]['other_parties'] = [
            {'name': 'COLES GROUP LIMITED', 'identifier': '11 004 089 936', 'identifier_type': 'ABN'}
        ]
        groups = parties.build_party_pages(mergers, [_COLES_GROUP])
        coles = next(g for g in groups if g['id'] == 'coles')
        assert set(coles['mergers_by_role']['acquirer'].keys()) == {'MN-1001', 'MN-1002'}
        assert 'MN-1001' not in coles['mergers_by_role']['other']

    def test_unlisted_party_gets_a_synthesized_group_of_one(self):
        # Depot Holdings has no canonical group entry but recurs (same ABN)
        # as a target in MN-1002 and an acquirer in MN-1003 — both appearances
        # must land in the same synthesized page.
        groups = parties.build_party_pages(_party_mergers_fixture(), [_COLES_GROUP])
        depot = next(g for g in groups if any('DEPOT HOLDINGS' in m['name'] for m in g['members']))
        assert depot['id'] != 'coles'
        assert set(depot['mergers_by_role']['target'].keys()) == {'MN-1002'}
        assert set(depot['mergers_by_role']['acquirer'].keys()) == {'MN-1003'}

    def test_single_appearance_party_still_gets_a_page(self):
        # Deviation from the spec's "groups only" recommendation: every party,
        # even one that appears in a single merger, gets its own page.
        groups = parties.build_party_pages(_party_mergers_fixture(), [_COLES_GROUP])
        warehouse = next(g for g in groups if any('WAREHOUSE CO' in m['name'] for m in g['members']))
        assert set(warehouse['mergers_by_role']['target'].keys()) == {'MN-1003'}

    def test_attaches_party_page_to_every_party_in_place(self):
        mergers = _party_mergers_fixture()
        parties.build_party_pages(mergers, [_COLES_GROUP])
        for m in mergers:
            for field in ('acquirers', 'targets', 'other_parties'):
                for p in m.get(field) or []:
                    assert 'party_page' in p
                    assert p['party_page']['id']

    def test_only_declared_group_pages_are_flagged_curated(self):
        # The merger page colours a curated group's link differently; the
        # flag replaces reading the (identical) ``canonical`` link for that.
        mergers = _party_mergers_fixture()
        parties.build_party_pages(mergers, [_COLES_GROUP])
        pages = {
            p['name']: p['party_page']
            for m in mergers
            for field in ('acquirers', 'targets', 'other_parties')
            for p in m.get(field) or []
        }
        assert pages['COLES GROUP LIMITED'] == {'id': 'coles', 'name': 'Coles Group', 'curated': True}
        uncurated = [page for name, page in pages.items() if 'COLES' not in name]
        assert uncurated and all('curated' not in page for page in uncurated)

    def test_slug_collisions_between_unrelated_parties_are_disambiguated(self):
        # Two distinct, unlisted entities that happen to share a display name
        # (different ABNs, no canonical group) must not be folded into one
        # page: the second gets a disambiguated id, and each keeps its own
        # merger appearances.
        clashing_mergers = [
            {
                'merger_id': 'MN-2001',
                'merger_name': 'Example Co (WA) buys X',
                'status': 'Determined',
                'is_waiver': False,
                'stage': 'Phase 1 - preliminary assessment',
                'effective_notification_datetime': '2025-05-01T09:00:00Z',
                'determination_publication_date': '2025-05-20T12:00:00Z',
                'phase_1_determination_date': '2025-05-20T12:00:00Z',
                'page_modified_datetime': '2025-05-20T12:30:00Z',
                'acquirers': [{'name': 'EXAMPLE CO PTY LTD', 'identifier': '11 111 111 111', 'identifier_type': 'ABN'}],
                'targets': [],
                'other_parties': [],
            },
            {
                'merger_id': 'MN-2002',
                'merger_name': 'Example Co (VIC) buys Y',
                'status': 'Determined',
                'is_waiver': False,
                'stage': 'Phase 1 - preliminary assessment',
                'effective_notification_datetime': '2025-06-01T09:00:00Z',
                'determination_publication_date': '2025-06-20T12:00:00Z',
                'phase_1_determination_date': '2025-06-20T12:00:00Z',
                'page_modified_datetime': '2025-06-20T12:30:00Z',
                'acquirers': [{'name': 'EXAMPLE CO PTY LTD', 'identifier': '22 222 222 222', 'identifier_type': 'ABN'}],
                'targets': [],
                'other_parties': [],
            },
        ]
        groups = parties.build_party_pages(clashing_mergers, [_COLES_GROUP])
        example_groups = [g for g in groups if g['canonical_name'] == 'Example Co Pty Ltd']
        assert len(example_groups) == 2
        ids = {g['id'] for g in example_groups}
        assert len(ids) == 2
        merger_ids = {next(iter(g['mergers_by_role']['acquirer'])) for g in example_groups}
        assert merger_ids == {'MN-2001', 'MN-2002'}

    def test_output_is_deterministic(self):
        first = parties.build_party_pages(_party_mergers_fixture(), [_COLES_GROUP])
        second = parties.build_party_pages(_party_mergers_fixture(), [_COLES_GROUP])
        assert [g['id'] for g in first] == [g['id'] for g in second]


class TestPartiesGenerateIndex:
    def test_returns_valid_shape_sorted_by_count_desc(self):
        groups = parties.build_party_pages(_party_mergers_fixture(), [_COLES_GROUP])
        payload = parties.generate_index(groups)
        json.dumps(payload)
        assert all({'id', 'name', 'merger_count'} <= set(p.keys()) for p in payload['parties'])
        counts = [p['merger_count'] for p in payload['parties']]
        assert counts == sorted(counts, reverse=True)
        assert payload['total_parties'] == len(groups)

    def test_coles_counts_both_notifications(self):
        groups = parties.build_party_pages(_party_mergers_fixture(), [_COLES_GROUP])
        payload = parties.generate_index(groups)
        coles = next(p for p in payload['parties'] if p['id'] == 'coles')
        assert coles['merger_count'] == 2


class TestPartiesDetailFiles:
    """generate_detail_files — party records packed into shard buckets.

    The bucketing itself is pinned by scripts/tests/test_shard.py against the
    fixture shared with the frontend; these cover the packing, the payloads and
    the pruning.
    """

    @staticmethod
    def _find_party(tmp_path, party_id):
        """The party's record, or None if it isn't published.

        Two ways it can be absent: the bucket holds other parties but not this
        one, or the bucket is gone entirely because this was the last party in
        it (empty buckets aren't written, and prune removes the stale file).
        """
        path = tmp_path / 'parties' / party_shard_name(party_id)
        if not path.exists():
            return None
        with open(path) as f:
            return json.load(f)['parties'].get(party_id)

    @classmethod
    def _load_party(cls, tmp_path, party_id):
        """Like :meth:`_find_party` but asserts the party is there."""
        record = cls._find_party(tmp_path, party_id)
        assert record is not None, f"{party_id} not published"
        return record

    def test_writes_every_group_into_its_bucket(self, tmp_path):
        groups = parties.build_party_pages(_party_mergers_fixture(), [_COLES_GROUP])
        n = parties.generate_detail_files(groups, tmp_path)
        assert n == len(groups)

        found = {}
        for path in (tmp_path / 'parties').glob('shard-*.json'):
            with open(path) as f:
                payload = json.load(f)
            # Every record must sit in the bucket its own id hashes to, or the
            # frontend — which computes the bucket rather than looking it up —
            # will ask for the wrong file.
            for party_id in payload['parties']:
                assert party_shard_name(party_id) == path.name
            found.update(payload['parties'])

        assert set(found) == {g['id'] for g in groups}

    def test_writes_only_shard_files(self, tmp_path):
        groups = parties.build_party_pages(_party_mergers_fixture(), [_COLES_GROUP])
        parties.generate_detail_files(groups, tmp_path)
        names = {p.name for p in (tmp_path / 'parties').glob('*.json')}
        assert names, "no party files written"
        assert all(re.fullmatch(r'shard-[0-9a-f]{2}\.json', n) for n in names)
        # Far fewer files than parties — the whole point of the exercise.
        assert len(names) <= len(groups)

    def test_bucket_payload_shape(self, tmp_path):
        groups = parties.build_party_pages(_party_mergers_fixture(), [_COLES_GROUP])
        parties.generate_detail_files(groups, tmp_path)
        with open(tmp_path / 'parties' / party_shard_name('coles')) as f:
            payload = json.load(f)
        assert payload['shard'] == party_shard('coles')
        assert payload['shard_count'] == SHARD_COUNT
        assert 'coles' in payload['parties']

    def test_output_is_deterministic(self, tmp_path):
        """Buckets are rewritten wholesale every run, so unstable ordering would
        churn the whole directory in git on every pipeline run."""
        groups = parties.build_party_pages(_party_mergers_fixture(), [_COLES_GROUP])
        parties.generate_detail_files(groups, tmp_path)
        first = {p.name: p.read_text() for p in (tmp_path / 'parties').glob('*.json')}
        parties.generate_detail_files(groups, tmp_path)
        second = {p.name: p.read_text() for p in (tmp_path / 'parties').glob('*.json')}
        assert first == second

    def test_prunes_party_folded_into_a_group(self, tmp_path):
        # Before: COLES SUPERMARKETS is ungrouped and has its own record.
        no_group = parties.build_party_pages(_party_mergers_fixture(), [])
        parties.generate_detail_files(no_group, tmp_path)
        supermarkets_id = next(
            g['id'] for g in no_group
            if 'COLES SUPERMARKETS AUSTRALIA PTY LTD' in [m['name'] for m in g['members']]
        )
        assert self._load_party(tmp_path, supermarkets_id)['id'] == supermarkets_id

        # After: it's declared a member of the Coles group, so it stops being
        # written and only coles remains. Under the old layout this needed an
        # explicit prune of its standalone file; now it just isn't packed into
        # a bucket, and the bucket itself is pruned if that emptied it.
        grouped = parties.build_party_pages(_party_mergers_fixture(), [_COLES_GROUP])
        parties.generate_detail_files(grouped, tmp_path)
        assert self._find_party(tmp_path, supermarkets_id) is None
        assert self._load_party(tmp_path, 'coles')['canonical_name'] == 'Coles Group'

    def test_prunes_legacy_per_party_files(self, tmp_path):
        """The first sharded run has to clear out the one-file-per-party layout
        it replaces, or the old files keep being served and keep costing us the
        deployment budget this change exists to reclaim."""
        parties_dir = tmp_path / 'parties'
        parties_dir.mkdir()
        (parties_dir / 'coles.json').write_text('{"id": "coles"}')
        (parties_dir / 'some-old-party.json').write_text('{"id": "some-old-party"}')

        groups = parties.build_party_pages(_party_mergers_fixture(), [_COLES_GROUP])
        parties.generate_detail_files(groups, tmp_path)

        assert not (parties_dir / 'coles.json').exists()
        assert not (parties_dir / 'some-old-party.json').exists()
        assert list(parties_dir.glob('shard-*.json'))

    def test_coles_record_contents(self, tmp_path):
        groups = parties.build_party_pages(_party_mergers_fixture(), [_COLES_GROUP])
        parties.generate_detail_files(groups, tmp_path)
        data = self._load_party(tmp_path, 'coles')
        assert data['canonical_name'] == 'Coles Group'
        assert data['merger_count'] == 2
        assert data['phase_1_count'] == 1
        assert data['phase_2_count'] == 1
        assert {m['merger_id'] for m in data['mergers']['acquirer']} == {'MN-1001', 'MN-1002'}
        assert data['mergers']['target'] == []

    def test_single_party_record_contents(self, tmp_path):
        groups = parties.build_party_pages(_party_mergers_fixture(), [_COLES_GROUP])
        parties.generate_detail_files(groups, tmp_path)
        warehouse_id = next(g['id'] for g in groups if 'WAREHOUSE CO' in [m['name'] for m in g['members']])
        data = self._load_party(tmp_path, warehouse_id)
        assert data['merger_count'] == 1
        assert [m['merger_id'] for m in data['mergers']['target']] == ['MN-1003']

    def test_summary_flags_merger_under_appeal(self, tmp_path):
        # The party page's merger cards show an "Under appeal" badge beside
        # the ACCC outcome, so the summary has to carry the flag.
        mergers = _party_mergers_fixture()
        mergers[0]['under_appeal'] = True
        groups = parties.build_party_pages(mergers, [_COLES_GROUP])
        parties.generate_detail_files(groups, tmp_path)
        data = self._load_party(tmp_path, 'coles')
        by_id = {m['merger_id']: m for m in data['mergers']['acquirer']}
        assert by_id['MN-1001']['under_appeal'] is True
        assert by_id['MN-1002']['under_appeal'] is False

    def test_includes_waiver_duration(self, tmp_path):
        # A party whose only merger is a completed waiver gets a waiver
        # duration but no Phase 1 duration.
        waiver = {
            'merger_id': 'WA-2001',
            'merger_name': 'Acme waiver',
            'status': 'Determined',
            'is_waiver': True,
            'stage': 'Waiver',
            'effective_notification_datetime': '2025-02-01T09:00:00Z',
            'determination_publication_date': '2025-02-10T12:00:00Z',
            'phase_1_determination_date': None,
            'page_modified_datetime': '2025-02-10T12:30:00Z',
            'acquirers': [{'name': 'ACME PTY LTD', 'identifier': '', 'identifier_type': ''}],
            'targets': [],
            'other_parties': [],
        }
        groups = parties.build_party_pages([waiver], [])
        parties.generate_detail_files(groups, tmp_path)
        acme_id = next(g['id'] for g in groups if 'ACME PTY LTD' in [m['name'] for m in g['members']])
        data = self._load_party(tmp_path, acme_id)
        assert data['phase_duration'] is None
        assert data['waiver_duration'] is not None
        assert data['waiver_duration']['average_days'] == 9
        assert data['waiver_duration']['average_business_days'] == 6
        assert data['waiver_duration']['completed_count'] == 1


class TestExtensionsGenerate:
    """extensions.generate — Phase 1 timeline-extension tracker."""

    def _extension_event(self, date, title):
        return {'date': date, 'title': title, 'display_title': title}

    def _matter(self, merger_id, name, events, stage='Phase 1 - initial assessment',
                status='Under assessment', is_waiver=False):
        return {
            'merger_id': merger_id,
            'merger_name': name,
            'status': status,
            'stage': stage,
            'is_waiver': is_waiver,
            'effective_notification_datetime': '2026-03-02T12:00:00Z',
            'page_modified_datetime': '2026-03-02T12:30:00Z',
            'anzsic_codes': [],
            'acquirers': [],
            'targets': [],
            'other_parties': [],
            'url': f'https://example.com/{merger_id}',
            'events': [
                {'date': '2026-03-02T12:00:00Z', 'title': f'{name} notified to ACCC',
                 'display_title': 'Merger notified to ACCC'},
                *events,
            ],
        }

    def test_ignores_matters_without_extensions(self):
        enriched = [enrich_merger(self._matter('MN-0001', 'Plain deal', []))]
        payload = extensions.generate(enriched)
        assert payload['matters'] == []
        assert payload['summary']['matters_extended'] == 0
        assert payload['summary']['notifications_total'] == 1

    def test_parses_days_and_reason_category(self):
        m = self._matter('MN-0002', 'Extended deal', [
            self._extension_event(
                '2026-04-01T12:00:00Z',
                'Timeline extended by 6 business days – following request for further information'),
            self._extension_event(
                '2026-04-10T12:00:00Z',
                'Timeline extended by 4 business days – following request by parties'),
        ])
        payload = extensions.generate([enrich_merger(m)])
        assert payload['summary']['matters_extended'] == 1
        assert payload['summary']['extension_events_total'] == 2
        assert payload['summary']['total_extension_bd'] == 10
        matter = payload['matters'][0]
        assert matter['total_extension_bd'] == 10
        assert matter['extension_count'] == 2
        cats = [e['reason_category'] for e in matter['extensions']]
        assert cats == ['ACCC information request', 'Requested by the merger parties']
        # Extensions are ordered chronologically.
        assert [e['date'] for e in matter['extensions']] == [
            '2026-04-01T12:00:00Z', '2026-04-10T12:00:00Z']

    def test_further_information_beats_generic_request(self):
        # "request for further information" contains "request" but must classify
        # as an ACCC information request, not a party request.
        assert extensions._classify_reason(
            'Timeline extended by 5 business days – following request for further information'
        ) == 'ACCC information request'

    def test_handles_extension_without_a_day_count(self):
        # The earliest long-form notice carries no "N business days" figure.
        m = self._matter('MN-0003', 'Legacy notice', [
            self._extension_event(
                '2025-11-06T12:00:00Z',
                'ACCC decided to extend the Phase 1 determination period following '
                'receipt of extension request from Ampol.'),
        ])
        payload = extensions.generate([enrich_merger(m)])
        matter = payload['matters'][0]
        assert matter['extension_count'] == 1
        assert matter['extensions'][0]['business_days'] is None
        # No parsed days -> total stays None, not 0.
        assert matter['total_extension_bd'] is None
        assert matter['extensions'][0]['reason_category'] == 'Requested by the merger parties'

    def test_excludes_waiver_extensions(self):
        waiver = self._matter('WA-0004', 'Waiver deal', [
            self._extension_event('2026-04-01T12:00:00Z',
                                  'Timeline extended by 4 business days – following request by parties'),
        ], stage='Waiver', is_waiver=True)
        payload = extensions.generate([enrich_merger(waiver)])
        assert payload['matters'] == []

    def test_flags_phase_2_escalation_and_correlation(self):
        extended_to_p2 = self._matter('MN-0005', 'Escalated deal', [
            self._extension_event('2026-04-01T12:00:00Z',
                                  'Timeline extended by 10 business days – following request by parties'),
            {'date': '2026-05-01T12:00:00Z',
             'title': 'ACCC decided notification is subject to Phase 2 review',
             'display_title': 'ACCC decided notification is subject to Phase 2 review'},
        ], stage='Phase 2 - detailed assessment')
        extended_only = self._matter('MN-0006', 'Extended but cleared', [
            self._extension_event('2026-04-01T12:00:00Z',
                                  'Timeline extended by 5 business days – following request by parties'),
        ])
        plain = self._matter('MN-0007', 'Plain deal', [])
        enriched = [enrich_merger(m) for m in (extended_to_p2, extended_only, plain)]
        payload = extensions.generate(enriched)
        s = payload['summary']
        assert s['matters_extended'] == 2
        assert s['phase_2_total'] == 1
        assert s['extended_escalated_to_phase_2'] == 1
        assert s['escalation_rate_given_extension_pct'] == 50.0
        assert s['phase_2_preceded_by_extension_pct'] == 100.0
        escalated = next(m for m in payload['matters'] if m['merger_id'] == 'MN-0005')
        assert escalated['escalated_to_phase_2'] is True


def test_normalise_division_full_commission():
    from scripts.generate.static_data.outputs.analysis import _normalise_division

    assert _normalise_division('Determination made by the Commission') == 'The Commission'
    assert _normalise_division('Decision made by the Commission.') == 'The Commission'


def test_normalise_division_folds_variants():
    from scripts.generate.static_data.outputs.analysis import _normalise_division

    # "a section 19" (stray article) is still the s19 division, not a raw sentence.
    assert _normalise_division(
        'Determination made by a division of the Commission constituted by a '
        'direction issued pursuant to a section 19 of the Act'
    ) == 'A division of the Commission (s19 direction)'
    # A published typo folds into the correct commissioner.
    assert _normalise_division(
        'Determination made by Commissioner Wiliams pursuant to a delegation under section 25(1) of the Act'
    ) == 'Commissioner Williams'


def test_ceased_phase_1_assessments_are_excluded_from_division_stats():
    raw = [{
        'merger_id': 'MN-5001',
        'merger_name': 'Ceased deal',
        'status': 'Assessment ceased',
        'accc_determination': None,
        'stage': 'Phase 1 - preliminary assessment',
        'effective_notification_datetime': '2025-06-05T09:00:00Z',
        'determination_publication_date': None,
        'page_modified_datetime': '2025-06-20T09:30:00Z',
        'anzsic_codes': [],
        'acquirers': [], 'targets': [], 'other_parties': [],
        'url': 'https://example.com/MN-5001',
        'events': [{'title': 'Consideration of Notification ceased', 'date': '2025-06-20T09:00:00Z', 'url': 'e1'}],
    }]
    assert analysis.generate([enrich_merger(m) for m in raw])['by_commission_division'] == []


def test_commission_division_falls_back_past_corrupted_text():
    from scripts.generate.static_data.outputs.analysis import _commission_division_for

    merger = {
        'events': [
            {'determination_commission_division': 'x' * 500},
            {'phase2_notice_commission_division': (
                'Determination made by a division of the Commission constituted by a '
                'direction issued pursuant to section 19 of the Act'
            )},
        ]
    }
    assert _commission_division_for(merger) == 'A division of the Commission (s19 direction)'


def test_phase_1_decision_maker_passes_over_a_corrupted_phase_2_notice():
    from scripts.generate.static_data.outputs.analysis import _phase_1_decision_maker

    merger = {
        'stage': 'Phase 2 - detailed assessment',
        'phase_1_determination': 'Referred to phase 2',
        'events': [
            {'phase2_notice_commission_division': 'x' * 500},
            {'phase2_notice_commission_division': 'Decision made by the Commission'},
        ],
    }
    assert _phase_1_decision_maker(merger) == 'The Commission'


def test_calculate_calendar_days_handles_mixed_naive_aware_and_time_of_day():
    from scripts.generate.static_data.business_days import calculate_calendar_days

    assert calculate_calendar_days('2026-07-01', '2026-07-10T12:00:00Z') == 9
    assert calculate_calendar_days('2026-07-01T12:00:00Z', '2026-07-02T00:00:00Z') == 1


@pytest.mark.parametrize('utc_now, upcoming', [
    ((2026, 7, 21, 4, 0), True),     # 2pm in Sydney on the day
    ((2026, 7, 21, 13, 59), True),   # a minute to midnight
    ((2026, 7, 21, 14, 0), False),   # midnight: the day is over in Sydney, not in UTC
])
def test_federal_court_hearing_stays_upcoming_all_day_in_sydney(monkeypatch, utc_now, upcoming):
    from datetime import datetime, timezone
    from scripts.generate.static_data.outputs import upcoming_events

    class FakeDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            utc = datetime(*utc_now, tzinfo=timezone.utc)
            return utc.astimezone(tz) if tz else utc.replace(tzinfo=None)

    monkeypatch.setattr(upcoming_events, 'datetime', FakeDateTime)
    merger = {
        'merger_id': 'MN-01068',
        'merger_name': 'Woolworths – Coles Kalgoorlie',
        'status': 'Determined',
        'stage': 'Phase 2 - detailed assessment',
        'is_waiver': False,
        'under_judicial_review': True,
        'judicial_reviews': [{
            'case_number': 'NSD1310/2026',
            'status': 'current',
            'listings': [{'date': '2026-07-21', 'hearing': True, 'reason': 'Hearing'}],
        }],
    }
    dates = [e['date'] for e in upcoming_events.generate([merger])['events']]
    assert dates == (['2026-07-21T12:00:00Z'] if upcoming else [])


@pytest.mark.parametrize('utc_now, upcoming', [
    ((2026, 12, 8, 11, 59), True),
    ((2026, 12, 8, 12, 30), True),   # 11:30pm AEDT: still the day it is due
    ((2026, 12, 8, 13, 0), False),   # midnight in Sydney
])
def test_accc_deadlines_stay_upcoming_all_day_in_sydney(monkeypatch, utc_now, upcoming):
    """Every ACCC deadline, like the hearings above: stored as midday UTC, but a day."""
    from datetime import datetime, timezone
    from scripts.generate.static_data.business_days import add_business_days, subtract_business_days

    class FakeDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            utc = datetime(*utc_now, tzinfo=timezone.utc)
            return utc.astimezone(tz) if tz else utc.replace(tzinfo=None)

    monkeypatch.setattr(upcoming_events, 'datetime', FakeDateTime)
    due = '2026-12-08T12:00:00Z'
    matter = {'merger_name': 'Acme – Widgets', 'status': 'Under assessment', 'is_waiver': False}
    # The notice is due on business day 25 of the 90.
    phase_2_end = add_business_days(subtract_business_days(datetime(2026, 12, 8, 12), 25), 90)
    mergers = [
        {**matter, 'merger_id': 'MN-1', 'stage': 'Phase 1 - initial assessment',
         'consultation_response_due_date': due, 'end_of_determination_period': due},
        {**matter, 'merger_id': 'MN-2', 'stage': 'Public benefit phase',
         'public_benefit_assessment_date': due, 'public_benefit_response_date': due},
        # Phase 2, with its notice of competition concerns due on the day.
        {**matter, 'merger_id': 'MN-3', 'stage': 'Phase 2 - detailed assessment',
         'end_of_determination_period': phase_2_end.strftime('%Y-%m-%dT12:00:00Z')},
    ]
    types = {e['type'] for e in upcoming_events.generate(mergers)['events']
             if e['date'] == due}
    assert types == ({
        'consultation_due', 'determination_due', 'public_benefit_assessment',
        'public_benefit_response_due', 'notice_of_competition_concerns',
    } if upcoming else set())
