"""Phase 2 referral odds for a live Phase 1 review — ``referral-probability-by-day.json``.

Answers "how likely is this open Phase 1 matter to be referred to Phase 2?",
read by the detail page's press-and-hold reveal (``Phase2OddsReveal.jsx``).

The model is a discrete-time logistic over completed Phase 1 reviews, one
observation per matter per business day it was still undecided::

    logit P(referred | undecided going into day N) = baseline[N] + adjustments

- **baseline[N]** — the log-odds for the *reference* matter (a questionnaire
  of fewer than :data:`MANY_QUESTIONS_MIN` questions, no extension). It rises
  with N as the quick clearances drop out of the pool. Each day's value is
  shrunk toward the pooled referral rate (:data:`PRIOR_WEIGHT` pseudo-matters,
  so a day with one or two matters open can't read 0% or 100%), then made
  non-decreasing by weighted isotonic regression.
- **many_questions** — the matter's consultation questionnaire asked at least
  :data:`MANY_QUESTIONS_MIN` questions. Read from the frozen at-filing
  ``phase_1_estimate.question_count``, never ``questionnaire_data``, which
  holds a matter's *latest* questionnaire (often a Phase 2 or remedy one, for
  exactly the matters that were referred). The only signal available in the
  first ~15 business days, when the baseline is flat for everyone.
- **questions_unknown** — added instead while the count isn't known yet (the
  questionnaire usually lands a business day after notification):
  ``many_questions`` weighted by how often it applies.
- **extension** — the Phase 1 timeline has been extended other than for a
  remedy offer. Strongest between business days 15 and 28. Remedy extensions
  are left out because none of the few so far preceded a referral.

The baseline and the coefficients are fitted together, alternating until they
settle. Taking the pooled curve as a fixed baseline instead would count the
adjustments twice, since that curve already rises partly *because* extended
and heavily questioned matters are the ones still open late. Fitted that way
it put the average matter's at-notification odds at half the observed rate.

Every open matter-day carries equal weight, in the fit and in the backtest,
because that is how readers meet the estimate: a long review is looked at on
more days than a quick clearance. A matter contributes one row per day it was
open, so the ridge penalty (:data:`RIDGE`) is in matter-days. Matters with no
frozen question count (the 2025 voluntary-window matters) build the baseline
but sit out the coefficient fit, since a missing count there marks a cohort,
not a signal.

With only a handful of referrals the weights are rough, which is why the ridge
penalty is there and why the output is a quiet hidden flourish, not a headline.
``python -m scripts.generate.static_data.referral_model`` prints the fit and a
cross-validated backtest against the pooled curve, on the enriched data the
last local generate run left in ``data/output/mergers.json``.
"""

import math
import random
from collections import Counter

from scripts.constants import merger_status

from .business_days import calculate_business_days
from .filters import filter_notifications
from .outputs.extensions import is_extension_event

# A questionnaire at least this long marks a matter the ACCC is probing harder.
MANY_QUESTIONS_MIN = 6

# Pseudo-matters at the pooled referral rate added to each day's pool.
PRIOR_WEIGHT = 2.0

# Ridge penalty on the coefficients, in matter-days. Chosen by cross-validated
# log-loss (`backtest`); 10 and 20 scored alike, 1 let the extension term run
# off to separation in the sparse tail.
RIDGE = 10.0

_MAX_PROBABILITY = 0.99
_MIN_PROBABILITY = 0.001


def _logit(p: float) -> float:
    p = min(max(p, _MIN_PROBABILITY), 1 - _MIN_PROBABILITY)
    return math.log(p / (1 - p))


def _sigmoid(z: float) -> float:
    return 1 / (1 + math.exp(-z))


def _is_counted_extension(title: str) -> bool:
    return is_extension_event(title) and 'remedy' not in (title or '').lower()


def completed_reviews(mergers: list) -> list[dict]:
    """One training row per notification whose Phase 1 ended in a clearance or referral.

    ``days`` is notification → Phase 1 end in business days, ``extension_day``
    the business day of the first counted extension granted before that end
    (``None`` if none), ``question_count`` the frozen at-filing count.
    """
    rows = []
    for m in filter_notifications(mergers):
        det = m.get('phase_1_determination')
        start = m.get('effective_notification_datetime')
        end = m.get('phase_1_determination_date')
        if not det or not start or not end:
            continue
        referred = det == merger_status.REFERRED_TO_PHASE_2
        if not referred and det not in merger_status.CLEARED_DETERMINATIONS:
            continue
        days = calculate_business_days(start, end)
        if days is None:
            continue
        extension_days = [
            calculate_business_days(start, e['date'])
            for e in m.get('events', [])
            if e.get('date') and e['date'][:10] < end[:10]
            and _is_counted_extension(e.get('title', ''))
        ]
        extension_days = [d for d in extension_days if d is not None]
        rows.append({
            'merger_id': m.get('merger_id'),
            'days': days,
            'referred': referred,
            'question_count': (m.get('phase_1_estimate') or {}).get('question_count'),
            'extension_day': min(extension_days) if extension_days else None,
        })
    return rows


def _isotonic(values: list[float], weights: list[float]) -> list[float]:
    """Weighted least-squares non-decreasing fit (pool adjacent violators)."""
    blocks: list[list[float]] = []  # [mean, weight, length]
    for v, w in zip(values, weights):
        blocks.append([v, w, 1])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            v2, w2, n2 = blocks.pop()
            v1, w1, n1 = blocks.pop()
            blocks.append([(v1 * w1 + v2 * w2) / (w1 + w2), w1 + w2, n1 + n2])
    out = []
    for v, _, n in blocks:
        out.extend([v] * n)
    return out


def _at(series: list[float], day: int) -> float:
    """``series[day]``, reusing the last value past the end."""
    return series[min(max(day, 0), len(series) - 1)]


def _features(row: dict, day: int) -> tuple[float, float]:
    """(many_questions, extension) indicators for ``row`` going into ``day``."""
    count = row['question_count']
    ext = row['extension_day']
    return (
        1.0 if count is not None and count >= MANY_QUESTIONS_MIN else 0.0,
        1.0 if ext is not None and ext <= day else 0.0,
    )


def _adjustment(row: dict, day: int, beta: list[float], unknown_questions: float) -> float:
    """The log-odds the adjustments add for ``row`` going into ``day``."""
    many, ext = _features(row, day)
    questions = unknown_questions if row['question_count'] is None else beta[0] * many
    return questions + beta[1] * ext


def _many_share(rows: list[dict]) -> float:
    counted = [r for r in rows if r['question_count'] is not None]
    if not counted:
        return 0.0
    return sum(r['question_count'] >= MANY_QUESTIONS_MIN for r in counted) / len(counted)


def _solve_day(adjustments: Counter, referred: int, pooled: float) -> float:
    """The baseline log-odds for one day that makes its expected referrals match.

    Solves ``sum(sigmoid(a + t)) + PRIOR_WEIGHT * sigmoid(a) = referred +
    PRIOR_WEIGHT * pooled`` over the matters open that day (``adjustments``
    counts them by their adjustment ``t``) by bisection: the score equation of
    a free per-day intercept, plus the prior's pseudo-matters.
    """
    target = referred + PRIOR_WEIGHT * pooled
    lo, hi = -12.0, 12.0
    for _ in range(50):
        mid = (lo + hi) / 2
        expected = PRIOR_WEIGHT * _sigmoid(mid) + sum(
            n * _sigmoid(mid + t) for t, n in adjustments.items()
        )
        if expected < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def _day_buckets(rows: list[dict]) -> tuple[float, list[tuple[int, int, Counter]]]:
    """Pre-aggregate per-day open matter counts by discrete ``(q_state, has_ext)``.

    ``q_state`` is 0 (unknown), 1 (few questions), or 2 (many questions);
    ``has_ext`` is 0 or 1. There are at most 6 distinct states per day, so
    each baseline iteration solves over 6 buckets instead of scanning every
    row on every day.
    """
    pooled = sum(r['referred'] for r in rows) / len(rows)
    max_day = max(r['days'] for r in rows)
    per_day: list[tuple[int, int, Counter]] = []
    # Pre-extract tuple per row to keep inner loop tight.
    compact = [
        (
            r['days'],
            1 if r['referred'] else 0,
            0 if r['question_count'] is None else (2 if r['question_count'] >= MANY_QUESTIONS_MIN else 1),
            r['extension_day'],
        )
        for r in rows
    ]
    for day in range(max_day + 1):
        counts: Counter = Counter()
        referred = 0
        open_count = 0
        for days, is_ref, q_state, ext in compact:
            if days >= day:
                open_count += 1
                referred += is_ref
                counts[(q_state, 1 if ext is not None and ext <= day else 0)] += 1
        per_day.append((open_count, referred, counts))
    return pooled, per_day


def _fit_baseline_precomputed(
    pooled: float,
    per_day: list[tuple[int, int, Counter]],
    beta: list[float],
    unknown_questions: float,
) -> list[float]:
    b0, b1 = beta[0], beta[1]
    adj_for_state = {
        (0, 0): unknown_questions,
        (0, 1): unknown_questions + b1,
        (1, 0): 0.0,
        (1, 1): b1,
        (2, 0): b0,
        (2, 1): b0 + b1,
    }
    baseline, weights = [], []
    for open_count, referred, counts in per_day:
        adjustments: Counter = Counter()
        for state, n in counts.items():
            adjustments[adj_for_state[state]] += n
        baseline.append(_solve_day(adjustments, referred, pooled))
        weights.append(open_count + PRIOR_WEIGHT)
    return _isotonic(baseline, weights)


def _fit_baseline(rows: list[dict], beta: list[float], unknown_questions: float) -> list[float]:
    """Per-day baseline log-odds given the coefficients, made non-decreasing."""
    pooled, per_day = _day_buckets(rows)
    return _fit_baseline_precomputed(pooled, per_day, beta, unknown_questions)


def _learnable_day_counts(rows: list[dict]) -> list[tuple[int, float, float, bool, int]]:
    """Aggregate learnable matter-days by ``(day, x0, x1, referred)`` once.

    ``range(r['days'])`` leaves out the day of the decision itself. Counting it
    was tried and left out (#1386): cross-validated log-loss went from 0.1771 to
    0.1776, and the fit diverges when the late days hold only referred matters.
    """
    counts: Counter = Counter()
    for r in rows:
        if r['question_count'] is None:
            continue
        x0 = 1.0 if r['question_count'] >= MANY_QUESTIONS_MIN else 0.0
        ext = r['extension_day']
        ref = bool(r['referred'])
        for day in range(r['days']):
            x1 = 1.0 if ext is not None and ext <= day else 0.0
            counts[(day, x0, x1, ref)] += 1
    return [(day, x0, x1, ref, n) for (day, x0, x1, ref), n in counts.items()]


def _fit_coefficients_precomputed(
    day_counts: list[tuple[int, float, float, bool, int]],
    baseline: list[float],
) -> list[float]:
    obs: Counter = Counter()
    max_idx = len(baseline) - 1
    for day, x0, x1, ref, n in day_counts:
        offset = baseline[day if day <= max_idx else max_idx]
        obs[(offset, x0, x1, ref)] += n
    beta = [0.0, 0.0]
    for _ in range(50):
        g0, g1 = RIDGE * beta[0], RIDGE * beta[1]
        h00, h01, h11 = RIDGE, 0.0, RIDGE
        b0, b1 = beta[0], beta[1]
        for (offset, x0, x1, referred), n in obs.items():
            p = _sigmoid(offset + b0 * x0 + b1 * x1)
            r = n * (p - (1.0 if referred else 0.0))
            v = n * p * (1 - p)
            g0 += r * x0
            g1 += r * x1
            h00 += v * x0 * x0
            h01 += v * x0 * x1
            h11 += v * x1 * x1
        det = h00 * h11 - h01 * h01
        s0 = (h11 * g0 - h01 * g1) / det
        s1 = (h00 * g1 - h01 * g0) / det
        beta = [b0 - s0, b1 - s1]
        if max(abs(s0), abs(s1)) < 1e-9:
            break
    return beta


def _fit_coefficients(rows: list[dict], baseline: list[float]) -> list[float]:
    """Ridge logistic fit of ``[many_questions, extension]`` over the baseline.

    Newton's method on the two coefficients, with the baseline as a fixed
    offset; rows without a question count sit out.
    """
    return _fit_coefficients_precomputed(_learnable_day_counts(rows), baseline)


def fit(rows: list[dict]) -> tuple[list[float], list[float], float]:
    """``(baseline_log_odds_by_day, [many_questions, extension], questions_unknown)``.

    Alternates between the baseline and the coefficients until the
    coefficients settle. With no referrals or no clearances among the rows
    that have a question count there is nothing to learn, and they stay 0.
    """
    if not rows:
        return [], [0.0, 0.0], 0.0
    share = _many_share(rows)
    beta = [0.0, 0.0]
    pooled, per_day = _day_buckets(rows)
    baseline = _fit_baseline_precomputed(pooled, per_day, beta, 0.0)
    learnable = [r['referred'] for r in rows if r['question_count'] is not None]
    if not any(learnable) or all(learnable):
        return baseline, beta, 0.0
    day_counts = _learnable_day_counts(rows)
    for _ in range(30):
        new_beta = _fit_coefficients_precomputed(day_counts, baseline)
        baseline = _fit_baseline_precomputed(pooled, per_day, new_beta, new_beta[0] * share)
        settled = max(abs(a - b) for a, b in zip(new_beta, beta)) < 1e-6
        beta = new_beta
        if settled:
            break
    return baseline, beta, beta[0] * share


def predict(baseline: list[float], beta: list[float], unknown_questions: float,
            row: dict, day: int) -> float:
    """The model's probability for ``row`` going into ``day``."""
    z = _at(baseline, day) + _adjustment(row, day, beta, unknown_questions)
    return min(_sigmoid(z), _MAX_PROBABILITY)


def referral_probability_by_day(mergers: list) -> dict:
    """The ``referral-probability-by-day.json`` payload.

    ``probabilities`` is the reference matter's curve, positional so the
    business day is the index (day 0 = at notification); ``adjustments`` are
    the log-odds the client adds to its logit for the matter in hand.
    Probabilities are rounded to 3 decimal places: 2 would flatten the early
    curve, where the whole story is the difference between 1% and 3%.
    """
    rows = completed_reviews(mergers)
    baseline, beta, unknown = fit(rows)
    return {
        'probabilities': [round(min(_sigmoid(a), _MAX_PROBABILITY), 3) for a in baseline],
        'adjustments': {
            'many_questions': round(beta[0], 3),
            'questions_unknown': round(unknown, 3),
            'extension': round(beta[1], 3),
        },
        'many_questions_min': MANY_QUESTIONS_MIN,
        'completed_reviews': len(rows),
        'referrals': sum(r['referred'] for r in rows),
    }


def pooled_curve(rows: list[dict]) -> list[float]:
    """The baseline with no adjustments: every matter treated alike."""
    if not rows:
        return []
    return [_sigmoid(a) for a in _fit_baseline(rows, [0.0, 0.0], 0.0)]


def backtest(mergers: list, repeats: int = 10, folds: int = 3) -> dict:
    """Cross-validated log-loss per open matter-day: pooled curve vs the model.

    Stratified k-fold over matters with a question count, repeated; each fold
    trains on everything else (2025 matters included, as in production).
    """
    all_rows = completed_reviews(mergers)
    rows = [r for r in all_rows if r['question_count'] is not None]
    pos = [r for r in rows if r['referred']]
    neg = [r for r in rows if not r['referred']]
    if len(pos) < folds or not neg:
        return {}
    totals = {'pooled_curve': 0.0, 'model': 0.0}
    scored = 0
    for rep in range(repeats):
        rnd = random.Random(rep)
        p, n = pos[:], neg[:]
        rnd.shuffle(p)
        rnd.shuffle(n)
        for k in range(folds):
            test_ids = {r['merger_id'] for r in p[k::folds] + n[k::folds]}
            train = [r for r in all_rows if r['merger_id'] not in test_ids]
            curve = pooled_curve(train)
            baseline, beta, unknown = fit(train)
            for r in rows:
                if r['merger_id'] not in test_ids:
                    continue
                for day in range(r['days']):
                    scored += 1
                    for name, prob in (
                        ('pooled_curve', _at(curve, day)),
                        ('model', predict(baseline, beta, unknown, r, day)),
                    ):
                        prob = min(max(prob, _MIN_PROBABILITY), 1 - _MIN_PROBABILITY)
                        totals[name] -= math.log(prob if r['referred'] else 1 - prob)
    return {name: total / scored for name, total in totals.items()}


if __name__ == '__main__':  # pragma: no cover - manual diagnostic
    import json

    from scripts.paths import REPO_ROOT

    data = json.loads((REPO_ROOT / 'data' / 'output' / 'mergers.json').read_text())
    enriched = data['mergers'] if isinstance(data, dict) else data
    payload = referral_probability_by_day(enriched)
    print(json.dumps({k: v for k, v in payload.items() if k != 'probabilities'}, indent=2))
    print('backtest log-loss per open matter-day:', backtest(enriched))
