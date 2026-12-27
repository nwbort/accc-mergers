#!/usr/bin/env python3
"""Check a Cloudflare Pages deployment serves what it should, by asking it.

deploy-site.yml runs this against each deployment's own address once it is
uploaded. An upload can succeed and still be wrong in ways nothing else reports:
a binding that didn't come with it, Functions left out, or PDFs that are
neither deployed nor in the bucket.

Usage (from the repository root, after scripts/build.sh):
    python -m scripts.check_deployment https://1a2b3c4d.mergers-fyi.pages.dev
"""

import argparse
import http.client
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, NamedTuple, Optional
from urllib.parse import quote

from scripts.compress_pdfs import PAGES_ASSET_LIMIT, TEMP_SUFFIX
from scripts.paths import REPO_ROOT
from scripts.r2_binding import bound_bucket

MANIFEST = Path("frontend/dist/data/manifest.json")

# A new deployment doesn't answer everywhere at once. The first one to production
# was live and complete, and 27 seconds in its API was still a "404 text/html",
# which nothing here sends but Cloudflare does for an address it doesn't know.
PATIENCE_SECONDS = 180
WAIT_SECONDS = 5


class Answer(NamedTuple):
    status: int
    content_type: str
    body: bytes
    ray: str = ""

    def __str__(self) -> str:
        # The ray ID ends in the Cloudflare location that answered.
        return f"HTTP {self.status} {self.content_type}".rstrip() + (f", cf-ray {self.ray}" if self.ray else "")


def _answer(status: int, response) -> Answer:
    headers = response.headers
    return Answer(status, headers.get("Content-Type", ""), response.read(), headers.get("CF-RAY", ""))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url: str, *, byte_range: Optional[str] = None) -> Answer:
    """GET ``url``, without following a redirect: here one is an answer in itself."""
    opener = urllib.request.build_opener(_NoRedirect)
    # Cloudflare turns away urllib's own User-Agent.
    headers = {"User-Agent": "Mozilla/5.0 (deployment check)"}
    if byte_range:
        headers["Range"] = byte_range
    request = urllib.request.Request(url, headers=headers)
    try:
        with opener.open(request, timeout=30) as response:
            return _answer(response.status, response)
    except urllib.error.HTTPError as err:
        with err:
            return _answer(err.code, err)


def first_pdf(root: Path) -> Optional[str]:
    """The path a mirrored PDF is served at. From git's index, as the deploy
    doesn't check the files themselves out when R2 serves them.

    Without R2, build.sh leaves out files over Pages' 25 MiB asset limit, so
    skip those here too rather than mistaking an expected redirect for a broken
    deployment. With R2, skip the size lookup so a partial clone doesn't have
    to fetch blob metadata over the network.
    """
    in_r2 = bool(bound_bucket(root))
    cmd = ["git", "ls-files", "-z"]
    if not in_r2:
        cmd.append("--format=%(objectsize) %(path)")
    cmd.extend(["--", "data/raw/matters/*.pdf"])
    listing = subprocess.run(cmd, cwd=root, check=True, capture_output=True).stdout.decode("utf-8")
    for entry in listing.split("\0"):
        if not entry:
            continue
        if in_r2:
            name = entry
        else:
            size_str, name = entry.split(" ", 1)
            if int(size_str) > PAGES_ASSET_LIMIT:
                continue
        if name.endswith(TEMP_SUFFIX):
            continue
        return f"/mergers/{quote(name.removeprefix('data/raw/matters/'))}"
    return None


def problems(base: str, root: Path, get: Callable[[str], Answer] = fetch) -> list[str]:
    """Everything wrong with the deployment at ``base``, in words."""
    found = []

    home = get(f"{base}/")
    if home.status != 200 or b'data-prerendered="page"' not in home.body:
        found.append(f"/ is not the prerendered homepage ({home})")

    manifest = root / MANIFEST
    if manifest.exists():
        served = get(f"{base}/data/manifest.json")
        if served.body != manifest.read_bytes():
            found.append(f"/data/manifest.json is not the one just built ({served}): this is some other "
                         "deployment's data")

    # A 401 takes the Function and its D1 binding; without the binding it is a
    # 503, and without the Function the SPA's index.html. (With API_REQUIRE_KEY
    # off, it is the data.)
    api = get(f"{base}/data/api/v1/mergers")
    if api.status != 401 and not (api.status == 200 and "json" in api.content_type):
        found.append(f"The API answered a request without a key with {api}: functions/ or the API_DB "
                     "binding didn't deploy")

    path = first_pdf(root)
    if path:
        # Ask only for the header bytes: avoids pulling a multi-MB PDF on every
        # retry and exercises R2's 206 byte-range path (Pages static assets
        # ignore Range and answer 200, which also passes).
        pdf_url = f"{base}{path}?raw=1"
        pdf = get(pdf_url, byte_range="bytes=0-15") if get is fetch else get(pdf_url)
        if pdf.status not in (200, 206) or not pdf.body.startswith(b"%PDF"):
            found.append(f"{path} is not served as a PDF ({pdf}): the PDFs are neither in the "
                         "deployment nor in the R2 bucket")
    return found


def main(argv: Optional[list[str]] = None, root: Path = REPO_ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("url", help="the deployment's address")
    args = parser.parse_args(argv)
    base = args.url.rstrip("/")
    if not base.startswith("https://"):
        print(f"::error::Not a deployment address: {args.url!r}")
        return 1

    started = time.monotonic()
    tries = 0
    while True:
        tries += 1
        try:
            found = problems(base, root)
        except (OSError, http.client.HTTPException) as err:
            found = [f"Could not reach it: {err!r}"]
        waited = time.monotonic() - started
        if not found:
            print(f"{base} works: homepage, data, API and PDFs (try {tries}, after {waited:.0f}s)")
            return 0
        for problem in found:
            print(f"Try {tries}, after {waited:.0f}s: {problem}", flush=True)
        if waited + WAIT_SECONDS > PATIENCE_SECONDS:
            break
        time.sleep(WAIT_SECONDS)
    for problem in found:
        print(f"::error title=Deployment check failed::{problem}")
    print(f"Still wrong after {waited:.0f}s. It was deployed all the same: a failed check undoes nothing.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
