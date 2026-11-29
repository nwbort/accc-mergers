"""The /merged redraft tool builds a page that opens off the filesystem.

The page is one self-contained file because it is opened over ``file://``,
where ``fetch`` is blocked and nothing can be loaded beside it. These tests
pin the two halves of that: the deck really is baked in, and what gets baked
in covers every card the deck has.
"""

import json
import re

import pytest

from scripts.tools import merged_redraft


@pytest.fixture
def merged():
    """A deck with one of each shape the extractor has to handle."""
    return {
        "year": 2026,
        "as_at": "2026-11-27",
        "coverage": "Figures cover 1 January to 27 November 2026.",
        "share_text": "{matters} mergers.\nhttps://mergers.fyi/merged",
        "score_lines": {"0": "None.", "1": "One."},
        "cards": [
            {
                "id": "opening",
                "kind": "opening",
                "tone": "primary",
                "eyebrow": "2026 year in review",
                "heading": "Australia Merged",
                "lede": "Year one.",
                "body": ["First.", "Second."],
            },
            {
                "id": "verdict",
                "kind": "stat",
                "tone": "cleared",
                "eyebrow": "The verdict",
                "glyph": "Approved",
                "stat": 99.7,
                "stat_suffix": "%",
                "heading": "of notifications cleared",
                "body": ["Only one."],
                "coda": "Almost.",
                "merger_id": "MN-00001",
            },
            {
                "id": "quiz-weekday",
                "kind": "quiz",
                "tone": "tertiary-container",
                "eyebrow": "Guess",
                "question": "Which day?",
                "options": [{"key": "Friday", "label": "Friday"}],
                "answer": "Friday",
                "answer_fill": "navy",
                "body": ["**Friday.**"],
                "weekdays": [{"day": "Friday", "short": "Fri", "count": 217}],
            },
            {
                "id": "phase-2",
                "kind": "rows",
                "tone": "phase-2",
                "eyebrow": "Phase 2",
                "rows": [{"glyph": "Not approved", "text": "**2 not approved**"}],
            },
            {
                "id": "long-war",
                "kind": "timeline",
                "tone": "refused",
                "eyebrow": "The long war",
                "timeline": [
                    {"date": "2025-11-27", "label": "**Filed**"},
                    {
                        "date": "2026-11-09",
                        "end_date": "2026-11-19",
                        "label": "**Hearing**",
                    },
                ],
            },
            {
                "id": "speed",
                "kind": "rail",
                "tone": "secondary-container",
                "eyebrow": "Speed",
                "heading": "30 business days.",
                "rail": {
                    "used": 18,
                    "total": 30,
                    "statutory": 30,
                    "mark": 30,
                    "mark_label": "Statutory day 30",
                    "start_label": "Day 1",
                    "end_label": "Day 30",
                },
            },
            {
                "id": "industries",
                "kind": "ranking",
                "tone": "surface",
                "eyebrow": "What Australia bought",
                "ranking": [{"label": "Financial Asset Investing", "value": 240}],
                "ranking_unit": "Industry",
            },
            {
                "id": "closing",
                "kind": "closing",
                "tone": "primary",
                "eyebrow": "That was year one",
                "heading": "896 matters",
                "figures": [{"value": 99.7, "suffix": "%", "label": "cleared"}],
                "share_label": "Share your result",
                "copy_label": "Copy your result",
            },
        ],
    }


def paths(card):
    return [field["path"] for field in card["fields"]]


def test_every_card_travels_with_its_copy(merged):
    deck = merged_redraft.build_deck(merged)
    assert [c["id"] for c in deck["cards"]] == [c["id"] for c in merged["cards"]]
    # Nothing a reader sees is left behind, whatever shape the card is.
    assert paths(deck["cards"][0]) == ["eyebrow", "heading", "lede", "body.0", "body.1"]
    assert paths(deck["cards"][3]) == ["eyebrow", "rows.0.text"]
    assert paths(deck["cards"][4]) == ["eyebrow", "timeline.0.label", "timeline.1.label"]
    assert paths(deck["cards"][7]) == [
        "eyebrow", "heading", "share_label", "copy_label", "figures.0.label",
    ]


def test_a_body_of_one_paragraph_is_not_numbered(merged):
    deck = merged_redraft.build_deck(merged)
    labels = {f["path"]: f["label"] for f in deck["cards"][1]["fields"]}
    assert labels["body.0"] == "Body"
    labels = {f["path"]: f["label"] for f in deck["cards"][0]["fields"]}
    assert labels["body.0"] == "Body 1"


def test_a_rail_only_offers_the_labels_it_has(merged):
    deck = merged_redraft.build_deck(merged)
    rail_paths = [p for p in paths(deck["cards"][5]) if p.startswith("rail.")]
    assert rail_paths == ["rail.mark_label", "rail.start_label", "rail.end_label"]

    bare = dict(merged["cards"][5], rail={"used": 1, "total": 2, "mark": 2})
    deck = merged_redraft.build_deck(dict(merged, cards=[bare]))
    assert not [p for p in paths(deck["cards"][0]) if p.startswith("rail.")]


def test_generated_values_travel_as_context_not_as_fields(merged):
    """Typing over a figure would only freeze it, so it is never a field."""
    deck = merged_redraft.build_deck(merged)
    verdict = deck["cards"][1]
    assert "stat" not in paths(verdict)
    assert {"label": "Figure", "value": "99.7%"} in verdict["context"]
    assert {"label": "Links to", "value": "MN-00001"} in verdict["context"]

    quiz = deck["cards"][2]
    assert {"label": "Answer", "value": "Friday"} in quiz["context"]
    assert {"label": "Answer colour", "value": "navy"} in quiz["context"]


def test_a_timeline_milestone_carries_its_dates(merged):
    deck = merged_redraft.build_deck(merged)
    asides = [f.get("aside") for f in deck["cards"][4]["fields"][1:]]
    assert asides == ["2025-11-27", "2026-11-09 – 2026-11-19"]


def test_the_page_is_one_standalone_document(merged):
    page = merged_redraft.render(
        merged_redraft.build_deck(merged),
        merged_redraft.TEMPLATE.read_text(encoding="utf-8"),
    )
    assert "__DECK_JSON__" not in page
    assert page.startswith("<!doctype html>")
    assert page.rstrip().endswith("</html>")
    # Over file:// there is no server to fetch from and no artifact runtime.
    assert "fetch(" not in page
    for runtime in ("claude.use", "window.claude"):
        assert runtime not in page


def test_the_baked_deck_cannot_close_its_own_script_tag():
    """A merger named with a '<' would otherwise end the data block early."""
    deck = {
        "year": 2026, "as_at": "2026-01-01", "coverage": "", "share_text": "",
        "score_lines": {},
        "cards": [{
            "id": "x", "kind": "stat", "tone": "surface", "eyebrow": "e",
            "heading": "</script><script>alert(1)</script>",
        }],
    }
    page = merged_redraft.render(deck, merged_redraft.TEMPLATE.read_text(encoding="utf-8"))
    assert "<script>alert(1)" not in page
    assert "\\u003c/script>" in page

    baked = re.search(
        r'<script type="application/json" id="deckdata">(.*?)</script>', page, re.S
    )
    assert baked, "the deck is not baked into the page"
    # And it still reads back as the heading it started as.
    assert json.loads(baked.group(1))["cards"][0]["heading"] == deck["cards"][0]["heading"]


def test_it_builds_from_the_real_deck(tmp_path):
    out = tmp_path / "page.html"
    assert merged_redraft.main(["--output", str(out)]) == 0
    page = out.read_text(encoding="utf-8")

    real = json.loads(merged_redraft.MERGED_JSON.read_text(encoding="utf-8"))
    baked = json.loads(
        re.search(
            r'<script type="application/json" id="deckdata">(.*?)</script>', page, re.S
        ).group(1)
    )
    assert [c["id"] for c in baked["cards"]] == [c["id"] for c in real["cards"]]
    assert all(card["fields"] for card in baked["cards"])
