"""Tests for the Standard.site records and their publisher."""

import json
import re

import pytest

from scripts.atproto import config, publish_standard_site, standard_site
from scripts.atproto.client import XrpcError
from scripts.atproto.standard_site import Document

DID = "did:plc:example"
TID = re.compile(r"^[234567a-j][234567a-z]{12}$")


class FakeClient:
    def __init__(self):
        self.records = {}
        self.uploads = []
        self.fail_on = set()

    def upload_blob(self, data, mime_type):
        self.uploads.append(mime_type)
        return {"$type": "blob", "size": len(data)}

    def put_record(self, collection, rkey, record, validate=None):
        if record.get("path", collection) in self.fail_on:
            raise XrpcError("refused")
        uri = f"at://{DID}/{collection}/{rkey}"
        self.records[uri] = record
        return {"uri": uri, "cid": f"cid-{rkey}"}


@pytest.fixture
def client(monkeypatch, tmp_path):
    fake = FakeClient()
    monkeypatch.setenv("ATPROTO_DID", DID)
    monkeypatch.setenv("ATPROTO_STANDARD_SITE_ENABLED", "true")
    monkeypatch.setattr(config, "STANDARD_SITE_STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(
        publish_standard_site, "open_client", lambda **_: (fake, config.load_identity())
    )
    return fake


def use(monkeypatch, *documents):
    monkeypatch.setattr(standard_site, "load_documents", lambda: list(documents))


def state():
    return json.loads(config.STANDARD_SITE_STATE_PATH.read_text())


REPORT = Document(path="/quarterly/26Q3", title="Q3", published="2026-10-23")
DIGEST = Document(path="/digest/2026-12-14", title="Week", published="2026-12-14")


def test_rkeys_are_stable_valid_tids_in_date_order():
    # Pinned: a changed key orphans the live record and publishes a duplicate.
    assert standard_site.publication_rkey() == "3n5b2fcibxcbl"
    assert standard_site.mint_rkey("/quarterly/26Q3", "2026-10-23") == "3mykmvs7riri7"
    keys = [standard_site.mint_rkey(f"/x/{d}", f"2026-10-{d}") for d in range(10, 30)]
    assert all(TID.match(key) for key in keys)
    assert keys == sorted(keys)


def test_real_quarters_become_valid_documents():
    documents = standard_site.quarterly_documents()
    assert documents
    for document in documents:
        record = standard_site.document_record(document, publication_uri="at://x/y/z")
        assert re.match(r"^/quarterly/\d\dQ[1-4]$", record["path"])
        assert re.match(r"^\d{4}-\d\d-\d\dT00:00:00\.000Z$", record["publishedAt"])
        assert record["title"] and record["description"]
        assert "](" not in record["textContent"]


def test_commentary_markdown_becomes_plain_text():
    assert (
        standard_site._plain("The **first** [appeal](https://x.y/a_b), _so far_, of WA_1.")
        == "The first appeal, so far, of WA_1."
    )
    assert standard_site._plain("*Once* **re**filed, see a_b_c.") == "Once refiled, see a_b_c."


def test_updated_only_when_it_moved():
    same = Document(path="/a", title="A", published="2026-01-01", updated="2026-01-01")
    moved = Document(path="/a", title="A", published="2026-01-01", updated="2026-01-02")
    assert "updatedAt" not in standard_site.document_record(same, publication_uri="at://p")
    assert (
        standard_site.document_record(moved, publication_uri="at://p")["updatedAt"]
        == "2026-01-02T00:00:00.000Z"
    )


def test_publishes_then_has_nothing_to_do(client, monkeypatch):
    # A second kind of document needs nothing from the publisher.
    use(monkeypatch, REPORT, DIGEST)
    assert publish_standard_site.main([]) == 0
    published = state()
    assert set(published["documents"]) == {REPORT.path, DIGEST.path}
    publication = published["publication"]["uri"]
    assert client.records[publication]["icon"]["$type"] == "blob"
    for entry in published["documents"].values():
        assert client.records[entry["uri"]]["site"] == publication

    client.records.clear()
    assert publish_standard_site.main([]) == 0
    assert client.records == {}


def test_a_late_cover_rewrites_the_same_record(client, monkeypatch, tmp_path):
    cover = tmp_path / "26q3.png"
    document = Document(path="/quarterly/26Q3", title="Q3", published="2026-10-23", cover=cover)
    use(monkeypatch, document)
    publish_standard_site.main([])
    uri = state()["documents"][document.path]["uri"]
    assert "coverImage" not in client.records[uri]

    cover.write_bytes(b"png")
    client.records.clear()
    publish_standard_site.main([])
    assert list(client.records) == [uri]
    assert "coverImage" in client.records[uri]


def test_keeps_its_key_when_dates_move_and_when_state_is_lost(client, monkeypatch):
    use(monkeypatch, REPORT)
    publish_standard_site.main([])
    uri = state()["documents"][REPORT.path]["uri"]

    use(monkeypatch, Document(path=REPORT.path, title="Q3", published="2026-11-01"))
    publish_standard_site.main([])
    assert state()["documents"][REPORT.path]["uri"] == uri

    config.STANDARD_SITE_STATE_PATH.unlink()
    use(monkeypatch, REPORT)
    publish_standard_site.main([])
    assert state()["documents"][REPORT.path]["uri"] == uri


def test_a_vanished_document_is_left_published(client, monkeypatch):
    use(monkeypatch, REPORT)
    publish_standard_site.main([])
    use(monkeypatch)
    assert publish_standard_site.main([]) == 0
    assert REPORT.path in state()["documents"]


def test_no_documents_without_a_publication(client, monkeypatch):
    use(monkeypatch, REPORT)
    client.fail_on = {standard_site.PUBLICATION_COLLECTION}
    assert publish_standard_site.main([]) == 1
    assert client.records == {}
    assert not config.STANDARD_SITE_STATE_PATH.exists()


def test_one_failed_document_does_not_cost_the_others(client, monkeypatch):
    use(monkeypatch, REPORT, DIGEST)
    client.fail_on = {REPORT.path}
    assert publish_standard_site.main([]) == 1
    assert set(state()["documents"]) == {DIGEST.path}


def test_state_for_another_account_is_ignored(client, monkeypatch):
    use(monkeypatch, REPORT)
    publish_standard_site.main([])
    assert publish_standard_site.load_state("did:plc:other")["documents"] == {}


@pytest.mark.parametrize("value", ["", "false"])
def test_inert_until_switched_on(client, monkeypatch, value):
    monkeypatch.setenv("ATPROTO_STANDARD_SITE_ENABLED", value)
    use(monkeypatch, REPORT)
    assert publish_standard_site.main([]) == 0
    assert client.records == {}


def test_dry_run_writes_nothing(client, monkeypatch, capsys):
    monkeypatch.delenv("ATPROTO_STANDARD_SITE_ENABLED")
    use(monkeypatch, REPORT)
    assert publish_standard_site.main(["--dry-run"]) == 0
    assert client.records == {}
    assert not config.STANDARD_SITE_STATE_PATH.exists()
    assert "/quarterly/26Q3" in capsys.readouterr().out
