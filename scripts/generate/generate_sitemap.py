#!/usr/bin/env python3
"""
Generate sitemap.xml for mergers.fyi.

Lists every merger detail page plus the static SPA routes, for search
engine crawlers.

Sitemap policy — mergers: unlike the weekly digest and RSS feed — which
exclude suspended assessments via :func:`merger_filters.filter_active` —
this generator does NOT apply any filter to merger pages. The detail page
``/mergers/<id>`` is publicly served for every merger, including waivers
*and* suspended mergers, and removing those URLs from the sitemap would
hurt discoverability without affecting what the site actually renders.

Sitemap policy — parties and industries: these ARE filtered, because the
pipeline generates a page for every party appearance and every ANZSIC node
whether or not there is anything on it. Listing all of them spends crawl
budget on ~1,800 single-merger shelf companies and ~290 empty ANZSIC nodes
at the expense of the merger pages that matter. Included are:

* every hand-declared canonical party group in ``related_parties.json``
  (curated, so notable by definition, even at one merger); plus
* every synthesised party with two or more mergers — repeat acquirers that
  simply have not been grouped by hand yet, and the exact candidates
  ``detect_related_parties.py`` surfaces for grouping; plus
* every ANZSIC node with at least one merger somewhere in its subtree.

Excluded pages are still built, prerendered with their own title/canonical
by ``frontend/prerender.js``, linked from merger detail
pages and served normally — they are simply not advertised for crawling.
They are deliberately NOT ``noindex``: each is a factually distinct record
and can still answer a long-tail "was <company> acquired" query.

Sitemap policy — static pages: the data-driven routes are dated by the data,
not the wall clock: the newest ``page_modified_datetime`` across every merger
(:func:`data_lastmod`). What they show can drift day to day on unchanged data
(a 14-day window sliding, an ``as_at`` moving), but that is not new content,
and dating them today made every run rewrite ``sitemap.xml`` — and so deploy
the site — even when nothing on the register had moved. The same date stands
in for any page or merger without a timestamp of its own, so the sitemap is
byte-identical across runs on unchanged data. Hand-edited pages
(commentary, author, privacy, copyright) instead carry a pinned date from
``sitemap_lastmod.json``, moved by the git pre-commit hook when one of their
source files changes — see ``scripts/generate/sitemap_lastmod.py``.

Sitemap policy — quarterly reports: each quarter is its own page,
``/quarterly/26Q3``, and only those are listed. ``/quarterly`` itself shows the
latest quarter but declares that quarter's URL as its canonical, so listing it
would advertise a URL that points elsewhere. The latest quarter gets the
highest priority, which is what steers a crawler to the newest report; a past
quarter is dated the day after it ended, when it was first published, since
it changes little once complete.

Output: frontend/public/sitemap.xml
"""

import json
from datetime import date, datetime, timedelta, timezone
from xml.sax.saxutils import escape

from scripts.merger_filters import load_mergers
from scripts.slug import industry_path, merger_path, party_path
from scripts.generate.static_data import anzsic
from scripts.generate.sitemap_lastmod import pinned_lastmods
from scripts.generate.static_data.loaders import load_related_parties
from scripts.generate.static_data.outputs.parties import build_party_pages
from scripts.paths import REPO_ROOT


BASE_URL = "https://mergers.fyi"
SITEMAP_OUT = REPO_ROOT / "frontend" / "public" / "sitemap.xml"
QUARTERLY_JSON = REPO_ROOT / "frontend" / "public" / "data" / "quarterly.json"

TODAY = datetime.now(timezone.utc).strftime("%Y-%m-%d")

STATIC_PAGES = [
    {"path": "/",            "changefreq": "daily",   "priority": "1.0"},
    {"path": "/mergers",     "changefreq": "daily",   "priority": "0.9"},
    {"path": "/industries",  "changefreq": "weekly",  "priority": "0.8"},
    {"path": "/parties",     "changefreq": "weekly",  "priority": "0.8"},
    {"path": "/stats",       "changefreq": "weekly",  "priority": "0.7"},
    {"path": "/phase-2",     "changefreq": "daily",   "priority": "0.7"},
    {"path": "/refiled-notifications", "changefreq": "daily", "priority": "0.6"},
    {"path": "/current-status", "changefreq": "daily", "priority": "0.7"},
    {"path": "/commentary",  "changefreq": "weekly",  "priority": "0.7"},
    {"path": "/digest",      "changefreq": "weekly",  "priority": "0.7"},
    # The year in review. Regenerated with the data until the year ends, then
    # fixed, which is what "monthly" is standing in for.
    {"path": "/merged",      "changefreq": "monthly", "priority": "0.6"},
    {"path": "/nick-twort",  "changefreq": "monthly", "priority": "0.8"},
    {"path": "/privacy",     "changefreq": "monthly", "priority": "0.8"},
    {"path": "/copyright",   "changefreq": "monthly", "priority": "0.5"},
    {"path": "/faq",         "changefreq": "monthly", "priority": "0.5"},
]

STATIC_COMMENTS = {
    "/":            "Homepage / Dashboard",
    "/mergers":     "All Mergers Page",
    "/industries":  "Industries Page",
    "/parties":     "Parties Page",
    "/stats":       "Statistics Page",
    "/phase-2":     "Phase 2 Tracker Page",
    "/refiled-notifications": "Refiled Notifications Page",
    "/current-status": "Current Status Page",
    "/commentary":  "Commentary Page",
    "/digest":      "Digest Page",
    "/merged":      "Australia Merged: the year in review",
    "/nick-twort":  "About / Author Page",
    "/privacy":     "Privacy Policy",
    "/copyright":   "Copyright and Licensing",
    "/faq":         "Questions",
}


def lastmod_for(merger, fallback=TODAY):
    return _format_lastmod(merger.get("page_modified_datetime", ""), fallback)


def _parse_datetime(raw):
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


def _format_lastmod(raw, fallback=TODAY):
    if not raw:
        return fallback
    dt = _parse_datetime(raw)
    if dt is not None:
        return dt.strftime("%Y-%m-%d")
    return raw[:10] if len(raw) >= 10 else fallback


def data_lastmod(mergers):
    """The date of the newest ``page_modified_datetime`` across ``mergers``.

    Dates the data-driven static routes and stands in for any page without a
    timestamp of its own, so the sitemap only changes when the data does. The
    newest timestamp is chosen by instant, not string order (the register mixes
    offsets), and formatted in its own offset as :func:`_format_lastmod` does.
    Falls back to today only when no merger carries a parseable timestamp.
    """
    newest = None
    for merger in mergers:
        dt = _parse_datetime(merger.get("page_modified_datetime") or "")
        if dt is None:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if newest is None or dt > newest:
            newest = dt
    return newest.strftime("%Y-%m-%d") if newest else TODAY


def industry_lastmods(mergers):
    """Return ``{anzsic_code: latest_page_modified_datetime}`` for every node.

    A page exists for every ANZSIC node (division → class). A merger's modified
    time rolls up to its node *and* that node's ancestors, so a parent page's
    lastmod reflects the most recent activity anywhere in its subtree. Nodes
    with no merger activity are omitted here and fall back to
    :func:`data_lastmod`.
    """
    latest = {}

    def bump(code, raw):
        if raw and (code not in latest or raw > latest[code]):
            latest[code] = raw

    for merger in mergers:
        raw = merger.get("page_modified_datetime", "")
        for entry in merger.get("anzsic_codes", []) or []:
            code = entry.get("code")
            if not code:
                continue
            bump(code, raw)
            for ancestor in anzsic.ancestors(code):
                bump(ancestor.code, raw)
    return latest


def industry_codes_with_mergers(mergers):
    """Return the set of ANZSIC codes with at least one merger in their subtree.

    A merger counts towards every code it is tagged with *and* all of that
    code's ancestors, so a division is included whenever anything beneath it
    has activity. Deliberately independent of ``page_modified_datetime`` (which
    :func:`industry_lastmods` keys on) so an industry with mergers but no
    timestamps is still listed.
    """
    codes = set()
    for merger in mergers:
        for entry in merger.get("anzsic_codes", []) or []:
            code = entry.get("code")
            if not code:
                continue
            codes.add(code)
            codes.update(ancestor.code for ancestor in anzsic.ancestors(code))
    return codes


def group_merger_count(group):
    """Distinct mergers on a party page, counted across all three roles."""
    return len({
        merger_id
        for role_mergers in group["mergers_by_role"].values()
        for merger_id in role_mergers
    })


def sitemap_party_groups(party_groups, related_parties):
    """Filter party pages down to the ones worth advertising for crawling.

    Keeps hand-declared canonical groups plus any synthesised group with two
    or more mergers — see the module docstring for the reasoning.
    """
    canonical_ids = {g.get("id") for g in related_parties if g.get("id")}
    return [
        g for g in party_groups
        if g["id"] in canonical_ids or group_merger_count(g) >= 2
    ]


def party_lastmods(party_groups):
    """Return ``{party_id: latest_page_modified_datetime}`` across each group's mergers."""
    latest = {}
    for group in party_groups:
        raw_values = [
            m.get("page_modified_datetime", "")
            for role_mergers in group["mergers_by_role"].values()
            for m in role_mergers.values()
        ]
        raw_values = [r for r in raw_values if r]
        if raw_values:
            latest[group["id"]] = max(raw_values)
    return latest


def url_entry(loc, lastmod, changefreq, priority):
    return (
        f"  <url>\n"
        f"    <loc>{loc}</loc>\n"
        f"    <lastmod>{lastmod}</lastmod>\n"
        f"    <changefreq>{changefreq}</changefreq>\n"
        f"    <priority>{priority}</priority>\n"
        f"  </url>"
    )


def load_quarters(path=QUARTERLY_JSON) -> list[dict]:
    """The published quarters, oldest first; none if quarterly.json is absent."""
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("quarters", [])
    except (OSError, ValueError, AttributeError):
        return []


def quarterly_entries(quarters: list[dict]) -> list[str]:
    """One entry per quarter page, the latest weighted highest (see policy above)."""
    entries = []
    for index, quarter in enumerate(quarters):
        latest = index == len(quarters) - 1
        published = date.fromisoformat(quarter["end"]) + timedelta(days=1)
        entries.append(url_entry(
            loc=escape(f"{BASE_URL}/quarterly/{quarter['url_key']}"),
            lastmod=published.isoformat(),
            changefreq="monthly" if latest else "yearly",
            priority="0.8" if latest else "0.5",
        ))
    return entries


def generate_sitemap(mergers, party_groups, related_parties, quarters=None):
    listed_party_groups = sitemap_party_groups(party_groups, related_parties)
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]

    # Hand-edited pages keep the date they were last edited (bumped by the
    # pre-commit hook); data-driven pages are dated by the newest data.
    data_date = data_lastmod(mergers)
    pinned = pinned_lastmods()
    for page in STATIC_PAGES:
        comment = STATIC_COMMENTS.get(page["path"])
        if comment:
            lines.append(f"  <!-- {comment} -->")
        lines.append(url_entry(
            loc=escape(f"{BASE_URL}{page['path']}"),
            lastmod=pinned.get(page["path"], data_date),
            changefreq=page["changefreq"],
            priority=page["priority"],
        ))
        lines.append("")

    if quarters:
        lines.append("  <!-- Quarterly Reports (one page per quarter, latest first in priority) -->")
        lines.extend(quarterly_entries(quarters))
        lines.append("")

    lines.append("  <!-- Industry Detail Pages (ANZSIC nodes with merger activity) -->")
    industry_latest = industry_lastmods(mergers)
    # Only nodes with mergers in their subtree; empty nodes are built and
    # served, just not advertised. Tagged codes outside the known tree are
    # included by the same rule.
    all_codes = industry_codes_with_mergers(mergers)
    for code in sorted(all_codes):
        raw = industry_latest.get(code)
        # Append the readable slug derived from the ANZSIC name, matching what
        # the SPA renders and links to. Codes tagged outside the known tree have
        # no node (and so no name) and fall back to the bare /industries/{code}.
        node = anzsic.get(code)
        path = industry_path(code, node.name if node else "")
        lines.append(url_entry(
            loc=escape(f"{BASE_URL}{path}"),
            lastmod=_format_lastmod(raw, data_date) if raw else data_date,
            changefreq="weekly",
            priority="0.5",
        ))
    lines.append("")

    lines.append("  <!-- Party Pages (canonical groups + repeat parties) -->")
    party_latest = party_lastmods(party_groups)
    for group in sorted(listed_party_groups, key=lambda g: g["id"]):
        path = party_path(group["id"], group["canonical_name"])
        raw = party_latest.get(group["id"])
        lines.append(url_entry(
            loc=escape(f"{BASE_URL}{path}"),
            lastmod=_format_lastmod(raw, data_date) if raw else data_date,
            changefreq="weekly",
            priority="0.5",
        ))
    lines.append("")

    lines.append("  <!-- Individual Merger Detail Pages -->")
    for merger in mergers:
        merger_id = merger.get("merger_id")
        if not merger_id:
            continue
        path = merger_path(merger_id, merger.get("merger_name", ""))
        lines.append(url_entry(
            loc=escape(f"{BASE_URL}{path}"),
            lastmod=lastmod_for(merger, data_date),
            changefreq="weekly",
            priority="0.6",
        ))

    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def main():
    mergers = load_mergers()
    related_parties = load_related_parties()
    party_groups = build_party_pages(mergers, related_parties)
    quarters = load_quarters()
    sitemap = generate_sitemap(mergers, party_groups, related_parties, quarters)
    SITEMAP_OUT.write_text(sitemap, encoding="utf-8")
    industry_count = len(industry_codes_with_mergers(mergers))
    listed_parties = len(sitemap_party_groups(party_groups, related_parties))
    print(
        f"Wrote sitemap with {len(STATIC_PAGES)} static pages, "
        f"{len(quarters)} quarterly reports, "
        f"{industry_count} industry pages, "
        f"{listed_parties} of {len(party_groups)} party pages "
        f"and {len(mergers)} merger pages -> {SITEMAP_OUT}"
    )


if __name__ == "__main__":
    main()
