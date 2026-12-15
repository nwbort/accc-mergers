"""The Digital Asset Links file that verifies the Android app's link handling.

Android checks it once at install: a typo here and every mergers.fyi link opens
in the browser again, with nothing failing anywhere to say so.
"""

import json
import re

from scripts.paths import REPO_ROOT

ASSETLINKS = REPO_ROOT / "frontend" / "public" / ".well-known" / "assetlinks.json"

# Google Play re-signs the Play copy (fyi.mergers.app) with its own app signing
# key, so that copy is verified by Play's key (Play Console > Test and release >
# App integrity > App signing), not ours.
PLAY_APP_SIGNING_KEY = "AB:0D:A1:F0:BF:E7:5B:B6:F7:5D:97:EE:CA:DA:17:32:31:E8:55:EA:EC:8A:09:9E:B4:1E:D9:63:04:9F:CC:DB"

# The app's own key: Play's upload key, and what signs the sideloaded dev copy
# (fyi.mergers.app.dev) and debug builds directly. Changing it needs the new
# key here before the APK it signs ships.
UPLOAD_KEY = "C1:3D:78:3A:1D:89:7E:10:A1:42:70:A9:D2:11:CC:4B:F9:2C:BA:AA:C7:B5:C2:9F:AB:20:83:7C:C3:C7:89:5D"

EXPECTED = {
    "fyi.mergers.app": PLAY_APP_SIGNING_KEY,
    "fyi.mergers.app.dev": UPLOAD_KEY,
    "fyi.mergers.app.debug": UPLOAD_KEY,
}


def test_assetlinks_names_each_copy_of_the_app_and_its_key():
    statements = json.loads(ASSETLINKS.read_text())
    by_package = {s["target"]["package_name"]: s for s in statements}
    assert len(by_package) == len(statements)
    assert set(by_package) == set(EXPECTED)
    for package, statement in by_package.items():
        assert statement["relation"] == ["delegate_permission/common.handle_all_urls"]
        assert statement["target"]["namespace"] == "android_app"
        fingerprints = statement["target"]["sha256_cert_fingerprints"]
        assert EXPECTED[package] in fingerprints
        for fp in fingerprints:
            assert re.fullmatch(r"(?:[0-9A-F]{2}:){31}[0-9A-F]{2}", fp)
