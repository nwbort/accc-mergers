"""Tests for the generic link-preview cards.

The card a page shows is chosen here and rendered by three JavaScript copies
that only read the name, so what matters is that the name is right for the
matter's latest milestone, and that every name it can give is a file that is
actually deployed.
"""

import json

import pytest

from scripts.atproto import post_bluesky
from scripts.atproto.card_image import render_status_card
from scripts.generate import og_cards
from scripts.generate.og_cards import CARDS, OG_DIR, card_for, current_card
from scripts.generate.static_data.outputs import individual


def matter(**overrides):
    record = {
        "merger_id": "MN-01016",
        "merger_name": "Asahi - Warehouse site",
        "status": "Under assessment",
        "stage": "Phase 1 - initial assessment",
        "is_waiver": False,
        "effective_notification_datetime": "2026-08-15T12:00:00Z",
    }
    record.update(overrides)
    return record


def decided(**overrides):
    return matter(**{
        "status": "Assessment completed",
        "accc_determination": "Approved",
        "phase_1_determination": "Approved",
        "phase_1_determination_date": "2026-09-10T12:00:00Z",
        **overrides,
    })


def test_every_card_is_committed():
    missing = [name for name in og_cards.ALL_FILES if not (OG_DIR / name).is_file()]
    assert not missing, f"run `python -m scripts.generate.og_cards` to draw {missing}"


def test_no_stray_cards_are_deployed():
    assert {p.name for p in OG_DIR.glob("*.png")} == set(og_cards.ALL_FILES)


def test_the_digest_has_its_own_card():
    assert og_cards.DIGEST_CARD in og_cards.PAGE_CARDS
    assert og_cards.DIGEST_CARD not in og_cards._FILES.values()


def test_every_outcome_headline_has_a_card():
    headlines = {headline for _, headline in CARDS}
    for headline in (
        *post_bluesky._OUTCOME_HEADLINES.values(),
        *post_bluesky._PUBLIC_BENEFIT_HEADLINES.values(),
    ):
        assert headline in headlines
    # The conditional variants are built by string, not looked up.
    assert "Cleared with conditions by the ACCC" in headlines
    assert "Cleared with conditions by the ACCC on public benefit grounds" in headlines


def test_every_milestone_headline_has_a_card():
    # A headline with no card leaves the page on the shared image, as every
    # matter with a remedy offer did when that milestone was first posted.
    offered = matter(
        effective_notification_datetime="2026-08-15T12:00:00Z",
        events=[{"date": "2026-10-01T12:00:00Z", "title": "Remedy offer - Asahi - Warehouse"}],
    )
    headlines = {headline for _, headline in CARDS}
    for record in (matter(), decided(), offered):
        for m in post_bluesky.milestones(record):
            assert m.headline in headlines, m.headline


def test_a_remedy_offer_after_filing_shows_its_card():
    offered = matter(
        events=[{"date": "2026-10-01T12:00:00Z", "title": "Remedy offer - Asahi - Warehouse"}],
    )
    assert current_card(offered) == "remedy-offered-to-the-accc.png"


def test_a_remedy_offer_is_drawn_in_the_referral_amber():
    from scripts.atproto.card_image import tone_for

    assert tone_for("_:remedy-offer:_", "Remedy offered to the ACCC") == "phase-2"
    assert tone_for("MN-01016:remedy-offer-2:2026-10-01", "Remedy offered to the ACCC") == "phase-2"


def test_an_open_matter_shows_the_notified_card():
    assert current_card(matter()) == "notified-to-the-accc.png"


def test_a_decided_matter_shows_its_outcome():
    assert current_card(decided()) == "cleared-by-the-accc.png"
    assert current_card(decided(has_conditions=True)) == "cleared-with-conditions-by-the-accc.png"
    assert current_card(
        decided(is_waiver=True, accc_determination="Not approved", phase_1_determination="Not approved")
    ) == "notification-waiver-refused.png"


def test_an_undated_determination_still_counts_as_latest():
    record = matter(status="Assessment completed", accc_determination="Approved")
    assert current_card(record) == "cleared-by-the-accc.png"


def test_a_same_day_cessation_beats_the_notification():
    record = matter(status="Assessment ceased")
    assert current_card(record) == "assessment-ceased.png"


def test_a_running_tribunal_review_shows_until_it_concludes():
    appeal = {"filed_date": "2026-10-01", "tribunal_number": "ACT 3 of 2026"}
    running = decided(appeal=appeal, under_appeal=True)
    assert current_card(running) == "under-review-in-the-competition-tribunal.png"
    concluded = decided(appeal=appeal, under_appeal=False)
    assert current_card(concluded) == "cleared-by-the-accc.png"


def test_a_materially_incomplete_notification_shows_its_card_until_it_has_a_date():
    held = matter(
        effective_notification_datetime=None,
        materially_incomplete=True,
        materially_incomplete_date="2026-11-04T12:00:00Z",
    )
    assert current_card(held) == "notification-materially-incomplete.png"
    # Once the parties fill the gap the flag clears, and the matter has
    # arrived: the notified card takes over.
    assert current_card(matter()) == "notified-to-the-accc.png"


def test_an_unknown_outcome_falls_back_to_the_shared_image():
    record = decided(accc_determination="Something new", phase_1_determination="Something new")
    assert current_card(record) is None


def test_card_for_names_by_headline():
    (milestone,) = post_bluesky.milestones(matter())
    assert card_for(milestone) == "notified-to-the-accc.png"


def test_detail_files_carry_the_card(tmp_path):
    individual.generate([decided()], tmp_path)
    record = json.loads((tmp_path / "mergers" / "MN-01016.json").read_text())
    assert record["og_card"] == "cleared-by-the-accc.png"


@pytest.mark.parametrize("kind,headline", CARDS[:3])
def test_status_cards_render_as_open_graph_pngs(kind, headline):
    png = render_status_card(kind=kind, headline=headline)
    if png is None:
        pytest.skip("no usable font on this machine")
    assert png.startswith(b"\x89PNG")
    # Width and height from the IHDR chunk: 2400x1260, the size the Pages
    # Function's tags declare for a card.
    assert int.from_bytes(png[16:20], "big") == 2400
    assert int.from_bytes(png[20:24], "big") == 1260


def test_every_published_quarter_has_a_committed_card():
    payload = json.loads((og_cards.REPO_ROOT / "frontend/public/data/quarterly.json").read_text())
    expected = {og_cards.quarter_card(q) for q in payload["quarters"]}
    assert expected, "quarterly.json has no quarters"
    committed = {p.name for p in og_cards.QUARTER_DIR.glob("*.png")}
    assert committed == expected, "run `python -m scripts.generate.quarterly_pdf` to redraw them"


def test_quarter_cards_are_named_like_the_page_path():
    assert og_cards.quarter_card({"url_key": "26Q3", "label": "Q3 2026"}) == "26q3.png"


def test_writing_quarter_cards_prunes_and_leaves_unchanged_files_alone(tmp_path):
    payload = {"quarters": [{"url_key": "26Q1", "label": "Q1 2026"}]}
    (tmp_path / "25q4.png").write_bytes(b"stale")
    assert og_cards.write_quarter_cards(payload, tmp_path) == ["26q1.png"]
    assert not (tmp_path / "25q4.png").exists()
    mtime = (tmp_path / "26q1.png").stat().st_mtime_ns
    og_cards.write_quarter_cards(payload, tmp_path)
    assert (tmp_path / "26q1.png").stat().st_mtime_ns == mtime


# --------------------------------------------------------------------------
# the /merged card, drawn in the deck's own shapes
# --------------------------------------------------------------------------

def test_the_merged_card_is_drawn_and_is_a_png():
    from scripts.generate import merged_og

    png = merged_og.render()
    assert png is not None, "no usable font found"
    assert png.startswith(b"\x89PNG")


def test_every_piece_of_the_scatter_lands_on_the_card():
    """A piece centred past the edge by its own radius draws nothing at all."""
    from scripts.generate import merged_og

    for shape, colour, cx, cy, size, _turn in merged_og.PIECES:
        assert colour in merged_og.CONFETTI, colour
        assert shape in merged_og.SHAPES, shape
        assert cx - size < merged_og.WIDTH and cx + size > 0, (shape, cx)
        assert cy - size < merged_og.HEIGHT and cy + size > 0, (shape, cy)


def test_the_scatter_keeps_clear_of_the_text_column():
    """The left half below the rule is type all the way to the footer."""
    from scripts.generate import merged_og

    for shape, _colour, cx, cy, size, _turn in merged_og.PIECES:
        overlaps_x = cx - size < 700
        overlaps_y = cy + size > 240 and cy - size < merged_og.HEIGHT
        assert not (overlaps_x and overlaps_y), f"{shape} sits under the text"


def test_the_shapes_are_the_ones_the_deck_wears():
    """Same names as frontend/src/utils/materialShapes.js, same silhouettes."""
    import math
    import pathlib

    from scripts.generate import merged_og

    js = (
        pathlib.Path(__file__).resolve().parents[2]
        / "frontend" / "src" / "utils" / "materialShapes.js"
    ).read_text(encoding="utf-8")
    for name in merged_og.SHAPES:
        assert f"  {name}:" in js, f"{name} is not a shape the deck has"

    # The sunny seal is the one with a closed form on both sides, so it can be
    # checked outright rather than by name: 1 + 0.07cos(8(t + pi/2)).
    for t in (0.0, 0.7, 2.1, 4.9):
        assert merged_og.SHAPES["sunny"](t) == pytest.approx(
            1 + 0.07 * math.cos(8 * (t + math.pi / 2))
        )
    # And every shape stays near the unit circle, or it is not a tile.
    for name, radius in merged_og.SHAPES.items():
        values = [radius(i / 48 * 2 * math.pi) for i in range(48)]
        assert 0.4 < min(values) <= max(values) < 1.2, name


def test_a_phase_2_clearance_shows_its_own_card():
    phase_2 = decided(
        phase_1_determination="Referred to phase 2",
        phase_2_determination="Approved",
        phase_2_determination_date="2026-12-01T12:00:00Z",
        accc_determination="Approved",
        stage="Phase 2 - detailed assessment",
    )
    assert current_card(phase_2) == "cleared-by-the-accc-after-phase-2.png"
    assert current_card({**phase_2, "has_conditions": True}) == (
        "cleared-with-conditions-by-the-accc-after-phase-2.png"
    )
    # A phase 2 refusal keeps the one refusal card.
    refused = {**phase_2, "phase_2_determination": "Not approved", "accc_determination": "Not approved"}
    assert current_card(refused) == "not-approved-by-the-accc.png"
    # Still referred, not yet decided: the referral card.
    referred = {**phase_2, "phase_2_determination": None, "accc_determination": None,
                "status": "Under assessment"}
    assert current_card(referred) == "referred-to-phase-2.png"


def test_a_phase_1_clearance_keeps_the_plain_card():
    assert current_card(decided()) == "cleared-by-the-accc.png"


# --------------------------------------------------------------------------
# the digest email's Australia Merged promo art
# --------------------------------------------------------------------------

def test_the_email_promo_art_is_committed_as_drawn():
    """Redraw with `python -m scripts.generate.og_cards` when this fails."""
    from scripts.generate import merged_og

    committed = og_cards.EMAIL_DIR / og_cards.MERGED_EMAIL_ART
    assert committed.read_bytes() == merged_og.render_email_art()


def test_every_piece_of_the_email_art_lands_on_it():
    from scripts.generate import merged_og

    for shape, colour, cx, cy, size, _turn in merged_og.EMAIL_PIECES:
        assert colour in merged_og.CONFETTI and shape in merged_og.SHAPES
        assert cx - size < merged_og.EMAIL_ART_WIDTH and cx + size > 0, (shape, cx)
        assert cy - size < merged_og.EMAIL_ART_HEIGHT and cy + size > 0, (shape, cy)
        # The left edge borders the card's text, so nothing crosses it.
        assert cx - size >= 0, (shape, cx)


def test_a_tribunal_decision_shows_its_own_card_in_the_colour_of_what_stands():
    from scripts.atproto.card_image import tone_for

    appeal = {"filed_date": "2026-07-15", "tribunal_number": "ACT 1 of 2026",
              "status": "concluded", "concluded_date": "2026-12-22"}
    refused = decided(accc_determination="Not approved", phase_1_determination="Not approved")
    upheld = {**refused, "appeal": {**appeal, "outcome": "affirmed",
                                    "effective_determination": "Not approved"}}
    assert current_card(upheld) == "competition-tribunal-affirms-accc-decision-not-to-clear.png"
    cleared = {**refused, "appeal": {**appeal, "outcome": "set_aside",
                                     "effective_determination": "Approved"}}
    assert current_card(cleared) == (
        "competition-tribunal-sets-aside-accc-decision-and-clears-acquisition.png"
    )
    key = "MN-1:tribunal-decided:2026-12-22"
    assert tone_for(key, "Competition Tribunal affirms ACCC decision not to clear") == "refused"
    assert tone_for(key, "Competition Tribunal sets aside ACCC decision and clears acquisition") == "cleared"
    assert tone_for(key, "Competition Tribunal varies ACCC determination") == "contested"


def test_every_tribunal_decision_headline_has_a_card():
    from scripts.atproto.post_bluesky import TRIBUNAL_DECISION_HEADLINES

    carded = {headline for _, headline in CARDS}
    assert set(TRIBUNAL_DECISION_HEADLINES) <= carded
