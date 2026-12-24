"""Publish the site and its articles as ``site.standard.*`` records.

One publication record for mergers.fyi and one document record for everything
``standard_site.load_documents`` returns. Runs are incremental: the state file
holds a digest of each record as last written.

The state file is also what the frontend build reads
(``frontend/prerender.js``) to write ``/.well-known/site.standard.publication``
and the ``<link>`` tags readers verify a record by. Those appear only for
records that have actually been published, and disappear with the file.

Nothing is ever deleted: a document that stops being generated is far likelier
to be a bad run than a retraction, so it is reported and left alone.

Inert unless ``ATPROTO_STANDARD_SITE_ENABLED`` is set, on top of the usual
credentials.

Usage:
    python -m scripts.atproto.publish_standard_site [--dry-run]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import sys
from pathlib import Path

from scripts.atproto import config, standard_site
from scripts.atproto.client import AtprotoClient, XrpcError
from scripts.atproto.connect import open_client
from scripts.atproto.records import record_digest

STATE_VERSION = 1


def empty_state(did: str) -> dict:
    return {"version": STATE_VERSION, "did": did, "publication": None, "documents": {}}


def load_state(did: str, path: Path | None = None) -> dict:
    """The state for ``did``'s repo; blank if the file is about another one."""
    path = path or config.STANDARD_SITE_STATE_PATH
    if not path.exists():
        return empty_state(did)
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        # A truncated or hand-mangled file shouldn't stop publishing; starting
        # blank re-derives rkeys from each document's path and date, so the
        # same records are rewritten rather than duplicated.
        return empty_state(did)
    if not isinstance(state, dict) or state.get("version") != STATE_VERSION or state.get("did") != did:
        return empty_state(did)
    return state


def save_state(state: dict, path: Path | None = None) -> None:
    path = path or config.STANDARD_SITE_STATE_PATH
    # The other atproto state writers create their directory; match them so a
    # fresh checkout (or a moved STANDARD_SITE_STATE_PATH) doesn't crash after
    # the records have already been written.
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(state, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def read_image(path: Path | None) -> bytes | None:
    """An image's bytes, or ``None`` if it is missing or over the lexicon's cap.

    A new quarter's card is drawn by a workflow that runs after the pipeline,
    so its first publish goes without and the next run adds it.
    """
    if path is None or not path.exists():
        return None
    data = path.read_bytes()
    if len(data) > standard_site.MAX_IMAGE_BYTES:
        print(f"  {path.name} is over the image size limit, leaving it out", file=sys.stderr)
        return None
    return data


def digest(record: dict, image: bytes | None) -> str:
    """Content hash of a record and the image that will be attached to it."""
    fingerprint = hashlib.sha256(image).hexdigest() if image else ""
    return record_digest({**record, "image": fingerprint})


def _write(
    client: AtprotoClient,
    collection: str,
    rkey: str,
    record: dict,
    image_field: str,
    image_path: Path | None,
) -> dict:
    """Upload the image, write the record, return its state entry."""
    image = read_image(image_path)
    entry_digest = digest(record, image)
    if image:
        mime_type = mimetypes.guess_type(image_path.name)[0] or "image/png"
        record = {**record, image_field: client.upload_blob(image, mime_type)}
    result = client.put_record(collection, rkey, record)
    # uri and cid together are a strong reference, which is what a Bluesky post
    # needs to carry to get the richer link card.
    return {"uri": result["uri"], "cid": result.get("cid", ""), "digest": entry_digest}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Print the plan, write nothing.")
    args = parser.parse_args(argv)

    if not args.dry_run and not config.standard_site_enabled():
        print("ATPROTO_STANDARD_SITE_ENABLED is not set - skipping. See docs/atproto.md.")
        return 0
    did = config.load_identity().did
    if not did:
        print("No DID in atproto/identity.json - skipping. See docs/atproto.md.")
        return 0

    state = load_state(did)
    documents = standard_site.load_documents()

    publication_rkey = standard_site.publication_rkey()
    publication_uri = standard_site.at_uri(
        did, standard_site.PUBLICATION_COLLECTION, publication_rkey
    )
    publication = standard_site.publication_record()
    icon = standard_site.PUBLICATION_ICON
    publication_stale = (state["publication"] or {}).get("digest") != digest(
        publication, read_image(icon)
    )

    writes = []
    for document in documents:
        known = state["documents"].get(document.path) or {}
        record = standard_site.document_record(document, publication_uri=publication_uri)
        if known.get("digest") == digest(record, read_image(document.cover)):
            continue
        # The key a document was published under is kept, whatever its date
        # says now.
        # ``known`` can be a partial entry (e.g. a digest with no URI from an
        # interrupted run); only reuse a key that was actually recorded.
        rkey = (
            known["uri"].rsplit("/", 1)[-1]
            if known.get("uri")
            else standard_site.mint_rkey(document.path, document.published)
        )
        writes.append((document, rkey, record))

    for path in sorted(set(state["documents"]) - {d.path for d in documents}):
        print(f"::warning::{path} is published but no longer generated; leaving its record")

    print(
        f"Publication {'to write' if publication_stale else 'unchanged'}; "
        f"{len(documents)} documents, {len(writes)} to write."
    )

    if args.dry_run:
        if publication_stale:
            print(f"\n{publication_uri}")
            print(json.dumps(publication, indent=2, ensure_ascii=False))
        for _, rkey, record in writes:
            print(f"\n{standard_site.at_uri(did, standard_site.DOCUMENT_COLLECTION, rkey)}")
            print(json.dumps(record, indent=2, ensure_ascii=False))
        return 0

    if not publication_stale and not writes:
        return 0
    opened = open_client()
    if opened is None:
        return 0
    client, _ = opened

    failures = 0
    try:
        if publication_stale:
            try:
                state["publication"] = _write(
                    client,
                    standard_site.PUBLICATION_COLLECTION,
                    publication_rkey,
                    publication,
                    "icon",
                    icon,
                )
            except XrpcError as exc:
                print(f"  FAILED  publication: {exc}", file=sys.stderr)
                failures += 1
                if not state["publication"]:
                    # Documents would point at a record that doesn't exist.
                    return 1

        for document, rkey, record in writes:
            try:
                state["documents"][document.path] = _write(
                    client,
                    standard_site.DOCUMENT_COLLECTION,
                    rkey,
                    record,
                    "coverImage",
                    document.cover,
                )
            except XrpcError as exc:
                print(f"  FAILED  {document.path}: {exc}", file=sys.stderr)
                failures += 1
                continue
            print(f"  wrote   {document.path}")
    finally:
        if state["publication"]:
            save_state(state)

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
