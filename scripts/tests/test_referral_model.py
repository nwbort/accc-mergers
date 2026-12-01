"""Tests for the Phase 2 referral odds model (static_data/referral_model.py)."""

import math

import pytest

from scripts.generate.static_data import referral_model as rm
from scripts.generate.static_data.business_days import calculate_business_days
from scripts.generate.static_data.enrichment import enrich_merger
from scripts.generate.static_data.outputs import analysis

NOTIFIED = '2025-02-03T09:00:00Z'


def _notification(mid, end, referred=False, question_count=None, extra_events=()):
    """A completed (or, with ``end=None``, open) Phase 1 notification, enriched."""
    events = [{'title': 'Merger notified to ACCC', 'date': NOTIFIED}, *extra_events]
    if end and referred:
        events.append({'title': 'Decision to Proceed to a Phase 2 review', 'date': end})
    elif end:
        events.append({'title': 'Phase 1 - Determination', 'date': end})
    merger = enrich_merger({
        'merger_id': mid,
        'merger_name': mid,
        'status': 'Under assessment' if referred or not end else 'Determined',
        'accc_determination': 'Approved' if end and not referred else None,
        'stage': 'Phase 2 - detailed assessment' if referred else 'Phase 1 - preliminary assessment',
        'effective_notification_datetime': NOTIFIED,
        'determination_publication_date': end if end and not referred else None,
        'page_modified_datetime': end or NOTIFIED,
        'anzsic_codes': [{'code': '0600', 'name': 'Coal Mining'}],
        'acquirers': ['A'], 'targets': ['B'], 'other_parties': [],
        'url': f'https://example.com/{mid}',
        'events': events,
    })
    if question_count is not None:
        merger['phase_1_estimate'] = {'question_count': question_count}
    return merger


def _waiver():
    return enrich_merger({
        'merger_id': 'WA-01',
        'merger_name': 'Waiver',
        'status': 'Determined',
        'accc_determination': 'Waiver granted',
        'stage': 'Waiver',
        'effective_notification_datetime': NOTIFIED,
        'determination_publication_date': '2025-02-14T12:00:00Z',
        'page_modified_datetime': '2025-02-14T12:30:00Z',
        'anzsic_codes': [{'code': '0600', 'name': 'Coal Mining'}],
        'acquirers': ['E'], 'targets': ['F'], 'other_parties': [],
        'url': 'https://example.com/WA-01',
        'events': [{'title': 'Waiver application received', 'date': NOTIFIED}],
    })


def _row(days, referred=False, questions=3, extension_day=None):
    return {
        'merger_id': f'R{id(object())}',
        'days': days,
        'referred': referred,
        'question_count': questions,
        'extension_day': extension_day,
    }


def _signal_rows():
    """Clearances spread over 5-30 days; referrals with long questionnaires
    and early extensions, plus a few clearances that share each trait."""
    rows = [_row(5 + i % 26) for i in range(150)]
    rows += [_row(20 + i, questions=8) for i in range(6)]
    rows += [_row(24 + i, extension_day=15) for i in range(6)]
    rows += [_row(30 + i, referred=True, questions=10, extension_day=16) for i in range(4)]
    rows += [_row(30, referred=True)]
    return rows


def _client_probability(payload, day, many_questions, extension, question_count_known=True):
    """The frontend's formula (Phase2OddsReveal.jsx), restated."""
    probabilities = payload['probabilities']
    p = probabilities[min(day, len(probabilities) - 1)]
    adj = payload['adjustments']
    z = math.log(p / (1 - p))
    if not question_count_known:
        z += adj['questions_unknown']
    elif many_questions:
        z += adj['many_questions']
    if extension:
        z += adj['extension']
    return 1 / (1 + math.exp(-z))


class TestCompletedReviews:
    def test_only_completed_notifications_count(self):
        mergers = [
            _notification('CD-01', '2025-02-14T12:00:00Z'),
            _notification('CD-02', '2025-03-13T12:00:00Z', referred=True),
            _notification('CD-03', None),  # still in Phase 1
            _waiver(),
        ]
        rows = rm.completed_reviews(mergers)
        assert {r['merger_id'] for r in rows} == {'CD-01', 'CD-02'}
        by_id = {r['merger_id']: r for r in rows}
        assert by_id['CD-02']['referred'] is True
        assert by_id['CD-01']['days'] == calculate_business_days(NOTIFIED, '2025-02-14T12:00:00Z')

    def test_question_count_comes_from_the_frozen_estimate(self):
        rows = rm.completed_reviews([
            _notification('CD-01', '2025-02-14T12:00:00Z', question_count=7),
            _notification('CD-02', '2025-02-14T12:00:00Z'),
        ])
        by_id = {r['merger_id']: r for r in rows}
        assert by_id['CD-01']['question_count'] == 7
        assert by_id['CD-02']['question_count'] is None

    def test_extension_day_is_the_first_phase_1_extension_not_for_a_remedy(self):
        merger = _notification(
            'CD-01', '2025-03-13T12:00:00Z', referred=True,
            extra_events=[
                # A remedy extension doesn't count...
                {'title': 'Timeline extended by 15 business days – following remedy offered by parties',
                 'date': '2025-02-17T12:00:00Z'},
                {'title': 'Timeline extended by 10 business days – following request by parties',
                 'date': '2025-02-24T12:00:00Z'},
                {'title': 'Timeline extended by 5 business days – following request by parties',
                 'date': '2025-02-28T12:00:00Z'},
                # ...nor does one after the referral (a Phase 2 extension).
                {'title': 'Timeline extended by 20 business days – following request by parties',
                 'date': '2025-04-01T12:00:00Z'},
            ],
        )
        [row] = rm.completed_reviews([merger])
        assert row['extension_day'] == calculate_business_days(NOTIFIED, '2025-02-24T12:00:00Z')

    def test_only_remedy_or_phase_2_extensions_leave_none(self):
        merger = _notification(
            'CD-01', '2025-03-13T12:00:00Z', referred=True,
            extra_events=[
                {'title': 'Timeline extended by 15 business days – following remedy offered by parties',
                 'date': '2025-02-17T12:00:00Z'},
                {'title': 'Timeline extended by 20 business days – following request by parties',
                 'date': '2025-04-01T12:00:00Z'},
            ],
        )
        [row] = rm.completed_reviews([merger])
        assert row['extension_day'] is None


class TestPayload:
    def _payload(self):
        return rm.referral_probability_by_day([
            _notification('CD-01', '2025-02-14T12:00:00Z', question_count=3),
            _notification('CD-02', '2025-02-27T12:00:00Z', question_count=3),
            _notification('CD-03', '2025-03-06T12:00:00Z', question_count=8),
            _notification('CD-04', '2025-03-13T12:00:00Z', referred=True, question_count=12),
            _notification('CD-05', '2025-03-25T12:00:00Z', referred=True, question_count=2),
            _notification('CD-06', None),
            _waiver(),
        ])

    def test_shape(self):
        payload = self._payload()
        assert set(payload) == {
            'probabilities', 'adjustments', 'many_questions_min',
            'completed_reviews', 'referrals',
        }
        assert set(payload['adjustments']) == {'many_questions', 'questions_unknown', 'extension'}
        assert payload['many_questions_min'] == rm.MANY_QUESTIONS_MIN
        assert payload['completed_reviews'] == 5
        assert payload['referrals'] == 2

    def test_probabilities_are_positional_by_business_day(self):
        # Day 0 through the longest completed review.
        longest = calculate_business_days(NOTIFIED, '2025-03-25T12:00:00Z')
        assert len(self._payload()['probabilities']) == longest + 1

    def test_probabilities_are_non_decreasing_rounded_and_never_certain(self):
        probs = self._payload()['probabilities']
        assert probs == sorted(probs)
        assert all(p == round(p, 3) for p in probs)
        # The last day has only referred matters open; the prior keeps it off 100%.
        assert 0 < probs[0] and probs[-1] < 0.99

    def test_not_exposed_in_analysis_payload(self):
        payload = analysis.generate([_notification('CD-01', '2025-02-14T12:00:00Z')])
        assert 'referral_probability_by_day' not in payload

    def test_empty_input(self):
        assert rm.referral_probability_by_day([]) == {
            'probabilities': [],
            'adjustments': {'many_questions': 0.0, 'questions_unknown': 0.0, 'extension': 0.0},
            'many_questions_min': rm.MANY_QUESTIONS_MIN,
            'completed_reviews': 0,
            'referrals': 0,
        }


class TestFit:
    def test_without_adjustments_day_zero_is_the_pooled_rate(self):
        # Nobody has many questions or an extension, so the baseline at day 0
        # (every matter open) is the referral share, and the prior's
        # pseudo-matters, sitting at that same share, leave it there.
        rows = [_row(10) for _ in range(18)] + [_row(30, referred=True) for _ in range(2)]
        baseline, beta, unknown = rm.fit(rows)
        assert rm._sigmoid(baseline[0]) == pytest.approx(0.1, abs=1e-6)
        assert beta == [0.0, 0.0]
        assert unknown == 0.0

    def test_learns_both_signals_when_present(self):
        _, beta, unknown = rm.fit(_signal_rows())
        assert beta[0] > 0  # many questions
        assert beta[1] > 0  # extension

    def test_questions_unknown_is_the_expected_question_term(self):
        rows = _signal_rows()
        _, beta, unknown = rm.fit(rows)
        share = sum(r['question_count'] >= rm.MANY_QUESTIONS_MIN for r in rows) / len(rows)
        assert unknown == pytest.approx(beta[0] * share)

    def test_no_referrals_leaves_coefficients_at_zero(self):
        _, beta, unknown = rm.fit([_row(5 + i) for i in range(20)])
        assert beta == [0.0, 0.0]
        assert unknown == 0.0

    def test_rows_without_a_question_count_sit_out_the_coefficients(self):
        # Referrals with no question count can't teach the question term.
        rows = [_row(10) for _ in range(30)]
        rows += [_row(30, referred=True, questions=None) for _ in range(5)]
        rows += [_row(20, questions=9) for _ in range(5)]
        _, beta, _ = rm.fit(rows)
        assert beta[0] <= 0

    def test_baseline_is_non_decreasing(self):
        baseline, _, _ = rm.fit(_signal_rows())
        assert baseline == sorted(baseline)

    def test_prediction_matches_the_client_formula(self):
        rows = _signal_rows()
        baseline, beta, unknown = rm.fit(rows)
        payload = {
            'probabilities': [rm._sigmoid(a) for a in baseline],
            'adjustments': {'many_questions': beta[0], 'questions_unknown': unknown, 'extension': beta[1]},
        }
        cases = [
            (_row(40, questions=10, extension_day=16), 20, True, True, True),
            (_row(40, questions=2), 5, False, False, True),
            (_row(40, questions=None, extension_day=16), 25, False, True, False),
            (_row(40, questions=2, extension_day=16), 10, False, False, True),  # not yet
        ]
        for row, day, many, ext, known in cases:
            assert rm.predict(baseline, beta, unknown, row, day) == pytest.approx(
                _client_probability(payload, day, many, ext, known)
            )

    def test_signals_raise_the_odds(self):
        rows = _signal_rows()
        baseline, beta, unknown = rm.fit(rows)
        plain = rm.predict(baseline, beta, unknown, _row(40), 20)
        flagged = rm.predict(baseline, beta, unknown, _row(40, questions=10, extension_day=16), 20)
        assert flagged > plain


class TestBacktest:
    def test_model_beats_the_pooled_curve_when_the_signals_are_real(self):
        mergers = []
        # Notified together; vary the end date to set the duration.
        ends = ['2025-02-14T12:00:00Z', '2025-02-21T12:00:00Z', '2025-02-27T12:00:00Z',
                '2025-03-06T12:00:00Z']
        for i in range(60):
            mergers.append(_notification(f'C{i}', ends[i % 4], question_count=2 + i % 3))
        for i in range(6):
            mergers.append(_notification(
                f'R{i}', '2025-03-25T12:00:00Z', referred=True, question_count=12,
                extra_events=[{'title': 'Timeline extended by 10 business days – following request by parties',
                               'date': '2025-02-24T12:00:00Z'}],
            ))
        result = rm.backtest(mergers, repeats=2)
        assert set(result) == {'pooled_curve', 'model'}
        assert result['model'] < result['pooled_curve']

    def test_too_few_referrals_to_fold(self):
        assert rm.backtest([_notification('C1', '2025-02-14T12:00:00Z', question_count=2)]) == {}
