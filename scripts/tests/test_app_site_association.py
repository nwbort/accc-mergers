"""The Apple App Site Association file that lets the iOS app open mergers.fyi links.

The iOS twin of assetlinks.json (test_assetlinks.py). Apple's CDN fetches it
when the app is installed: a typo here and every link opens in Safari again,
with nothing failing anywhere to say so.

It names the app as ``{team id}.fyi.mergers.app``. The team id comes with the
paid Apple Developer Program; until it's added to ``appIDs`` the file matches
no app and changes nothing.
"""

import json
import re
from fnmatch import fnmatchcase

from scripts.paths import REPO_ROOT

AASA = REPO_ROOT / "frontend" / "public" / ".well-known" / "apple-app-site-association"
BUNDLE_ID = "fyi.mergers.app"

# What the iOS app shows (SiteLink.from in MergersKit's Links.swift), as the
# Android app's manifest claims them; documents and pages it has no screen for
# stay in the browser.
OPENS_IN_THE_APP = [
    "/",
    "/mergers",
    "/mergers/MN-01016",
    "/mergers/MN-01016/asahi-warehouse",
    "/industries",
    "/industries/4110",
    "/industries/4110/supermarket-and-grocery-stores",
    "/parties/coles",
    "/digest",
]
STAYS_IN_THE_BROWSER = [
    "/mergers/MN-01016/notice.pdf",
    "/mergers/MN-01016/Notice.PDF",
    "/parties",
    "/phase-2",
    "/quarterly/26Q3",
    "/analysis",
    "/faq",
]


def _details():
    return json.loads(AASA.read_text())["applinks"]["details"]


def _opens(path: str) -> bool:
    """Apple's rule: the first component whose pattern matches decides."""
    for detail in _details():
        for component in detail["components"]:
            pattern = component["/"]
            case_sensitive = component.get("caseSensitive", True)
            subject, pattern = (path, pattern) if case_sensitive else (path.lower(), pattern.lower())
            if fnmatchcase(subject, pattern):
                return not component.get("exclude", False)
    return False


def test_app_ids_name_the_app_under_a_team():
    for detail in _details():
        for app_id in detail["appIDs"]:
            assert re.fullmatch(r"[A-Z0-9]{10}\." + re.escape(BUNDLE_ID), app_id)


def test_the_app_opens_the_pages_it_has_screens_for():
    for path in OPENS_IN_THE_APP:
        assert _opens(path), path


def test_documents_and_other_pages_stay_in_the_browser():
    for path in STAYS_IN_THE_BROWSER:
        assert not _opens(path), path


def test_served_as_json():
    headers = (REPO_ROOT / "frontend" / "public" / "_headers").read_text()
    block = headers.split("/.well-known/apple-app-site-association\n", 1)[1].split("\n\n", 1)[0]
    assert "Content-Type: application/json" in block
