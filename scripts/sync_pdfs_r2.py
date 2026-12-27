#!/usr/bin/env python3
"""Mirror data/raw/matters' PDFs into the R2 bucket the site serves them from.

The PDFs used to be copied into every deployment: some 1,500 files and 390 MB
that hardly change, against Cloudflare Pages' 20,000-file cap and its 25 MiB
limit per file. With an R2 bucket bound to the Pages project as ``PDFS``
(wrangler.toml), scripts/build.sh leaves them out and the Pages Function reads
them from the bucket instead, at the same URLs. This script keeps the bucket in
step. The repository stays the source of truth: the pipeline still commits and
parses the files, and the bucket can be rebuilt from it at any time.

pipeline.yml runs it before the commit, so a document is in the bucket before
the data that links to it goes live. It works from a comparison of the two, not
from "what this run changed", so a run that fails is made good by the next one,
and a run with less time than it needs is carried on by the next. Filling an
empty bucket takes about eight minutes, which is what sync-pdfs.yml is for.

An object is named by its path under data/raw/matters, as ``pdfKey`` in
functions/_lib/pdf-bucket.js reads it back. Two files are the same if the
object's ETag is the file's MD5, which is what R2 gives an object uploaded in
one request.

A PDF that has gone from the repository is deleted from the bucket, or taking a
document down here would leave it up on the site. Not at once: only when the
last commit doesn't have it either, since the live site links to what that
commit had. And never many at a time (``--max-prune``), nor any at all when there
are no local PDFs, in case the checkout is what's wrong. Cloudflare's cache can
go on serving it for days after that, unless it is purged: see "Caching" in
docs/deployment.md.

Needs R2_PDF_BUCKET, CLOUDFLARE_API_TOKEN (with Workers R2 Storage: Edit) and
CLOUDFLARE_ACCOUNT_ID. Without a bucket name it does nothing, unless
wrangler.toml already has the site reading from one, which is an error: nothing
would be putting new documents where readers are sent for them.

Usage:
    python -m scripts.sync_pdfs_r2             # bring the bucket up to date
    python -m scripts.sync_pdfs_r2 --dry-run   # say what would change
"""

import argparse
import hashlib
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import quote

import requests

from scripts.compress_pdfs import TEMP_SUFFIX
from scripts.paths import REPO_ROOT
from scripts.r2_binding import bound_bucket

API_BASE = "https://api.cloudflare.com/client/v4"

MATTERS_DIR = Path("data/raw/matters")

# The API allows 1,200 requests per five minutes across the whole account, and
# blocks everything for the next five once that is passed. This is 1,000, which
# leaves room for a deploy running at the same time.
REQUEST_INTERVAL = 0.3
UPLOAD_THREADS = 4
ATTEMPTS = 4

# Uploads that fail for good before the rest aren't tried: a token that can list
# the bucket but not write to it would fail every one of them.
GIVE_UP_AFTER = 5

# Enough to fill an empty bucket: ~1,550 uploads at that pace is about eight
# minutes. pipeline.yml allows itself less.
DEFAULT_MAX_SECONDS = 600

# A register document is rarely withdrawn, so more than this at once is likelier
# to be a fault here than a decision there.
DEFAULT_MAX_PRUNE = 25


class SyncError(Exception):
    """Something to report and fail on, already in words a person can act on."""


@dataclass(frozen=True)
class RemoteObject:
    etag: str
    size: int


def local_pdfs(root: Path) -> dict[str, Path]:
    """Every mirrored PDF, by object key. The files build.sh would deploy."""
    base = root / MATTERS_DIR
    return {
        path.relative_to(base).as_posix(): path
        for path in base.rglob("*.pdf")
        if path.is_file() and not path.name.endswith(TEMP_SUFFIX)
    }


def committed_keys(root: Path) -> set[str]:
    """Object keys of the PDFs in the last commit, which the live site may link to."""
    listing = subprocess.run(
        ["git", "ls-tree", "-r", "-z", "--name-only", "HEAD", "--", f"{MATTERS_DIR.as_posix()}/"],
        cwd=root, check=True, capture_output=True,
    ).stdout.decode("utf-8")
    prefix = f"{MATTERS_DIR.as_posix()}/"
    return {name.removeprefix(prefix) for name in listing.split("\0") if name.endswith(".pdf")}


def _md5(path: Path) -> str:
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, lambda: hashlib.md5(usedforsecurity=False)).hexdigest()


def in_step(path: Path, remote: Optional[RemoteObject], digests: dict[Path, str]) -> bool:
    """Whether the bucket's copy of ``path`` is that file.

    ``digests`` holds the MD5s already worked out, and gains any this needs.
    """
    if remote is None or remote.size != path.stat().st_size:
        return False
    # An object somebody uploaded in parts has "{hash}-{parts}" for an ETag,
    # which can't be compared. The size, already checked, has to do.
    if "-" in remote.etag:
        return True
    if path not in digests:
        digests[path] = _md5(path)
    return remote.etag == digests[path]


class Bucket:
    """The few calls this needs of the R2 REST API, paced and retried."""

    def __init__(self, name: str, account_id: str, token: str):
        self.name = name
        self._url = f"{API_BASE}/accounts/{account_id}/r2/buckets/{name}/objects"
        self._auth = {"Authorization": f"Bearer {token}"}
        self._pace = threading.Lock()
        self._next_request = 0.0
        self._sessions = threading.local()

    def _session(self) -> requests.Session:
        session = getattr(self._sessions, "session", None)
        if session is None:
            session = requests.Session()
            self._sessions.session = session
        return session

    def _wait_turn(self) -> None:
        with self._pace:
            now = time.monotonic()
            wait = self._next_request - now
            self._next_request = max(now, self._next_request) + REQUEST_INTERVAL
        if wait > 0:
            time.sleep(wait)

    def _back_off(self, delay: float) -> None:
        with self._pace:
            self._next_request = max(self._next_request, time.monotonic() + delay)

    def _request(self, method: str, url: str, **kwargs) -> requests.Response:
        headers = {**self._auth, **kwargs.pop("headers", {})}
        session = self._session()
        for attempt in range(1, ATTEMPTS + 1):
            self._wait_turn()
            try:
                response = session.request(method, url, headers=headers, timeout=120, **kwargs)
            except requests.RequestException as err:
                # Named by type: the message can quote the whole request.
                problem, delay = type(err).__name__, 2 ** attempt
            else:
                if response.status_code != 429 and response.status_code < 500:
                    return response
                problem = f"HTTP {response.status_code}"
                retry_after = response.headers.get("Retry-After", "")
                delay = min(int(retry_after), 300) if retry_after.isdigit() else 2 ** attempt
                if response.status_code == 429:
                    # Hold every upload thread back, not only this one.
                    self._back_off(delay)
            if attempt < ATTEMPTS:
                time.sleep(delay)
        raise SyncError(f"{method} failed {ATTEMPTS} times, last with {problem}")

    def _check(self, response: requests.Response, doing: str, *, expect_json: bool = False) -> dict:
        try:
            body = response.json()
            is_json = isinstance(body, dict)
        except ValueError:
            body, is_json = {}, False
        if response.ok and (body.get("success") is True if expect_json else body.get("success", True)):
            if not expect_json or is_json:
                return body
        if response.ok and expect_json and not is_json:
            raise SyncError(f"Could not {doing}: expected JSON from the API (HTTP {response.status_code})")
        detail = "; ".join(
            f"{e.get('message')} ({e.get('code')})" for e in body.get("errors") or []
        ) or f"HTTP {response.status_code}"
        hint = ""
        if response.status_code in (401, 403):
            hint = (
                ". Check that CLOUDFLARE_API_TOKEN has the Workers R2 Storage: Edit "
                "permission and that R2 is enabled on the account"
            )
        elif response.status_code == 404:
            hint = f". Check that there is a bucket called {self.name}"
        raise SyncError(f"Could not {doing}: {detail}{hint}")

    def list(self) -> dict[str, RemoteObject]:
        """Every object in the bucket, by key."""
        objects: dict[str, RemoteObject] = {}
        cursor = None
        while True:
            params = {"per_page": 1000, **({"cursor": cursor} if cursor else {})}
            body = self._check(
                self._request("GET", self._url, params=params), f"list {self.name}", expect_json=True,
            )
            items = body.get("result")
            if not isinstance(items, list):
                raise SyncError(f"Could not list {self.name}: unexpected listing shape")
            for item in items:
                objects[item["key"]] = RemoteObject(item["etag"].strip('"'), int(item["size"]))
            info = body.get("result_info") or {}
            if not info.get("is_truncated"):
                return objects
            if not info.get("cursor") or info["cursor"] == cursor:
                raise SyncError(f"Could not list {self.name}: a page came back with no way to the next")
            cursor = info["cursor"]

    def put(self, key: str, path: Path) -> None:
        self._check(
            self._request(
                "PUT", f"{self._url}/{quote(key)}",
                data=path.read_bytes(), headers={"Content-Type": "application/pdf"},
            ),
            f"upload {key}",
        )

    def delete(self, key: str) -> None:
        response = self._request("DELETE", f"{self._url}/{quote(key)}")
        if response.status_code != 404:
            self._check(response, f"delete {key}")


def sync(root: Path, bucket: Bucket, *, dry_run: bool, max_seconds: float, max_prune: int) -> None:
    """Bring ``bucket`` in step with the PDFs under ``root``. Raises SyncError."""
    local = local_pdfs(root)
    if not local:
        raise SyncError(f"No PDFs under {MATTERS_DIR}, so there is nothing to compare the bucket with")
    committed = committed_keys(root)
    remote = bucket.list()

    digests: dict[Path, str] = {}
    # This run's new documents first, in case there isn't time for everything.
    uploads = sorted(
        (key for key, path in local.items() if not in_step(path, remote.get(key), digests)),
        key=lambda key: (key in committed, key),
    )
    # Only what this script could have put there: a PDF filed under something.
    gone = sorted(
        key for key in remote
        if key not in local and key not in committed and key.endswith(".pdf") and "/" in key
    )
    print(f"{bucket.name}: {len(local) - len(uploads):,} of {len(local):,} PDFs in step, "
          f"{len(uploads):,} to upload, {len(gone):,} to delete", flush=True)
    if dry_run:
        for key in uploads:
            print(f"  would upload {key}")
        for key in gone:
            print(f"  would delete {key}")
        return

    problems: list[str] = []
    deadline = time.monotonic() + max_seconds

    late: list[str] = []

    def upload(key: str) -> None:
        if len(problems) >= GIVE_UP_AFTER:
            return
        if time.monotonic() > deadline:
            late.append(key)
            return
        try:
            bucket.put(key, local[key])
        except SyncError as err:
            problems.append(str(err))
        else:
            # The newline goes in the same write, or the threads' lines can mix.
            print(f"  uploaded {key}\n", end="", flush=True)

    with ThreadPoolExecutor(UPLOAD_THREADS) as pool:
        list(pool.map(upload, uploads))
    if late:
        problems.append(f"Ran out of time with {len(late):,} PDF(s) still to upload. "
                        "Run it again to carry on from there")

    if len(gone) > max_prune:
        problems.append(f"{len(gone):,} PDFs in the bucket are no longer in the repository. That is "
                        "too many to delete unasked: if it is right, run this by hand with "
                        f"--max-prune {len(gone)}")
    else:
        for key in gone:
            try:
                bucket.delete(key)
                print(f"  deleted {key}", flush=True)
            except SyncError as err:
                problems.append(str(err))

    # Don't take the API's word for an upload: see what the bucket now holds.
    if uploads:
        remote = bucket.list()
        missing = [key for key, path in local.items() if not in_step(path, remote.get(key), digests)]
        print(f"{bucket.name}: now holds {len(local) - len(missing):,} of {len(local):,} PDFs", flush=True)
        if missing and not problems:
            problems.append(f"{len(missing):,} PDF(s) didn't arrive as uploaded, e.g. {missing[0]}")
    if problems:
        extra = f" (and {len(problems) - 1:,} more like it)" if len(problems) > 1 else ""
        raise SyncError(problems[0] + extra)


def main(argv: Optional[list[str]] = None, root: Path = REPO_ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--dry-run", action="store_true", help="say what would change, change nothing")
    parser.add_argument("--max-seconds", type=float, default=DEFAULT_MAX_SECONDS,
                        help="stop starting uploads after this long (default: %(default)s)")
    parser.add_argument("--max-prune", type=int, default=DEFAULT_MAX_PRUNE,
                        help="delete at most this many objects, or none (default: %(default)s)")
    args = parser.parse_args(argv)

    name = os.environ.get("R2_PDF_BUCKET", "").strip()
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    account_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    bound = bound_bucket(root)
    try:
        if not name:
            if bound:
                raise SyncError(f"The site reads PDFs from {bound} (wrangler.toml) but R2_PDF_BUCKET "
                                "isn't set, so new ones aren't reaching it")
            print("R2_PDF_BUCKET not set, PDFs are deployed with the site; nothing to sync")
            return 0
        if bound and bound != name:
            raise SyncError(f"R2_PDF_BUCKET is {name} but the site reads PDFs from {bound} (wrangler.toml)")
        if not token or not account_id:
            raise SyncError("R2_PDF_BUCKET is set but CLOUDFLARE_API_TOKEN or CLOUDFLARE_ACCOUNT_ID isn't")
        sync(root, Bucket(name, account_id, token), dry_run=args.dry_run,
             max_seconds=args.max_seconds, max_prune=args.max_prune)
    except SyncError as err:
        print(f"::error title=PDF bucket out of step::{err}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
