"""Tests for deploying the site from GitHub Actions (deploy-site.yml): the check
it runs on each deployment, and that nothing pushes deployed files to main
without starting it."""

import re
import subprocess

import pytest

from scripts import check_deployment
from scripts.check_deployment import Answer
from scripts.paths import REPO_ROOT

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
    return lambda url: answers[url.removeprefix(BASE)]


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

    def test_waits_for_a_deployment_that_is_not_answering_yet(self, repo, monkeypatch, capsys):
        waits = []
        tries = iter([OSError("no route"), OSError("no route"), []])

        def problems(base, root):
            outcome = next(tries)
            if isinstance(outcome, OSError):
                raise outcome
            return outcome

        monkeypatch.setattr(check_deployment, "problems", problems)
        monkeypatch.setattr(check_deployment.time, "sleep", waits.append)
        assert check_deployment.main([BASE], root=repo) == 0
        assert len(waits) == 2

    def test_gives_up_and_fails(self, repo, monkeypatch, capsys):
        monkeypatch.setattr(check_deployment, "problems", lambda base, root: ["it is broken"])
        monkeypatch.setattr(check_deployment.time, "sleep", lambda s: None)
        assert check_deployment.main([BASE], root=repo) == 1
        assert "it is broken" in capsys.readouterr().out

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

    def test_push_paths_match_the_documented_watch_paths(self):
        # docs/deployment.md records the dashboard's build watch paths, whose
        # `*` crosses directories where GitHub's needs `**`.
        docs = (REPO_ROOT / "docs/deployment.md").read_text(encoding="utf-8")
        listed = re.search(r"#### Build watch paths.*?```\n(.*?)```", docs, re.S).group(1).split()
        block = re.search(r"    paths:\n((?:      - .*\n)+)", workflow("deploy-site.yml")).group(1)
        paths = set(re.findall(r"- '(.+)'", block)) - {".github/workflows/deploy-site.yml"}
        assert paths == {re.sub(r"/\*$", "/**", path) for path in listed}
