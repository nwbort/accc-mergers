"""Tests for scripts/sync_pdfs_r2.py, which keeps the R2 bucket the site serves
PDFs from in step with data/raw/matters, and for the switch it shares with
scripts/build.sh and scripts/check_deploy_assets.py."""

import hashlib
import importlib
import json
import re
import subprocess
import sys
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from scripts.check_deploy_assets import count_deploy_files, deploy_sources, find_oversized
from scripts.paths import REPO_ROOT
from scripts.r2_binding import bound_bucket

# As in test_push_fcm.py: test_pipeline.py leaves a MagicMock as requests for
# the whole session, and these tests need its real responses and exceptions.
_stand_in = sys.modules.get("requests")
if isinstance(_stand_in, mock.Mock):
    del sys.modules["requests"]
requests = importlib.import_module("requests")
sys.modules.pop("scripts.sync_pdfs_r2", None)
from scripts import sync_pdfs_r2  # noqa: E402

if isinstance(_stand_in, mock.Mock):
    sys.modules["requests"] = _stand_in

BOUND = '[[r2_buckets]]\nbinding = "PDFS"\nbucket_name = "pdf-bucket"\n'
KEY = "MN-1/Questionnaire – Toll (glass).pdf"


def md5(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


class FakeR2:
    """The R2 REST object endpoints, as documented, over a dict."""

    def __init__(self, objects=None, page_size=1000):
        self.objects = dict(objects or {})
        self.page_size = page_size
        self.calls = []
        self.fail = {}  # method -> list of (status, headers) to answer with first

    def __call__(self, method, url, headers=None, params=None, data=None, timeout=None):
        assert headers["Authorization"] == "Bearer token"
        assert timeout
        parts = urlsplit(url)
        prefix = "/client/v4/accounts/acct/r2/buckets/pdf-bucket/objects"
        assert parts.path.startswith(prefix)
        key = unquote(parts.path[len(prefix):].lstrip("/"))
        self.calls.append((method, key))
        if self.fail.get(method):
            status, extra = self.fail[method].pop(0)
            if status is None:
                raise requests.ConnectionError("https://secret-looking-url")
            return self.reply(status, None, headers=extra)
        if method == "PUT":
            assert headers["Content-Type"] == "application/pdf"
            self.objects[key] = data
            return self.reply(200, {"key": key})
        if method == "DELETE":
            if self.objects.pop(key, None) is None:
                return self.reply(404, None)
            return self.reply(200, {"key": key})
        assert not parse_qs(parts.query)
        keys = sorted(self.objects)
        start = int((params or {}).get("cursor", 0))
        page = keys[start:start + self.page_size]
        more = start + len(page) < len(keys)
        info = {"is_truncated": more, **({"cursor": str(start + len(page))} if more else {})}
        return self.reply(200, [
            {"key": k, "etag": md5(self.objects[k]), "size": len(self.objects[k])} for k in page
        ], result_info=info)

    @staticmethod
    def reply(status, result, headers=None, **extra):
        response = requests.Response()
        response.status_code = status
        response.headers.update(headers or {})
        ok = status < 400
        errors = [] if ok else [{"code": 10000, "message": "Authentication error"}]
        response._content = json.dumps({"success": ok, "errors": errors, "result": result, **extra}).encode()
        return response

    def made(self, method):
        return [key for m, key in self.calls if m == method]


@pytest.fixture
def repo(tmp_path):
    """A git repository with one committed PDF."""
    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                       cwd=tmp_path, check=True, capture_output=True)

    write(tmp_path, KEY, b"first")
    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "x")
    return tmp_path


def write(root: Path, key: str, data: bytes) -> Path:
    path = root / "data/raw/matters" / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


@pytest.fixture
def run(repo, monkeypatch, capsys):
    monkeypatch.setenv("R2_PDF_BUCKET", "pdf-bucket")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "token")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acct")
    monkeypatch.setattr(sync_pdfs_r2, "REQUEST_INTERVAL", 0)
    monkeypatch.setattr(sync_pdfs_r2, "UPLOAD_THREADS", 1)  # so calls come in order
    slept = []
    monkeypatch.setattr(sync_pdfs_r2.time, "sleep", slept.append)

    def go(r2, *args):
        monkeypatch.setattr(
            sync_pdfs_r2.requests.Session,
            "request",
            lambda _self, method, url, **kwargs: r2(method, url, **kwargs),
        )
        code = sync_pdfs_r2.main(list(args), root=repo)
        return code, capsys.readouterr().out

    go.slept = slept
    return go


class TestSync:
    def test_fills_an_empty_bucket(self, repo, run):
        write(repo, "MN-1/new.pdf", b"second")
        r2 = FakeR2()
        code, out = run(r2)
        assert code == 0
        assert r2.objects == {KEY: b"first", "MN-1/new.pdf": b"second"}
        # This run's new document goes ahead of the backlog.
        assert r2.made("PUT")[0] == "MN-1/new.pdf"
        assert "now holds 2 of 2 PDFs" in out

    def test_changes_nothing_when_in_step(self, run):
        r2 = FakeR2({KEY: b"first"})
        assert run(r2)[0] == 0
        assert r2.calls == [("GET", "")]

    def test_replaces_a_file_that_changed(self, repo, run):
        r2 = FakeR2({KEY: b"older"})  # the same length, so only the hash differs
        code, out = run(r2)
        assert code == 0
        assert r2.objects[KEY] == b"first"
        # By name: the log is how to tell it is safe to purge the old copy.
        assert f"  uploaded {KEY}\n" in out

    def test_reuses_local_digests_across_verification_pass(self, repo, run, monkeypatch):
        write(repo, "MN-1/new.pdf", b"second")
        hashed = []
        real_md5 = sync_pdfs_r2._md5

        def counted_md5(path):
            hashed.append(path.name)
            return real_md5(path)

        monkeypatch.setattr(sync_pdfs_r2, "_md5", counted_md5)
        r2 = FakeR2({KEY: b"first"})
        assert run(r2)[0] == 0
        # Existing file hashed once (pass 1) and reused in pass 2; new file
        # had no remote object in pass 1 and is hashed once in pass 2.
        assert hashed.count(Path(KEY).name) == 1
        assert hashed.count("new.pdf") == 1

    def test_reads_every_page_of_the_listing(self, repo, run):
        for i in range(7):
            write(repo, f"MN-2/{i}.pdf", b"x")
        r2 = FakeR2({KEY: b"first", **{f"MN-2/{i}.pdf": b"x" for i in range(7)}}, page_size=3)
        assert run(r2)[0] == 0
        assert r2.calls == [("GET", "")] * 3

    def test_leaves_out_what_build_sh_does(self, repo, run):
        write(repo, "MN-1/.big.ebook.part.pdf", b"half-written")
        write(repo, "MN-1/notice.docx", b"word")
        r2 = FakeR2()
        run(r2)
        assert set(r2.objects) == {KEY}

    def test_dry_run_only_looks(self, run):
        r2 = FakeR2({"MN-9/gone.pdf": b"x"})
        code, out = run(r2, "--dry-run")
        assert code == 0
        assert f"would upload {KEY}" in out and "would delete MN-9/gone.pdf" in out
        assert {method for method, _ in r2.calls} == {"GET"}


class TestPrune:
    def test_deletes_a_document_the_repository_no_longer_has(self, run):
        r2 = FakeR2({KEY: b"first", "MN-9/gone.pdf": b"x"})
        assert run(r2)[0] == 0
        assert set(r2.objects) == {KEY}

    def test_keeps_one_the_last_commit_still_has(self, repo, run):
        # Deleted by this run, so the site that is live until it deploys links
        # to it yet.
        write(repo, "MN-1/other.pdf", b"other")
        (repo / "data/raw/matters" / KEY).unlink()
        r2 = FakeR2({KEY: b"first"})
        assert run(r2)[0] == 0
        assert set(r2.objects) == {KEY, "MN-1/other.pdf"}

    def test_refuses_to_delete_many(self, run):
        r2 = FakeR2({KEY: b"first", **{f"MN-9/{i}.pdf": b"x" for i in range(26)}})
        code, out = run(r2)
        assert code == 1
        assert "--max-prune 26" in out
        assert r2.made("DELETE") == []
        assert run(r2, "--max-prune", "26")[0] == 0
        assert set(r2.objects) == {KEY}

    def test_an_empty_checkout_deletes_nothing(self, repo, run):
        (repo / "data/raw/matters" / KEY).unlink()
        r2 = FakeR2({KEY: b"first"})
        code, out = run(r2)
        assert code == 1 and "No PDFs under data/raw/matters" in out
        assert r2.calls == []

    def test_leaves_alone_what_it_did_not_put_there(self, run):
        r2 = FakeR2({KEY: b"first", "readme.txt": b"x", "MN-9/scan.docx": b"x"})
        assert run(r2)[0] == 0
        assert r2.made("DELETE") == []


class TestFailure:
    def test_retries_what_may_pass(self, run):
        r2 = FakeR2()
        r2.fail["PUT"] = [(500, {}), (None, {}), (429, {"Retry-After": "17"})]
        assert run(r2)[0] == 0
        assert r2.objects == {KEY: b"first"}
        assert 17 in run.slept

    def test_a_refused_token_says_what_to_check(self, run):
        r2 = FakeR2()
        r2.fail["GET"] = [(403, {})]
        code, out = run(r2)
        assert code == 1
        assert out.startswith("::error") and "Workers R2 Storage: Edit" in out

    def test_a_read_only_token_does_not_try_every_file(self, repo, run):
        for i in range(60):
            write(repo, f"MN-2/{i}.pdf", b"x")
        r2 = FakeR2()
        r2.fail["PUT"] = [(403, {})] * 100
        code, _ = run(r2)
        assert code == 1
        assert len(r2.made("PUT")) == sync_pdfs_r2.GIVE_UP_AFTER

    def test_an_unreachable_api_fails_without_quoting_the_request(self, run):
        r2 = FakeR2()
        r2.fail["GET"] = [(None, {})] * 10
        code, out = run(r2)
        assert code == 1
        assert "ConnectionError" in out and "secret-looking" not in out

    def test_running_out_of_time_is_a_failure_that_says_so(self, run):
        code, out = run(FakeR2(), "--max-seconds", "-1")
        assert code == 1
        assert "1 PDF(s) still to upload" in out

    def test_an_upload_that_does_not_arrive_is_a_failure(self, run):
        class Forgetful(FakeR2):
            def __call__(self, method, url, **kwargs):
                response = super().__call__(method, url, **kwargs)
                if method == "PUT":
                    self.objects.clear()
                return response

        code, out = run(Forgetful())
        assert code == 1 and "didn't arrive" in out

    def test_a_non_json_listing_fails_instead_of_looking_empty(self, run):
        class HtmlListing(FakeR2):
            def __call__(self, method, url, **kwargs):
                response = requests.Response()
                response.status_code = 200
                response._content = b"<html>gateway error</html>"
                return response

        r2 = HtmlListing()
        code, out = run(r2)
        assert code == 1 and "expected JSON" in out
        assert r2.made("PUT") == [] and r2.made("DELETE") == []

    def test_a_429_holds_back_the_shared_pacer(self, monkeypatch):
        slept = []
        monkeypatch.setattr(sync_pdfs_r2, "REQUEST_INTERVAL", 0)
        monkeypatch.setattr(sync_pdfs_r2.time, "sleep", slept.append)
        r2 = FakeR2()
        r2.fail["GET"] = [(429, {"Retry-After": "17"})]
        monkeypatch.setattr(
            sync_pdfs_r2.requests.Session,
            "request",
            lambda _self, method, url, **kwargs: r2(method, url, **kwargs),
        )
        bucket = sync_pdfs_r2.Bucket("pdf-bucket", "acct", "token")
        before = sync_pdfs_r2.time.monotonic()
        assert bucket.list() == {}
        assert bucket._next_request >= before + 16
        assert 17 in slept


class TestConfiguration:
    def test_does_nothing_until_there_is_a_bucket(self, run, monkeypatch):
        monkeypatch.delenv("R2_PDF_BUCKET")
        r2 = FakeR2()
        assert run(r2)[0] == 0
        assert r2.calls == []

    @pytest.mark.parametrize("name, complaint", [
        ("", "R2_PDF_BUCKET isn't set"),
        ("another-bucket", "the site reads PDFs from pdf-bucket"),
    ])
    def test_fails_when_the_site_reads_from_a_bucket_nothing_fills(self, repo, run, monkeypatch, name, complaint):
        (repo / "wrangler.toml").write_text(BOUND)
        monkeypatch.setenv("R2_PDF_BUCKET", name)
        r2 = FakeR2()
        code, out = run(r2)
        assert code == 1 and complaint in out
        assert r2.calls == []

    def test_fails_without_credentials(self, run, monkeypatch):
        monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "")
        assert run(FakeR2())[0] == 1


class TestSwitch:
    """wrangler.toml's binding, as the three things that follow it read it."""

    @staticmethod
    def build_sh_sees_binding(text: str, tmp_path: Path) -> bool:
        script = (REPO_ROOT / "scripts/build.sh").read_text(encoding="utf-8")
        assert 'if grep -Eq "$PDF_BINDING_RE" ../wrangler.toml; then' in script
        pattern = re.search(r"^PDF_BINDING_RE='(.+)'$", script, re.M).group(1)
        config = tmp_path / "wrangler.toml"
        config.write_text(text, encoding="utf-8")
        return subprocess.run(["grep", "-Eq", pattern, str(config)]).returncode == 0

    def uncommented(self) -> str:
        """The repository's own wrangler.toml, switched on as its comment says."""
        text = (REPO_ROOT / "wrangler.toml").read_text(encoding="utf-8")
        lines = text.splitlines(keepends=True)
        start = next(i for i, line in enumerate(lines) if line.lstrip("#") == "[[r2_buckets]]\n")
        return "".join(lines[:start]) + "".join(line.lstrip("#") for line in lines[start:start + 3])

    def test_the_committed_block_switches_on_by_uncommenting_it(self, tmp_path):
        text = self.uncommented()
        assert self.build_sh_sees_binding(text, tmp_path)
        assert bound_bucket(tmp_path) == "mergers-fyi-pdfs"

    @pytest.mark.parametrize("text, bucket", [
        (BOUND, "pdf-bucket"),
        (BOUND.replace("binding =", "  binding="), "pdf-bucket"),
        ("".join(f"#{line}\n" for line in BOUND.splitlines()), None),
        ("".join(f"# {line}\n" for line in BOUND.splitlines()), None),
        (BOUND.replace("PDFS", "OTHER"), None),
        ('name = "site"\n', None),
    ])
    def test_build_sh_and_python_agree(self, tmp_path, text, bucket):
        assert self.build_sh_sees_binding(text, tmp_path) == (bucket is not None)
        assert bound_bucket(tmp_path) == bucket

    def test_the_function_reads_the_same_binding(self):
        source = (REPO_ROOT / "functions/mergers/[matter]/[[path]].js").read_text(encoding="utf-8")
        assert "env.PDFS" in source

    def test_the_asset_check_stops_counting_pdfs(self, tmp_path):
        big = write(tmp_path, "MN-1/big.pdf", b"")
        with big.open("r+b") as fh:
            fh.truncate(30 * 1024 * 1024)
        write(tmp_path, "MN-1/small.pdf", b"x")
        assert count_deploy_files(tmp_path)["breakdown"]["pdfs"] == 1
        assert len(find_oversized(tmp_path)) == 1

        (tmp_path / "wrangler.toml").write_text(BOUND)
        assert count_deploy_files(tmp_path)["breakdown"]["pdfs"] == 0
        assert find_oversized(tmp_path) == []
        assert deploy_sources(tmp_path) == (("frontend/public", "*"),)
