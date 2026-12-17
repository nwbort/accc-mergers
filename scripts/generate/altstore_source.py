"""Write the AltStore source for the iOS app: frontend/public/altstore.json.

    python -m scripts.generate.altstore_source [--dry-run]

AltStore Classic installs apps from a "source", a JSON file listing each app
and its versions (https://faq.altstore.io/developers/make-a-source). The
iOS app's source is served from https://mergers.fyi/altstore.json, a URL this
site owns, while the IPAs stay on the iOS repo's GitHub releases (each one's
``downloadURL``), out of this repo and well clear of Pages' 25 MiB file limit.

The releases are made by that repo's ``release.yml``, one per pull request
merged there, each with two assets under fixed names: the IPA and
``altstore-version.json``, its ``versions`` entry already written (version,
build, date, notes and the entitlements and privacy permissions read off the
built app). This module only gathers them: every published release that has
both, newest build first, with the IPA's URL and byte size taken from GitHub's
own record of the asset. Drafts and pre-releases are left out, so marking a
release a pre-release takes it out of the source.

AltStore checks an app's entitlements and privacy permissions against what
its source lists and refuses to install on a mismatch, so the app's
``appPermissions`` are the newest release's, never written by hand here.

Run by ``pipeline.yml`` on every run, whatever the scrape found, since a
release lands independently of the register. The output is deterministic, so
a run with no new release leaves the file untouched and commits nothing. With
no usable release the file is not written at all (an absent source 404s,
where an empty one would be added to AltStore and show nothing). A failed
request to GitHub raises, and the pipeline step is ``continue-on-error``: the
published source is left as it was.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import requests

from scripts.paths import REPO_ROOT

#: The iOS app's repository, whose releases are the source's versions.
IOS_REPO = "nwbort/accc-mergers-app-ios"

#: The asset names release.yml publishes under.
IPA_ASSET = "mergers-fyi.ipa"
META_ASSET = "altstore-version.json"

SITE = "https://mergers.fyi"
OUTPUT = REPO_ROOT / "frontend" / "public" / "altstore.json"

TINT = "#335145"
ICON_URL = f"{SITE}/maskable-512x512.png"
DESCRIPTION = (
    "Track the Australian Competition and Consumer Commission's merger "
    "register: every matter under assessment, its timeline and documents, "
    "decision times, the weekly digest, and the mergers, industries and "
    "parties you follow, with a background check that tells you what's new."
)

#: Fields of altstore-version.json copied into each versions entry, in order.
VERSION_FIELDS = ("version", "buildVersion", "date", "localizedDescription", "minOSVersion")

_API = "https://api.github.com"
_TIMEOUT = 30


def _session() -> requests.Session:
    session = requests.Session()
    session.headers["Accept"] = "application/vnd.github+json"
    session.headers["User-Agent"] = "mergers-fyi-altstore-source"
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        session.headers["Authorization"] = f"Bearer {token}"
    return session


def fetch_releases(session: requests.Session, repo: str = IOS_REPO) -> list[dict]:
    """Every release of ``repo``, drafts included (the caller filters)."""
    releases: list[dict] = []
    page = 1
    while True:
        response = session.get(
            f"{_API}/repos/{repo}/releases",
            params={"per_page": 100, "page": page},
            timeout=_TIMEOUT,
        )
        response.raise_for_status()
        batch = response.json()
        releases.extend(batch)
        if len(batch) < 100:
            return releases
        page += 1


def fetch_metadata(session: requests.Session, asset: dict) -> dict:
    """One release's altstore-version.json, through the API's asset URL."""
    response = session.get(
        asset["url"],
        headers={"Accept": "application/octet-stream"},
        timeout=_TIMEOUT,
    )
    response.raise_for_status()
    return response.json()


def _asset(release: dict, name: str) -> dict | None:
    return next((a for a in release.get("assets", []) if a.get("name") == name), None)


def version_entry(meta: dict, ipa: dict) -> dict | None:
    """One ``versions`` entry, or None if the metadata is unusable."""
    if not all(isinstance(meta.get(key), str) and meta[key] for key in ("version", "buildVersion", "date")):
        return None
    if not meta["buildVersion"].isdigit():
        return None
    entry = {key: meta[key] for key in VERSION_FIELDS if meta.get(key)}
    entry["downloadURL"] = ipa["browser_download_url"]
    entry["size"] = ipa["size"]
    return entry


def collect(session: requests.Session, releases: list[dict]) -> list[tuple[dict, dict]]:
    """``(versions entry, metadata)`` for each usable release, newest build first."""
    found: dict[tuple[str, str], tuple[dict, dict]] = {}
    for release in releases:
        if release.get("draft") or release.get("prerelease"):
            continue
        ipa, meta_asset = _asset(release, IPA_ASSET), _asset(release, META_ASSET)
        if not ipa or not meta_asset:
            print(f"::warning::{release.get('tag_name')}: no {IPA_ASSET} and {META_ASSET}; skipped")
            continue
        meta = fetch_metadata(session, meta_asset)
        entry = version_entry(meta, ipa)
        if entry is None:
            print(f"::warning::{release.get('tag_name')}: unusable {META_ASSET}; skipped")
            continue
        # Two releases of one build (a re-run, re-tagged by hand): keep the first listed, the newest.
        found.setdefault((entry["version"], entry["buildVersion"]), (entry, meta))
    return sorted(found.values(), key=lambda pair: int(pair[0]["buildVersion"]), reverse=True)


def build_source(versions: list[tuple[dict, dict]]) -> dict:
    """The source document, from :func:`collect`'s output (non-empty)."""
    newest = versions[0][1]
    permissions = newest.get("appPermissions") or {}
    app = {
        "name": "mergers.fyi",
        "bundleIdentifier": newest.get("bundleIdentifier") or "fyi.mergers.app",
        "developerName": "Nick Twort",
        "subtitle": "Track the ACCC's merger register.",
        "localizedDescription": DESCRIPTION,
        "iconURL": ICON_URL,
        "tintColor": TINT,
        "versions": [entry for entry, _ in versions],
        "appPermissions": {
            "entitlements": sorted(permissions.get("entitlements") or []),
            "privacy": dict(sorted((permissions.get("privacy") or {}).items())),
        },
    }
    return {
        "name": "mergers.fyi",
        "identifier": "fyi.mergers.source",
        "sourceURL": f"{SITE}/altstore.json",
        "subtitle": "The mergers.fyi app for iPhone and iPad.",
        "description": "The iOS app for mergers.fyi, the tracker for the ACCC's merger register.",
        "iconURL": ICON_URL,
        "website": SITE,
        "tintColor": TINT,
        "featuredApps": [app["bundleIdentifier"]],
        "apps": [app],
        "news": [],
    }


def render(source: dict) -> str:
    return json.dumps(source, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="print the source instead of writing it")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args(argv)

    session = _session()
    versions = collect(session, fetch_releases(session))
    if not versions:
        print(f"No usable release of {IOS_REPO} yet; {args.output.name} not written")
        return 0
    text = render(build_source(versions))
    if args.dry_run:
        sys.stdout.write(text)
        return 0
    if args.output.exists() and args.output.read_text(encoding="utf-8") == text:
        print(f"{args.output.name} unchanged ({len(versions)} versions)")
        return 0
    args.output.write_text(text, encoding="utf-8")
    newest = versions[0][0]
    print(f"Wrote {args.output.name}: {newest['version']} ({newest['buildVersion']}), {len(versions)} versions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
