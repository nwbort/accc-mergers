#!/usr/bin/env python3
"""Build one issue of the monthly email: the month's figures plus the
hand-written parts, ready for ``scripts/send_monthly_email.py`` to render.

The weekly digest lists what happened; the monthly email says what the month
meant. It is pitched at the reader who
wants the stock take rather than the deal list (a partner, say, where the
weekly serves the associate who runs the file), so it leads with what changed
and why it matters. An issue has six parts:

- **The month in brief**: three or four takeaways. Hand-written ones from
  ``data/processed/monthly_email.json`` (``takeaways``) when there are any,
  otherwise the generated ``findings``: sentences built from the figures below,
  so an issue is never sent without its point.
- **Month at a glance**: notifications filed, waiver decisions, the median
  Phase 1 time for matters decided in the month and Phase 2 referrals, each
  against the month before, plus what was still open at month end.
- **The month's story**: hand-written, from ``data/processed/monthly_email.json``.
  Without one, the issue carries only the generated lede.
- **One chart**: chosen per issue (``chart``), drawn by the sender as table
  bars so every mail client, Outlook included, shows it with no image to host.
- **Coming up**: Phase 2 milestones, notices of competition concerns and
  Tribunal hearings ahead, from ``upcoming-events.json``.
- **On the site**: one feature from ``data/processed/monthly_email_features.json``,
  chosen per issue or, failing that, by the catalogue's monthly rotation.

Everything is read from the files the pipeline already generates and commits
(``frontend/public/data/``), so building an issue needs no scrape and no
pipeline run, and the figures match the site's.

Usage (from the repo root)::

    python -m scripts.generate.generate_monthly_email               # last full month
    python -m scripts.generate.generate_monthly_email --month 2026-11

Writes ``data/monthly-email/issue-YYYY-MM.json``. Not deployed.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from scripts.date_utils import parse_iso_datetime
from scripts.paths import REPO_ROOT

SYDNEY = ZoneInfo("Australia/Sydney")

DATA_DIR = REPO_ROOT / "frontend" / "public" / "data"
CONTENT_PATH = REPO_ROOT / "data" / "processed" / "monthly_email.json"
FEATURES_PATH = REPO_ROOT / "data" / "processed" / "monthly_email_features.json"
ISSUE_DIR = REPO_ROOT / "data" / "monthly-email"

#: The charts an issue can carry. Each is drawn by send_monthly_email from the
#: series this module puts in the issue under ``chart``.
CHARTS = ("turnaround", "filings", "waiver_turnaround")
DEFAULT_CHART = "turnaround"

#: How many months a chart shows, ending at the issue's month.
CHART_MONTHS = 12

#: Upcoming events worth a line of their own. Phase 1 determinations due are
#: counted rather than listed: there are dozens and the weekly has them.
COMING_UP_TYPES = (
    "notice_of_competition_concerns",
    "public_benefit_assessment",
    "public_benefit_response_due",
    "tribunal_hearing",
    "federal_court_hearing",
)

#: Wording for events whose register label reads as if they had happened:
#: these dates are statutory deadlines, not events on the record.
COMING_UP_LABELS = {
    "notice_of_competition_concerns": "Notice of competition concerns due",
    "public_benefit_assessment": "Public benefit assessment due",
}

#: How far ahead "Coming up" counts Phase 1 decisions due.
PHASE_1_DUE_DAYS = 31


# ---------------------------------------------------------------------------
# Months
# ---------------------------------------------------------------------------

def previous_month(today: date) -> str:
    """The last full calendar month before ``today``, as ``YYYY-MM``."""
    first = today.replace(day=1)
    return (first - timedelta(days=1)).strftime("%Y-%m")


def shift_month(month: str, delta: int) -> str:
    """``month`` moved by ``delta`` months: shift_month('2026-01', -1) == '2025-12'."""
    year, mon = (int(p) for p in month.split("-"))
    index = year * 12 + (mon - 1) + delta
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def month_label(month: str) -> str:
    """'2026-11' -> 'November 2026'."""
    return datetime.strptime(month, "%Y-%m").strftime("%B %Y")


def month_name(month: str) -> str:
    """'2026-11' -> 'November'."""
    return datetime.strptime(month, "%Y-%m").strftime("%B")


def sydney_month(iso: str | None) -> str | None:
    """The Sydney calendar month an ISO datetime falls in, or None."""
    dt = parse_iso_datetime(iso) if iso else None
    if dt is None:
        return None
    return dt.astimezone(SYDNEY).strftime("%Y-%m")


def sydney_date(iso: str | None) -> date | None:
    dt = parse_iso_datetime(iso) if iso else None
    return dt.astimezone(SYDNEY).date() if dt else None


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------

def _load(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_inputs(data_dir: Path = DATA_DIR) -> dict:
    """The generated files an issue is built from."""
    return {
        "mergers": _load(data_dir / "mergers" / "list.json")["mergers"],
        "analysis": _load(data_dir / "analysis.json"),
        "phase2": _load(data_dir / "phase2.json"),
        "upcoming": _load(data_dir / "upcoming-events.json"),
        "quarterly": _load(data_dir / "quarterly.json"),
    }


def load_content(path: Path = CONTENT_PATH) -> dict:
    """The hand-written parts of every issue, keyed by month."""
    if not path.exists():
        return {}
    return {k: v for k, v in _load(path).get("issues", {}).items() if not k.startswith("_")}


def load_features(path: Path = FEATURES_PATH) -> dict:
    data = _load(path)
    return {
        "features": {f["id"]: f for f in data["features"]},
        "rotation": {k: v for k, v in data.get("rotation", {}).items() if not k.startswith("_")},
    }


# ---------------------------------------------------------------------------
# Series
# ---------------------------------------------------------------------------

def _series(labels: list[str], values: list, month: str, default=None):
    """The value for ``month`` in a label-aligned series."""
    try:
        return values[labels.index(month)]
    except ValueError:
        return default


def notifications_filed(analysis: dict, month: str) -> int:
    """Notifications filed in the month (the site's monthly-volume chart).
    Months with no filings are absent from that series, so absent is zero."""
    mv = analysis["monthly_volume"]
    return _series(mv["labels"], mv["notifications"], month, 0) or 0


def decisions(analysis: dict, kind: str, month: str) -> dict:
    """``{count, median}`` for notifications or waivers decided in the month,
    in business days, as /current-status computes them."""
    monthly = analysis["current_status"]["monthly"]
    block = _series(monthly["labels"], monthly[kind], month, None) or {}
    return {"count": block.get("count", 0) or 0, "median": block.get("median")}


def open_at_month_end(analysis: dict, month: str) -> int | None:
    oc = analysis["open_caseload"]
    return _series(oc["labels"], oc["notifications"], month, None)


def waivers_declined(mergers: list, month: str) -> list[dict]:
    """Waivers the ACCC declined that were published in the month."""
    return [
        {"merger_id": m["merger_id"], "merger_name": m["merger_name"]}
        for m in mergers
        if m.get("is_waiver")
        and m.get("accc_determination") == "Not approved"
        and sydney_month(m.get("determination_publication_date")) == month
    ]


def phase_2_referrals(phase2: dict, month: str) -> list[dict]:
    rows = (phase2.get("current") or []) + (phase2.get("completed") or [])
    return [
        {"merger_id": m["merger_id"], "merger_name": m["merger_name"],
         "referral_date": m["referral_date"]}
        for m in rows
        if sydney_month(m.get("referral_date")) == month
    ]


def phase_2_determinations(phase2: dict, month: str) -> list[dict]:
    return [
        {"merger_id": m["merger_id"], "merger_name": m["merger_name"],
         "determination": m.get("determination"),
         "determination_date": m.get("determination_date")}
        for m in phase2.get("completed") or []
        if sydney_month(m.get("determination_date")) == month
    ]


def _trim_leading_gaps(months: list[str], values: list) -> tuple[list[str], list]:
    """Drop the months before the first one with a figure: the regime began
    in January 2026, so a chart drawn early in its life has nothing to show
    for the months before it, and an empty row reads as a zero."""
    for i, v in enumerate(values):
        if v:
            return months[i:], values[i:]
    return [], []


def chart_series(analysis: dict, chart: str, month: str) -> dict:
    """The bars for one chart: up to CHART_MONTHS months ending at ``month``."""
    if chart not in CHARTS:
        raise ValueError(f"unknown chart {chart!r}; expected one of {', '.join(CHARTS)}")
    months = [shift_month(month, -i) for i in range(CHART_MONTHS - 1, -1, -1)]
    all_time = analysis["current_status"]["all_time"]
    if chart == "filings":
        values = [notifications_filed(analysis, m) for m in months]
    else:
        kind = "notifications" if chart == "turnaround" else "waivers"
        values = [decisions(analysis, kind, m)["median"] for m in months]
    months, values = _trim_leading_gaps(months, values)
    if chart == "turnaround":
        return {
            "id": chart,
            "title": "How long Phase 1 reviews took",
            "caption": "Median business days to a Phase 1 decision, by the month it was decided.",
            "unit": "business days",
            "months": months,
            "values": values,
            "reference": {"label": "all-time median", "value": all_time["notifications"]["median"]},
        }
    if chart == "waiver_turnaround":
        return {
            "id": chart,
            "title": "How long waiver decisions took",
            "caption": "Median business days to a waiver decision, by the month it was decided.",
            "unit": "business days",
            "months": months,
            "values": values,
            "reference": {"label": "all-time median", "value": all_time["waivers"]["median"]},
        }
    return {
        "id": chart,
        "title": "Notifications filed each month",
        "caption": "Merger notifications filed with the ACCC, by filing month.",
        "unit": "notifications",
        "months": months,
        "values": values,
        "reference": {
            "label": f"{len(months)}-month average",
            "value": round(statistics.mean(values), 1) if values else None,
        },
    }


def coming_up(upcoming: dict, phase2: dict, as_at: date) -> dict:
    """What is ahead from ``as_at``: Phase 2 milestones, notices of
    competition concerns and hearings listed one by one, Phase 1 decisions
    due in the next PHASE_1_DUE_DAYS days counted."""
    # Phase 2 proper, plus a public benefit application after it: both keep a
    # matter live past Phase 1, and a determination due on either is news.
    live_phase_2 = {m["merger_id"] for m in phase2.get("current") or []} | {
        m["merger_id"] for m in phase2.get("completed") or [] if m.get("public_benefit_in_progress")
    }
    horizon = as_at + timedelta(days=PHASE_1_DUE_DAYS)
    listed, phase_1_due = [], 0
    for e in upcoming.get("events") or []:
        when = sydney_date(e.get("date"))
        if when is None or when < as_at:
            continue
        is_phase_2 = e["merger_id"] in live_phase_2
        if e["type"] in COMING_UP_TYPES or (e["type"] == "determination_due" and is_phase_2):
            label = COMING_UP_LABELS.get(e["type"]) or e.get("event_type_display") or e["type"]
            if e["type"] == "determination_due" and is_phase_2 and label == "Determination due":
                label = "Phase 2 determination due"
            listed.append({
                "date": when.isoformat(),
                "label": label,
                "merger_id": e["merger_id"],
                "merger_name": e["merger_name"],
            })
        elif e["type"] == "determination_due" and when <= horizon:
            phase_1_due += 1
    listed.sort(key=lambda r: (r["date"], r["merger_name"]))
    return {"as_at": as_at.isoformat(), "events": listed,
            "phase_1_due": phase_1_due, "phase_1_due_days": PHASE_1_DUE_DAYS}


# ---------------------------------------------------------------------------
# Feature
# ---------------------------------------------------------------------------

def choose_feature(features: dict, issue: dict, month: str) -> dict:
    """The issue's own ``feature`` if it names one, else the rotation's pick
    for the month, else none. An unknown id is an error, not a silent skip:
    a typo should fail the build, not send the email without its spotlight."""
    feature_id = issue.get("feature") or features["rotation"].get(month[5:])
    if not feature_id:
        return {}
    if feature_id not in features["features"]:
        known = ", ".join(sorted(features["features"]))
        raise ValueError(f"unknown feature {feature_id!r} for {month}; known: {known}")
    return {k: v for k, v in features["features"][feature_id].items() if not k.startswith("_")}


# ---------------------------------------------------------------------------
# Issue
# ---------------------------------------------------------------------------

def _change(now, before) -> int | None:
    if now is None or before is None:
        return None
    return now - before


def build_issue(inputs: dict, content: dict, features: dict, month: str, as_at: date) -> dict:
    """Everything the sender needs for ``month``'s issue."""
    analysis, mergers, phase2 = inputs["analysis"], inputs["mergers"], inputs["phase2"]
    prev = shift_month(month, -1)
    issue = content.get(month, {})

    filed, filed_prev = notifications_filed(analysis, month), notifications_filed(analysis, prev)
    p1, p1_prev = decisions(analysis, "notifications", month), decisions(analysis, "notifications", prev)
    wv, wv_prev = decisions(analysis, "waivers", month), decisions(analysis, "waivers", prev)
    referrals = phase_2_referrals(phase2, month)
    referrals_prev = phase_2_referrals(phase2, prev)
    declined = waivers_declined(mergers, month)

    chart_id = issue.get("chart") or DEFAULT_CHART
    ytd = year_to_date(inputs, month)

    built = {
        "month": month,
        "label": month_label(month),
        "month_name": month_name(month),
        "previous_month_name": month_name(prev),
        "generated_at": datetime.now(SYDNEY).isoformat(timespec="seconds"),
        "as_at": as_at.isoformat(),
        "subject": issue.get("subject"),
        "preheader": issue.get("preheader"),
        "glance": {
            "notifications_filed": {"value": filed, "change": _change(filed, filed_prev)},
            "phase_1_decided": {
                "count": p1["count"], "median": p1["median"],
                "median_change": _change(p1["median"], p1_prev["median"]),
            },
            "waivers_decided": {
                "count": wv["count"], "change": _change(wv["count"], wv_prev["count"]),
                "median": wv["median"], "declined": len(declined),
            },
            "phase_2_referrals": {"value": len(referrals), "change": _change(len(referrals), len(referrals_prev))},
            "open_at_month_end": open_at_month_end(analysis, month),
            "live_phase_2": len(phase2.get("current") or []),
            "all_time_phase_1_median": analysis["current_status"]["all_time"]["notifications"]["median"],
        },
        "year_to_date": ytd,
        "highlights": {
            "phase_2_referrals": referrals,
            "phase_2_determinations": phase_2_determinations(phase2, month),
            "waivers_declined": declined,
        },
        "takeaways": issue.get("takeaways") or [],
        "story": issue.get("story"),
        "chart": chart_series(analysis, chart_id, month),
        "coming_up": coming_up(inputs["upcoming"], phase2, as_at),
        "feature": choose_feature(features, issue, month),
        "did_you_know": issue.get("did_you_know"),
    }
    built["findings"] = findings(built, analysis, month)
    return built


def year_to_date(inputs: dict, month: str) -> dict:
    """The calendar year so far, to the end of ``month``: the stock take a
    partner asks for, where the month's own figures are the change."""
    analysis, phase2, mergers = inputs["analysis"], inputs["phase2"], inputs["mergers"]
    months = [f"{month[:4]}-{m:02d}" for m in range(1, int(month[5:]) + 1)]
    filed = sum(notifications_filed(analysis, m) for m in months)
    phase_1_decided = sum(decisions(analysis, "notifications", m)["count"] for m in months)
    waivers_decided = sum(decisions(analysis, "waivers", m)["count"] for m in months)
    referred = sum(len(phase_2_referrals(phase2, m)) for m in months)
    declined = sum(len(waivers_declined(mergers, m)) for m in months)
    return {
        "year": month[:4],
        "notifications_filed": filed,
        "phase_1_decided": phase_1_decided,
        "phase_2_referrals": referred,
        "waivers_decided": waivers_decided,
        "waivers_declined": declined,
        "waiver_decline_rate": round(declined / waivers_decided, 3) if waivers_decided else None,
    }


def _signed(n: float, unit: str) -> str:
    n = round(n, 1)
    n = int(n) if n == int(n) else n
    return f"{abs(n)} {unit}{'' if abs(n) == 1 else 's'}"


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%" if x >= 0.1 else f"{x * 100:.1f}%"


def findings(issue: dict, analysis: dict, month: str) -> list[str]:
    """Plain sentences on what moved, built from the figures. They stand in
    for hand-written takeaways and are never sent beside them."""
    g, y = issue["glance"], issue["year_to_date"]
    name, prev = issue["month_name"], issue["previous_month_name"]
    out = []

    filed = g["notifications_filed"]
    chart = chart_series(analysis, "filings", month)
    avg = chart["reference"]["value"]
    sentence = f"{filed['value']} notifications were filed in {name}"
    if filed["change"]:
        sentence = (
            f"{filed['value']} notifications were filed in {name}, "
            f"{abs(filed['change'])} {'fewer' if filed['change'] < 0 else 'more'} than in {prev}"
        )
    if avg:
        sentence += f" (the {chart['reference']['label']} is {avg:g})"
    out.append(sentence + ".")

    p1 = g["phase_1_decided"]
    if p1["median"] is not None:
        base = g["all_time_phase_1_median"]
        diff = p1["median"] - base
        pace = (
            "in line with the all-time median" if diff == 0
            else f"{_signed(diff, 'day')} {'slower' if diff > 0 else 'faster'} than the all-time median of {base:g}"
        )
        out.append(
            f"Phase 1 reviews decided in {name} took a median {p1['median']:g} business days, {pace}."
        )

    referrals = issue["highlights"]["phase_2_referrals"]
    if referrals:
        names = ", ".join(r["merger_name"] for r in referrals)
        out.append(f"{len(referrals)} {'matter was' if len(referrals) == 1 else 'matters were'} referred to Phase 2: {names}.")
    else:
        out.append(
            f"No matter was referred to Phase 2 in {name}. There have been {y['phase_2_referrals']} "
            f"referrals this year, against {y['notifications_filed']} notifications filed."
        )

    wv = g["waivers_decided"]
    if wv["count"]:
        line = f"The ACCC decided {wv['count']} waiver applications and declined {wv['declined']}"
        if y["waiver_decline_rate"] is not None:
            line += f"; it has declined {_pct(y['waiver_decline_rate'])} of waivers this year"
        out.append(line + ".")
    return out


def issue_path(month: str, issue_dir: Path = ISSUE_DIR) -> Path:
    return issue_dir / f"issue-{month}.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--month", help="YYYY-MM to build (default: the last full month, Sydney time)")
    args = parser.parse_args(argv)

    today = datetime.now(SYDNEY).date()
    month = args.month or previous_month(today)
    try:
        datetime.strptime(month, "%Y-%m")
    except ValueError:
        print(f"ERROR: --month must be YYYY-MM, got {month!r}", file=sys.stderr)
        return 1

    issue = build_issue(load_inputs(), load_content(), load_features(), month, today)
    path = issue_path(month)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(issue, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    g = issue["glance"]
    print(f"Monthly email issue for {issue['label']}: {path.relative_to(REPO_ROOT)}")
    print(f"  Notifications filed : {g['notifications_filed']['value']}")
    print(f"  Phase 1 decided     : {g['phase_1_decided']['count']} (median {g['phase_1_decided']['median']} BD)")
    print(f"  Waivers decided     : {g['waivers_decided']['count']} ({g['waivers_decided']['declined']} declined)")
    print(f"  Phase 2 referrals   : {g['phase_2_referrals']['value']}")
    print(f"  Story               : {'yes' if issue['story'] else 'none (generated lede only)'}")
    print(f"  Chart               : {issue['chart']['id']}")
    print(f"  Feature             : {issue['feature'].get('id', 'none')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
