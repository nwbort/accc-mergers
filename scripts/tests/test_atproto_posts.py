"""Tests for the Bluesky poster.

Two of these matter more than the rest: the seeding rule, which is the only
thing standing between switching posting on and 673 matters landing in a feed,
and the length budget, which a PDS enforces by rejecting the post.
"""

import pytest

from scripts.atproto import config, post_bluesky
from scripts.atproto.client import XrpcError
from scripts.atproto.post_bluesky import (
    MAX_POST_CHARS,
    POST_HASHTAGS,
    hashtag_line,
    load_state,
    main,
    milestones,
    already_posted,
    first_sentence,
    pending,
    plain_text,
    post_record,
    post_text,
    save_state,
    tag_facets,
    upload_card_image,
    upload_milestone_card,
)



@pytest.fixture(autouse=True)
def _nothing_held(monkeypatch):
    """The refile hold reads the real register; these tests hold nothing
    (test_refile_hold.py covers the hold)."""
    monkeypatch.setattr(post_bluesky, "refile_held", lambda matters: set())

def matter(merger_id="MN-01016", **overrides):
    record = {
        "merger_id": merger_id,
        "merger_name": "Asahi - Warehouse site",
        "status": "Under assessment",
        "stage": "Phase 1 - initial assessment",
        "is_waiver": False,
        "effective_notification_datetime": "2026-08-15T12:00:00Z",
        "merger_description": "Asahi will enter into an agreement for lease.",
        "events": [],
    }
    record.update(overrides)
    return record


BLOB = {"$type": "blob", "ref": {"$link": "bafk"}, "mimeType": "image/png", "size": 3}


class FakeClient:
    def __init__(self, upload_fails=False):
        self.posts = []
        self.uploads = []
        self.upload_fails = upload_fails
        self.listed = []
        self.list_fails = False

    def list_records(self, collection, limit=100):
        if self.list_fails:
            raise XrpcError("listRecords failed (500 error): boom", status=500)
        # Newest first, as the PDS returns them, under the URI create_record gave.
        return list(reversed(self.listed + [{"uri": self._uri(collection, n), "value": p}
                                            for n, p in enumerate(self.posts, start=1)]))[:limit]

    @staticmethod
    def _uri(collection, n):
        return f"at://did:plc:example/{collection}/{n}"

    def upload_blob(self, data, mime_type):
        if self.upload_fails:
            raise XrpcError("uploadBlob failed (500 error): boom", status=500)
        self.uploads.append((data, mime_type))
        return BLOB

    def create_record(self, collection, record, validate=None):
        self.posts.append(record)
        return {"uri": self._uri(collection, len(self.posts)), "cid": "c"}


@pytest.fixture
def state_file(tmp_path, monkeypatch):
    path = tmp_path / "atproto_posts.json"
    monkeypatch.setattr(config, "POST_STATE_PATH", path)
    return path


@pytest.fixture
def fake_client(monkeypatch):
    client = FakeClient()
    monkeypatch.setattr(
        post_bluesky, "open_client", lambda **_kwargs: (client, config.load_identity())
    )
    return client


def use_matters(monkeypatch, matters):
    monkeypatch.setattr(post_bluesky, "load_matters", lambda: matters)


# -- what counts as worth posting -------------------------------------------


def test_a_new_notification_is_one_milestone():
    found = milestones(matter())
    assert [m.key for m in found] == ["MN-01016:notified:2026-08-15"]
    assert found[0].headline == "Notified to the ACCC"


def test_a_waiver_application_is_not_posted_on_arrival():
    """The register only publishes a waiver once it is decided."""
    found = milestones(matter(is_waiver=True, stage="Waiver application"))
    assert found == []


def test_a_decided_waiver_is_posted_as_a_waiver():
    found = milestones(
        matter(
            is_waiver=True,
            stage="Waiver application",
            status="Assessment completed",
            accc_determination="Approved",
            phase_1_determination="Approved",
            phase_1_determination_date="2026-09-05T12:00:00Z",
        )
    )
    assert [m.key for m in found] == ["MN-01016:determined:2026-09-05"]
    assert found[0].headline == "Notification waiver granted"


def test_a_cleared_matter_carries_both_its_arrival_and_its_clearance():
    found = milestones(
        matter(
            status="Assessment completed",
            accc_determination="Approved",
            phase_1_determination="Approved",
            phase_1_determination_date="2026-09-05T12:00:00Z",
        )
    )
    assert [m.headline for m in found] == ["Notified to the ACCC", "Cleared by the ACCC"]


def test_conditions_change_the_wording():
    found = milestones(
        matter(
            accc_determination="Approved",
            has_conditions=True,
            phase_1_determination_date="2026-09-05T12:00:00Z",
        )
    )
    assert found[-1].headline == "Cleared with conditions by the ACCC"


def test_a_blocked_matter_says_so():
    found = milestones(
        matter(accc_determination="Not approved", determination_publication_date="2026-09-05T12:00:00Z")
    )
    assert found[-1].headline == "Not approved by the ACCC"


def test_a_referral_is_posted_once_as_a_referral_not_twice_as_a_determination():
    found = milestones(
        matter(
            stage="Phase 2 - detailed assessment",
            accc_determination="Referred to phase 2",
            phase_1_determination="Referred to phase 2",
            phase_1_determination_date="2026-01-29T12:00:00Z",
        )
    )
    assert [m.headline for m in found] == ["Notified to the ACCC", "Referred to Phase 2"]


def test_a_phase_2_decision_is_not_dated_on_the_day_it_was_referred():
    """MN-65005: the register said "Not approved" before it carried a Phase 2
    date, and the referral's date stood in for it."""
    found = milestones(
        matter(
            stage="Phase 2 - detailed assessment",
            status="Assessment completed",
            accc_determination="Not approved",
            phase_1_determination="Referred to phase 2",
            phase_1_determination_date="2026-04-16T12:00:00Z",
        )
    )
    assert found[-1].headline == "Not approved by the ACCC"
    assert found[-1].key == "MN-01016:determined:undated"
    assert "Apr" not in post_text(found[-1])

    found = milestones(
        matter(
            stage="Phase 2 - detailed assessment",
            status="Assessment completed",
            accc_determination="Not approved",
            events=[
                {"date": "2026-04-16T12:00:00Z", "title": "IAG-RACI - Phase 1 determination"},
                {"date": "2026-09-22T12:00:00Z", "title": "IAG-RACI - Phase 2 determination"},
            ],
            phase_1_determination="Referred to phase 2",
            phase_1_determination_date="2026-04-16T12:00:00Z",
        )
    )
    assert found[-1].key == "MN-01016:determined:2026-09-22"


def test_both_review_forums_get_their_own_milestone():
    found = milestones(
        matter(
            appeal={"filed_date": "2026-07-15", "tribunal_number": "ACT 1 of 2026"},
            judicial_review={"filed_date": "2026-07-17", "case_number": "NSD1310/2026"},
        )
    )
    assert [m.key.split(":")[1] for m in found] == ["notified", "tribunal", "judicial-review"]


def test_routine_timeline_traffic_is_not_a_milestone():
    """Questionnaires and extensions are on the site; posting them is noise."""
    found = milestones(
        matter(
            events=[
                {"date": "2026-08-20T12:00:00Z", "title": "Questionnaire", "is_questionnaire_event": True},
                {"date": "2026-08-25T12:00:00Z", "title": "Timeline extended by 10 business days"},
            ]
        )
    )
    assert [m.key.split(":")[1] for m in found] == ["notified"]


# -- the post itself --------------------------------------------------------


def test_a_post_fits_the_limit_and_keeps_the_matter_id():
    milestone = milestones(matter(merger_name="A " * 400))[0]
    text = post_text(milestone)

    assert len(text) <= MAX_POST_CHARS
    assert text.endswith(hashtag_line())
    assert "MN-01016 ·" in text
    assert "…" in text, "the title is what gives, and it should say so"


def test_the_link_is_the_card_not_the_text():
    """The card is what gets tapped; a URL in the text only repeated it."""
    milestone = milestones(matter())[0]
    record = post_record(milestone, created_at="2026-09-22T00:00:00Z")

    assert "mergers.fyi/" not in record["text"]
    assert record["embed"]["external"]["uri"] == "https://mergers.fyi/mergers/MN-01016"


def test_the_tag_facet_is_measured_in_utf8_bytes():
    """A dash in a party name shifts every byte offset after it."""
    text = post_text(milestones(matter(merger_name="Asahi – Warehouse"))[0])
    facet = tag_facets(text)[0]

    encoded = text.encode("utf-8")
    start, end = facet["index"]["byteStart"], facet["index"]["byteEnd"]
    assert encoded[start:end].decode("utf-8") == "#accc"
    assert start != text.find("#accc"), "byte and character offsets differ here"


def test_every_post_carries_the_accc_hashtag():
    assert "accc" in POST_HASHTAGS
    assert post_text(milestones(matter())[0]).endswith(hashtag_line())


def test_the_hashtags_are_faceted_so_bluesky_indexes_them_as_tags():
    """An unfaceted hashtag is a run of characters and nothing else."""
    milestone = milestones(matter(merger_name="Asahi – Warehouse"))[0]
    text = post_text(milestone)
    tags = ("accc", "auslaw")

    spans = []
    for tag, facet in zip(tags, tag_facets(text + f" #{tags[1]}", tags)):
        start, end = facet["index"]["byteStart"], facet["index"]["byteEnd"]
        spans.append((text + f" #{tags[1]}").encode("utf-8")[start:end].decode("utf-8"))
        assert facet["features"][0] == {
            "$type": "app.bsky.richtext.facet#tag",
            "tag": tag,
        }
    assert spans == ["#accc", "#auslaw"]


def test_a_hash_in_the_title_is_not_mistaken_for_the_hashtag():
    """The tags are found as a line, so stray text cannot steal their offsets."""
    text = post_text(milestones(matter(merger_name="#accc Holdings - Acme"))[0])
    facet = tag_facets(text)[0]

    assert facet["index"]["byteStart"] == text.encode("utf-8").rfind(b"#accc")


def test_a_post_record_carries_the_tags_in_byte_order():
    record = post_record(milestones(matter())[0], created_at="2026-09-22T00:00:00Z")
    kinds = [facet["features"][0]["$type"] for facet in record["facets"]]

    assert kinds == ["app.bsky.richtext.facet#tag"] * len(POST_HASHTAGS)
    starts = [facet["index"]["byteStart"] for facet in record["facets"]]
    assert starts == sorted(starts)


def test_more_hashtags_leave_less_room_for_the_title(monkeypatch):
    """Whatever the tag list, the post fits and the title is what gives."""
    monkeypatch.setattr(post_bluesky, "POST_HASHTAGS", ("accc", "auslaw", "mergers"))
    milestone = milestones(matter(merger_name="A " * 400))[0]
    text = post_text(milestone)

    assert len(text) <= MAX_POST_CHARS
    assert text.endswith("#accc #auslaw #mergers")
    assert [f["features"][0]["tag"] for f in tag_facets(text, post_bluesky.POST_HASHTAGS)] == [
        "accc",
        "auslaw",
        "mergers",
    ]


def test_the_post_record_is_a_bluesky_post_with_a_link_card():
    record = post_record(milestones(matter())[0], created_at="2026-09-22T00:00:00Z")

    assert record["$type"] == "app.bsky.feed.post"
    assert record["langs"] == ["en-AU"]
    assert record["embed"]["$type"] == "app.bsky.embed.external"
    assert record["embed"]["external"]["uri"] == "https://mergers.fyi/mergers/MN-01016"


def test_the_card_carries_a_thumbnail_only_when_one_was_uploaded():
    milestone = milestones(matter())[0]
    bare = post_record(milestone, created_at="2026-09-22T00:00:00Z")
    pictured = post_record(milestone, created_at="2026-09-22T00:00:00Z", thumb=BLOB)

    assert "thumb" not in bare["embed"]["external"]
    assert pictured["embed"]["external"]["thumb"] == BLOB


def test_the_card_image_is_the_sites_own_og_image():
    assert config.CARD_IMAGE_PATH.name == "og-image.png"
    assert config.CARD_IMAGE_PATH.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    # Bluesky rejects a thumbnail over 1,000,000 bytes.
    assert config.CARD_IMAGE_PATH.stat().st_size < 1_000_000


def test_a_missing_or_rejected_card_image_falls_back_to_a_text_card(tmp_path):
    assert upload_card_image(FakeClient(), tmp_path / "missing.png") is None
    image = tmp_path / "card.png"
    image.write_bytes(b"png")
    assert upload_card_image(FakeClient(upload_fails=True), image) is None
    client = FakeClient()
    assert upload_card_image(client, image) == BLOB
    assert client.uploads == [(b"png", "image/png")]


def test_the_card_description_has_no_markdown_left_in_it():
    record = post_record(
        milestones(
            matter(
                merger_description=(
                    "Coles Group Limited (**Coles**) operates:\n\n"
                    "* supermarkets; and\n* [liquor stores](https://example.com)."
                )
            )
        )[0],
        created_at="2026-09-22T00:00:00Z",
    )
    assert record["embed"]["external"]["description"] == (
        "Coles Group Limited (Coles) operates: supermarkets; and liquor stores."
    )


def test_plain_text_leaves_ordinary_asterisks_and_numbers_alone():
    assert plain_text("1. *one* and 2*3") == "one and 2*3"
    assert plain_text("updated on 3 September**2026") == "updated on 3 September 2026"
    assert plain_text("Pty Ltd (__Acme__)") == "Pty Ltd (Acme)"


def test_a_long_summary_is_trimmed_to_fit_the_card():
    record = post_record(
        milestones(matter(merger_description="x" * 900))[0], created_at="2026-09-22T00:00:00Z"
    )
    assert len(record["embed"]["external"]["description"]) == 300


DEAL = (
    "CAMP Australia Pty Ltd proposes to acquire 20 outside school hours care "
    "businesses from Jabiru Community Services Limited by way of asset sale."
)


def test_the_card_carries_the_first_sentence_not_a_character_cut():
    record = post_record(
        milestones(matter(merger_description=f"{DEAL} Camp Australia operates OSHC services."))[0],
        created_at="2026-09-22T00:00:00Z",
    )
    assert record["embed"]["external"]["description"] == DEAL


@pytest.mark.parametrize(
    "name",
    [
        "The Carlyle Group Inc.",
        "L'Oréal S.A.",
        "Acme Pty. Limited",
        "Foo Co. Limited",
        "Bar Corp. Australia",
        "Baz Holdings LLC. Australia",
        "Fund II, L.P. Australia",
        "Heineken N.V. Australia",
        "Qux B.V. Australia",
        "Quux plc. Australia",
        "Corge Pte. Ltd",
        "Siemens AG. Australia",
        "Pirelli & C. S.p.A.",
        "Trust (e.g. Smith Family Trust)",
        "Trust (i.e. The Smith Trust)",
        "Fund No. 4",
        "J. Smith",
        "Luxembourg MidCo 4 S.à.r.l. (MidCo)",
    ],
)
def test_a_name_ending_in_an_abbreviation_does_not_end_the_sentence(name):
    text = (
        f"{name} proposes to acquire all of the shares in a widget maker based "
        "in Melbourne, which supplies widgets to retailers across Australia. "
        "The target operates three factories."
    )
    assert first_sentence(text, 500) == text.rsplit(" The target", 1)[0]


def test_a_sentence_can_end_before_a_bracket_or_quote():
    long = "A" * 120 + " acquires Bravo."
    assert first_sentence(f"{long} (B) makes widgets.", 500) == long
    assert first_sentence(f'{long} "B" makes widgets.', 500) == long
    assert first_sentence(f"{long} it continues.", 500) == f"{long} it continues."


def test_a_short_first_sentence_brings_the_second_with_it():
    text = (
        "The Principal Party is Ampol Petroleum Pty Limited (Ampol Australia). "
        "Ampol Australia proposes to acquire a service station in Victoria. "
        "Ampol Australia operates service stations."
    )
    assert first_sentence(text, 500) == (
        "The Principal Party is Ampol Petroleum Pty Limited (Ampol Australia). "
        "Ampol Australia proposes to acquire a service station in Victoria."
    )
    # Only ever two: a short second sentence does not pull in a third.
    assert first_sentence("Short. Also short. Third.", 500) == "Short. Also short."
    assert first_sentence("Only one short sentence.", 500) == "Only one short sentence."


def test_a_first_sentence_over_the_cap_is_cut_with_an_ellipsis():
    text = "word " * 100 + "ends here. Second sentence."
    cut = first_sentence(text, 300)
    assert len(cut) <= 300
    assert cut.endswith("…")
    assert first_sentence(DEAL, len(DEAL)) == DEAL
    assert first_sentence("", 300) == ""


# -- ordering and state -----------------------------------------------------


def test_a_backlog_drains_oldest_first():
    matters = [
        matter("MN-2", effective_notification_datetime="2026-08-20T12:00:00Z"),
        matter("MN-1", effective_notification_datetime="2026-08-15T12:00:00Z"),
    ]
    assert [m.key for m in pending(matters, {})] == [
        "MN-1:notified:2026-08-15",
        "MN-2:notified:2026-08-20",
    ]


def test_posting_is_off_unless_it_is_switched_on(monkeypatch, state_file, capsys):
    use_matters(monkeypatch, [matter()])
    monkeypatch.delenv("ATPROTO_POST_ENABLED", raising=False)
    monkeypatch.setattr(
        post_bluesky, "open_client", lambda **_kwargs: pytest.fail("must not post")
    )

    assert main([]) == 0
    assert not state_file.exists(), "a disabled run must not consume the seed"
    assert "ATPROTO_POST_ENABLED" in capsys.readouterr().err


def test_the_first_enabled_run_seeds_and_posts_nothing(monkeypatch, state_file, fake_client):
    """Switching posting on must not replay the whole register."""
    use_matters(monkeypatch, [matter("MN-1"), matter("MN-2")])
    monkeypatch.setenv("ATPROTO_POST_ENABLED", "true")

    assert main([]) == 0
    assert fake_client.posts == []
    assert sorted(load_state()["posted"]) == [
        "MN-1:notified:2026-08-15",
        "MN-2:notified:2026-08-15",
    ]


def test_what_happens_after_seeding_is_what_gets_posted(monkeypatch, state_file, fake_client):
    use_matters(monkeypatch, [matter("MN-1")])
    monkeypatch.setenv("ATPROTO_POST_ENABLED", "true")
    main([])

    use_matters(monkeypatch, [matter("MN-1"), matter("MN-2")])
    assert main([]) == 0
    assert len(fake_client.posts) == 1
    assert "MN-2" in fake_client.posts[0]["text"]
    assert fake_client.posts[0]["embed"]["external"]["thumb"] == BLOB


def test_a_posted_milestone_is_never_posted_again(monkeypatch, state_file, fake_client):
    use_matters(monkeypatch, [matter("MN-1")])
    monkeypatch.setenv("ATPROTO_POST_ENABLED", "true")
    main([])
    use_matters(monkeypatch, [matter("MN-1"), matter("MN-2")])
    main([])
    fake_client.posts.clear()

    assert main([]) == 0
    assert fake_client.posts == []


def test_max_posts_caps_a_burst(monkeypatch, state_file, fake_client, capsys):
    use_matters(monkeypatch, [matter("MN-1")])
    monkeypatch.setenv("ATPROTO_POST_ENABLED", "true")
    main([])

    use_matters(monkeypatch, [matter(f"MN-{n}") for n in range(1, 9)])
    assert main(["--max-posts", "3"]) == 0
    assert len(fake_client.posts) == 3
    assert "held over" in capsys.readouterr().out


def test_dry_run_needs_neither_the_switch_nor_credentials(monkeypatch, state_file, capsys):
    use_matters(monkeypatch, [matter()])
    monkeypatch.delenv("ATPROTO_POST_ENABLED", raising=False)
    monkeypatch.setattr(
        post_bluesky, "open_client", lambda **_kwargs: pytest.fail("must not post")
    )

    assert main(["--dry-run"]) == 0
    assert "Notified to the ACCC" in capsys.readouterr().out
    assert not state_file.exists()


def test_state_survives_a_round_trip(state_file):
    save_state({"posted": {"MN-1:notified:2026-08-15": {"uri": "at://x"}}})
    assert load_state()["posted"]["MN-1:notified:2026-08-15"]["uri"] == "at://x"


def test_a_re_dated_milestone_is_not_posted_again(monkeypatch, state_file, fake_client):
    """MN-65005 was announced as not approved three times, once per date the
    register gave its determination."""
    decided = dict(accc_determination="Not approved", status="Assessment completed")
    use_matters(monkeypatch, [matter("MN-1")])
    monkeypatch.setenv("ATPROTO_POST_ENABLED", "true")
    main([])

    use_matters(monkeypatch, [matter("MN-1", determination_publication_date="2026-09-22T12:00:00Z", **decided)])
    main([])
    assert len(fake_client.posts) == 1

    use_matters(monkeypatch, [matter("MN-1", determination_publication_date="2026-09-23T12:00:00Z", **decided)])
    assert main([]) == 0
    assert len(fake_client.posts) == 1


def test_state_written_before_the_fix_still_counts_as_posted():
    state = {"posted": {"MN-1:determined:2026-04-16": {"uri": "at://x"}}}
    decided = matter(
        "MN-1", accc_determination="Not approved", determination_publication_date="2026-09-23T12:00:00Z"
    )
    assert [m.key for m in pending([decided], state)] == ["MN-1:notified:2026-08-15"]


def test_a_referral_and_the_phase_2_decision_after_it_are_both_posted(
    monkeypatch, state_file, fake_client
):
    """Once per kind, not once per matter: the referral must not swallow the
    decision it leads to, nor the decision the public benefit steps after it."""
    use_matters(monkeypatch, [matter("MN-1")])
    monkeypatch.setenv("ATPROTO_POST_ENABLED", "true")
    main([])

    referred = dict(
        stage="Phase 2 - detailed assessment",
        phase_1_determination="Referred to phase 2",
        phase_1_determination_date="2026-04-16T12:00:00Z",
    )
    use_matters(monkeypatch, [matter("MN-1", accc_determination="Referred to phase 2", **referred)])
    main([])

    # Decided before the register carries a date: posted now, dated from the
    # determination document on the timeline, and not again once it has one.
    decided = dict(
        referred,
        status="Assessment completed",
        accc_determination="Not approved",
        events=[{"date": "2026-09-22T12:00:00Z", "title": "Phase 2 determination"}],
    )
    use_matters(monkeypatch, [matter("MN-1", **decided)])
    main([])
    assert len(fake_client.posts) == 2

    decided.update(
        phase_2_determination="Not approved",
        phase_2_determination_date="2026-09-22T12:00:00Z",
    )
    use_matters(monkeypatch, [matter("MN-1", **decided)])
    main([])

    public_benefit = dict(
        decided,
        stage="Public benefit phase",
        status="Under assessment",
        accc_determination=None,
        public_benefit_in_progress=True,
        public_benefit_application_date="2026-10-01T12:00:00Z",
    )
    use_matters(monkeypatch, [matter("MN-1", **public_benefit)])
    main([])

    public_benefit.update(
        public_benefits_determination="Approved",
        public_benefits_determination_date="2026-12-10T12:00:00Z",
        public_benefit_in_progress=False,
    )
    use_matters(monkeypatch, [matter("MN-1", **public_benefit)])
    main([])
    main([])

    assert [post["text"].split(":")[0] for post in fake_client.posts] == [
        "Referred to Phase 2",
        "Not approved by the ACCC",
        "Public benefit determination sought",
        "Cleared by the ACCC on public benefit grounds",
    ]
    assert "22 Sep 2026" in fake_client.posts[1]["text"]


# -- a run whose commit was lost -------------------------------------------


def posted(milestone, uri="at://p/old"):
    return {"uri": uri, "value": post_record(milestone, created_at="2026-09-22T00:00:00Z")}


def test_a_recent_post_is_recognised_by_its_card_and_headline():
    notified = milestones(matter())[0]
    recent = [posted(notified)]

    assert already_posted(notified, recent) == "at://p/old"
    other = milestones(matter("MN-2"))[0]
    assert already_posted(other, recent) is None


def test_a_headline_that_prefixes_another_is_not_a_match():
    cleared = milestones(matter(accc_determination="Approved", phase_1_determination="Approved",
                                phase_1_determination_date="2026-09-01T12:00:00Z"))[-1]
    assert cleared.headline == "Cleared by the ACCC"
    lookalike = {
        "uri": "at://p/pb",
        "value": {
            "text": "Cleared by the ACCC on public benefit grounds: Asahi",
            "embed": {"external": {"uri": cleared.url}},
        },
    }
    assert already_posted(cleared, [lookalike]) is None


def test_a_milestone_posted_by_a_run_that_lost_its_commit_is_not_posted_again(
    monkeypatch, state_file, fake_client
):
    use_matters(monkeypatch, [matter("MN-1")])
    monkeypatch.setenv("ATPROTO_POST_ENABLED", "true")
    main([])

    use_matters(monkeypatch, [matter("MN-1"), matter("MN-2")])
    main([])
    assert len(fake_client.posts) == 1

    # That run's commit never reached main: its state is gone, its post is not.
    lost_state = load_state()
    del lost_state["posted"]["MN-2:notified:2026-08-15"]
    save_state(lost_state)

    assert main([]) == 0
    assert len(fake_client.posts) == 1
    assert load_state()["posted"]["MN-2:notified:2026-08-15"]["recovered"] is True


def test_nothing_is_posted_when_recent_posts_cannot_be_read(
    monkeypatch, state_file, fake_client
):
    use_matters(monkeypatch, [matter("MN-1")])
    monkeypatch.setenv("ATPROTO_POST_ENABLED", "true")
    main([])
    use_matters(monkeypatch, [matter("MN-1"), matter("MN-2")])
    fake_client.list_fails = True

    assert main([]) == 1
    assert fake_client.posts == []


def test_each_post_gets_its_own_card_image_and_the_shared_one_is_the_fallback(monkeypatch):
    from scripts.atproto import card_image

    milestone = milestones(matter())[0]
    client = FakeClient()
    assert upload_milestone_card(client, milestone, {"shared": True}) == BLOB
    data, mime = client.uploads[0]
    assert mime == "image/png" and data[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(data) < 1_000_000  # Bluesky's thumbnail limit

    assert upload_milestone_card(FakeClient(upload_fails=True), milestone, {"shared": True}) == {"shared": True}
    monkeypatch.setattr(post_bluesky, "render_card", lambda **_: None)
    assert upload_milestone_card(FakeClient(), milestone, {"shared": True}) == {"shared": True}


def test_card_colour_follows_the_outcome():
    from scripts.atproto.card_image import TONES, tone_for

    assert tone_for("MN-1:determined:2026-09-05", "Cleared by the ACCC") == "cleared"
    assert tone_for("MN-1:determined:2026-09-05", "Not approved by the ACCC") == "refused"
    assert tone_for("MN-1:public-benefit-determined:undated", "Cleared by the ACCC on public benefit grounds") == "cleared"
    assert tone_for("MN-1:phase-2:2026-09-05", "Referred to Phase 2") == "phase-2"
    assert tone_for("MN-1:tribunal:2026-09-05", "Under review in the Competition Tribunal") == "contested"
    assert tone_for("MN-1:notified:2026-09-05", "Notified to the ACCC") == "live"
    assert set(TONES) >= {"cleared", "refused", "ceased", "phase-2", "contested", "live"}


def test_a_very_long_title_still_renders():
    from scripts.atproto.card_image import render_card

    png = render_card(key="MN-1:notified:2026-09-05", headline="Notified to the ACCC",
                      title="Supercalifragilistic " * 40, detail="MN-1 · Phase 1")
    assert png is not None and png[:8] == b"\x89PNG\r\n\x1a\n"


# -- remedy offers ------------------------------------------------------------


def remedy(date, title="Remedy offer - Asahi - Warehouse"):
    return {"date": f"{date}T12:00:00Z", "title": title}


def remedy_keys(record):
    return [m.key for m in milestones(record) if ":remedy-offer-" in m.key]


def test_a_remedy_offer_made_after_filing_is_a_milestone():
    record = matter(events=[remedy("2026-10-01")])
    assert remedy_keys(record) == ["MN-01016:remedy-offer-1:2026-10-01"]


def test_a_remedy_offer_filed_with_the_notification_is_not_news():
    record = matter(
        original_notification_datetime="2026-08-15T12:00:00Z",
        events=[remedy("2026-08-15"), remedy("2026-08-18", "Remedy offer - re-upload"),
                remedy("2026-10-01", "Remedy offer - revised")],
    )
    assert remedy_keys(record) == ["MN-01016:remedy-offer-1:2026-10-01"]


def test_one_milestone_per_offer_not_per_document():
    record = matter(events=[
        remedy("2026-10-01"),
        remedy("2026-10-01", "Draft s87B Undertaking - Asahi"),
        remedy("2026-10-01", "Remedy offer - public benefit phase - Asahi"),
        remedy("2026-10-01", "Asahi - Questionnaire - Remedy Offer"),
        remedy("2026-10-02", "Timeline extended by 15 business days – following remedy offered by parties"),
        remedy("2026-10-08"),  # the same document re-uploaded
        remedy("2026-11-20", "Remedy offer - revised - Asahi"),
    ])
    assert remedy_keys(record) == [
        "MN-01016:remedy-offer-1:2026-10-01",
        "MN-01016:remedy-offer-2:2026-11-20",
    ]


def test_a_redated_remedy_offer_is_not_posted_again():
    posted = {"posted": {"MN-01016:remedy-offer-1:2026-10-01": {"uri": "at://x"}}}
    record = matter(events=[remedy("2026-10-02")])
    due = [m.key for m in pending([record], posted)]
    assert not [k for k in due if ":remedy-offer-" in k]


OFFER_1 = "MN-01016:remedy-offer-1:2026-10-01"
OFFER_2 = "MN-01016:remedy-offer-2:2026-11-20"


@pytest.fixture
def first_offer_posted(monkeypatch, state_file, fake_client):
    """A matter whose first remedy offer was posted by an ordinary run, and
    which has since had a second one."""
    monkeypatch.setenv("ATPROTO_POST_ENABLED", "true")
    use_matters(monkeypatch, [matter()])
    main([])  # seeds
    use_matters(monkeypatch, [matter(events=[remedy("2026-10-01")])])
    main([])
    assert len(fake_client.posts) == 1
    use_matters(monkeypatch, [matter(events=[
        remedy("2026-10-01"), remedy("2026-11-20", "Remedy offer - revised - Asahi"),
    ])])
    return fake_client


def forget(*keys):
    """Drop milestones from the state, as a run whose commit was lost does."""
    state = load_state()
    for key in keys:
        del state["posted"][key]
    save_state(state)


def test_a_second_remedy_offer_is_posted_while_the_first_is_still_recent(first_offer_posted):
    assert main([]) == 0
    assert len(first_offer_posted.posts) == 2
    assert "20 Nov 2026" in first_offer_posted.posts[1]["text"]
    assert "recovered" not in load_state()["posted"][OFFER_2]


def test_a_second_remedy_offer_whose_state_was_lost_is_not_posted_again(first_offer_posted):
    main([])
    forget(OFFER_2)
    assert main([]) == 0
    assert len(first_offer_posted.posts) == 2
    entry = load_state()["posted"][OFFER_2]
    assert entry["recovered"] is True and entry["uri"].endswith("/2")


def test_two_offers_whose_state_was_lost_each_recover_their_own_post(first_offer_posted):
    main([])
    posted = load_state()["posted"]
    own = {key: posted[key]["uri"] for key in (OFFER_1, OFFER_2)}
    forget(OFFER_1, OFFER_2)
    assert main([]) == 0
    assert len(first_offer_posted.posts) == 2
    posted = load_state()["posted"]
    assert {key: posted[key]["uri"] for key in own} == own


def test_one_post_is_not_recovered_for_two_offers_in_the_same_run(first_offer_posted):
    # The first offer's state was lost, and the second has never been posted.
    forget(OFFER_1)
    assert main([]) == 0
    assert len(first_offer_posted.posts) == 2
    posted = load_state()["posted"]
    assert posted[OFFER_1]["recovered"] is True
    assert "recovered" not in posted[OFFER_2]


# --- The Competition Tribunal's decision --------------------------------------

def refused(**appeal):
    """A refused matter whose refusal went to the Tribunal (Coles – Kalgoorlie)."""
    return matter(
        status="Assessment completed",
        stage="Phase 2 - detailed assessment",
        accc_determination="Not approved",
        phase_1_determination="Referred to phase 2",
        phase_1_determination_date="2026-01-29T12:00:00Z",
        phase_2_determination="Not approved",
        phase_2_determination_date="2026-07-01T12:00:00Z",
        appeal={"filed_date": "2026-07-15", "tribunal_number": "ACT 1 of 2026", **appeal},
    )


def _decided(record):
    return [m for m in milestones(record) if m.key.split(":")[1] == "tribunal-decided"]


def test_a_running_review_has_no_decision_to_post():
    assert _decided(refused(status="current")) == []


@pytest.mark.parametrize("outcome, stands, conditions, headline", [
    ("affirmed", "Not approved", None, "Competition Tribunal affirms ACCC decision not to clear"),
    ("dismissed", "Not approved", None, "Competition Tribunal affirms ACCC decision not to clear"),
    ("affirmed", "Approved", None, "Competition Tribunal affirms ACCC decision to clear"),
    ("set_aside", "Approved", None,
     "Competition Tribunal sets aside ACCC decision and clears acquisition"),
    ("set_aside", "Approved", True,
     "Competition Tribunal sets aside ACCC decision and clears acquisition with conditions"),
    ("set_aside", "Not approved", None, "Competition Tribunal sets aside ACCC decision to clear"),
    ("set_aside", None, None, "Competition Tribunal sets aside ACCC decision"),
    ("varied", "Approved", False, "Competition Tribunal varies ACCC determination"),
])
def test_a_decision_is_posted_as_what_now_stands(outcome, stands, conditions, headline):
    record = refused(status="concluded", outcome=outcome, effective_determination=stands,
                     effective_has_conditions=conditions, concluded_date="2026-12-22")
    [found] = _decided(record)
    assert found.headline == headline
    assert found.key == "MN-01016:tribunal-decided:2026-12-22"
    assert found.detail == "MN-01016 · ACT 1 of 2026 · 22 Dec 2026"
    assert post_text(found).startswith(f"{headline}: Asahi - Warehouse site\n")


def test_a_withdrawn_review_decides_nothing_and_is_not_posted():
    record = refused(status="concluded", outcome="withdrawn", concluded_date="2026-12-22")
    assert _decided(record) == []


def test_a_decision_without_a_date_is_still_posted():
    record = refused(status="concluded", outcome="affirmed", effective_determination="Not approved")
    [found] = _decided(record)
    assert found.date == "undated"


def test_the_lodgement_already_posted_does_not_hold_back_the_decision():
    record = refused(status="concluded", outcome="affirmed",
                     effective_determination="Not approved", concluded_date="2026-12-22")
    state = {"posted": {m.key: "at://x" for m in milestones(record)
                        if m.key.split(":")[1] != "tribunal-decided"}}
    assert [m.key for m in pending([record], state)] == ["MN-01016:tribunal-decided:2026-12-22"]


def test_every_decision_headline_is_its_own_prefix_for_recognising_a_post():
    # already_posted matches a headline up to the ": " before the title, so
    # one decision headline that begins another must still tell them apart.
    from scripts.atproto.post_bluesky import TRIBUNAL_DECISION_HEADLINES

    for headline in TRIBUNAL_DECISION_HEADLINES:
        others = [h for h in TRIBUNAL_DECISION_HEADLINES if h != headline]
        assert not any(f"{headline}: ".startswith(f"{o}: ") for o in others)
