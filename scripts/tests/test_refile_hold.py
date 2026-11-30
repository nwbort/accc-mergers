"""Tests for holding a new matter's arrival post while it may be a refile,
and for how a refile is announced once it is recorded."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from scripts.atproto import card_image, post_bluesky, refile_hold
from scripts.atproto.post_bluesky import (
    REFILED_HEADLINE,
    already_posted,
    milestones,
    pending,
    post_text,
)
from scripts.generate import og_cards
from scripts.linkedin import share_links, text

NOW = datetime(2026, 11, 30, 3, 0, tzinfo=timezone.utc)


def matter(merger_id="MN-01016", **overrides):
    record = {
        "merger_id": merger_id,
        "merger_name": "Salesforce – Qualified",
        "status": "Under assessment",
        "stage": "Phase 1 - initial assessment",
        "is_waiver": False,
        "effective_notification_datetime": "2026-11-28T12:00:00Z",
        "merger_description": "Salesforce proposes to acquire Qualified.",
    }
    record.update(overrides)
    return record


REFILED = {"merger_id": "WA-35003", "relationship": "refiled_from", "merger_name": "x"}


def notified(m):
    return next(x for x in milestones(m) if x.key.split(":")[1] == "notified")


# --- wording -----------------------------------------------------------------


def test_plain_notification_is_unchanged():
    m = notified(matter())
    assert m.headline == "Notified to the ACCC"
    assert m.note == ""


@pytest.mark.parametrize("relationship, expected", [
    ("refiled_from", "refused a notification waiver for the deal (WA-35003)"),
    ("suspended_refiled_from", "earlier assessment (WA-35003) was suspended"),
    ("resubmitted_from", "was filed as WA-35003"),
])
def test_refile_has_its_own_headline_and_note(relationship, expected):
    m = notified(matter(related_merger={"merger_id": "WA-35003", "relationship": relationship}))
    assert m.headline == REFILED_HEADLINE
    assert expected in m.note
    # Still the one arrival per matter, so a matter can't be announced twice.
    assert m.key == "MN-01016:notified:2026-11-28"


def test_the_earlier_side_of_a_pair_is_not_a_refile():
    m = notified(matter(related_merger={"merger_id": "MN-2", "relationship": "suspended_refiled_as"}))
    assert m.headline == "Notified to the ACCC"


def test_refile_note_is_in_every_post():
    m = notified(matter(related_merger=REFILED))
    assert m.note in post_text(m)
    assert m.note in text.preview(text.post_text(m))
    assert m.note in share_links.share_text(m)
    assert len(post_text(m)) <= post_bluesky.MAX_POST_CHARS


def test_long_title_still_fits_with_the_note():
    m = notified(matter(merger_name="A" * 400, related_merger=REFILED))
    out = post_text(m)
    assert len(out) <= post_bluesky.MAX_POST_CHARS
    assert m.note in out and "MN-01016" in out


def test_refile_gets_its_own_card_and_tone():
    m = matter(related_merger=REFILED)
    assert og_cards.current_card(m) == "refiled-with-the-accc.png"
    assert (og_cards.OG_DIR / "refiled-with-the-accc.png").exists()
    assert card_image.tone_for("MN-1:notified:2026-11-28", REFILED_HEADLINE) == "refiled"
    assert card_image._REFILED_HEADLINE == REFILED_HEADLINE


def test_a_plain_notified_post_counts_as_the_refile_already_posted():
    m = notified(matter(related_merger=REFILED))
    recent = [{"uri": "at://x/1", "value": {
        "text": "Notified to the ACCC: Salesforce – Qualified\n\n...",
        "embed": {"external": {"uri": m.url}},
    }}]
    assert already_posted(m, recent) == "at://x/1"


# --- pending() ---------------------------------------------------------------


def test_pending_leaves_out_only_the_held_arrival():
    m = matter(phase_1_determination="Referred to phase 2", phase_1_determination_date="2026-11-29")
    due = pending([m], {"posted": {}}, held={"MN-01016"})
    kinds = [x.key.split(":")[1] for x in due]
    assert "notified" not in kinds
    assert "phase-2" in kinds
    assert "notified" in [x.key.split(":")[1] for x in pending([m], {"posted": {}})]


# --- held() ------------------------------------------------------------------


@pytest.fixture
def related(tmp_path):
    path = tmp_path / "related_mergers.json"

    def write(pairs=(), rejected=()):
        path.write_text(json.dumps({"pairs": list(pairs), "rejected": list(rejected)}))
        return path

    write()
    return write


def test_recorded_pair_without_regenerated_data_is_held(related):
    path = related([{"from": "WA-1", "to": "MN-01016", "type": "waiver_refiled"}])
    assert refile_hold.held([matter()], now=NOW, holds={}, suggestions={},
                            related_path=path) == {"MN-01016"}
    regenerated = matter(related_merger={"merger_id": "WA-1", "relationship": "refiled_from"})
    assert refile_hold.held([regenerated], now=NOW, holds={}, suggestions={},
                            related_path=path) == set()


def test_unreviewed_suggestion_is_held_until_its_window_runs_out(related):
    path = related()
    kwargs = dict(window=120, suggestions={"MN-01016": "WA-1"}, related_path=path)
    # Never seen by wait(): held, erring towards waiting.
    assert refile_hold.held([matter()], now=NOW, holds={}, **kwargs) == {"MN-01016"}
    since = {"MN-01016": refile_hold._iso(NOW)}
    assert refile_hold.held([matter()], now=NOW + timedelta(seconds=60), holds=since,
                            **kwargs) == {"MN-01016"}
    assert refile_hold.held([matter()], now=NOW + timedelta(seconds=121), holds=since,
                            **kwargs) == set()


# --- wait() ------------------------------------------------------------------


class Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def setup(monkeypatch, tmp_path, related):
    path = related()
    monkeypatch.setattr(refile_hold, "_RELATED_PATH", path)
    monkeypatch.setattr(refile_hold, "HOLDS_PATH", tmp_path / "holds.json")
    open_suggestions = {"MN-01016": "WA-1"}
    monkeypatch.setattr(refile_hold, "suggested", lambda **_: dict(open_suggestions))
    return path, open_suggestions


def test_wait_ends_early_when_the_pair_is_merged(setup, related):
    path, open_suggestions = setup
    clock = Clock()
    polls = []

    def merged_on_second_poll():
        polls.append(clock())
        if len(polls) == 2:
            related([{"from": "WA-1", "to": "MN-01016", "type": "waiver_refiled"}])
            open_suggestions.clear()
            return True
        return False

    still = refile_hold.wait([matter()], {"MN-01016"}, window=120, poll=15,
                             fetch_review=merged_on_second_poll, sleep=clock.sleep, clock=clock)
    assert len(polls) == 2
    # Recorded but not regenerated: left for the run the merge starts.
    assert still == {"MN-01016"}
    assert refile_hold.load_holds() == {}


def test_wait_releases_an_unreviewed_suggestion_after_the_window(setup):
    clock = Clock()
    still = refile_hold.wait([matter()], {"MN-01016"}, window=120, poll=15,
                             fetch_review=lambda: False, sleep=clock.sleep, clock=clock)
    assert still == set()
    assert (clock() - NOW).total_seconds() == 120
    # The start is kept, so the next run doesn't hold it all over again.
    assert refile_hold.load_holds() == {"MN-01016": refile_hold._iso(NOW)}


def test_wait_skips_matters_with_nothing_due(setup):
    clock = Clock()
    still = refile_hold.wait([matter()], set(), window=120,
                             fetch_review=lambda: False, sleep=clock.sleep, clock=clock)
    assert still == set()
    assert clock() == NOW


def test_wait_measures_from_when_the_hold_began(setup):
    clock = Clock()
    refile_hold.save_holds({"MN-01016": refile_hold._iso(NOW - timedelta(seconds=100))})
    refile_hold.wait([matter()], {"MN-01016"}, window=120, poll=15,
                     fetch_review=lambda: False, sleep=clock.sleep, clock=clock)
    assert (clock() - NOW).total_seconds() == 20
