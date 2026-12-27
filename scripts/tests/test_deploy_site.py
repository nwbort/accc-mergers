"""Tests for deploying the site from GitHub Actions (deploy-site.yml): the check
it runs on each deployment, and that nothing pushes deployed files to main
without starting it."""

import http.client
import http.server
import re
import subprocess
import threading
from types import SimpleNamespace

import pytest

from scripts import check_deployment
from scripts.check_deployment import Answer
from scripts.paths import REPO_ROOT
from scripts.r2_binding import bound_bucket

BASE = "https://1a2b3c4d.mergers-fyi.pages.dev"
PDF = "/mergers/MN-1/Notice%20%E2%80%93%20final.pdf?raw=1"
WORKFLOWS = REPO_ROOT / ".github" / "workflows"


@pytest.fixture
def repo(tmp_path):
    manifest = tmp_path / "frontend/dist/data/manifest.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_bytes(b'{"mergers": {}}')
    pdf = tmp_path / "data/raw/matters/MN-1/Notice – final.pdf"
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(b"%PDF")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "data"], cwd=tmp_path, check=True)
    # As in the deploy, which has the PDFs in git's index and not on disk.
    pdf.unlink()
    return tmp_path


def site(**changes):
    """A ``get`` over a deployment that works, but for ``changes``."""
    answers = {
        "/": Answer(200, "text/html", b'<main data-prerendered="page">'),
        "/data/manifest.json": Answer(200, "application/json", b'{"mergers": {}}'),
        "/data/api/v1/mergers": Answer(401, "application/json", b"{}"),
        PDF: Answer(200, "application/pdf", b"%PDF-1.7"),
        **changes,
    }

    def get(url, *, byte_range=None):
        path = url.removeprefix(BASE)
        # The PDF may be a large one, so only its start is asked for.
        assert byte_range == ("bytes=0-15" if path == PDF else None)
        return answers[path]

    return get


# What Cloudflare itself answers for a deployment it doesn't know about yet.
NOT_THERE_YET = Answer(404, "text/html", b"<!DOCTYPE html>", "a7051177ddaa608d-ORD")


@pytest.fixture
def clock(monkeypatch):
    """A clock that only moves when the check sleeps, or a test moves it."""
    fake = SimpleNamespace(now=1000.0, waits=[])
    fake.monotonic = lambda: fake.now

    def sleep(seconds):
        fake.waits.append(seconds)
        fake.now += seconds

    fake.sleep = sleep
    monkeypatch.setattr(check_deployment, "time", fake)
    return fake


class TestCheckDeployment:
    def test_a_working_deployment_passes(self, repo):
        assert check_deployment.problems(BASE, repo, site()) == []

    def test_an_open_api_passes(self, repo):
        get = site(**{"/data/api/v1/mergers": Answer(200, "application/json", b"{}")})
        assert check_deployment.problems(BASE, repo, get) == []

    @pytest.mark.parametrize("path, answer, complaint", [
        ("/", Answer(200, "text/html", b"<div id=root>"), "prerendered homepage"),
        ("/data/manifest.json", Answer(200, "application/json", b"{}"), "some other deployment"),
        # The D1 binding missing, and functions/ missing altogether.
        ("/data/api/v1/mergers", Answer(503, "application/json", b"{}"), "API_DB"),
        ("/data/api/v1/mergers", Answer(200, "text/html", b"<!doctype html>"), "API_DB"),
        # The redirect to the ACCC's copy, and the viewer's not-found page.
        (PDF, Answer(302, "", b""), "neither in the deployment nor in the R2 bucket"),
        (PDF, Answer(404, "text/html", b"<!doctype html>"), "neither in the deployment nor in the R2 bucket"),
    ])
    def test_each_thing_that_can_be_wrong_is_reported(self, repo, path, answer, complaint):
        found = check_deployment.problems(BASE, repo, site(**{path: answer}))
        assert len(found) == 1
        assert complaint in found[0]

    # A response cut short is an HTTPException, which isn't an OSError.
    @pytest.mark.parametrize("error", [OSError("no route"), http.client.IncompleteRead(b"")])
    def test_waits_for_a_deployment_that_is_not_answering_yet(self, repo, monkeypatch, clock, error):
        tries = iter([error, error, []])

        def problems(base, root):
            outcome = next(tries)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        monkeypatch.setattr(check_deployment, "problems", problems)
        assert check_deployment.main([BASE], root=repo) == 0
        assert len(clock.waits) == 2

    @pytest.mark.parametrize("ready_after", [30, 170])
    def test_waits_for_an_api_that_is_slow_to_start(self, repo, monkeypatch, clock, capsys, ready_after):
        # The first production deploy: everything else was there, and the API
        # wasn't for more than 27 seconds.
        ready = clock.now + ready_after
        real = check_deployment.problems
        monkeypatch.setattr(check_deployment, "problems", lambda base, root: real(
            base, root, site() if clock.now >= ready else site(**{"/data/api/v1/mergers": NOT_THERE_YET})))
        assert check_deployment.main([BASE], root=repo) == 0
        out = capsys.readouterr().out
        assert f"after {ready_after}s)" in out
        # Each try says what it got and from where, without failing the run.
        assert "Try 1, after 0s: The API answered a request without a key with HTTP 404 text/html, " \
               "cf-ray a7051177ddaa608d-ORD" in out
        assert "::error" not in out

    def test_gives_up_on_one_that_never_works(self, repo, monkeypatch, clock, capsys):
        monkeypatch.setattr(check_deployment, "problems", lambda base, root: ["it is broken"])
        assert check_deployment.main([BASE], root=repo) == 1
        assert sum(clock.waits) == check_deployment.PATIENCE_SECONDS
        out = capsys.readouterr().out
        assert out.count("::error") == 1
        assert "::error title=Deployment check failed::it is broken" in out
        assert "a failed check undoes nothing" in out

    def test_slow_answers_count_towards_the_wait(self, repo, monkeypatch, clock):
        # Four requests can each take their whole 30 seconds, and the job has 15
        # minutes: it is the clock that ends this, not a number of tries.
        def problems(base, root):
            clock.now += 120
            return ["it is broken"]

        monkeypatch.setattr(check_deployment, "problems", problems)
        assert check_deployment.main([BASE], root=repo) == 1
        assert len(clock.waits) == 1

    def test_reports_the_status_type_and_ray_of_an_answer(self):
        assert str(NOT_THERE_YET) == "HTTP 404 text/html, cf-ray a7051177ddaa608d-ORD"
        assert str(Answer(302, "", b"")) == "HTTP 302"

    def test_a_partial_content_pdf_passes(self, repo):
        get = site(**{PDF: Answer(206, "application/pdf", b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")})
        assert check_deployment.problems(BASE, repo, get) == []

    @pytest.mark.parametrize("status", [200, 206, 302, 404])
    def test_fetch_reads_any_answer(self, status):
        seen_range = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen_range.append(self.headers.get("Range"))
                self.send_response(status)
                self.send_header("Content-Type", "text/html")
                self.send_header("CF-RAY", "abc-SYD")
                self.send_header("Location", "/elsewhere")
                self.end_headers()
                self.wfile.write(b"body")

            def log_message(self, *args):
                pass

        with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
            threading.Thread(target=server.handle_request, daemon=True).start()
            byte_range = "bytes=0-15" if status == 206 else None
            answer = check_deployment.fetch(f"http://127.0.0.1:{server.server_port}/", byte_range=byte_range)
        assert answer == Answer(status, "text/html", b"body", "abc-SYD")
        assert seen_range == [byte_range]

    def test_refuses_an_empty_address(self, repo):
        # What the workflow would pass if wrangler hadn't reported one.
        assert check_deployment.main([""], root=repo) == 1

    def test_skips_oversized_pdf_when_r2_is_off(self, repo, monkeypatch):
        # Sorts ahead of MN-1/Notice – final.pdf and exceeds the Pages asset cap.
        big = repo / "data/raw/matters/MN-0/Big.pdf"
        big.parent.mkdir(parents=True)
        big.write_bytes(b"%PDF" + b"0" * 100)
        subprocess.run(["git", "add", "data/raw/matters/MN-0/Big.pdf"], cwd=repo, check=True)
        monkeypatch.setattr(check_deployment, "PAGES_ASSET_LIMIT", 50)
        assert check_deployment.first_pdf(repo) == "/mergers/MN-1/Notice%20%E2%80%93%20final.pdf"

        # With R2 bound, all sizes are served from the bucket.
        (repo / "wrangler.toml").write_text('[[r2_buckets]]\nbinding = "PDFS"\nbucket_name = "b"\n')
        assert check_deployment.first_pdf(repo) == "/mergers/MN-0/Big.pdf"


def workflow(name):
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def code(text):
    """``text`` without its comment lines."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


class TestWhoDeploys:
    DISPATCH = "gh workflow run deploy-site.yml --ref main -f target=production"

    # Workflows that push and need not deploy, and why.
    EXEMPT = {
        "post-milestones.yml": "[skip ci]: records of what was posted, which aren't deployed",
        "send-weekly-email.yml": "[skip ci]: the log of digests sent, which isn't deployed",
        "scrape-tribunal.yml": "[skip ci]: dispatches the pipeline, whose commit deploys",
        "revert-auto-merge.yml": "changes related_parties.json only, and dispatches the pipeline",
        "publish-cli-sqlite.yml": "pushes to cli-dist, not main",
    }

    def test_every_workflow_that_pushes_deploys_or_says_why_not(self):
        # GITHUB_TOKEN's pushes start no workflow, so a new one that pushes
        # deployed files and doesn't dispatch the deploy would commit data that
        # never goes live, with every run green.
        pushing = {p.name for p in WORKFLOWS.glob("*.yml") if "git push" in code(p.read_text(encoding="utf-8"))}
        deploying = {name for name in pushing if self.DISPATCH in code(workflow(name))}
        assert deploying == {"pipeline.yml", "quarterly-report.yml", "weekly-digest.yml"}
        assert pushing - deploying == set(self.EXEMPT)

    @pytest.mark.parametrize("name", [n for n, why in EXEMPT.items() if why.startswith("[skip ci]")])
    def test_the_exempt_ones_still_skip_ci(self, name):
        assert re.search(r'git commit -m "[^"]*\[skip ci\]"', code(workflow(name)))

    @pytest.mark.parametrize("name", ["pipeline.yml", "quarterly-report.yml", "weekly-digest.yml"])
    def test_a_dispatch_is_allowed_and_waits_for_the_switch(self, name):
        text = code(workflow(name))
        assert re.search(r"^  actions: write\b", text, re.M)
        assert "vars.PAGES_DEPLOY_FROM_ACTIONS" in text

    def test_deploys_to_the_real_project(self):
        # The Pages project isn't named after the repository, and wrangler.toml
        # had it wrong for a year without anything noticing.
        assert "PROJECT: mergers-fyi\n" in workflow("deploy-site.yml")
        assert 'name = "mergers-fyi"\n' in (REPO_ROOT / "wrangler.toml").read_text(encoding="utf-8")

    def test_push_paths_are_the_watch_paths_and_the_deploys_own_files(self):
        # docs/deployment.md records the dashboard's build watch paths, whose
        # `*` crosses directories where GitHub's needs `**`.
        docs = (REPO_ROOT / "docs/deployment.md").read_text(encoding="utf-8")
        listed = re.search(r"#### Build watch paths.*?```\n(.*?)```", docs, re.S).group(1).split()
        watched = {re.sub(r"/\*$", "/**", path) for path in listed}

        # A change to what the workflow runs is only tried out by a deploy, so
        # read what that is off the workflow: another script it starts using
        # fails here until it is listed.
        triggers, jobs = code(workflow("deploy-site.yml")).split("\njobs:\n")
        own = {f"scripts/{name}.py" for name in re.findall(r"\bscripts\.(\w+)", jobs)}
        own.add(re.search(r"WRANGLER_DIR: (\S+)", jobs).group(1) + "/package-lock.json")
        own.add(".github/workflows/deploy-site.yml")
        # A path that matches nothing is no error to GitHub: it just never fires.
        assert [path for path in own if not (REPO_ROOT / path).is_file()] == []

        block = re.search(r"^    paths:\n((?:      .*\n)+)", triggers, re.M).group(1)
        paths = set(re.findall(r"- '(.+)'", block))
        assert paths == watched | own

        # The mirrored PDFs are in the deployment only while R2 doesn't serve
        # them. Listed when it does, each new one costs a deploy for nothing;
        # missing when it doesn't, a person's push of one never goes live.
        assert ("data/raw/matters/**" in paths) == (bound_bucket() is None)
