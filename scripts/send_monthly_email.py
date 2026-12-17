#!/usr/bin/env python3
"""Render, and optionally send, one issue of the mergers.fyi monthly email.

The issue is built first by ``scripts/generate/generate_monthly_email.py``
(``data/monthly-email/issue-YYYY-MM.json``); this module only draws it. It
borrows the weekly digest's palette, masthead, section heads, promo card and
Resend calls from ``scripts/send_weekly_email.py``, so the two emails look like
one publication, and keeps to the same Outlook-safe table layout.

The monthly is the stock take for the reader who doesn't want the deal list:
it leads with the month in brief, then the few figures behind it, one story,
one chart, the dates ahead and one feature of the site.

Usage (from the repo root)::

    DRY_RUN=true python -m scripts.send_monthly_email --month 2026-11

Environment variables:
    DRY_RUN                        'true' writes the HTML to /tmp/monthly_email_preview.html
                                   (or OUTPUT, if set) and prints the text version; nothing is sent
    OUTPUT                         Where a dry run writes the HTML
    AUDIENCE                       'production' (default) or 'test'
    RESEND_API_KEY                 Required unless DRY_RUN
    RESEND_AUDIENCE_ID             The weekly digest's segment (production)
    RESEND_TEST_AUDIENCE_ID        The test segment (AUDIENCE=test)
    RESEND_MONTHLY_TOPIC_ID        The "Monthly insights" Resend Topic every send is
                                   scoped to. Required unless DRY_RUN

The monthly goes to the weekly's own segment, scoped to the "Monthly
insights" Resend Topic (RESEND_MONTHLY_TOPIC_ID): only the contacts subscribed to
that topic receive it, and Resend's unsubscribe page lists the topic, so a
reader can drop the monthly without dropping the weekly. Who gets the monthly is decided by the topic's
subscriptions, not by a separate list. The topic was created with an opt-out
default, so a contact receives it only once subscribed to it. Test sends are
scoped to the same topic, so a test proves the scoping too: a test contact
must be subscribed to receive one.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date
from html import escape as esc
from pathlib import Path

from scripts.generate.generate_monthly_email import issue_path, previous_month, SYDNEY
from scripts.send_weekly_email import (
    BODY_TEXT,
    FONT,
    FOOTER_DOT,
    FOOTER_MUTED,
    FOOTER_TEXT,
    FULL_TABLE,
    GREEN,
    INK,
    LINE,
    MUTED,
    PAGE_BG,
    SITE_BASE,
    TABLE,
    TILE_BG,
    WORDMARK_DOT,
    COLORS,
    _eyebrow,
    _wordmark,
    build_promo,
    create_broadcast,
    pluralise,
    require_broadcast_topic,
    require_topic,
    section_head,
    send_broadcast,
    strip_markdown,
)

PREVIEW_PATH = Path("/tmp/monthly_email_preview.html")

#: The bar for the issue's own month, and the bars for the months before it.
BAR_CURRENT = GREEN
BAR_OTHER = "#C9D8CF"


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def site_url(href: str) -> str:
    """A markdown link target: a path on the site, or an absolute URL."""
    return f"{SITE_BASE}{href}" if href.startswith("/") else href


_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITALIC = re.compile(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)")


def inline_markdown(text: str, link_color: str = GREEN) -> str:
    """The little markdown the hand-written parts use (**bold**, *italic*,
    [links](/path)) as email-safe HTML. Everything else is escaped."""
    out, last = [], 0
    for m in _LINK.finditer(text):
        out.append(_emphasis(esc(text[last:m.start()])))
        href = esc(site_url(m.group(2)), quote=True)
        out.append(
            f'<a href="{href}" style="color:{link_color};text-decoration:underline;">'
            f"{_emphasis(esc(m.group(1)))}</a>"
        )
        last = m.end()
    out.append(_emphasis(esc(text[last:])))
    return "".join(out)


def _emphasis(html: str) -> str:
    html = _BOLD.sub(lambda m: f'<strong style="color:{INK};">{m.group(1)}</strong>', html)
    return _ITALIC.sub(lambda m: f"<em>{m.group(1)}</em>", html)


def plain(text: str) -> str:
    """Markdown flattened for the text version, links kept as 'label (url)'."""
    text = _LINK.sub(lambda m: f"{m.group(1)} ({site_url(m.group(2))})", text)
    return strip_markdown(text)


def number(n) -> str:
    """19.0 -> '19', 18.5 -> '18.5', None -> '–'."""
    if n is None:
        return "–"
    return f"{n:g}" if isinstance(n, float) else str(n)


def short_month(month: str) -> str:
    """'2026-11' -> 'Nov 26'."""
    from datetime import datetime
    return datetime.strptime(month, "%Y-%m").strftime("%b %y")


def long_date(iso: str) -> str:
    """'2027-01-27' -> '27 Jan 2027'."""
    d = date.fromisoformat(iso[:10])
    return f"{d.day} {d.strftime('%b %Y')}"


def change_note(change, before: str, unit_more: str = "more", unit_fewer: str = "fewer") -> str:
    if change is None:
        return ""
    if change == 0:
        return f"same as {before}"
    word = unit_more if change > 0 else unit_fewer
    return f"{number(abs(change))} {word} than {before}"


# ---------------------------------------------------------------------------
# Subject and preheader
# ---------------------------------------------------------------------------

def takeaways(issue: dict) -> list[str]:
    """The hand-written takeaways, or the generated findings without them."""
    return issue.get("takeaways") or issue.get("findings") or []


def build_subject(issue: dict) -> str:
    if issue.get("subject"):
        return issue["subject"]
    g = issue["glance"]
    bits = [f"{g['notifications_filed']['value']} notified"]
    if g["phase_1_decided"]["median"] is not None:
        bits.append(f"Phase 1 in {number(g['phase_1_decided']['median'])} business days")
    referred = g["phase_2_referrals"]["value"]
    if referred:
        bits.append(f"{referred} to Phase 2")
    return f"Australian mergers in {issue['label']}: {', '.join(bits)}"


def build_preheader(issue: dict) -> str:
    if issue.get("preheader"):
        return issue["preheader"]
    points = takeaways(issue)
    return plain(points[0]) if points else f"The month in Australian mergers, {issue['label']}."


# ---------------------------------------------------------------------------
# HTML sections
# ---------------------------------------------------------------------------

def build_brief(issue: dict) -> str:
    """'The month in brief': the three or four points a partner reads."""
    rows = []
    for point in takeaways(issue):
        rows.append(
            "<tr>"
            f'<td width="18" valign="top" style="padding:6px 0;font-size:16px;line-height:24px;color:{GREEN};font-weight:700;">&bull;</td>'
            f'<td valign="top" style="padding:6px 0;font-size:16px;line-height:24px;color:{BODY_TEXT};">{inline_markdown(point)}</td>'
            "</tr>"
        )
    if not rows:
        return ""
    return _eyebrow("The month in brief") + f"<table {FULL_TABLE}>{''.join(rows)}</table>"


def _tile(value: str, label: str, note: str, color: dict, href: str) -> str:
    return (
        f'<td width="23.5%" valign="top" bgcolor="{TILE_BG}" style="background-color:{TILE_BG};'
        f'border-top:3px solid {color["border"]};padding:0;mso-padding-alt:12px 12px;">'
        f'<a href="{href}" class="tile" style="display:block;padding:12px 12px;text-decoration:none;">'
        f'<span class="tile-n" style="font-size:28px;line-height:32px;font-weight:700;color:{INK};">{value}</span><br>'
        f'<span style="font-size:12px;line-height:16px;color:{INK};font-weight:600;">{label}</span><br>'
        f'<span style="font-size:12px;line-height:16px;color:{MUTED};">{note or "&nbsp;"}</span>'
        "</a></td>"
    )


def build_glance(issue: dict) -> str:
    """Four figures for the month, each with its change, and the year so far."""
    g, prev = issue["glance"], issue["previous_month_name"]
    filed, p1, wv, p2 = (
        g["notifications_filed"], g["phase_1_decided"], g["waivers_decided"], g["phase_2_referrals"],
    )
    gap = '<td width="2%" style="font-size:1px;line-height:1px;">&nbsp;</td>'
    tiles = gap.join([
        _tile(number(filed["value"]), "Notifications filed",
              change_note(filed["change"], prev), COLORS["new_merger"], f"{SITE_BASE}/analysis"),
        _tile(number(p1["median"]), "Phase 1 median, days",
              f"{p1['count']} decided", COLORS["phase_1"], f"{SITE_BASE}/current-status"),
        _tile(number(wv["count"]), "Waivers decided",
              f"{wv['declined']} declined", COLORS["cleared"], f"{SITE_BASE}/current-status"),
        _tile(number(p2["value"]), "Referred to Phase 2",
              f"{g['live_phase_2']} in Phase 2 now", COLORS["phase_2"], f"{SITE_BASE}/phase-2"),
    ])
    y = issue.get("year_to_date") or {}
    ytd = ""
    if y:
        rate = y.get("waiver_decline_rate")
        declined = f" ({rate * 100:.1f}%)" if rate is not None else ""
        ytd = (
            f'<div style="font-size:13px;line-height:20px;color:{MUTED};padding-top:12px;">'
            f'<strong style="color:{INK};">{esc(y["year"])} so far:</strong> '
            f'{y["notifications_filed"]} notifications filed, {y["phase_2_referrals"]} referred to Phase 2, '
            f'{y["waivers_decided"]} waivers decided and {y["waivers_declined"]} declined{declined}.'
            f"{_open_note(g)}</div>"
        )
    return _eyebrow(f"{issue['month_name']} at a glance") + f'<table {FULL_TABLE}><tr>{tiles}</tr></table>' + ytd


def _open_note(g: dict) -> str:
    n = g.get("open_at_month_end")
    if n is None:
        return ""
    return f" {n} {pluralise(n, 'notification was', 'notifications were')} still open at month end."


def build_story(issue: dict) -> str:
    story = issue.get("story")
    if not story:
        return ""
    paragraphs = "".join(
        f'<div style="font-size:16px;line-height:26px;color:{BODY_TEXT};padding-top:14px;">{inline_markdown(p)}</div>'
        for p in story.get("body") or []
    )
    byline = (
        f'<div style="font-size:13px;line-height:18px;color:{MUTED};padding-top:14px;">{esc(story["author"])}</div>'
        if story.get("author") else ""
    )
    return (
        f"<table {FULL_TABLE}>{section_head('In focus', GREEN)}</table>"
        f'<div style="font-size:20px;line-height:27px;font-weight:700;color:{INK};padding-top:18px;">'
        f"{inline_markdown(story['title'])}</div>{paragraphs}{byline}"
    )


def build_chart(issue: dict) -> str:
    """A bar chart drawn as table cells, so every client draws it, Outlook
    included, and there is no image to host or to be blocked."""
    chart = issue.get("chart")
    if not chart:
        return ""
    values = [v for v in chart["values"] if v is not None]
    top = max(values + [chart["reference"]["value"] or 0]) if values else 0
    rows = []
    for month, value in zip(chart["months"], chart["values"]):
        current = month == issue["month"]
        width = round(100 * value / top) if value and top else 0
        bar = (
            f'<table width="{max(width, 1)}%" {TABLE}><tr><td height="14" bgcolor="{BAR_CURRENT if current else BAR_OTHER}" '
            f'style="background-color:{BAR_CURRENT if current else BAR_OTHER};font-size:1px;line-height:14px;">&nbsp;</td></tr></table>'
            if width else "&nbsp;"
        )
        weight = f"font-weight:700;color:{INK};" if current else f"color:{MUTED};"
        rows.append(
            "<tr>"
            f'<td width="56" style="padding:3px 8px 3px 0;font-size:12px;line-height:16px;white-space:nowrap;{weight}">{esc(short_month(month))}</td>'
            f'<td style="padding:3px 0;">{bar}</td>'
            f'<td width="40" align="right" style="padding:3px 0 3px 8px;font-size:12px;line-height:16px;{weight}">{number(value)}</td>'
            "</tr>"
        )
    ref = chart.get("reference") or {}
    ref_line = (
        f" The {esc(ref['label'])} is {number(ref['value'])}." if ref.get("value") is not None else ""
    )
    return (
        f"<table {FULL_TABLE}>{section_head(chart['title'], GREEN)}</table>"
        f'<div style="font-size:13px;line-height:20px;color:{MUTED};padding:12px 0 10px;">{esc(chart["caption"])}{ref_line}</div>'
        f'<table {FULL_TABLE}>{"".join(rows)}</table>'
    )


def build_coming_up(issue: dict) -> str:
    up = issue.get("coming_up") or {}
    events = up.get("events") or []
    rows = []
    for i, e in enumerate(events):
        divider = "" if i == len(events) - 1 else f"border-bottom:1px solid {LINE};"
        href = esc(f"{SITE_BASE}/mergers/{e['merger_id']}", quote=True)
        rows.append(
            "<tr>"
            f'<td width="96" valign="top" style="padding:12px 12px 12px 0;{divider}font-size:13px;line-height:20px;color:{INK};font-weight:700;white-space:nowrap;">{long_date(e["date"])}</td>'
            f'<td valign="top" style="padding:12px 0;{divider}font-size:14px;line-height:20px;">'
            f'<a href="{href}" style="color:{INK};text-decoration:none;font-weight:600;">{esc(e["merger_name"])}</a><br>'
            f'<span style="font-size:13px;color:{MUTED};">{esc(e["label"])}</span></td>'
            "</tr>"
        )
    due = up.get("phase_1_due") or 0
    tail = (
        f'<div style="font-size:13px;line-height:20px;color:{MUTED};padding-top:12px;">'
        f"{due} Phase 1 {pluralise(due, 'decision is', 'decisions are')} due in the next "
        f"{up.get('phase_1_due_days', 31)} days. "
        f'<a href="{SITE_BASE}" style="color:{GREEN};text-decoration:underline;">See them all on the dashboard</a>.</div>'
        if due else ""
    )
    if not rows and not tail:
        return ""
    return f"<table {FULL_TABLE}>{section_head('Coming up', GREEN)}{''.join(rows)}</table>{tail}"


def build_feature(issue: dict) -> str:
    feature = issue.get("feature")
    if not feature:
        return ""
    return build_promo({"eyebrow": "On the site", **feature})


def build_did_you_know(issue: dict) -> str:
    fact = issue.get("did_you_know")
    if not fact:
        return ""
    return (
        f'<div style="font-size:14px;line-height:22px;color:{BODY_TEXT};padding-top:28px;">'
        f'<strong style="color:{INK};">Did you know?</strong> {inline_markdown(fact)}</div>'
    )


def build_html_email(issue: dict) -> str:
    white = 'bgcolor="#ffffff" style="background-color:#ffffff;'
    gutter = "padding-left:40px;padding-right:40px;"
    unsub_var = "{{{RESEND_UNSUBSCRIBE_URL}}}"
    label = esc(issue["label"])
    body = "".join(
        part for part in (
            build_story(issue), build_chart(issue), build_coming_up(issue),
        ) if part
    )
    return f"""<!DOCTYPE html>
<html lang="en" xmlns="http://www.w3.org/1999/xhtml" xmlns:o="urn:schemas-microsoft-com:office:office">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta http-equiv="X-UA-Compatible" content="IE=edge">
  <meta name="x-apple-disable-message-reformatting">
  <!--[if mso]>
  <noscript>
    <xml>
      <o:OfficeDocumentSettings>
        <o:PixelsPerInch>96</o:PixelsPerInch>
      </o:OfficeDocumentSettings>
    </xml>
  </noscript>
  <style>table {{border-collapse:collapse;}} td {{font-family:'Segoe UI',Arial,sans-serif;}}</style>
  <![endif]-->
  <style>
    body, table, td, div, p, a, span {{font-family:'Segoe UI',Arial,Helvetica,sans-serif;}}
    @media only screen and (max-width:620px) {{
      .gutter {{padding-left:20px !important;padding-right:20px !important;}}
      .headline {{font-size:28px !important;line-height:34px !important;}}
      a.tile {{padding:10px 6px !important;}}
      .tile-n {{font-size:22px !important;line-height:26px !important;}}
      .promo-art {{display:none !important;width:0 !important;}}
    }}
  </style>
  <title>The month in Australian mergers, {label} | mergers.fyi</title>
</head>
<body style="margin:0;padding:0;background-color:{PAGE_BG};font-family:{FONT};">

<div style="display:none;font-size:1px;line-height:1px;max-height:0;max-width:0;opacity:0;overflow:hidden;mso-hide:all;">
  {esc(build_preheader(issue))}
</div>

<table {FULL_TABLE} bgcolor="{PAGE_BG}" style="background-color:{PAGE_BG};">
  <tr>
    <td align="center" style="padding:28px 12px 48px;">
      <!--[if mso]><table width="640" align="center" {TABLE}><tr><td><![endif]-->
      <table {FULL_TABLE} style="width:100%;max-width:640px;">

        <tr>
          <td bgcolor="{GREEN}" height="6" style="background-color:{GREEN};font-size:1px;line-height:6px;">&nbsp;</td>
        </tr>

        <!-- MASTHEAD -->
        <tr>
          <td class="gutter" {white}{gutter}padding-top:28px;font-family:{FONT};">
            <table {FULL_TABLE}>
              <tr>
                <td valign="middle"><a href="{SITE_BASE}" style="text-decoration:none;">{_wordmark(WORDMARK_DOT, 17, GREEN)}</a></td>
                <td align="right" valign="middle" style="font-size:13px;color:{MUTED};">Monthly&nbsp;&nbsp;&middot;&nbsp;&nbsp;{label}</td>
              </tr>
            </table>
          </td>
        </tr>

        <!-- HEADLINE + BRIEF -->
        <tr>
          <td class="gutter" {white}{gutter}padding-top:36px;font-family:{FONT};">
            <div class="headline" style="font-size:34px;line-height:40px;font-weight:700;color:{INK};letter-spacing:-0.5px;">{esc(issue['month_name'])} in<br>Australian mergers</div>
            <div style="padding-top:22px;">{build_brief(issue)}</div>
          </td>
        </tr>

        <!-- AT A GLANCE -->
        <tr>
          <td class="gutter" {white}{gutter}padding-top:28px;">
            {build_glance(issue)}
          </td>
        </tr>

        <!-- STORY, CHART, COMING UP -->
        <tr>
          <td class="gutter" {white}{gutter}padding-bottom:12px;">
            {body}
          </td>
        </tr>

        <!-- ON THE SITE -->
        {build_feature(issue)}

        <tr>
          <td class="gutter" {white}{gutter}padding-bottom:44px;">
            {build_did_you_know(issue)}
          </td>
        </tr>

        <!-- FOOTER -->
        <tr>
          <td class="gutter" bgcolor="{GREEN}" style="background-color:{GREEN};{gutter}padding-top:28px;padding-bottom:28px;font-family:{FONT};">
            <table {FULL_TABLE}>
              <tr>
                <td valign="middle"><a href="{SITE_BASE}" style="text-decoration:none;">{_wordmark(FOOTER_DOT, 15, "#ffffff")}</a></td>
                <td align="right" valign="middle" style="font-size:12px;">
                  <a href="{unsub_var}" style="color:{FOOTER_TEXT};text-decoration:underline;">Unsubscribe</a>
                </td>
              </tr>
              <tr>
                <td colspan="2" style="padding-top:10px;font-size:12px;line-height:18px;color:{FOOTER_MUTED};">
                  You&rsquo;re receiving this because you subscribed to the mergers.fyi monthly email
                  at <a href="{SITE_BASE}" style="color:#ffffff;text-decoration:none;font-weight:600;">mergers<span style="color:{FOOTER_DOT};">.</span>fyi</a>.
                  For every deal as it happens, there&rsquo;s the <a href="{SITE_BASE}/digest" style="color:#ffffff;text-decoration:underline;">weekly digest</a>.
                </td>
              </tr>
            </table>
          </td>
        </tr>

      </table>
      <!--[if mso]></td></tr></table><![endif]-->
    </td>
  </tr>
</table>

</body>
</html>"""


# ---------------------------------------------------------------------------
# Text version
# ---------------------------------------------------------------------------

def build_text_email(issue: dict) -> str:
    g, prev = issue["glance"], issue["previous_month_name"]
    lines = [f"{issue['month_name'].upper()} IN AUSTRALIAN MERGERS", issue["label"], ""]
    points = takeaways(issue)
    if points:
        lines += ["THE MONTH IN BRIEF", ""] + [f"- {plain(p)}" for p in points] + [""]
    filed, p1, wv, p2 = (
        g["notifications_filed"], g["phase_1_decided"], g["waivers_decided"], g["phase_2_referrals"],
    )
    lines += [
        "AT A GLANCE", "",
        f"Notifications filed: {filed['value']} ({change_note(filed['change'], prev) or 'no comparison'})",
        f"Phase 1 median: {number(p1['median'])} business days ({p1['count']} decided)",
        f"Waivers decided: {wv['count']} ({wv['declined']} declined)",
        f"Referred to Phase 2: {p2['value']} ({g['live_phase_2']} in Phase 2 now)",
    ]
    y = issue.get("year_to_date")
    if y:
        lines.append(
            f"{y['year']} so far: {y['notifications_filed']} notifications filed, "
            f"{y['phase_2_referrals']} referred to Phase 2, {y['waivers_decided']} waivers decided "
            f"and {y['waivers_declined']} declined."
        )
    lines.append("")
    story = issue.get("story")
    if story:
        lines += ["IN FOCUS", "", plain(story["title"]), ""]
        lines += [plain(p) + "\n" for p in story.get("body") or []]
        if story.get("author"):
            lines += [story["author"], ""]
    chart = issue.get("chart")
    if chart:
        lines += [chart["title"].upper(), chart["caption"], ""]
        lines += [f"{short_month(m)}  {number(v)}" for m, v in zip(chart["months"], chart["values"])]
        lines.append("")
    up = issue.get("coming_up") or {}
    if up.get("events") or up.get("phase_1_due"):
        lines += ["COMING UP", ""]
        lines += [
            f"{long_date(e['date'])}  {e['merger_name']}: {e['label']} ({SITE_BASE}/mergers/{e['merger_id']})"
            for e in up.get("events") or []
        ]
        if up.get("phase_1_due"):
            lines.append(f"{up['phase_1_due']} Phase 1 decisions due in the next {up['phase_1_due_days']} days.")
        lines.append("")
    feature = issue.get("feature")
    if feature:
        href = feature.get("href") or f"{SITE_BASE}{feature['path']}"
        lines += ["ON THE SITE", "", feature["title"], feature.get("description", ""), href, ""]
    if issue.get("did_you_know"):
        lines += [f"Did you know? {plain(issue['did_you_know'])}", ""]
    lines += ["--", "mergers.fyi", "Unsubscribe: {{{RESEND_UNSUBSCRIBE_URL}}}"]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def load_issue(month: str) -> dict:
    path = issue_path(month)
    if not path.exists():
        print(
            f"ERROR: {path} not found. Build it first: "
            f"python -m scripts.generate.generate_monthly_email --month {month}",
            file=sys.stderr,
        )
        sys.exit(1)
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> None:
    from datetime import datetime

    parser = argparse.ArgumentParser(description="Render or send the monthly email.")
    parser.add_argument("--month", help="YYYY-MM (default: the last full month, Sydney time)")
    args = parser.parse_args(argv)
    month = args.month or previous_month(datetime.now(SYDNEY).date())

    dry_run = os.environ.get("DRY_RUN", "").lower() == "true"
    audience_mode = os.environ.get("AUDIENCE", "").strip().lower() or "production"
    if audience_mode not in ("production", "test"):
        print(f"ERROR: AUDIENCE must be 'production' or 'test', got '{audience_mode}'.", file=sys.stderr)
        sys.exit(1)
    is_test = audience_mode == "test"
    # Never fall back from one audience to the other: a misconfigured test
    # send must fail rather than email real subscribers.
    audience_var = "RESEND_TEST_AUDIENCE_ID" if is_test else "RESEND_AUDIENCE_ID"
    audience_id = os.environ.get(audience_var, "").strip()
    api_key = os.environ.get("RESEND_API_KEY", "").strip()
    topic_id = os.environ.get("RESEND_MONTHLY_TOPIC_ID", "").strip()
    if not dry_run:
        if not api_key:
            print("ERROR: RESEND_API_KEY environment variable is not set.", file=sys.stderr)
            sys.exit(1)
        if not audience_id:
            print(f"ERROR: {audience_var} environment variable is not set "
                  f"(required for AUDIENCE={audience_mode}).", file=sys.stderr)
            sys.exit(1)
        # Never send unscoped: without the topic the monthly would reach the
        # whole weekly segment, subscribed to it or not.
        if not topic_id:
            print("ERROR: RESEND_MONTHLY_TOPIC_ID environment variable is not set.", file=sys.stderr)
            sys.exit(1)
        require_topic(api_key, topic_id)

    issue = load_issue(month)
    subject = build_subject(issue)
    name = f"Monthly – {issue['label']}"
    if is_test:
        subject, name = f"[TEST] {subject}", f"{name} (test)"

    html = build_html_email(issue)
    text = build_text_email(issue)
    print(f"Issue: {issue['label']}  Audience: {audience_mode}")
    print(f"Subject: {subject}")

    if dry_run:
        out = Path(os.environ.get("OUTPUT") or PREVIEW_PATH)
        out.write_text(html, encoding="utf-8")
        print(f"\nDRY RUN — email HTML written to {out}\n\n--- TEXT VERSION ---\n")
        print(text)
        return

    broadcast_id = create_broadcast(
        api_key, audience_id, subject, html, name, text, topic_id=topic_id,
    )
    print(f"Broadcast created: {broadcast_id}")
    require_broadcast_topic(api_key, broadcast_id, topic_id)
    send_broadcast(api_key, broadcast_id)
    print("Broadcast sent.")


if __name__ == "__main__":
    main()
