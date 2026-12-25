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

# A new deployment can take a few seconds to answer everywhere.
ATTEMPTS = 6
WAIT_SECONDS = 5


class Answer(NamedTuple):
    status: int
    content_type: str
    body: bytes


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url: str) -> Answer:
    """GET ``url``, without following a redirect: here one is an answer in itself."""
    opener = urllib.request.build_opener(_NoRedirect)
    # Cloudflare turns away urllib's own User-Agent.
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (deployment check)"})
    try:
        with opener.open(request, timeout=30) as response:
            return Answer(response.status, response.headers.get("Content-Type", ""), response.read())
    except urllib.error.HTTPError as err:
        with err:
            return Answer(err.code, err.headers.get("Content-Type", ""), err.read())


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
        found.append(f"/ is not the prerendered homepage (HTTP {home.status})")

    manifest = root / MANIFEST
    if manifest.exists() and get(f"{base}/data/manifest.json").body != manifest.read_bytes():
        found.append("/data/manifest.json is not the one just built: this is some other deployment's data")

    # A 401 takes the Function and its D1 binding; without the binding it is a
    # 503, and without the Function the SPA's index.html. (With API_REQUIRE_KEY
    # off, it is the data.)
    api = get(f"{base}/data/api/v1/mergers")
    if api.status != 401 and not (api.status == 200 and "json" in api.content_type):
        found.append(f"The API answered a request without a key with HTTP {api.status} "
                     f"{api.content_type}: functions/ or the API_DB binding didn't deploy")

    path = first_pdf(root)
    if path:
        pdf = get(f"{base}{path}?raw=1")
        if pdf.status != 200 or not pdf.body.startswith(b"%PDF"):
            found.append(f"{path} is not served as a PDF (HTTP {pdf.status}): the PDFs are neither in the "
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

    for attempt in range(1, ATTEMPTS + 1):
        try:
            found = problems(base, root)
        except OSError as err:
            found = [f"Could not reach it: {err}"]
        if not found:
            print(f"{base} works: homepage, data, API and PDFs")
            return 0
        if attempt < ATTEMPTS:
            time.sleep(WAIT_SECONDS)
    for problem in found:
        print(f"::error title=Deployment check failed::{problem}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
