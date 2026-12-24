"""Regression tests for the fixes from the post-merge review of #1327–#1402.

Each test names the bug it pins down; see the PR description for context.
"""

from scripts.atproto.post_bluesky import already_posted, milestones
from scripts.atproto.standard_site import _plain
from scripts.document_versions import FIELD, record_superseded
from scripts.generate.build_cli_sqlite import _effective_has_conditions
from scripts.normalization import normalize_determination


# --- normalize_determination ---------------------------------------------------


def test_refusal_spellings_without_the_exact_phrase_are_not_read_as_approved():
    for raw in ("Not-approved", "Unapproved", "Disapproved", "ACCC Determination Not  approved"):
        assert normalize_determination(raw) == "Not approved", raw
    assert normalize_determination("Approved") == "Approved"
    assert normalize_determination("Not opposed") == "Not opposed"


# --- record_superseded -----------------------------------------------------------


def test_a_history_that_is_all_the_current_document_is_dropped():
    old = {
        "url": "https://accc.gov.au/a.pdf",
        FIELD: [{"url": "https://accc.gov.au/b.pdf", "title": "B"}],
    }
    # The ACCC moved the document back to b.pdf: the only history entry is now
    # the current document, so no history should remain on the event.
    new = {
        "url": "https://accc.gov.au/b.pdf",
        FIELD: [{"url": "https://accc.gov.au/b.pdf", "title": "B"}],
    }
    record_superseded(old, new, today="2026-12-24")
    assert [v["url"] for v in new.get(FIELD, [])] == ["https://accc.gov.au/a.pdf"]

    same = {"url": "https://accc.gov.au/b.pdf", FIELD: [{"url": "https://accc.gov.au/b.pdf"}]}
    record_superseded({"url": "https://accc.gov.au/b.pdf"}, same, today="2026-12-24")
    assert FIELD not in same


# --- standard_site._plain --------------------------------------------------------


def test_plain_keeps_underscores_inside_words():
    assert _plain("see foo_bar_baz") == "see foo_bar_baz"
    assert _plain("**bold**, _em_ and [a link](https://x)") == "bold, em and a link"


# --- build_cli_sqlite._effective_has_conditions ----------------------------------


def test_a_stale_conditions_flag_on_a_refusal_is_ignored():
    assert _effective_has_conditions({"has_conditions": True, "accc_determination": "Approved"})
    assert not _effective_has_conditions(
        {"has_conditions": True, "accc_determination": "Not approved"}
    )
    assert not _effective_has_conditions({"has_conditions": True, "accc_determination": None})


# --- post_bluesky.already_posted ---------------------------------------------------


def test_recovery_pairs_with_the_oldest_matching_post_first():
    m = milestones({
        "merger_id": "MN-01016",
        "merger_name": "Asahi - Warehouse site",
        "status": "Under assessment",
        "stage": "Phase 1 - initial assessment",
        "effective_notification_datetime": "2026-08-15T12:00:00Z",
        "events": [],
    })[0]

    def post(uri):
        return {
            "uri": uri,
            "value": {"text": f"{m.headline}: x", "embed": {"external": {"uri": m.url}}},
        }

    # listRecords order: newest first.
    recent = [post("at://p/newer"), post("at://p/older")]
    assert already_posted(m, recent) == "at://p/older"
    assert already_posted(m, recent, {"at://p/older"}) == "at://p/newer"
