"""The AltStore source is gathered from the iOS repo's releases.

AltStore refuses an install whose entitlements differ from the source's and
offers updates by the first entry of ``versions``, so the order and the
permissions are what these pin.
"""

import json

from scripts.generate import altstore_source as alt


def _release(tag, build, *, version="0.1.0", draft=False, prerelease=False, assets=True,
             entitlements=("com.apple.security.application-groups",)):
    meta = {
        "bundleIdentifier": "fyi.mergers.app",
        "version": version,
        "buildVersion": str(build),
        "minOSVersion": "18.0",
        "date": f"2026-12-{build:02d}T00:00:00Z",
        "size": 1,
        "localizedDescription": f"Build {build}",
        "appPermissions": {"entitlements": list(entitlements), "privacy": {}},
    }
    release = {"tag_name": tag, "draft": draft, "prerelease": prerelease, "assets": []}
    if assets:
        release["assets"] = [
            {"name": alt.IPA_ASSET, "size": 1000 + build,
             "browser_download_url": f"https://github.com/x/releases/download/{tag}/{alt.IPA_ASSET}",
             "url": f"meta:{tag}:ipa"},
            {"name": alt.META_ASSET, "size": 10, "browser_download_url": "unused",
             "url": json.dumps(meta)},
        ]
    return release


class _Session:
    """Answers fetch_metadata with the JSON stashed in the asset's url."""


def _collect(releases, monkeypatch):
    monkeypatch.setattr(alt, "fetch_metadata", lambda _s, asset: json.loads(asset["url"]))
    return alt.collect(_Session(), releases)


def test_versions_are_newest_build_first_with_the_assets_own_url_and_size(monkeypatch):
    versions = _collect([_release("v0.1.0-build.3", 3), _release("v0.1.0-build.5", 5)], monkeypatch)
    entries = [entry for entry, _ in versions]
    assert [e["buildVersion"] for e in entries] == ["5", "3"]
    assert entries[0]["size"] == 1005
    assert entries[0]["downloadURL"].endswith("/v0.1.0-build.5/mergers-fyi.ipa")
    assert entries[0]["localizedDescription"] == "Build 5"


def test_builds_sort_as_numbers_not_strings(monkeypatch):
    versions = _collect([_release("a", 9), _release("b", 10)], monkeypatch)
    assert [e["buildVersion"] for e, _ in versions] == ["10", "9"]


def test_drafts_prereleases_and_releases_without_the_assets_are_left_out(monkeypatch):
    versions = _collect([
        _release("draft", 7, draft=True),
        _release("pre", 6, prerelease=True),
        _release("bare", 5, assets=False),
        _release("real", 4),
    ], monkeypatch)
    assert [e["buildVersion"] for e, _ in versions] == ["4"]


def test_the_apps_permissions_are_the_newest_releases(monkeypatch):
    versions = _collect([
        _release("old", 1, entitlements=("com.apple.security.application-groups", "aps-environment")),
        _release("new", 2),
    ], monkeypatch)
    source = alt.build_source(versions)
    (app,) = source["apps"]
    assert app["appPermissions"] == {"entitlements": ["com.apple.security.application-groups"], "privacy": {}}
    assert app["bundleIdentifier"] == "fyi.mergers.app"
    assert source["sourceURL"] == "https://mergers.fyi/altstore.json"


def test_no_usable_release_writes_nothing(monkeypatch, tmp_path):
    out = tmp_path / "altstore.json"
    monkeypatch.setattr(alt, "fetch_releases", lambda _s: [_release("bare", 1, assets=False)])
    assert alt.main(["--output", str(out)]) == 0
    assert not out.exists()


def test_output_is_stable_so_an_unchanged_run_commits_nothing(monkeypatch, tmp_path):
    out = tmp_path / "altstore.json"
    monkeypatch.setattr(alt, "fetch_releases", lambda _s: [_release("v", 2)])
    monkeypatch.setattr(alt, "fetch_metadata", lambda _s, asset: json.loads(asset["url"]))
    alt.main(["--output", str(out)])
    first = out.read_text()
    alt.main(["--output", str(out)])
    assert out.read_text() == first
    assert json.loads(first)["apps"][0]["versions"][0]["buildVersion"] == "2"
