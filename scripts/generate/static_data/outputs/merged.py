"""Australia Merged, the year in review — ``merged.json``.

Everything the ``/merged`` deck shows, as a list of cards plus the quiz, so the
page renders what it is handed and no figure is ever typed into JSX by hand.
See `docs/australia-merged.md` for the editorial brief behind each card.

Two rules this module exists to keep:

**The numbers are derived, the wording is not.** Every figure below is computed
from the enriched mergers; every sentence is written in `_cards()`, which reads
those figures out of one `facts` dict. Editing the copy means editing strings in
one place and cannot change a number. The page then has no arithmetic in it.

**The year is a snapshot, not a live view.** `as_at` is the day (in Sydney)
the file was generated, or :data:`FREEZE_AFTER` once that has passed and the
deck is frozen, and `complete` says whether the year has actually finished, because a
"year in review" published in December is covering eleven months and should say
so. A card that depends on the cut-off (the monthly chart's last bar) carries
`partial` so the page can mark it rather than let a short month read as a
collapse in filings.

**Scope.** Counting cards (how many matters, how fast, what share cleared) are
scoped to matters *filed* in `YEAR`, which is what a volume statistic means.
Narrative cards (the refusals, the appeals, the records) are scoped to what
*happened* in `YEAR`, because the regime's most consequential matter —
Coles – Kalgoorlie — was filed in the 2025 voluntary window and decided,
appealed and litigated through 2026. Each fact below says which it uses.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import math
from collections import Counter, defaultdict
from zoneinfo import ZoneInfo

from scripts.constants import merger_status, tribunal
from scripts.generate.static_data.business_days import (
    calculate_business_days,
    is_business_day,
)
from scripts.generate.static_data.outputs import extensions as extensions_out
from scripts.generate.static_data.outputs.analysis import pending_waivers_estimate
from scripts.merger_filters import filter_notifications, filter_waivers

# The year the deck covers. A 2027 edition changes this line and nothing else.
YEAR = 2026

#: Whether the deck is published yet. While this is False the page at /merged
#: is the teaser main already had there, and ``merged.json`` carries nothing
#: but the words on it.
#:
#: The switch is here and not in the page because the page is the smaller half
#: of the problem: ``merged.json`` is a public static file, so a deck hidden
#: only by a React branch still ships every quiz answer to anyone who opens
#: /data/merged.json. Not generating them is the only version of "not shown"
#: that holds.
#:
#: Publishing it also took the "Coming soon." off STATIC_PAGE_META['/merged']
#: in frontend/src/utils/pageMeta.js and added AUSTRALIA_MERGED_PROMO to
#: frontend/src/constants/promo.js; set this back to False and undo those two
#: to withdraw it.
LIVE = True

#: The last day the deck counts, in Sydney time, or None to keep it rolling.
#:
#: Until the end of this day every run regenerates the deck as usual. The
#: first run after it writes the final edition — its figures stop at this
#: date, and it is marked ``frozen`` — and every run after that hands that
#: edition back byte for byte, so the deck stops moving whenever it actually
#: goes live. Copy edits made after the freeze therefore don't show either:
#: to change the frozen deck, delete ``frontend/public/data/merged.json`` (or
#: move this date) and regenerate.
FREEZE_AFTER: dt.date | None = dt.date(2026, 12, 4)

#: The deck is dated where the register is kept, not in the runner's UTC,
#: which is still on yesterday for the first ten or eleven hours of a
#: Sydney day.
SYDNEY = ZoneInfo("Australia/Sydney")

_UNSET = object()

#: What the page shows until then. Written here with the rest of the copy, and
#: drawn by the deck's own card component, so the teaser is a card of the deck
#: rather than a second thing that has to be kept looking like one.
COMING_SOON = {
    "id": "coming-soon",
    "kind": "opening",
    "tone": "primary",
    "eyebrow": "Year in review",
    "heading": "Australia Merged",
    "lede": "Australia's first year of mandatory merger control, in review",
    "body": ["Coming soon"],
}

# The statutory phase 1 clock, in business days, before any extension.
STATUTORY_PHASE_1_BD = extensions_out.STATUTORY_PHASE_1_BD

MONTH_LABELS = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
]

# Outcome keys the frontend maps to a Material shape and colour
# (frontend/src/utils/materialShapes.js, constants/mergedTones.js). They are
# the register's own determination strings so the mapping needs no translation.
#
# A card carries one only when it is *about* that outcome. In the app a shape
# is what an outcome looks like — a sunny seal is cleared, a four-sided cookie
# is refused — so putting one on a card about filing volumes would spend that
# meaning on decoration, and a glyph on all 22 cards is wallpaper either way.
GLYPH_CLEARED = merger_status.APPROVED
GLYPH_REFUSED = merger_status.NOT_APPROVED
GLYPH_LIVE = merger_status.UNDER_ASSESSMENT
GLYPH_PHASE_2 = merger_status.REFERRED_TO_PHASE_2
GLYPH_CEASED = merger_status.ASSESSMENT_CEASED

# Two marks that are not determinations. An appeal and a re-filing are things
# that happen *to* a matter rather than outcomes of one, so each gets its own
# tile (frontend/src/constants/mergedTones.js) instead of wearing an outcome's
# shape and colour for a card that is not about that outcome.
GLYPH_APPEAL = "Appeal"
GLYPH_REFILED = "Refiled"


# --------------------------------------------------------------------------
# dates
# --------------------------------------------------------------------------

def _date(value: str | None) -> dt.date | None:
    """The calendar date of an ISO timestamp, or None."""
    if not value:
        return None
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _in_year(value: str | None, year: int) -> bool:
    d = _date(value)
    return d is not None and d.year == year


def _filed(merger: dict) -> str | None:
    return merger.get("effective_notification_datetime")


def _phase_1_in_year(merger: dict, year: int) -> bool:
    """Whether the matter's phase 1 is the year's: it ended in the year, or,
    still running, the matter was filed in it.

    The scope of everything the deck says about phase 1 leading to phase 2
    (the phase 2 card and the extensions card), so the two count the same
    referrals: a matter filed in the 2025 voluntary window and referred in
    2026 is one of the year's referrals on both.
    """
    return _in_year(merger.get("phase_1_determination_date") or _filed(merger), year)


def _decided(merger: dict) -> str | None:
    return merger.get("determination_publication_date")


def _concluded(merger: dict) -> str | None:
    """When the review ended — its determination, or the day it was dropped.

    A matter the parties withdraw mid-review has no determination but is not
    still running, and counting it as neither makes "99.7% cleared" a rate
    over the matters that reached an answer rather than over the matters that
    ended. The register leaves it in `ceased_date`.
    """
    return _decided(merger) or merger.get("ceased_date")


def _business_days_in(year: int, upto: dt.date) -> list[dt.date]:
    """Every business day of `year` up to and including `upto`."""
    day = dt.date(year, 1, 1)
    end = min(upto, dt.date(year, 12, 31))
    days = []
    while day <= end:
        if is_business_day(dt.datetime(day.year, day.month, day.day)):
            days.append(day)
        day += dt.timedelta(days=1)
    return days


def _fmt_date(value: str | dt.date | None) -> str:
    """"14 August" — a date as the cards write it, without the year."""
    d = value if isinstance(value, dt.date) else _date(value)
    return f"{d.day} {d.strftime('%B')}" if d else ""


def _fmt_full(value: str | dt.date | None) -> str:
    """"14 August 2026"."""
    d = value if isinstance(value, dt.date) else _date(value)
    return f"{d.day} {d.strftime('%B %Y')}" if d else ""


def _median(values: list[float]):
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        value = ordered[mid]
    else:
        value = round((ordered[mid - 1] + ordered[mid]) / 2, 1)
    # A whole median reads as "18", not "18.0".
    return int(value) if float(value).is_integer() else value


def _pct(part: int, whole: int, places: int = 1):
    return round(part / whole * 100, places) if whole else None


def _ref(merger: dict) -> dict:
    """A matter as the cards cite it: id, name and nothing else."""
    return {"merger_id": merger.get("merger_id"), "merger_name": merger.get("merger_name")}


# --------------------------------------------------------------------------
# facts
# --------------------------------------------------------------------------

def _volume(filed_this_year: list, notifications: list, waivers: list, all_matters: list,
            year: int, as_at: dt.date) -> dict:
    """How many matters arrived, how often, and on which days."""
    days = [_date(_filed(m)) for m in filed_this_year]
    per_day = Counter(d for d in days if d)
    business_days = _business_days_in(year, as_at)
    quiet = [d for d in business_days if not per_day.get(d)]

    busiest_date, busiest_count = (per_day.most_common(1) or [(None, 0)])[0]
    weekday = Counter(d.strftime("%A") for d in days if d)
    weekend = [m for m in filed_this_year if (_date(_filed(m)) or as_at).weekday() >= 5]
    first_weekend = min(
        (m for m in weekend),
        key=lambda m: _filed(m) or "",
        default=None,
    )

    # Waivers reach the register only once decided, so the last month or two
    # read low. The /stats monthly-volume chart tops them up with a nowcast
    # of the waivers already filed but still undecided; this is the same
    # figure, stacked on the same bars, so the deck's shape of the year does
    # not show a collapse in November that is only the ACCC's in-tray.
    pending = pending_waivers_estimate(all_matters, as_at)

    months = []
    for index, label in enumerate(MONTH_LABELS, start=1):
        month_days = [d for d in days if d and d.month == index]
        if not month_days and dt.date(year, index, 1) > as_at:
            continue  # a month that hasn't started yet is not a zero
        months.append({
            "month": index,
            "label": label,
            "name": dt.date(year, index, 1).strftime("%B"),
            "count": len(month_days),
            # Estimated waivers filed this month and not yet decided: drawn
            # shaded above the count, never added into it or quoted.
            "estimated": pending.get(f"{year}-{index:02d}", 0),
            # The month the cut-off falls in is still running, so its bar is
            # short for a reason the reader needs told.
            "partial": index == as_at.month and as_at.year == year,
        })

    busiest_month = max(months, key=lambda m: (m["count"], -m["month"]), default=None)
    opening_month = months[0] if months else None

    return {
        "matters": len(filed_this_year),
        "notifications": len(notifications),
        "waivers": len(waivers),
        "business_days": len(business_days),
        "per_business_day": round(len(filed_this_year) / len(business_days), 1) if business_days else None,
        "quiet_business_days": len(quiet),
        "busiest_day": busiest_date.isoformat() if busiest_date else None,
        "busiest_day_count": busiest_count,
        "by_weekday": [
            {"day": day, "short": day[:3], "count": weekday.get(day, 0),
             "weekend": day in ("Saturday", "Sunday")}
            for day in ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        ],
        "busiest_weekday": max(
            ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
            key=lambda d: weekday.get(d, 0),
        ),
        "quietest_weekday": min(
            ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
            key=lambda d: weekday.get(d, 0),
        ),
        "weekday_counts": {d: weekday.get(d, 0) for d in weekday},
        "weekend_filings": len(weekend),
        "first_weekend_filing": (
            {**_ref(first_weekend), "date": (_date(_filed(first_weekend)) or as_at).isoformat()}
            if first_weekend else None
        ),
        "months": months,
        "busiest_month": busiest_month,
        "opening_month": opening_month,
    }


def _durations(notifications: list, waivers: list, all_matters: list, year: int) -> dict:
    """How long reviews took, and the records at each end."""
    def runs(matters, end=_decided):
        out = []
        for m in matters:
            days = calculate_business_days(_filed(m), end(m))
            if days is not None:
                related = m.get("related_merger") or {}
                out.append({
                    **_ref(m),
                    "business_days": days,
                    "determination": m.get("accc_determination"),
                    "ceased": m.get("status") == merger_status.ASSESSMENT_CEASED,
                    "refiled_as": (
                        related.get("merger_id")
                        if related.get("relationship") == "suspended_refiled_as"
                        else None
                    ),
                })
        return sorted(out, key=lambda r: (r["business_days"], r["merger_id"] or ""))

    notification_runs = runs(notifications)
    waiver_runs = runs(waivers)

    # The longest *review* is scoped to what concluded in the year, not what
    # was filed in it: the longest of 2026 were filed in the 2025 voluntary
    # window, so `all_matters` is every matter on the register, not the
    # year's intake.
    concluded = runs(
        [m for m in all_matters if _in_year(_concluded(m), year)], end=_concluded
    )
    longest = list(reversed(concluded))[:4]

    # Phase 1 alone, which is the clock the statute actually sets.
    phase_1 = []
    for m in notifications:
        days = calculate_business_days(_filed(m), m.get("phase_1_determination_date"))
        if days is not None:
            phase_1.append({**_ref(m), "business_days": days,
                            "determination": m.get("phase_1_determination"),
                            "has_conditions": bool(m.get("has_conditions"))})
    phase_1.sort(key=lambda r: (-r["business_days"], r["merger_id"] or ""))
    longest_cleared_phase_1 = next(
        (r for r in phase_1 if r["determination"] in merger_status.CLEARED_DETERMINATIONS),
        None,
    )

    return {
        "statutory_phase_1_bd": STATUTORY_PHASE_1_BD,
        "notification_median_bd": _median([r["business_days"] for r in notification_runs]),
        "notification_fastest_bd": notification_runs[0]["business_days"] if notification_runs else None,
        "notification_fastest_count": sum(
            1 for r in notification_runs
            if notification_runs and r["business_days"] == notification_runs[0]["business_days"]
        ),
        "waiver_median_bd": _median([r["business_days"] for r in waiver_runs]),
        "fastest_waiver": waiver_runs[0] if waiver_runs else None,
        "fastest_waiver_filed": (
            _date(_filed(next(m for m in waivers if m.get("merger_id") == waiver_runs[0]["merger_id"]))).isoformat()
            if waiver_runs else None
        ),
        "fastest_waiver_decided": (
            _date(_decided(next(m for m in waivers if m.get("merger_id") == waiver_runs[0]["merger_id"]))).isoformat()
            if waiver_runs else None
        ),
        "longest_concluded": longest,
        "longest_cleared_phase_1": longest_cleared_phase_1,
    }


def _outcomes(waivers: list, all_matters: list, year: int) -> dict:
    """What the ACCC decided, and the few times it said no.

    Scoped to the year's *conclusions*, not its filings, and a conclusion is
    any review that ended: a matter the parties withdrew is not a clearance,
    and leaving it out of the denominator for want of a determination reads
    the rate over the matters that got an answer rather than over the matters
    that finished.
    """
    completed = [m for m in filter_notifications(all_matters)
                 if _in_year(_concluded(m), year)]
    cleared = [m for m in completed
               if m.get("accc_determination") in merger_status.CLEARED_DETERMINATIONS]
    waivers_decided = [m for m in waivers if m.get("accc_determination")]
    waivers_granted = [m for m in waivers_decided
                       if m.get("accc_determination") in merger_status.CLEARED_DETERMINATIONS]

    # Refusals are scoped to the year's *decisions*, so a 2025 filing refused
    # in 2026 counts — which is the whole Coles story. The date is the phase 2
    # determination's own where there is one: a matter that goes on to apply
    # for a public benefit determination has its headline determination
    # cleared again while that runs (enrichment.public_benefit_in_progress),
    # so the refusal would otherwise have no date and drop out of the year.
    refused = []
    for m in filter_notifications(all_matters):
        phase_2 = m.get("phase_2_determination")
        if phase_2 in merger_status.BLOCKED_DETERMINATIONS:
            when = m.get("phase_2_determination_date") or _decided(m)
        elif m.get("accc_determination") in merger_status.BLOCKED_DETERMINATIONS:
            when = _decided(m)
        else:
            continue
        if _in_year(when, year):
            refused.append((when, m))
    refused.sort(key=lambda pair: pair[0] or "")

    return {
        "notifications_completed": len(completed),
        "notifications_ceased": sum(1 for m in completed if not m.get("accc_determination")),
        "clearance_rate_pct": _pct(len(cleared), len(completed)),
        "waivers_decided": len(waivers_decided),
        "waiver_grant_rate_pct": _pct(len(waivers_granted), len(waivers_decided)),
        "waivers_declined": len(waivers_decided) - len(waivers_granted),
        "refused": [
            {**_ref(m), "date": _date(when).isoformat(),
             # Still arguable: the public benefit phase can clear a matter the
             # ACCC has already refused, so this refusal is not the last word.
             "not_over": bool(m.get("public_benefit_in_progress"))}
            for when, m in refused
        ],
        "refused_after_phase_2": sum(
            1 for _, m in refused if extensions_out._escalated_to_phase_2(m)
        ),
        "refused_all_phase_2": all(
            extensions_out._escalated_to_phase_2(m) for _, m in refused
        ) if refused else False,
    }


def _phase_2(all_matters: list, year: int) -> dict:
    """Phase 2: how many got there and how they ended.

    Scoped to what *reached* phase 2 during the year, not to the year's own
    filings. The two matters referred in 2026 that were filed in the 2025
    voluntary window — Ampol – EG and Coles – Kalgoorlie — are the two the
    deck talks about most, and a card that left them out disagreed with the
    refusals card three cards earlier.
    """
    reached = [
        m for m in all_matters
        if extensions_out._escalated_to_phase_2(m) and _phase_1_in_year(m, year)
    ]
    completed, current = [], []
    for m in reached:
        outcome = m.get("phase_2_determination")
        if m.get("status") == merger_status.ASSESSMENT_CEASED:
            outcome = merger_status.ASSESSMENT_CEASED
        if outcome:
            completed.append({**_ref(m), "outcome": outcome,
                              "has_conditions": bool(m.get("has_conditions"))})
        else:
            current.append(_ref(m))

    counts = Counter(
        merger_status.APPROVED_WITH_CONDITIONS
        if c["outcome"] in merger_status.CLEARED_DETERMINATIONS and c["has_conditions"]
        else c["outcome"]
        for c in completed
    )
    conditional = next(
        (c for c in completed
         if c["outcome"] in merger_status.CLEARED_DETERMINATIONS and c["has_conditions"]),
        None,
    )
    # A ceased matter that was notified again: the register links the two
    # with `suspended_refiled_as`, pointing forward from the abandoned one.
    came_back = [
        m for m in reached
        if m.get("status") == merger_status.ASSESSMENT_CEASED
        and (m.get("related_merger") or {}).get("relationship") == "suspended_refiled_as"
    ]
    ceased_refiled = len(came_back)

    return {
        "referred": len(reached),
        "completed": len(completed),
        "ceased_refiled": ceased_refiled,
        # The abandoned matter, not the one it was re-filed as: the card is
        # about the review that stopped.
        "ceased_refiled_matter": _ref(came_back[0]) if came_back else None,
        "current": current,
        "outcomes": [{"outcome": k, "count": v} for k, v in counts.most_common()],
        "refused": counts.get(merger_status.NOT_APPROVED, 0),
        "ceased": counts.get(merger_status.ASSESSMENT_CEASED, 0),
        "conditional": conditional,
    }


def _public_benefit(all_matters: list, year: int) -> dict:
    """The stage after a phase 2 refusal, which 2026 reached exactly once.

    A matter refused at phase 2, or cleared on conditions, has 21 calendar
    days to apply for a public benefit determination. The register then reads
    the matter as live again, which is why its refusal has no headline date
    (see `_outcomes`). The clock is 50 business days from the application.

    Scoped to applications made in the year, as `_appeals` is to reviews lodged.
    """
    live, decided = [], []
    for m in all_matters:
        applied = m.get("public_benefit_application_date")
        if not applied or not _in_year(applied, year):
            continue
        entry = {
            **_ref(m),
            "short_name": _short(m.get("merger_id"), m.get("merger_name")),
            "refused_date": m.get("phase_2_determination_date"),
            "applied_date": applied,
            "response_date": m.get("public_benefit_response_date"),
            "deadline": m.get("end_of_determination_period"),
            "determination": m.get("public_benefits_determination"),
        }
        (decided if entry["determination"] else live).append(entry)

    return {
        "applications": len(live) + len(decided),
        "live": live,
        "decided": decided,
        "business_days": merger_status.PUBLIC_BENEFIT_BUSINESS_DAYS,
        "assessment_bd": merger_status.PUBLIC_BENEFIT_ASSESSMENT_BD,
        "response_bd": merger_status.PUBLIC_BENEFIT_RESPONSE_BD,
    }


def _extensions(all_matters: list, year: int) -> dict:
    """The clock being stretched, and what that turned out to predict.

    Scoped to the notifications whose phase 1 was the year's
    (:func:`_phase_1_in_year`), not to the year's filings, so its phase 2
    referrals are the same matters the phase 2 card counts, and its rates
    are taken over one population: referrals and extensions alike over the
    phase 1 reviews of the year.
    """
    payload = extensions_out.generate(
        [m for m in filter_notifications(all_matters) if _phase_1_in_year(m, year)]
    )
    summary = payload["summary"]
    reasons = {r["category"]: r for r in payload["reasons"]}
    matters = [m for m in payload["matters"] if m.get("total_extension_bd")]
    top = [
        {"merger_id": m["merger_id"], "merger_name": m["merger_name"],
         "business_days": m["total_extension_bd"], "count": m["extension_count"]}
        for m in matters[:4]
    ]
    longest_single_matter = max(
        (
            m for m in payload["matters"]
            if any(e["business_days"] for e in m["extensions"])
        ),
        key=lambda m: max(e["business_days"] or 0 for e in m["extensions"]),
        default=None,
    )
    return {
        "matters_extended": summary["matters_extended"],
        "share_extended_pct": summary["share_extended_pct"],
        "events": summary["extension_events_total"],
        "total_bd": summary["total_extension_bd"],
        "longest_single_bd": summary["longest_single_bd"],
        "longest_single_matter": _ref(longest_single_matter) if longest_single_matter else None,
        "by_parties": reasons.get("Requested by the merger parties", {}).get("events", 0),
        "by_accc": reasons.get("ACCC information request", {}).get("events", 0),
        "for_remedy": reasons.get("Remedy under consideration", {}).get("events", 0),
        "base_phase_2_rate_pct": summary["base_phase_2_rate_pct"],
        "phase_2_rate_given_extension_pct": summary["escalation_rate_given_extension_pct"],
        "phase_2_preceded_by_extension": summary["extended_escalated_to_phase_2"],
        "phase_2_total": summary["phase_2_total"],
        "top": top,
    }


def _questionnaires(notifications: list, questionnaire_data: dict) -> dict:
    """What the ACCC asked the market, and how rarely it asked more."""
    names = {m.get("merger_id"): m.get("merger_name") for m in notifications}
    rows = []
    for merger_id, record in (questionnaire_data or {}).items():
        if merger_id not in names:
            continue
        count = (record or {}).get("questions_count")
        if count:
            rows.append({"merger_id": merger_id, "merger_name": names[merger_id], "count": count})
    rows.sort(key=lambda r: (-r["count"], r["merger_id"]))
    counts = [r["count"] for r in rows]
    median = _median(counts)
    return {
        "published": len(rows),
        "questions": sum(counts),
        "median": median,
        "at_median": sum(1 for c in counts if c == median),
        "most": rows[0] if rows else None,
        "fewest": rows[-1] if rows else None,
    }


def _pre_notification(notifications: list) -> dict:
    """The stage before the clock starts, which the register never dates."""
    rows = []
    for m in notifications:
        estimate = (m.get("pre_notification") or {}).get("estimated_days")
        if estimate is not None:
            rows.append({**_ref(m), "days": estimate})
    rows.sort(key=lambda r: (-r["days"], r["merger_id"] or ""))
    return {
        "estimated": len(rows),
        "median_days": _median([r["days"] for r in rows]),
        "longest": rows[:3],
    }


def _parties(filed_this_year: list) -> dict:
    """Who kept turning up."""
    counts = Counter()
    seen = defaultdict(set)
    for m in filed_this_year:
        for role in ("acquirers", "targets", "other_parties"):
            for party in m.get(role) or []:
                page = party.get("party_page") or {}
                key = page.get("id") or party.get("name")
                name = page.get("name") or party.get("name")
                if not key or m.get("merger_id") in seen[key]:
                    continue
                seen[key].add(m.get("merger_id"))
                counts[(key, name)] += 1
    # Ranked by count, then by name, so a tie anywhere in the list is broken
    # the same way on every run rather than by which matter was read first.
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0][1].casefold(), item[0][0]))
    rows = [{"id": key, "name": name, "count": n} for (key, name), n in ranked]
    # Everyone level on the top count is a leader. They all stay in the list,
    # however many there are, with at least two others behind them for the
    # quiz to offer as wrong answers.
    leaders = [r for r in rows if rows and r["count"] == rows[0]["count"]]
    top = rows[:max(4, len(leaders) + 2)]
    return {"total": len(counts), "top": top, "leaders": [r["id"] for r in leaders]}


def _industries(filed_this_year: list) -> dict:
    counts = Counter()
    for m in filed_this_year:
        for code in m.get("anzsic_codes") or []:
            if code.get("name"):
                counts[code["name"]] += 1
    return {"top": [{"name": n, "count": c} for n, c in counts.most_common(4)]}


def _appeals(mergers: list, year: int, as_at: dt.date) -> dict:
    """Tribunal reviews lodged in the year, and the matter fighting hardest."""
    lodged = []
    for m in mergers:
        for appeal in m.get("appeals") or []:
            if _in_year(appeal.get("filed_date"), year):
                lodged.append({
                    **_ref(m),
                    "appellant": appeal.get("appellant"),
                    "number": appeal.get("tribunal_number"),
                    "filed_date": appeal.get("filed_date"),
                    "hearing_date": appeal.get("hearing_date"),
                    # As at the deck's date, so a frozen deck keeps the
                    # count it had then.
                    "concluded": (_date(appeal.get("concluded_date")) or dt.date.max) <= as_at,
                })
    lodged.sort(key=lambda a: a.get("filed_date") or "")

    # The matter with both a Tribunal review and a Federal Court file is the
    # year's long war; if more than one, the one with the most events.
    contested = [
        m for m in mergers
        if (m.get("appeals") and m.get("judicial_reviews"))
    ]
    contested.sort(key=lambda m: len(m.get("events") or []), reverse=True)
    long_war = None
    if contested:
        m = contested[0]
        appeal = (m.get("appeals") or [{}])[0]
        review = (m.get("judicial_reviews") or [{}])[0]
        decided = m.get("appeal") or {}
        # A deck frozen before the decision says what it knew then.
        if (_date(decided.get("concluded_date")) or as_at) > as_at:
            decided = {}
        long_war = {
            **_ref(m),
            "short_name": SHORT_NAMES.get(m.get("merger_id"), m.get("merger_name")),
            "events": len(m.get("events") or []),
            "filed_date": (_date(_filed(m)) or dt.date(year, 1, 1)).isoformat(),
            "filed_before_regime": (_date(_filed(m)) or dt.date(year, 1, 1)).year < year,
            "phase_2_referral_date": m.get("phase_1_determination_date"),
            "refused_date": _decided(m),
            "tribunal_number": appeal.get("tribunal_number"),
            "tribunal_filed_date": appeal.get("filed_date"),
            "tribunal_documents": len(appeal.get("documents") or []),
            "hearing_date": appeal.get("hearing_date"),
            "hearing_end_date": appeal.get("hearing_end_date"),
            "court_case_number": review.get("case_number"),
            "court_filed_date": review.get("filed_date"),
            "court_outcome": review.get("outcome"),
            "court_concluded_date": review.get("concluded_date"),
            # The Tribunal's decision, once every review of the decision has
            # concluded: the merger-level summary, so two applicants heard
            # together are one decision. ``tribunal_decision`` is
            # constants.tribunal.decision_kind's reading, None until then.
            "tribunal_decision": tribunal.decision_kind(decided),
            "tribunal_outcome": decided.get("outcome"),
            "tribunal_effective": decided.get("effective_determination"),
            "tribunal_concluded_date": decided.get("concluded_date"),
        }

    # Two applicants can take the same decision to the Tribunal separately
    # (MN-65005: IAG as ACT 3, RACWA as ACT 4), so the reviews outnumber the
    # decisions under review. Listing them apart reads as two disputes.
    by_matter: dict[str, dict] = {}
    for appeal in lodged:
        entry = by_matter.setdefault(
            appeal["merger_id"],
            {"merger_id": appeal["merger_id"], "merger_name": appeal["merger_name"],
             "short_name": SHORT_NAMES.get(appeal["merger_id"], appeal["merger_name"]),
             "appellants": [], "numbers": []},
        )
        entry["appellants"].append(appeal["appellant"])
        entry["numbers"].append(appeal["number"])

    pending = [a for a in lodged if not a["concluded"]]
    next_hearing = min(
        (a["hearing_date"] for a in pending
         if a.get("hearing_date") and _date(a["hearing_date"]) > as_at),
        default=None,
    )
    return {
        "lodged": lodged,
        "decisions": list(by_matter.values()),
        "undecided": len(pending),
        "next_hearing": next_hearing,
        "long_war": long_war,
    }


def _refiles(mergers: list, year: int) -> dict:
    """Waivers declined, then filed again as full notifications.

    Scoped to the year the matter came back, so one refused in December and
    filed again in January is counted once, in the second year.
    """
    from scripts.generate.static_data.outputs import refiled as refiled_out

    payload = refiled_out.generate(mergers)
    completed, current = (
        [r for r in payload[group] if _in_year(r.get("notification_filed_date"), year)]
        for group in ("completed", "current")
    )
    cleared = [
        r for r in completed
        if r.get("notification_determination") in merger_status.CLEARED_DETERMINATIONS
    ]
    cleared_phase_1 = [
        r for r in cleared
        if r.get("notification_phase_1_determination") in merger_status.CLEARED_DETERMINATIONS
    ]
    # A refile whose waiver decline date is unknown would sort first under an
    # ``or ""`` key and be named "the first knocked back"; leave such rows out.
    first = min(
        (r for r in completed + current if r.get("waiver_declined_date")),
        key=lambda r: r["waiver_declined_date"],
        default=None,
    )
    first_detail = None
    if first:
        first_detail = {
            "waiver_id": first.get("waiver_id"),
            "name": first.get("waiver_name"),
            "waiver_filed_date": first.get("waiver_filed_date"),
            "waiver_declined_date": first.get("waiver_declined_date"),
            "waiver_business_days": calculate_business_days(
                first.get("waiver_filed_date"), first.get("waiver_declined_date")
            ),
            "notification_id": first.get("notification_id"),
            "notification_filed_date": first.get("notification_filed_date"),
            "notification_determination_date": first.get("notification_determination_date"),
            "notification_business_days": calculate_business_days(
                first.get("notification_filed_date"),
                first.get("notification_determination_date"),
            ),
            "notification_determination": first.get("notification_determination"),
            # Declined to re-filed: how long it took to come back.
            "gap_business_days": calculate_business_days(
                first.get("waiver_declined_date"), first.get("notification_filed_date")
            ),
        }
    return {
        "refiled": len(completed) + len(current),
        "completed": len(completed),
        "cleared": len(cleared),
        "cleared_phase_1": len(cleared_phase_1),
        "first": first_detail,
    }


def build_facts(mergers: list, questionnaire_data: dict | None,
                year: int, as_at: dt.date) -> dict:
    """Every figure the deck quotes, computed once."""
    filed_this_year = [m for m in mergers if _in_year(_filed(m), year)]
    notifications = filter_notifications(filed_this_year)
    waivers = filter_waivers(filed_this_year)

    return {
        "volume": _volume(filed_this_year, notifications, waivers, mergers, year, as_at),
        "durations": _durations(notifications, waivers, mergers, year),
        "outcomes": _outcomes(waivers, mergers, year),
        "phase_2": _phase_2(mergers, year),
        "extensions": _extensions(mergers, year),
        "public_benefit": _public_benefit(mergers, year),
        "questionnaires": _questionnaires(notifications, questionnaire_data),
        "pre_notification": _pre_notification(notifications),
        "parties": _parties(filed_this_year),
        "industries": _industries(filed_this_year),
        "appeals": _appeals(mergers, year, as_at),
        "refiles": _refiles(mergers, year),
    }


# --------------------------------------------------------------------------
# copy
#
# Everything below this line is wording. Every number in it comes out of the
# `facts` dict built above, so editing a sentence cannot change a figure and a
# data change cannot leave a sentence stale. Rewrite freely; keep the `{}`
# slots pointing at facts rather than typing a number in.
#
# Body paragraphs are markdown (`**bold**`), as the quarterly commentary and
# merger commentary already are, and render through the same ReactMarkdown.
# --------------------------------------------------------------------------

# The register names a matter in full ("Coles – supermarket and liquor site in
# Kalgoorlie, WA"), which is right on its own page and unreadable inside a
# sentence. These are the short forms the deck says out loud, by merger id;
# anything not listed keeps its register name. Checked at generation time
# (`_check_short_names`), so a renamed or deduped matter fails the build
# rather than quietly leaving the long name in a headline.
SHORT_NAMES = {
    "MN-01068": "Coles – Kalgoorlie",
    "MN-80005": "Kimberly-Clark / Kenvue",
    "MN-60027": "Amadeus / Idemia",
    "MN-01072": "Saipem / Subsea7",
    "MN-05013": "Zoetis / Neogen",
}

# A guess with one or two options is not a guess. A card that cannot field at
# least this many real options is dropped rather than shown as a formality.
MIN_QUIZ_OPTIONS = 3

#: The deck's running order, by card id. `_cards()` builds the cards in
#: whatever order reads best in code; this is the order they are shown in,
#: so moving a card is moving its line here. The story: how much came in;
#: who and what; the process in the order it happens (before the clock, the
#: questionnaire, the decision); the verdict, whose "Almost." the hard cases
#: then unpack; the longest-review quiz as a recap of them, where Coles is
#: the name freshest in mind and not the answer; and an upbeat finish.
#: Every card `_cards()` can make must be listed (a test checks it); a card
#: the data doesn't support is simply absent.
CARD_ORDER = (
    "opening",
    "scale",
    "months",
    "quiz-weekday",
    "industries",
    "quiz-parties",
    "pre-notification",
    "quiz-questions",
    "speed",
    "verdict",
    "extensions",
    "extension-cost",
    "phase-2",
    "refusals",
    "long-war",
    "appeals",
    "quiz-longest",
    "comeback",
    "your-year",
    "closing",
)

# Three lines, because that is how it reads when it is pasted somewhere.
SHARE_TEXT = (
    "{matters} mergers. {refused} refused.\n"
    "I got {score} out of {total} on Australia Merged {year}\n"
    "https://mergers.fyi/merged"
)

# One line per score, written out rather than bucketed, because each says
# something different and points somewhere different. Markdown: the page
# renders these through the same reader as a card's body, so the links work.
# `{score}` and `{total}` are filled in, so no line can name a question count
# that the deck has stopped having.
SCORE_LINE_ALL = (
    "You got all {total} questions right. You had your "
    "[finger on the pulse](/digest) this year."
)
SCORE_LINES_BY_SCORE = {
    0: ("You got none of them. Don't worry - nobody saw this year coming "
        "either ([except us](/digest))."),
    1: ("You got {score} of {total} right. Study up for next year - "
        "[the register is right here](/mergers)."),
    2: ("You got {score} of {total} right. Check out [our statistics](/stats) "
        "to help for next year."),
    3: ("You got {score} of {total} right. Seriously impressive! But we've "
        "always got [room for improvement](/quarterly)."),
}
# Only reached if the deck grows past the scores written above.
SCORE_LINE_OTHER = "You got {score} of {total} right."


def _score_lines(total: int) -> dict:
    """A line per possible score, so the page never has to pick one."""
    lines = {}
    for score in range(total + 1):
        if total and score == total:
            line = SCORE_LINE_ALL
        else:
            line = SCORE_LINES_BY_SCORE.get(score, SCORE_LINE_OTHER)
        lines[str(score)] = line.format(score=score, total=total)
    return lines


def _check_short_names(mergers: list) -> None:
    """Every short form must still name a matter on the register."""
    known = {m.get("merger_id") for m in mergers}
    missing = sorted(set(SHORT_NAMES) - known)
    if missing:
        raise ValueError(
            f"merged.json: SHORT_NAMES names {', '.join(missing)}, which "
            f"{'is' if len(missing) == 1 else 'are'} not on the register. "
            f"Drop the entry or point it at the matter that replaced it."
        )


def _short(merger_id: str | None, fallback: str | None) -> str:
    """How the deck says a matter's name inside a sentence."""
    return SHORT_NAMES.get(merger_id) or fallback or ""


# The long-war card once the Tribunal has decided, keyed by
# constants.tribunal.decision_kind: the timeline's last entry, the body, and
# the coda that lands it. "It" is the matter the card's heading names.
_TRIBUNAL_TIMELINE_LABELS = {
    tribunal.DECISION_AFFIRMS_REFUSAL: "**Tribunal affirmed** the refusal",
    tribunal.DECISION_AFFIRMS_CLEARANCE: "**Tribunal affirmed** the clearance",
    tribunal.DECISION_CLEARS: "**Tribunal set aside** the refusal and cleared it",
    tribunal.DECISION_CLEARS_WITH_CONDITIONS:
        "**Tribunal set aside** the refusal and cleared it with conditions",
    tribunal.DECISION_SETS_ASIDE_CLEARANCE: "**Tribunal set aside** the clearance",
    tribunal.DECISION_SETS_ASIDE: "**Tribunal set aside** the determination",
    tribunal.DECISION_VARIES: "**Tribunal varied** the determination",
    tribunal.OUTCOME_WITHDRAWN: "**Tribunal review withdrawn**",
}
_TRIBUNAL_BODIES = {
    tribunal.DECISION_AFFIRMS_REFUSAL:
        "The Competition Tribunal affirmed the ACCC's decision not to clear it.",
    tribunal.DECISION_AFFIRMS_CLEARANCE:
        "The Competition Tribunal affirmed the ACCC's decision to clear it.",
    tribunal.DECISION_CLEARS:
        "The Competition Tribunal set aside the ACCC's decision and cleared it.",
    tribunal.DECISION_CLEARS_WITH_CONDITIONS:
        "The Competition Tribunal set aside the ACCC's decision and cleared it with conditions.",
    tribunal.DECISION_SETS_ASIDE_CLEARANCE:
        "The Competition Tribunal set aside the ACCC's decision to clear it.",
    tribunal.DECISION_SETS_ASIDE:
        "The Competition Tribunal set aside the ACCC's decision.",
    tribunal.DECISION_VARIES:
        "The Competition Tribunal varied the ACCC's determination.",
}
_TRIBUNAL_CODAS = {
    tribunal.DECISION_AFFIRMS_REFUSAL: "The refusal stands.",
    tribunal.DECISION_CLEARS: "Cleared, in the end.",
    tribunal.DECISION_CLEARS_WITH_CONDITIONS: "Cleared, in the end.",
}


def _link(merger_id: str | None, fallback: str | None = None) -> str:
    """A matter's name as a markdown link to its page.

    Every matter the deck names in prose links to it, so a reader who wants
    the detail is one tap away. The exception is a quiz option, where a link
    would both give the game away and be the wrong thing to tap.
    """
    name = _short(merger_id, fallback)
    return f"[{name}](/mergers/{merger_id})" if merger_id else name


def _plural(n: int, one: str, many: str | None = None) -> str:
    return one if n == 1 else (many or one + "s")


def _num(value) -> str:
    """A figure as a sentence says it: 4, not 4.0; 4.3 stays 4.3."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _ordinal(n: int) -> str:
    """1 -> first. Only the small numbers a sentence ever spells out."""
    words = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth",
             6: "sixth", 7: "seventh", 8: "eighth", 9: "ninth", 10: "tenth"}
    return words.get(n, f"{n}th")


def _times(value: int, baseline: int) -> str:
    """"more than 8 times" — a multiple, qualified so it cannot overstate.

    Written out rather than printed as 8.2, because the sentence is making a
    point about scale and a decimal invites reading it as a measurement.
    """
    ratio = value / baseline
    nearest = round(ratio)
    if nearest <= 1:
        return "about the same length"
    if abs(ratio - nearest) <= 0.05:
        return f"about {nearest} times"
    if ratio > nearest:
        return f"more than {int(ratio)} times"
    return f"nearly {math.ceil(ratio)} times"


def _length_against(value: int, baseline: int) -> str:
    """How one median reads beside another.

    The deck says waivers were "a little shorter" than notifications. That is
    true of 15 against 18 and false the moment either moves far, so the phrase
    is derived rather than typed.
    """
    if not baseline:
        return "about the same length"
    gap = (value - baseline) / baseline
    if abs(gap) < 0.05:
        return "about the same length"
    direction = "longer" if gap > 0 else "shorter"
    return f"{'much' if abs(gap) >= 0.25 else 'a little'} {direction}"


def _gap_phrase(business_days: int) -> str:
    """How long a wait reads in a sentence, from a business-day count."""
    if business_days < 10:
        return f"{business_days} business {_plural(business_days, 'day')} later"
    if business_days < 30:
        return "a few weeks later"
    if business_days < 65:
        return "a few months later"
    return "months later"


def _shuffled(options: list[dict], salt: str, answer: str | list[str] | None = None) -> list[dict]:
    """A quiz's options, scrambled the same way on every run.

    The options arrive ranked, which puts the answer first every time. Sorted
    by a digest rather than shuffled at random: the order has to be identical
    on each run or the pipeline commits a reordered file for no new data, and
    identical in any Python, which `random` does not promise across versions.

    A fixed scramble still lands the answer in front once every few cards,
    which reads as no scramble at all, so that one case is rotated away. It
    costs a sliver of uniformity — an answer that would have led goes last
    instead — and buys the thing the shuffle is here for.
    """
    out = sorted(
        options,
        key=lambda o: hashlib.sha256(f"{salt}:{o['key']}".encode()).hexdigest(),
    )
    right = {answer} if isinstance(answer, str) else set(answer or ())
    # With more than one right answer, rotate past all of them: the point is
    # that the first option is not a free point. If every option is right
    # there is nothing to rotate to, so leave it.
    for _ in range(len(out)):
        if out[0]["key"] not in right:
            break
        out = out[1:] + out[:1]
    return out


def _join_case_numbers(numbers: list[str]) -> str:
    """"ACT 3 and 4 of 2026", where two numbers share everything but a digit."""
    import re
    parts = [re.fullmatch(r"(.*?)(\d+)( of \d{4})", n) for n in numbers]
    if len(numbers) > 1 and all(parts):
        heads = {m.group(1) for m in parts}
        tails = {m.group(3) for m in parts}
        if len(heads) == 1 and len(tails) == 1:
            return (heads.pop() + _join([m.group(2) for m in parts]) + tails.pop())
    return _join(numbers)


def _outcome_plural(outcome: str, count: int) -> str:
    """"3 assessments ceased", not "3 assessment ceased"."""
    lower = (outcome or "").lower()
    if count == 1:
        return lower
    # Only the noun takes the plural: it is the assessments that ceased.
    return lower.replace("assessment ", "assessments ", 1)


def _runner_up(run: dict) -> str:
    """One entry in the longest-reviews list, and how it ended.

    A matter the parties withdrew is in the list because it ran that long,
    not because it was decided, so it says so rather than sitting beside
    three determinations as if it were a fourth. The clause reads best in
    last place, which is where a withdrawal lands: they stop early, so they
    are short against the reviews that went the distance.
    """
    text = f"{_link(run['merger_id'], run['merger_name'])} at {run['business_days']}"
    if not run.get("ceased"):
        return text
    if run.get("refiled_as"):
        return f"{text}, before the parties withdrew and [refiled](/mergers/{run['refiled_as']})"
    return f"{text}, before the parties withdrew"


def _party_reveal(leaders: list[dict], runner_up: dict | None) -> str:
    """The busiest-party reveal, which has to cope with a dead heat.

    A tie is a real result rather than a flaw in the question, so every
    leader counts as right (the page marks it so), and the line names them
    together instead of calling one "second" on the same count.
    """
    count = leaders[0]["count"]
    if len(leaders) == 1:
        text = f"**{leaders[0]['name']}: {count} matters.**"
        if runner_up:
            text += f" {runner_up['name']} was second with {runner_up['count']}."
        return text
    names = _join([r["name"] for r in leaders])
    text = f"**A dead heat: {names}, {count} matters each.**"
    if runner_up:
        text += f" Next was {runner_up['name']}, with {runner_up['count']}."
    return text


def _join(items: list[str]) -> str:
    """"a, b and c" — a list as a sentence reads it.

    An item can carry a clause of its own ("at 66, before the parties
    withdrew"). After the final item the "and" has already closed the list,
    so a comma there is unambiguous; anywhere else the clause reads as one
    more item, and the list switches to semicolons, which is what they are
    for.
    """
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    separator = "; " if any("," in item for item in items[:-1]) else ", "
    tail = "; and " if separator == "; " else " and "
    return separator.join(items[:-1]) + tail + items[-1]


def _cards(f: dict, mergers: list, filed_this_year: list, year: int, as_at: dt.date) -> list[dict]:
    v, d, o = f["volume"], f["durations"], f["outcomes"]
    p2, ext, q = f["phase_2"], f["extensions"], f["questionnaires"]
    pre, parties, inds = f["pre_notification"], f["parties"], f["industries"]
    appeals, refiles = f["appeals"], f["refiles"]

    war = appeals["long_war"]
    fastest_waiver = d["fastest_waiver"]
    longest = d["longest_concluded"]
    slowest = longest[0] if longest else None
    top_party = parties["top"][0] if parties["top"] else None
    leaders = [r for r in parties["top"] if r["id"] in set(parties.get("leaders") or [])]
    runner_up = (
        parties["top"][len(leaders)] if len(parties["top"]) > len(leaders) else None
    )
    first_refile = refiles["first"]

    cards = [{
        "id": "opening",
        "kind": "opening",
        "tone": "primary",
        "eyebrow": f"{year} year in review",
        "heading": "Australia Merged",
        "lede": (
            f"Year one of mandatory merger control. **{v['matters']} deals** went "
            f"to the ACCC. Almost all of them were fine."
        ),
        "body": ["Almost."],
    }]

    cards.append({
        "id": "scale",
        "kind": "stat",
        "tone": "primary-container",
        "eyebrow": "The scale",
        "stat": v["matters"],
        "heading": f"matters came to the ACCC in {year}",
        "figures": [
            {"value": v["notifications"], "label": "notifications"},
            {"value": v["waivers"], "label": "waiver applications"},
        ],
        # A rate is not a count, so it reads as a sentence rather than sitting
        # in a third tile beside two things that were actually counted.
        "body": ([
            f"That's **{_num(v['per_business_day'])}** per business day."
        ] if v["per_business_day"] else []) + ([
            f"Only **{v['quiet_business_days']}** of the year's "
            f"{v['business_days']} business days passed without a single filing."
        ] if v["business_days"] else []),
    })

    if v["opening_month"] and v["busiest_month"] and v["opening_month"]["count"]:
        cards.append({
            "id": "months",
            "kind": "months",
            "tone": "surface",
            "eyebrow": "The shape of the year",
            "heading": (
                f"{v['opening_month']['name']} was a trickle. By "
                f"{v['busiest_month']['name']} the ACCC was taking "
                f"{v['busiest_month']['count']} matters a month."
            ),
            "months": v["months"],
            "body": [],
        })

    if v["busiest_day"]:
        busiest = dt.date.fromisoformat(v["busiest_day"])
        body = [
            f"**{busiest.strftime('%A')} {_fmt_date(busiest)}.** "
            f"{v['busiest_weekday']}s took "
            f"{v['weekday_counts'].get(v['busiest_weekday'], 0)} filings across the "
            f"year. {v['quietest_weekday']}s took "
            f"{v['weekday_counts'].get(v['quietest_weekday'], 0)}."
        ]
        if v["weekend_filings"] and v["first_weekend_filing"]:
            first_day = dt.date.fromisoformat(v["first_weekend_filing"]["date"])
            same_day = sum(
                1 for day in [_date(_filed(m)) for m in filed_this_year] if day == first_day
            )
            body.append(
                f"{v['weekend_filings']} deals were filed on a **weekend**. "
                f"{same_day} lonely souls filed on {first_day.strftime('%A')} "
                f"{_fmt_date(first_day)}."
            )
        cards.append({
            "id": "quiz-weekday",
            "kind": "quiz",
            "tone": "tertiary-container",
            "eyebrow": "Guess",
            "question": (
                f"One day in {year}, {v['busiest_day_count']} matters landed at once. "
                f"What day of the week was it?"
            ),
            "options": [
                {"key": day["day"], "label": day["day"]} for day in v["by_weekday"]
            ],
            "answer": busiest.strftime("%A"),
            # A day of the week is not an outcome, so the reveal doesn't mark
            # it in the cleared green every other quiz uses.
            "answer_fill": "navy",
            # The week behind the answer: a single busiest day means little
            # without the shape of an ordinary one beside it.
            "weekdays": v["by_weekday"],
            "body": body,
        })

    if d["notification_median_bd"]:
        body = []
        if fastest_waiver and d["fastest_waiver_filed"] and d["fastest_waiver_decided"]:
            filed = dt.date.fromisoformat(d["fastest_waiver_filed"])
            answered = dt.date.fromisoformat(d["fastest_waiver_decided"])
            body.append(
                f"Waivers were "
                f"{_length_against(d['waiver_median_bd'], d['notification_median_bd'])} "
                f"at **{d['waiver_median_bd']}**. The fastest took only "
                f"**{fastest_waiver['business_days']}** - "
                f"{_link(fastest_waiver['merger_id'], fastest_waiver['merger_name'])} "
                f"filed on a {filed.strftime('%A')} and had its answer by "
                f"{answered.strftime('%A')}."
            )
        cards.append({
            "id": "speed",
            "kind": "rail",
            "tone": "secondary-container",
            "eyebrow": "Speed",
            "heading": (
                f"The law gives the ACCC {d['statutory_phase_1_bd']} business days. "
                f"It used a median of {d['notification_median_bd']}."
            ),
            "rail": {
                "used": d["notification_median_bd"],
                "total": d["statutory_phase_1_bd"],
                "statutory": d["statutory_phase_1_bd"],
                "mark": d["notification_median_bd"],
                "mark_label": f"Median {d['notification_median_bd']}",
                "start_label": "Day 1",
                "end_label": f"Day {d['statutory_phase_1_bd']}",
            },
            "body": body,
        })

    if q["most"]:
        cards.append({
            "id": "quiz-questions",
            "kind": "quiz",
            "tone": "surface",
            "eyebrow": "Guess",
            "question": (
                f"The ACCC published {q['published']} market questionnaires in {year}, "
                f"asking {q['questions']:,} questions. The median asked {q['median']}. "
                f"How many did the most-questioned deal get?"
            ),
            "options": _question_options(q["most"]["count"]),
            "answer": str(q["most"]["count"]),
            "body": [
                f"**{q['most']['count']}**, for "
                f"{_link(q['most']['merger_id'], q['most']['merger_name'])}. The shortest, "
                f"{_link(q['fewest']['merger_id'], q['fewest']['merger_name'])}, "
                f"got {q['fewest']['count']}.",
                f"{q['at_median']} of the {q['published']} asked exactly {q['median']} "
                f"questions, drawing on a standard set.",
            ],
            # The point of the card, so it lands last and in its own voice.
            # One past the median, since that is what "standard set" means.
            "coda": (
                f"When the ACCC asks a {_ordinal(q['median'] + 1)} question, "
                f"pay attention."
            ),
        })

    if pre["longest"]:
        cards.append({
            "id": "pre-notification",
            "kind": "stat",
            "tone": "secondary-container",
            "eyebrow": "Before the clock even starts",
            "stat": pre["median_days"],
            "heading": "estimated median days in pre-notification, before day one",
            "body": [
                f"The longest: **{_link(pre['longest'][0]['merger_id'], pre['longest'][0]['merger_name'])}**, "
                f"an estimated **{pre['longest'][0]['days']} days** of conversation with "
                f"the ACCC before the clock even started. "
                + _join([
                    _link(r["merger_id"], r["merger_name"]) for r in pre["longest"][1:]
                ])
                + (
                    " took the next two places."
                    if len(pre["longest"]) > 2
                    else " took second place."
                ),
            ],
        })

    if len(parties["top"]) >= MIN_QUIZ_OPTIONS:
        cards.append({
            "id": "quiz-parties",
            "kind": "quiz",
            "tone": "surface",
            "eyebrow": "Guess",
            "question": (
                f"{parties['total']:,} different companies appeared on the register in "
                f"{year}. Who turned up most?"
            ),
            "options": _shuffled(
                [{"key": r["id"], "label": r["name"]} for r in parties["top"]],
                "quiz-parties",
                [r["id"] for r in leaders],
            ),
            "answer": top_party["id"],
            "answers": [r["id"] for r in leaders],
            "body": [_party_reveal(leaders, runner_up)],
        })

    if inds["top"]:
        cards.append({
            "id": "industries",
            "kind": "ranking",
            "tone": "primary-container",
            "eyebrow": "What Australia actually bought",
            "heading": (
                f"The most-tagged industry of the year was {inds['top'][0]['name']}."
            ),
            "ranking": [
                {"label": r["name"], "value": r["count"]} for r in inds["top"]
            ],
            "ranking_unit": "Industry",
        })

    if first_refile:
        # One cleared only after phase 2 can't be counted as cleared at phase 1.
        if refiles["cleared_phase_1"] == refiles["cleared"]:
            cleared_line = f"**{refiles['cleared']} were cleared at phase 1.**"
        else:
            cleared_line = (
                f"**{refiles['cleared']} were cleared**, "
                f"{refiles['cleared_phase_1']} of them at phase 1."
            )
        cards.append({
            "id": "comeback",
            "kind": "stat",
            "tone": "cleared",
            # Not an outcome: a comeback is a matter going round again, so it
            # takes the refiled mark rather than spending the cleared seal.
            "glyph": GLYPH_REFILED,
            "eyebrow": "The comeback kids",
            "lede": "Getting knocked back isn't the end.",
            "stat": refiles["refiled"],
            "heading": "deals were refused a waiver and came back as a full notification",
            "body": [
                # Early in a year every refile can still be under review;
                # "Of the 0 that have finished, 0 were cleared" says nothing.
                *(
                    [f"Of the {refiles['completed']} that have finished, {cleared_line}"]
                    if refiles["completed"] else
                    ["None of them has been decided yet."]
                ),
                f"**{_link(first_refile['notification_id'], first_refile['name'])}** was "
                f"the first knocked back, {first_refile['waiver_business_days']} business "
                f"days after filing, only to come back stronger "
                f"{_gap_phrase(first_refile['gap_business_days'])}.",
            ],
        })

    if o["clearance_rate_pct"] is not None:
        body = []
        if o["waiver_grant_rate_pct"] is not None:
            body.append(
                f"**{o['waiver_grant_rate_pct']}%** of waiver applications were "
                f"granted. If you filed a merger in Australia in {year}, you were "
                f"almost certainly fine."
            )
        cards.append({
            "id": "verdict",
            "kind": "stat",
            "tone": "cleared",
            "glyph": GLYPH_CLEARED,
            "eyebrow": "The verdict",
            "stat": o["clearance_rate_pct"],
            "stat_suffix": "%",
            "heading": "of completed notifications ended in clearance at phase 1 or 2",
            "body": body,
            "coda": "Almost.",
        })

    if o["refused"]:
        cards.append({
            "id": "refusals",
            "kind": "rows",
            "tone": "refused",
            "glyph": GLYPH_REFUSED,
            "eyebrow": "The exceptions",
            "heading": (
                f"{len(o['refused'])} {_plural(len(o['refused']), 'deal was', 'deals were')} "
                + (
                    "declined at phase 2."
                    if o["refused_all_phase_2"] else
                    f"declined, {o['refused_after_phase_2']} of them at phase 2."
                )
            ),
            "rows": [
                {
                    "glyph": GLYPH_REFUSED,
                    "merger_id": r["merger_id"],
                    "text": (
                        f"**{_link(r['merger_id'], r['merger_name'])}**, "
                        f"declined {_fmt_date(r['date'])}"
                        # A matter in the public benefit phase can still be
                        # cleared, so its refusal is not the last word.
                        + (" (but not over)." if r.get("not_over") else ".")
                    ),
                }
                for r in o["refused"]
            ],
        })

    if slowest and len(longest) >= MIN_QUIZ_OPTIONS:
        cards.append({
            "id": "quiz-longest",
            "kind": "quiz",
            # The red tint rather than the plain surface: the longest reviews
            # are the deck's hard cases, which it closes (see CARD_ORDER).
            "tone": "refused",
            "eyebrow": "Guess",
            "question": f"Which review concluded in {year} took the longest?",
            "options": _shuffled(
                [{"key": r["merger_id"], "label": r["merger_name"]} for r in longest],
                "quiz-longest",
                slowest["merger_id"],
            ),
            "answer": slowest["merger_id"],
            "body": [
                f"**{_link(slowest['merger_id'], slowest['merger_name'])}: "
                f"{slowest['business_days']} business days**, "
                f"notification to determination. That's "
                f"{_times(slowest['business_days'], d['notification_median_bd'])} "
                f"the length for a typical phase 1.",
                "Runners-up: "
                + _join([_runner_up(r) for r in longest[1:]])
                + ".",
            ],
        })

    cards.append({
        "id": "extensions",
        "kind": "stat",
        "tone": "phase-2",
        "glyph": GLYPH_PHASE_2,
        "eyebrow": "Extensions",
        "stat": ext["total_bd"],
        "heading": f"business days of extra time, across {ext['events']} extensions",
        "body": [
            f"**{ext['matters_extended']} matters** had their phase 1 clock extended, "
            f"{ext['share_extended_pct']}% of the phase 1 reviews of {year}.",
        ],
        "figures": [
            {"value": ext["base_phase_2_rate_pct"], "suffix": "%",
             "label": "phase 2 referral rate"},
            {"value": ext["phase_2_rate_given_extension_pct"], "suffix": "%",
             "label": "referred when extended"},
        ],
        "coda": (
            f"{ext['phase_2_preceded_by_extension']} of the {ext['phase_2_total']} "
            f"matters referred to phase 2 in {year} had been extended in phase 1."
        ),
    })

    slow_p1 = d["longest_cleared_phase_1"]
    if slow_p1 and slow_p1["business_days"] > d["statutory_phase_1_bd"]:
        cards.append({
            "id": "extension-cost",
            "kind": "rail",
            "tone": "phase-2",
            "glyph": GLYPH_PHASE_2,
            "eyebrow": "What an extension costs",
            "rail": {
                "used": slow_p1["business_days"],
                "total": slow_p1["business_days"],
                "statutory": d["statutory_phase_1_bd"],
                "mark": d["statutory_phase_1_bd"],
                "mark_label": f"Statutory day {d['statutory_phase_1_bd']}",
                "start_label": "Day 1",
                "end_label": f"Day {slow_p1['business_days']}",
            },
            "merger_id": slow_p1["merger_id"],
            "heading": (
                f"{slow_p1['merger_name']} spent {slow_p1['business_days']} business "
                f"days in phase 1."
            ),
            "lede": (
                "It was the longest review of any deal the ACCC cleared at phase 1."
            ),
        })

    cards.append({
        "id": "phase-2",
        "kind": "rows",
        "tone": "surface",
        "glyph": GLYPH_PHASE_2,
        "eyebrow": "Phase 2",
        "stat": p2["referred"],
        # No denominator: the card counts what reached phase 2 during the
        # year, two of which were filed in the 2025 voluntary window and so
        # are not among the year's notifications.
        "heading": (
            f"matters reached phase 2 in {year}. {p2['completed']} finished."
        ),
        "rows": (
            [
                {
                    "glyph": (
                        GLYPH_REFUSED if row["outcome"] == merger_status.NOT_APPROVED
                        else GLYPH_CEASED if row["outcome"] == merger_status.ASSESSMENT_CEASED
                        else GLYPH_CLEARED
                    ),
                    "text": f"**{row['count']} {_outcome_plural(row['outcome'], row['count'])}**",
                }
                for row in p2["outcomes"]
            ]
            + ([{
                "glyph": GLYPH_LIVE,
                "text": "**" + str(len(p2["current"])) + " still running**: "
                        + _join([
                            _link(c["merger_id"], c["merger_name"]) for c in p2["current"]
                        ]),
            }] if p2["current"] else [])
        ),
        "body": [
            f"{p2['ceased']} of the {p2['completed']} completed phase 2 reviews ended "
            f"with the parties walking away."
        ] if p2["ceased"] else [],
        "coda": (
            f"But {p2['ceased_refiled']} came back."
            if p2["ceased_refiled"] == 1 and p2["ceased_refiled_matter"]
            else None
        ),
        "coda_merger_id": (
            p2["ceased_refiled_matter"]["merger_id"] if p2["ceased_refiled_matter"] else None
        ),
    })

    if war:
        decision = war.get("tribunal_decision")
        ended = decision or war.get("tribunal_outcome") == tribunal.OUTCOME_WITHDRAWN
        cards.append({
            "id": "long-war",
            "kind": "timeline",
            "tone": "appeal",
            # What stands once the Tribunal has spoken; the refusal until then.
            "glyph": (
                GLYPH_CLEARED
                if decision and war.get("tribunal_effective") in merger_status.CLEARED_DETERMINATIONS
                else GLYPH_REFUSED
            ),
            "eyebrow": "The long war",
            "merger_id": war["merger_id"],
            "heading": (
                (
                    f"{war['short_name']} was filed before the regime was mandatory, "
                    f"and went all the way to the Tribunal."
                    if war["filed_before_regime"]
                    else f"{war['short_name']} went all the way to the Tribunal."
                ) if ended else (
                    f"{war['short_name']} was filed before the regime was mandatory, "
                    f"and it continues."
                    if war["filed_before_regime"]
                    else f"{war['short_name']} continues."
                )
            ),
            "timeline": [
                {"date": war["filed_date"], "label": "**Filed**"
                    + (" in the voluntary window" if war["filed_before_regime"] else "")},
                {"date": war["phase_2_referral_date"], "label": "**Referred to phase 2**"},
                {"date": war["refused_date"], "label": "**Refused**"},
                {"date": war["tribunal_filed_date"],
                 "label": f"**Tribunal review lodged**, {war['tribunal_number']}"},
                {"date": war["court_filed_date"],
                 "label": f"**Federal Court judicial review filed**, {war['court_case_number']}"},
                {"date": war.get("court_concluded_date"),
                 "label": f"**Federal Court review {war.get('court_outcome') or 'concluded'}**"},
                {"date": war["hearing_date"], "end_date": war.get("hearing_end_date"),
                 "label": "**Tribunal hearing**"},
                {"date": war.get("tribunal_concluded_date"),
                 "label": _TRIBUNAL_TIMELINE_LABELS.get(
                     decision or war.get("tribunal_outcome"), "**Tribunal decision**")},
            ],
            "body": (
                [_TRIBUNAL_BODIES[decision]] if decision
                else ["The Tribunal review was withdrawn."] if ended
                else ["Tribunal decision forthcoming."]
            ),
            "coda": _TRIBUNAL_CODAS.get(decision),
        })

    if appeals["lodged"]:
        cards.append({
            "id": "appeals",
            "kind": "rows",
            "tone": "appeal",
            "glyph": GLYPH_APPEAL,
            "eyebrow": "Appeals",
            "stat": len(appeals["lodged"]),
            "heading": (
                f"Tribunal {_plural(len(appeals['lodged']), 'review was', 'reviews were')} "
                f"lodged in {year}, over "
                + (
                    f"{len(appeals['decisions'])} decisions. "
                    if len(appeals["decisions"]) != len(appeals["lodged"])
                    else f"{_plural(len(appeals['decisions']), 'one decision', 'as many decisions')}. "
                )
                + (
                    "None has been decided."
                    if appeals["undecided"] == len(appeals["lodged"])
                    else "All have been decided."
                    if not appeals["undecided"]
                    # Counted in reviews, not decisions, so it says so.
                    else f"{len(appeals['lodged']) - appeals['undecided']} "
                    f"{_plural(len(appeals['lodged']) - appeals['undecided'], 'review has', 'reviews have')} "
                    f"been decided and {appeals['undecided']} "
                    f"{_plural(appeals['undecided'], 'is', 'are')} still to be."
                )
            ),
            # One row per decision under review, not per review: two applicants
            # taking the same decision to the Tribunal is one dispute.
            "rows": [
                {
                    "glyph": GLYPH_APPEAL,
                    "merger_id": decision["merger_id"],
                    # The appellants are the matter's own parties, so naming
                    # it again after them only repeats them: the link goes on
                    # the verb instead.
                    "text": (
                        f"**{_join(decision['appellants'])}**"
                        + (" both" if len(decision["appellants"]) == 2 else "")
                        + (" each" if len(decision["appellants"]) > 2 else "")
                        + f" [appealed](/mergers/{decision['merger_id']})"
                        + f" ({_join_case_numbers(decision['numbers'])})"
                    ),
                }
                for decision in appeals["decisions"]
            ],
            "body": [],
        })

    # The only card the generator cannot write: the figures come from this
    # browser's own follow list. `{followed}` and `{industries}` are filled in
    # by the page (pages/Merged.jsx), which is also why the counts are not in
    # `facts` — they never leave the device.
    cards.append({
        "id": "your-year",
        "kind": "personal",
        "tone": "primary",
        "eyebrow": "Your year on mergers.fyi",
        # {followed} and {industries} each carry their own noun, because the
        # count is the reader's and only their browser knows it: the page
        # writes "1 matter" or "8 matters" (pages/Merged.jsx, YourYear).
        "heading": "You followed {followed} this year.",
        "body": ["Keep it up."],
        "industries_line": "You followed {industries}: {names}.",
        "empty_heading": "You didn't follow any matters this year.",
        "empty_body": "There's always next year - [learn how here](/faq).",
    })

    cards.append({
        "id": "closing",
        "kind": "closing",
        "tone": "primary",
        "eyebrow": "That was year one",
        "heading": f"{v['matters']} matters",
        "lede": f"See you in {year + 1}.",
        # The card's one figure is the reader's own score, which only the page
        # knows: it fills the tile in and reads the matching line out of
        # `score_lines` below it. The line reads from the start, whether or
        # not every question has been answered — a question you skipped is a
        # question you did not get right.
        "score_label": "Your quiz results:",
        # The one button the card ends on, and the first item in the menu it
        # opens: a reader who wants the result as text rather than a post.
        "share_label": "Share your result",
        "copy_label": "Copy your result",
    })

    return cards


def _question_options(answer: int) -> list[dict]:
    """Four plausible answers for the questionnaire card, around the real one.

    Spread rather than centred: the median is three, so every option should
    feel absurd, and the over-guess should be the furthest away.
    """
    candidates = sorted({
        max(2, answer // 2),
        max(3, answer - 4),
        answer,
        answer * 2,
    })
    while len(candidates) < 4:
        candidates.append(max(candidates) + 5)
    return [{"key": str(c), "label": str(c)} for c in sorted(candidates)[:4]]


def _quiz(cards: list[dict]) -> list[dict]:
    """The quiz cards in order, as the page's score needs them."""
    return [
        {"id": c["id"], "question": c["question"], "answer": c["answer"], "answers": c["answers"]}
        for c in cards if c["kind"] == "quiz"
    ]


def generate(mergers: list, questionnaire_data: dict | None = None,
             *, year: int = YEAR, today: dt.date | None = None,
             live: bool | None = None, previous: dict | None = None,
             freeze_after=_UNSET) -> dict:
    """Return the merged.json payload.

    Until :data:`LIVE`, that payload is the teaser and nothing else: no facts,
    no cards, no answers. The file is served publicly, so anything in it is
    published whatever the page chooses to draw.

    ``previous`` is the merged.json already on disk. Past
    :data:`FREEZE_AFTER`, a frozen one is returned unchanged; otherwise the
    deck is built with its figures stopping at the freeze date and marked
    frozen, which makes it the one every later run keeps.
    """
    today = today or dt.datetime.now(SYDNEY).date()
    freeze = FREEZE_AFTER if freeze_after is _UNSET else freeze_after
    frozen = freeze is not None and today > freeze
    as_at = freeze if frozen else today
    if not (LIVE if live is None else live):
        as_at = today
        return {
            "live": False,
            "year": year,
            "as_at": as_at.isoformat(),
            "coming_soon": COMING_SOON,
            "cards": [],
        }
    if (frozen and previous and previous.get("live") and previous.get("frozen")
            and previous.get("year") == year and previous.get("as_at") == freeze.isoformat()):
        return previous
    _check_short_names(mergers)
    facts = build_facts(mergers, questionnaire_data, year, as_at)
    filed_this_year = [m for m in mergers if _in_year(_filed(m), year)]
    cards = _cards(facts, mergers, filed_this_year, year, as_at)
    unplaced = [c["id"] for c in cards if c["id"] not in CARD_ORDER]
    if unplaced:
        raise ValueError(f"cards missing from CARD_ORDER: {unplaced}")
    cards.sort(key=lambda c: CARD_ORDER.index(c["id"]))
    for card in cards:
        # Every quiz names all its right answers, so the page has one rule to
        # score by. `answer` stays as the first of them for older readers.
        if card["kind"] == "quiz":
            card.setdefault("answers", [card["answer"]])
    quiz = _quiz(cards)
    complete = as_at >= dt.date(year, 12, 31)

    for index, card in enumerate(cards, start=1):
        card["index"] = index
    for position, card in enumerate(c for c in cards if c["kind"] == "quiz"):
        card["eyebrow"] = f"{card['eyebrow']} · {position + 1} of {len(quiz)}"

    return {
        "live": True,
        "year": year,
        "as_at": as_at.isoformat(),
        # The final edition: later runs return this file as it stands.
        "frozen": frozen,
        "complete": complete,
        "coverage": (
            f"Figures cover 1 January to 31 December {year}."
            if complete else
            f"Figures cover 1 January to {_fmt_full(as_at)}; the year is not over."
        ),
        "share_text": SHARE_TEXT,
        "score_lines": _score_lines(len(quiz)),
        "quiz_total": len(quiz),
        "facts": facts,
        "cards": cards,
    }
