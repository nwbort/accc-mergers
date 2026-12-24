"""
Clean PDF-extracted determination text for the CLI bundle.

Used by ``scripts/generate/cli_bundle.py`` on every merger record it bundles.

PDFs are extracted with pdfplumber in parse_determination.py, which preserves
the raw layout newlines from the source document. The frontend strips those
newlines at render time in DeterminationExplanationSection.jsx, but the CLI
bundle is consumed by a tool that has no JavaScript layer, so the same
heuristics need to be applied here.

This module mirrors the JS heuristics so that fields under
``determination_table_content`` arrive at the CLI already-cleaned.

Heuristics for body text (in priority order):
  1. Hyphen before ``\\n`` -> word-wrap split, join with no space
     (e.g. "post-\\nacquisition" -> "post-acquisition").
  2. ``\\n`` followed by a bullet character (``•`` or ``▪``)
     -> real paragraph break (rendered as ``\\n\\n``).
  3. ``\\n`` followed by ``[a-z].`` -> real paragraph break (lettered list item).
  4. ``\\n`` preceded by ``.`` or ``)`` and followed by an uppercase letter
     -> real paragraph break.
  5. Anything else -> layout break, replaced with a single space.

Labels (the ``item`` column of the determination table) are pure layout text
and are collapsed to single-spaced strings.
"""

from __future__ import annotations

import re
from typing import Any

_BULLET_CHARS = ("•", "▪")  # • and ▪


def clean_explanation(text: str) -> str:
    """Apply the layout-vs-paragraph heuristics to PDF-extracted body text."""
    if not isinstance(text, str):
        return text
    pos = text.find("\n")
    if pos == -1:
        return text

    out: list[str] = []
    last = 0
    n = len(text)
    while pos != -1:
        if pos > last:
            out.append(text[last:pos])
        before = text[pos - 1] if pos > 0 else ""
        after = text[pos + 1 : pos + 3] if pos + 1 < n else ""

        if before == "-":
            pass
        elif (
            (after and after[0] in _BULLET_CHARS)
            or (len(after) >= 2 and "a" <= after[0] <= "z" and after[1] == ".")
            or (before in (".", ")") and after and "A" <= after[0] <= "Z")
        ):
            out.append("\n\n")
        else:
            out.append(" ")

        last = pos + 1
        pos = text.find("\n", last)

    if last < n:
        out.append(text[last:])
    return "".join(out)


def clean_label(text: str) -> str:
    """Collapse all whitespace in a table label (e.g. ``Explanation for\\ndetermination``)."""
    if not isinstance(text, str):
        return text
    return re.sub(r"\s+", " ", text).strip()


def clean_merger(merger: dict[str, Any]) -> dict[str, Any]:
    """Return ``merger`` with ``determination_table_content`` cleaned, without mutating input.

    Only copies the ``events`` list and individual events/rows that actually
    carry ``determination_table_content``, avoiding a full JSON round-trip
    deep copy of every merger record.
    """
    events = merger.get("events")
    if not events or not any(e.get("determination_table_content") for e in events):
        return merger

    new_events = []
    for event in events:
        rows = event.get("determination_table_content")
        if not rows:
            new_events.append(event)
            continue
        new_rows = []
        for row in rows:
            if not isinstance(row, dict):
                new_rows.append(row)
                continue
            new_row = dict(row)
            if "item" in new_row:
                new_row["item"] = clean_label(new_row["item"])
            if "details" in new_row:
                new_row["details"] = clean_explanation(new_row["details"])
            new_rows.append(new_row)
        new_event = dict(event)
        new_event["determination_table_content"] = new_rows
        new_events.append(new_event)

    cleaned = dict(merger)
    cleaned["events"] = new_events
    return cleaned
