"""Estimate how long a notification sat in pre-notification before it was filed.

Parties work with the ACCC on a draft notification before filing it, and that
pre-notification stage never appears on the register: the first public date a
merger has is the day it was formally notified. The merger ID leaks it anyway.

Method
------
An ACCC merger ID is ``<kind>-<group><seq>`` — ``MN-01016`` is kind ``MN``,
group ``01``, sequence ``16``. There are 20 groups (``01``, ``05``, ``10`` …
``95``), a case is assigned to one on some basis we can't see, and each group
carries its own counter. Two facts make the counter useful:

* **The counter is shared between merger notifications and waiver
  applications.** No sequence number is ever used by both an ``MN-`` and a
  ``WA-`` ID in the same group, so waivers and notifications interleave on one
  timeline.
* **The number is issued when the case is opened, not when it is filed.** A
  notification's ID is therefore stamped at the *start* of pre-notification.

So within a group, ``seq(A) < seq(B)`` implies A's ID was issued before B's,
and since B cannot have been notified before its own ID existed:

    issued(A) <= issued(B) <= notified(B)

If A was nonetheless notified *after* B, the gap is pre-notification A must
have spent, giving a hard lower bound:

    pre_notification(A) >= notified(A) - min{ notified(B) : seq(B) > seq(A) }

Waivers pin this down much harder. A waiver application has no pre-notification
stage — it is lodged when it is opened — so a waiver's notification date dates
the counter directly. The nearest waiver *above* a notification's sequence
number bounds when its ID was issued from above (the lower bound on
pre-notification), and the nearest waiver *below* bounds it from below (the
upper bound), bracketing the period from both sides.

Why we trust the ordering
-------------------------
The bounds only hold if sequence numbers really are issued in time order, and
waivers test that independently: since they are filed on issue, waiver-vs-waiver
pairs should almost never appear out of order, and on the current data they
invert 0.9% of the time (and waiver-then-notification pairs 0.1%). Inversions
concentrate in pairs whose *earlier* ID is a notification — 21% for
notification-then-waiver — which is the pre-notification period showing through
rather than noise in the counter.

What the counter cannot see
---------------------------
The counter records the *order* IDs were issued in, never the dates, so every
date here is read off filing dates. A delay shared by every case therefore
cancels out of the arithmetic and is invisible: simulating the real counter
with an extra 0, 10, 30 or 90 days between issue and filing for every case
alike produces byte-identical output. Only *differences* in that delay move
anything.

That leaves one quantity the register cannot pin down — how long a waiver
itself sits between being opened and being lodged, which is the zero these
estimates are measured from. ``WAIVER_LODGEMENT_LAG_DAYS`` is that zero, and
it shifts every estimate by the same amount. It defaults to 0 because a waiver
application has no drafting stage to sit in: the case is opened by lodging it.
The residue if that is slightly wrong is a uniform understatement, not noise —
so treat differences between mergers as sound and the absolute level as
carrying an unknown common offset.

The waiver-side *spread* around that zero is measurable, and it is small: the
18 waivers (of 327) that invert against a later ID imply day-scale dispersion,
with a tail reaching 34 days.

Each notification therefore ends up with three numbers at three standards of
proof — a proven floor (``min_days``), a best guess (``estimated_days``) and a
deliberately generous ceiling (``max_days``) — each also given as the date the
ID is reckoned to have been issued, which is where pre-notification started.
See :func:`compute_estimate`.

Those guesses are then reconciled along each counter by
:func:`_enforce_counter_order`, because a case weighed on its own witnesses can
otherwise come out ahead of one below it in the sequence — which is precisely
what the counter says cannot happen.

Unlike :mod:`static_data.phase1_estimate`, these estimates are **not** frozen.
A bound is only as tight as the cases sitting above and below it in the
counter, so it genuinely improves as later IDs surface; recomputing every run
is the point.
"""

import re
from datetime import date, timedelta

from scripts.constants.regime import is_voluntary_period_notification
from scripts.date_utils import parse_iso_datetime

# Days a waiver is assumed to sit between having its ID issued and being lodged
# — the zero every estimate here is measured from (see "What the counter cannot
# see" above). Zero is the best central choice: a waiver has no drafting stage,
# so opening the case and lodging it are the same act, and the measured floor
# on the average is half a day.
WAIVER_LODGEMENT_LAG_DAYS = 0

# The same quantity at a generous-but-plausible level, used only for
# ``max_days``. Of the 26 waiver-vs-waiver pairs in the register that invert
# (i.e. show a real lodgement lag), the gap is 7 days or under for about
# two-thirds of them and the true maximum ever observed is 34 days — a single
# outlier. 7 favours a ceiling that stays informative over one that's
# technically safe but rarely tight; a lag beyond it will understate max_days
# for that case.
WAIVER_LODGEMENT_LAG_MAX_DAYS = 7

# Bump when the method changes so stored values are recognisable.
METHOD_VERSION = 1

# How firmly a bracketed estimate pins its start, from the width of the window
# between its proven floor and generous ceiling (see :func:`summary_confidence`).
# Within a fortnight is as tight as this method gets; past six weeks the bracket
# is little better than a single bound.
HIGH_CONFIDENCE_WINDOW_DAYS = 14
MEDIUM_CONFIDENCE_WINDOW_DAYS = 42

# MN-01016 -> kind "MN", group "01", sequence 16.
_ID_PATTERN = re.compile(r"^(?P<kind>[A-Z]{2})-(?P<group>\d{2})(?P<seq>\d{3})$")


def parse_merger_id(merger_id: str) -> tuple[str, str, int] | None:
    """Split a merger ID into ``(kind, group, sequence)``.

    Returns ``None`` for anything that isn't a well-formed ID, so a stray or
    hand-entered value can't silently land in the wrong group's counter.
    """
    match = _ID_PATTERN.match((merger_id or "").strip())
    if not match:
        return None
    return match["kind"], match["group"], int(match["seq"])


def filing_date(merger: dict) -> date | None:
    """The day the matter was actually lodged — the end of pre-notification.

    Prefers the original notification date over the effective one: where the
    two differ the ACCC has moved the effective date after the fact, which
    changes the review clock but not when the parties filed.
    """
    raw = merger.get("original_notification_datetime") or merger.get(
        "effective_notification_datetime"
    )
    parsed = parse_iso_datetime(raw)
    return parsed.date() if parsed else None


def _counter_positions(mergers: list) -> list[dict]:
    """Every merger that has both a place on a group counter and a filing date."""
    positions = []
    for merger in mergers:
        parsed = parse_merger_id(merger.get("merger_id", ""))
        filed = filing_date(merger)
        if not parsed or not filed:
            continue
        kind, group, seq = parsed
        positions.append(
            {
                "merger_id": merger["merger_id"],
                "kind": kind,
                "group": group,
                "seq": seq,
                "filed": filed,
                "merger": merger,
            }
        )
    return positions


def _issue_date(position: dict, lag: int) -> date:
    """When a case's ID was issued, as far as its filing date reveals.

    Exact for a waiver, which is opened by being lodged (less whatever
    ``lag`` allows for). For a notification the ID predates filing by the
    unknown period we're trying to measure, so this is only an upper bound.
    """
    if position["kind"] == "WA":
        return position["filed"] - timedelta(days=lag)
    return position["filed"]


def _issued_before(group: list[dict], seq: int, lag: int) -> tuple[date, str] | None:
    """Tightest evidence that an ID at ``seq`` was issued before some date.

    Any case further up the counter was issued later, so the earliest issue
    date above ``seq`` caps this one.
    """
    above = [p for p in group if p["seq"] > seq]
    if not above:
        return None
    best = min(above, key=lambda p: (_issue_date(p, lag), p["seq"]))
    return _issue_date(best, lag), best["merger_id"]


def _tautological_upper_bound(group: list[dict], position: dict) -> date:
    """The provable ceiling on when ``position``'s own ID was issued, using
    nothing but ``seq(A) < seq(B) => issued(A) <= issued(B)`` — no lag
    assumption, so it holds for a waiver exactly as it does for a notification.

    Every position is at least its own ceiling, since nothing is filed before
    its ID exists.
    """
    cached = position.get("_tautological_upper")
    if cached is not None:
        return cached
    witness = _issued_before(group, position["seq"], 0)
    return min(position["filed"], witness[0]) if witness else position["filed"]


def _precompute_tautological_upper(group: list[dict]) -> None:
    """Cache ``_tautological_upper`` on each position in ``group`` in one O(G log G) pass."""
    ordered = sorted(group, key=lambda p: p["seq"])
    # Walk from highest seq down; track min filed date strictly above current seq.
    suffix_min: date | None = None
    i = len(ordered) - 1
    while i >= 0:
        seq = ordered[i]["seq"]
        j = i
        while j >= 0 and ordered[j]["seq"] == seq:
            j -= 1
        # Positions (j+1)..i all share ``seq``, so "strictly above" uses suffix_min before this run.
        run_min = suffix_min
        for k in range(j + 1, i + 1):
            p = ordered[k]
            filed = p["filed"]
            p["_tautological_upper"] = filed if (run_min is None or filed < run_min) else run_min
            if suffix_min is None or filed < suffix_min:
                suffix_min = filed
        i = j


def _issued_after(group: list[dict], seq: int, lag: int) -> tuple[date, str] | None:
    """Tightest evidence that an ID at ``seq`` was issued after some date.

    Only waivers can supply this: a notification's own ID predates its filing
    by an unknown amount, so it places no floor under anything above it.

    A waiver below ``seq`` normally dates the counter by ``filed - lag``, but
    that estimate is only as good as the lag assumption. Every waiver, seq
    itself included, also has a lag-free ceiling from
    :func:`_tautological_upper_bound` — anything with a higher sequence
    number was filed no earlier than it. Since ``seq`` is one such witness,
    clamping against that ceiling keeps this bound from ever landing after
    the upper bound computed for ``seq``, however large ``lag`` is pushed.
    """
    best_date: date | None = None
    best_seq = -1
    best_id = ""
    for p in group:
        if p["seq"] < seq and p["kind"] == "WA":
            d = min(_issue_date(p, lag), _tautological_upper_bound(group, p))
            if best_date is None or d > best_date or (d == best_date and p["seq"] > best_seq):
                best_date = d
                best_seq = p["seq"]
                best_id = p["merger_id"]
    if best_date is None:
        return None
    return best_date, best_id


def _interpolate_issue_date(group: list[dict], seq: int, lag: int) -> date | None:
    """Read an ID's issue date off the counter, between the waivers around it.

    The nearest waiver on each side of ``seq`` dates two points on the group's
    counter; a sequence number between them is dated by advancing linearly from
    one to the other.
    """
    below = [p for p in group if p["seq"] < seq and p["kind"] == "WA"]
    above = [p for p in group if p["seq"] > seq and p["kind"] == "WA"]
    if not below or not above:
        return None
    start, end = max(below, key=lambda p: p["seq"]), min(above, key=lambda p: p["seq"])
    steps = end["seq"] - start["seq"]
    if steps <= 0:
        return None
    first, last = _issue_date(start, lag), _issue_date(end, lag)
    return first + (last - first) * ((seq - start["seq"]) / steps)


def compute_estimate(
    position: dict,
    group: list[dict],
    lag: int = WAIVER_LODGEMENT_LAG_DAYS,
    lag_max: int | None = None,
) -> dict | None:
    """Bound and estimate one notification's pre-notification period, in days.

    Three numbers with three different standards of proof:

    ``min_days``
        The floor, and the only one that is genuinely proven — a later ID was
        filed first, so this one must have waited at least the difference. It
        rests on nothing but the counter running in order.
    ``estimated_days``
        The best single guess, reading the issue date off the waivers either
        side of this sequence number using ``lag`` as their own lodgement delay.
    ``max_days``
        The ceiling, computed with ``lag_max`` instead so that every waiver
        anchor is given the most lodgement delay any waiver is known to have
        taken. Deliberately generous rather than central.

    Each is also returned as the date pre-notification is reckoned to have
    started — ``id_issued_estimated`` for the estimate, and the dates the
    bounds were already carrying, ``id_issued_before`` for the floor and
    ``id_issued_after`` for the ceiling.

    This weighs one case against its own witnesses only;
    :func:`_enforce_counter_order` afterwards reconciles the guesses of a whole
    group so they run in sequence order.

    ``None`` when the counter says nothing about this case — it sits at the top
    of its group with nothing above it and no waiver below it.
    """
    if lag_max is None:
        lag_max = max(lag, WAIVER_LODGEMENT_LAG_MAX_DAYS)
    filed = position["filed"]
    upper_witness = _issued_before(group, position["seq"], lag)
    lower_witness = _issued_after(group, position["seq"], lag_max)
    if not upper_witness and not lower_witness:
        return None

    min_days = max_days = None
    issued_before = issued_after = None
    if upper_witness:
        issued_before = min(upper_witness[0], filed)
        min_days = (filed - issued_before).days
    if lower_witness:
        issued_after = min(lower_witness[0], filed)
        max_days = (filed - issued_after).days

    # ``issued_after`` above is deliberately generous: it pads every waiver
    # anchor with lag_max, the most lodgement delay any waiver is known to have
    # taken, so that max_days stays a safe ceiling. The central guess is a
    # different question and answers to ``lag`` throughout — the same anchor
    # read at the lag we actually believe. Mixing the padded date into it drags
    # the guess earlier than the method claims, and can push it past a
    # neighbouring case's guess in a direction the counter rules out.
    tight_witness = _issued_after(group, position["seq"], lag)
    issued_after_tight = min(tight_witness[0], filed) if tight_witness else issued_after

    # Both sides known: read the issue date off the counter by interpolating
    # between the waivers bracketing this sequence number, then clamp it into
    # the range the bounds already proved. Falls back to the midpoint of the
    # bounds when no pair of waivers brackets the case.
    if issued_before is not None and issued_after is not None:
        interpolated = _interpolate_issue_date(group, position["seq"], lag)
        if interpolated is None:
            interpolated = issued_after_tight + (issued_before - issued_after_tight) / 2
        issued = min(max(interpolated, issued_after_tight), issued_before)
        estimated_days = (filed - issued).days
        basis = "bracketed"
    elif min_days is not None:
        estimated_days = min_days
        basis = "lower-bound-only"
    else:
        estimated_days = (filed - issued_after_tight).days
        basis = "upper-bound-only"

    # The same estimate as a date: the day pre-notification is reckoned to have
    # started, derived from ``estimated_days`` so the two can never disagree.
    id_issued_estimated = filed - timedelta(days=estimated_days)

    return {
        "estimated_days": estimated_days,
        "min_days": min_days,
        "max_days": max_days,
        "id_issued_estimated": id_issued_estimated.isoformat(),
        "id_issued_before": issued_before.isoformat() if issued_before else None,
        "id_issued_after": issued_after.isoformat() if issued_after else None,
        "min_days_witness": upper_witness[1] if upper_witness else None,
        "max_days_witness": lower_witness[1] if lower_witness else None,
        "basis": basis,
        "method_version": METHOD_VERSION,
    }


def _enforce_counter_order(estimates: list[tuple[dict, dict]]) -> None:
    """Make estimated issue dates run in sequence order, in place.

    :func:`compute_estimate` weighs each case on its own witnesses, so two
    neighbours can come out in an order the counter forbids — most visibly
    where a case at the very top of its group has only a waiver below it to go
    on and lands earlier than a better-bracketed case beneath it.
    ``seq(A) < seq(B) => issued(A) <= issued(B)`` is the assumption the whole
    method rests on, so a case is dragged up to its predecessor's estimate
    whenever it falls behind: the case with witnesses on both sides is the
    better informed of the two, and its estimate is evidence about everything
    above it.

    Raising is always the safe direction. ``id_issued_before`` is itself
    non-decreasing in sequence (anything above B is also above A, and A's own
    ceiling includes B), so an estimate lifted to a lower-sequence neighbour's
    can never overshoot its own proven ceiling, and lifting only ever moves an
    estimate further from ``id_issued_after``. Both bounds therefore still hold
    afterwards, unchanged.
    """
    earliest: date | None = None
    for position, estimate in sorted(estimates, key=lambda pair: pair[0]["seq"]):
        issued = date.fromisoformat(estimate["id_issued_estimated"])
        if earliest is not None and issued < earliest:
            issued = earliest
            estimate["estimated_days"] = (position["filed"] - issued).days
            estimate["id_issued_estimated"] = issued.isoformat()
        earliest = issued


def attach_prenotification_estimates(
    enriched: list,
    lag: int = WAIVER_LODGEMENT_LAG_DAYS,
    lag_max: int | None = None,
) -> int:
    """Attach ``pre_notification`` to each notification in-place; return the count.

    Each one with something to show also gets ``pre_notification_summary``
    (:func:`pre_notification_summary`), read from the reconciled estimate.

    Waiver applications get no estimate of their own — they are the anchors the
    notifications are measured against, so measuring one against the others
    would only restate the assumption that they're filed on issue.
    """
    positions = _counter_positions(enriched)
    groups: dict[str, list[dict]] = {}
    for position in positions:
        groups.setdefault(position["group"], []).append(position)
    for group_positions in groups.values():
        _precompute_tautological_upper(group_positions)

    attached: dict[str, list[tuple[dict, dict]]] = {}
    for position in positions:
        if position["kind"] != "MN":
            continue
        estimate = compute_estimate(
            position, groups[position["group"]], lag, lag_max
        )
        if estimate is None:
            continue
        position["merger"]["pre_notification"] = estimate
        attached.setdefault(position["group"], []).append((position, estimate))

    # Each group's counter runs on its own, so the ordering is reconciled within
    # a group and never across them.
    for group_estimates in attached.values():
        _enforce_counter_order(group_estimates)

    # Read each reconciled estimate once, here, for everything that shows it.
    for group_estimates in attached.values():
        for position, _estimate in group_estimates:
            merger = position["merger"]
            summary = pre_notification_summary(merger)
            if summary is not None:
                merger["pre_notification_summary"] = summary
    return sum(len(group_estimates) for group_estimates in attached.values())


def _window_days(estimate: dict) -> int | None:
    """Width of the window the period could have started in, or None with one bound.

    ``min_days`` is the floor the counter proves and ``max_days`` the generous
    ceiling, so their difference is the estimate's error bar.
    """
    min_days, max_days = estimate.get("min_days"), estimate.get("max_days")
    if not isinstance(min_days, (int, float)) or not isinstance(max_days, (int, float)):
        return None
    return max(max_days - min_days, 0)


def summary_confidence(estimate: dict) -> str:
    """How much weight an estimate carries: ``low``, ``medium`` or ``high``.

    Only a bracketed estimate has evidence on both sides, and how good it is
    depends on how far apart those two witnesses are. An estimate resting on a
    single bound is a floor or a ceiling being read as a point, so it is always
    low.
    """
    window = _window_days(estimate)
    if estimate.get("basis") != "bracketed" or window is None:
        return "low"
    if window <= HIGH_CONFIDENCE_WINDOW_DAYS:
        return "high"
    if window <= MEDIUM_CONFIDENCE_WINDOW_DAYS:
        return "medium"
    return "low"


def pre_notification_summary(merger: dict) -> dict | None:
    """The estimate as it is shown, or None when there's nothing to say.

    ``{kind, start_date, confidence}``, where ``kind`` says how to read
    ``start_date``: ``around`` (bracketed, a point), ``after`` (only the
    earliest possible start is known: an upper bound alone says the case number
    can't have been issued before its anchor), ``before`` (only the latest), or
    ``none`` (no pre-notification period detectable, so no date).

    Attached to each notification as ``pre_notification_summary`` by
    :func:`attach_prenotification_estimates`, and read from there by the
    detail page (frontend/src/components/PreNotificationEstimate.jsx), the API
    (outputs/api.py) and the CLI bundle — this is the only copy of the rule.
    Skipped for voluntary-period notifications, which predate the waiver
    applications that date the counter.
    """
    estimate = merger.get("pre_notification")
    if not estimate or not estimate.get("id_issued_estimated"):
        return None
    if estimate.get("estimated_days") is None:
        return None
    if is_voluntary_period_notification(merger):
        return None

    confidence = summary_confidence(estimate)
    # A nought-day estimate dates the case number to the filing day itself:
    # the absence of a pre-notification period, not a measurement of one.
    if estimate["estimated_days"] <= 0:
        return {"kind": "none", "start_date": None, "confidence": confidence}

    kind = "around"
    if estimate.get("basis") == "upper-bound-only":
        kind = "after"
    elif estimate.get("basis") == "lower-bound-only":
        kind = "before"
    return {"kind": kind, "start_date": estimate["id_issued_estimated"], "confidence": confidence}
