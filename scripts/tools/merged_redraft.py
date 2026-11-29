"""Build the standalone redraft page for the /merged deck.

``merged.json`` is generated, copy and all: every sentence on /merged comes
out of the ``# copy`` block in
``scripts/generate/static_data/outputs/merged.py``. This tool turns the
current deck into a single self-contained HTML file for redrafting that copy
and reordering the cards, which is a job done by reading the deck end to end
rather than by hunting through f-strings.

The page is one file on purpose. It opens off the filesystem with no server,
so ``fetch`` is unavailable (``file://`` blocks it): the deck travels baked
into the page as JSON, and the draft is kept in the browser, with Save draft
writing it out as the file that actually travels.

Rebuild it whenever the deck changes::

    python -m scripts.tools.merged_redraft

A draft already in the browser survives a rebuild: the page keys its storage
on the tool, not on the deck, and drops only the fields a rebuilt deck no
longer has.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from scripts.paths import REPO_ROOT

MERGED_JSON = REPO_ROOT / "frontend" / "public" / "data" / "merged.json"
TEMPLATE = Path(__file__).resolve().parent / "merged_redraft_template.html"
DEFAULT_OUT = REPO_ROOT / "data" / "output" / "merged-redraft.html"

#: Every scalar copy field a card can carry: (label, key, kind). ``md`` fields
#: take ``**bold**`` and ``[text](/mergers/ID)``; the page previews those.
SCALAR_FIELDS: list[tuple[str, str, str]] = [
    ("Eyebrow", "eyebrow", "plain"),
    ("Heading", "heading", "md"),
    ("Question", "question", "md"),
    ("Lede", "lede", "md"),
    ("Coda", "coda", "md"),
    ("Heading when nothing is followed", "empty_heading", "md"),
    ("Body when nothing is followed", "empty_body", "md"),
    ("Industries line", "industries_line", "md"),
    ("Share button", "share_label", "plain"),
    ("Copy item", "copy_label", "plain"),
    ("Ranking unit", "ranking_unit", "plain"),
]

#: What each card kind does, so a sentence can be judged without the site.
KIND_NOTE = {
    "opening": "Title card.",
    "stat": "One big counting figure over a heading.",
    "months": "Twelve monthly bars.",
    "rail": "A filling progress rail.",
    "rows": "Glyph-and-sentence rows.",
    "timeline": "Dated milestones down the card.",
    "ranking": "Horizontal bars that grow one after another.",
    "quiz": "Guess-the-answer. The reveal shows after a pick.",
    "personal": (
        "Reads this browser's follows. {followed} and {industries} carry "
        "their own noun."
    ),
    "closing": "Score, share button, start again.",
}


def editable_fields(card: dict[str, Any]) -> list[dict[str, Any]]:
    """Every string on the card a person would rewrite, with its write path.

    The path is how the page names the field in a saved draft, so it reads
    the same way as the card's own shape (``body.1``, ``rows.0.text``).
    """
    out: list[dict[str, Any]] = []
    for label, key, kind in SCALAR_FIELDS:
        if isinstance(card.get(key), str):
            out.append({"label": label, "path": key, "kind": kind, "value": card[key]})

    body = card.get("body") or []
    for i, para in enumerate(body):
        suffix = f" {i + 1}" if len(body) > 1 else ""
        out.append(
            {"label": f"Body{suffix}", "path": f"body.{i}", "kind": "md", "value": para}
        )

    for i, row in enumerate(card.get("rows") or []):
        out.append({
            "label": f"Row {i + 1}",
            "path": f"rows.{i}.text",
            "kind": "md",
            "value": row["text"],
            "aside": row.get("glyph", ""),
        })

    for i, event in enumerate(card.get("timeline") or []):
        dates = event["date"][:10]
        if event.get("end_date"):
            dates += f" – {event['end_date'][:10]}"
        out.append({
            "label": f"Milestone {i + 1}",
            "path": f"timeline.{i}.label",
            "kind": "md",
            "value": event["label"],
            "aside": dates,
        })

    for i, figure in enumerate(card.get("figures") or []):
        out.append({
            "label": f"Figure {i + 1}",
            "path": f"figures.{i}.label",
            "kind": "plain",
            "value": figure["label"],
            "aside": f"{figure['value']}{figure.get('suffix', '')}",
        })

    rail = card.get("rail") or {}
    for key in ("mark_label", "start_label", "end_label"):
        if rail.get(key):
            out.append({
                "label": key.replace("_", " ").capitalize(),
                "path": f"rail.{key}",
                "kind": "plain",
                "value": rail[key],
            })

    return out


def card_context(card: dict[str, Any]) -> list[dict[str, str]]:
    """What the card draws that isn't a sentence: shown, never edited.

    These are generated from the register, so typing over one would only
    freeze it at today's value. They travel so a card can be judged whole.
    """
    bits: list[tuple[str, str]] = []
    if "stat" in card:
        bits.append(("Figure", f"{card['stat']}{card.get('stat_suffix', '')}"))
    if card.get("glyph"):
        bits.append(("Outcome glyph", card["glyph"]))
    if card.get("merger_id"):
        bits.append(("Links to", card["merger_id"]))
    if card.get("coda_merger_id"):
        bits.append(("Coda links to", card["coda_merger_id"]))
    if card.get("rail"):
        rail = card["rail"]
        bits.append((
            "Rail",
            f"fills to {rail['used']} of {rail['total']}, marked at {rail['mark']}",
        ))
    if card.get("ranking"):
        bits.append((
            "Bars",
            "; ".join(f"{b['label']} {b['value']}" for b in card["ranking"]),
        ))
    if card.get("months"):
        bits.append((
            "Months",
            f"{len(card['months'])} bars, "
            + ", ".join(f"{m['label']} {m['count']}" for m in card["months"]),
        ))
    if card.get("weekdays"):
        bits.append((
            "Weekday bars",
            ", ".join(f"{d['short']} {d['count']}" for d in card["weekdays"]),
        ))
    if card.get("options"):
        bits.append(("Options", " / ".join(o["label"] for o in card["options"])))
        bits.append(("Answer", card["answer"]))
    if card.get("answer_fill"):
        bits.append(("Answer colour", card["answer_fill"]))
    return [{"label": label, "value": value} for label, value in bits]


def build_deck(merged: dict[str, Any]) -> dict[str, Any]:
    """The deck as the page needs it: copy to edit, data to read."""
    return {
        "year": merged["year"],
        "as_at": merged["as_at"],
        "coverage": merged["coverage"],
        "share_text": merged["share_text"],
        "score_lines": merged["score_lines"],
        "cards": [
            {
                "id": card["id"],
                "kind": card["kind"],
                "tone": card["tone"],
                "note": KIND_NOTE.get(card["kind"], ""),
                "fields": editable_fields(card),
                "context": card_context(card),
            }
            for card in merged["cards"]
        ],
    }


def render(deck: dict[str, Any], template: str) -> str:
    """Bake the deck into the template.

    The JSON sits in a ``<script type="application/json">``, so every ``<``
    is escaped: left alone, a ``</script>`` inside the data would end the
    block early. JSON reads ``\\u003c`` back as ``<``.
    """
    payload = json.dumps(deck, ensure_ascii=False, separators=(",", ":"))
    return template.replace("__DECK_JSON__", payload.replace("<", "\\u003c"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUT,
        help=f"where to write the page (default: {DEFAULT_OUT.relative_to(REPO_ROOT)})",
    )
    parser.add_argument(
        "--merged",
        type=Path,
        default=MERGED_JSON,
        help="the generated merged.json to build from",
    )
    args = parser.parse_args(argv)

    merged = json.loads(args.merged.read_text(encoding="utf-8"))
    deck = build_deck(merged)
    page = render(deck, TEMPLATE.read_text(encoding="utf-8"))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(page, encoding="utf-8")

    fields = sum(len(card["fields"]) for card in deck["cards"])
    print(f"✓ {args.output}")
    print(
        f"  {len(deck['cards'])} cards, {fields} editable fields, "
        f"deck as at {deck['as_at']}, {args.output.stat().st_size / 1024:.0f} KB"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
