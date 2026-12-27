# Deployment configuration

This document describes the deployment setup for the ACCC Merger Tracker using Cloudflare Pages.

## Overview

The architecture is fully static:

- **GitHub Actions** runs the pipeline (scrape, extract, generate) and commits updated data files
- **Cloudflare Pages** serves the React frontend and static JSON data
- **Cloudflare Workers** handle digest signup and feedback submissions, and trigger the pipeline when the ACCC's register mailing list sends an email
- No backend server required

```
GitHub Actions (pipeline.yml — weekdays 4×/day, Sundays once, on push, on register email)
    ↓
Scrapes ACCC → data/raw/matters/*.html
    ↓
Extracts → data/processed/mergers.json
    ↓
Generates static data files:
  - frontend/public/data/
  - data/output/cli/ (CLI bundle; only its manifest is committed)
  - frontend/public/feed.xml (RSS), frontend/public/sitemap.xml
    ↓
New PDFs → R2 (once "PDFs in R2", below, is switched on)
    ↓
Commits to main branch
    ↓
Site deploys: Cloudflare Pages builds the push, or deploy-site.yml does
(see "Who deploys the site")
```

## Cloudflare Pages configuration

Build configuration is codified in the repo:

- **`wrangler.toml`** — Pages project settings (name, output directory, compatibility date)
- **`scripts/build.sh`** — Build script that compiles the frontend and copies PDFs into the output

The build script runs `npm ci --omit=dev && npm run build` (so everything the build needs, Vite and Tailwind included, is in `dependencies`; `devDependencies` holds only test, lint and code-generation packages), then writes the site's ATProto DID to `dist/.well-known/atproto-did` (only when one is configured — see [`atproto.md`](atproto.md)) and copies all PDFs from `data/raw/matters/` into `dist/mergers/`, preserving the folder structure (e.g., `dist/mergers/MN-40008/file.pdf`), unless they are [served from R2](#pdfs-in-r2). PDFs over Pages' 25 MiB per-asset limit are left out of `dist/`; the Pages Function redirects those to the document's source URL. Documents are served at `mergers.fyi/mergers/{id}/file.pdf`.

### Who deploys the site

Either of two, both running the same `scripts/build.sh`:

- **Cloudflare Pages**, through its Git integration, building each push itself.
  The default. The free plan allows
  [500 builds a month](https://developers.cloudflare.com/pages/platform/limits/)
  and runs one at a time. November 2026 used 435, and December had used 474 by
  the 24th.
- **GitHub Actions**, with [`deploy-site.yml`](../.github/workflows/deploy-site.yml):
  it builds on a runner and uploads with `wrangler pages deploy`. Actions
  minutes are free for a public repository. After each upload it checks the
  deployment serves the homepage, that build's data, the API and a PDF
  (`scripts/check_deployment.py`), and sends an ntfy push if a production deploy
  fails. A new deployment can take a while to answer everywhere, so the check
  keeps trying for three minutes and logs what was wrong each time. It runs after
  the upload: a red check doesn't mean the site wasn't deployed, nor undo it.

The repository variable `PAGES_DEPLOY_FROM_ACTIONS` picks: `true` for Actions,
anything else for Pages. It covers production only. Previews of other branches
are always Pages' own, since `send-weekly-email.yml` uses their addresses.

**To move to Actions:**

1. Give the token in the `CLOUDFLARE_API_TOKEN` secret one more permission,
   **Account → Cloudflare Pages → Edit** (Cloudflare dashboard → My Profile →
   API Tokens → Edit). The *Edit Cloudflare Workers* template doesn't include
   it. The token's value stays the same, so the secret does too.
2. Run Actions → **Deploy Site** with the target `preview`. It publishes a test
   copy at an address of its own, linked from the run's summary, and leaves the
   live site alone. It should finish green.
3. Add a repository variable (Settings → Secrets and variables → Actions →
   Variables) `PAGES_DEPLOY_FROM_ACTIONS` = `true`.
4. Run **Deploy Site** again with the target `production`, and check
   mergers.fyi.
5. In the Pages project: Settings → Build → Branch control, turn off **Enable
   automatic production branch deployments**. Leave previews on. In between, a
   push deploys twice, which is harmless.

**To go back:** turn that setting on again and delete the variable. The next
push deploys the old way. To undo a bad deployment, use *Rollback* on the
project's Deployments page, whichever of the two made it.

How a push reaches `deploy-site.yml`: a person's triggers it, by the same paths
as the build watch paths below, plus the files the deploy itself runs on (the
workflow, `check_deployment.py`, `r2_binding.py` and the lockfile that sets
wrangler's version), so that a change to one is tried out at once. The workflows push with `GITHUB_TOKEN`, which
starts no workflow, so each one whose commit is deployed (`pipeline.yml`,
`quarterly-report.yml`, `weekly-digest.yml`) dispatches it afterwards.
`scripts/tests/test_deploy_site.py` fails if a new workflow pushes to `main` and
does neither that nor say why not. Unlike Pages, a `[skip ci]` in the message
only stops a person's push. Runs are one at a time and each deploys `main` as it
stands, so overlapping pushes share a deploy.

Every deploy builds everything. Reusing the last JavaScript bundle for pushes
that only change data was considered and left out: `vite build` is about four
seconds of it, the bundle comes out identical anyway (so nothing is uploaded or
re-downloaded), and a stale cache would ship old code with new data.

### PDFs in R2

The mirrored documents (about 1,550 PDFs and 390 MB in December 2026, growing by
some 50 MB a month) would be most of the size of a deployment and hardly change.
So they are served from an R2 bucket instead of being copied into every one. A
reader sees no difference: the same URLs, viewer and redirects.

One thing switches it: the `PDFS` binding in the root
[`wrangler.toml`](../wrangler.toml), on since December 2026. With it on,

- the Pages Function reads a document from the bucket
  ([`functions/_lib/pdf-bucket.js`](../functions/_lib/pdf-bucket.js)), then
  falls back to one in the deployment, then to the document's source URL;
- `build.sh` stops copying the PDFs, `deploy-site.yml` stops checking them out,
  and `check_deploy_assets.py` stops counting them.

`pipeline.yml` keeps the bucket in step
([`scripts/sync_pdfs_r2.py`](../scripts/sync_pdfs_r2.py)), uploading new PDFs
*before* it commits the data that links to them. The PDFs stay in git, which is
what the pipeline parses and what the bucket can be rebuilt from. If a sync
fails the run ends red, but its data is still committed; a document that isn't
in the bucket yet redirects to the ACCC's copy, and the next run tries again.

**To switch it on:**

1. In the Cloudflare dashboard, open **R2** and enable it. It asks for a payment
   method even for the free tier.
2. Create a bucket named `mergers-fyi-pdfs`. Leave public access off: only the
   site reads it.
3. Check the token in `CLOUDFLARE_API_TOKEN` has **Account → Workers R2 Storage →
   Edit**. The *Edit Cloudflare Workers* template includes it.
4. Add a repository variable `R2_PDF_BUCKET` = `mergers-fyi-pdfs`.
5. Run Actions → **Sync PDFs to R2**. The first run takes about eight minutes.
   It should finish green, with the log saying it holds all of them
   (`now holds 1,544 of 1,544 PDFs`).
6. Uncomment the last three lines of `wrangler.toml` and push to `main`.

**To go back:** comment out the last three lines of `wrangler.toml`, add
`data/raw/matters/*` back to the build watch paths below (in the dashboard and
in this file) and `data/raw/matters/**` to the `paths` in `deploy-site.yml`, and
push. The next deployment has its own copies again. `test_deploy_site.py` fails
if the binding and the paths disagree.

**Caching:** a PDF from R2 (`?raw=1`) is kept by the browser for an hour
(`Cache-Control: public, max-age=3600`) and by Cloudflare's edge for a day
(`CDN-Cache-Control: public, max-age=86400, stale-while-revalidate=604800`).
Until then the edge answers without the Function or R2 (`cf-cache-status: HIT`).
For the week after, the next reader still gets the old copy while the edge
fetches the current one behind it. Any other answer at a document's address, a
redirect or the not-found page, is kept for five minutes, or not at all if R2
failed.

**To take a document down at once,** or to replace one under the same name:
removing it from the repository leaves the edge's copy up for as long as eight
days. Wait for the pipeline run that push starts to finish (or run **Actions →
Sync PDFs to R2** directly if you pushed with `[skip ci]`), and confirm in its
log that the object was deleted or replaced in the bucket (`deleted` or
`uploaded`, with its name) — a purge before then only caches the old copy again.
Then in the `mergers.fyi` zone go to **Caching → Configuration → Custom Purge**,
choose **Prefix**, and enter the matter's folder, such as
`mergers.fyi/mergers/MN-01016/`. A prefix takes in every query string; purging
the one `?raw=1` URL would leave `?raw` or `?raw=true`. A browser that has
already opened it keeps its copy for up to an hour.

Two things bring a deleted PDF back. If there is a DOCX of the same name beside
it, delete that too, or the pipeline converts it again. And for a matter still
within cutoff, `extract_mergers.py` re-downloads the file if the ACCC page still
links to it. After a `[skip ci]` push that happens on a later run, so the sync's
log can say `deleted` and the document still return.

**Cost:** nothing at this size. R2's
[free tier](https://developers.cloudflare.com/r2/pricing/) is 10 GB stored, a
million writes and ten million reads a month, with no charge for downloads. The
PDFs are 4% of the storage; a pipeline run is a few operations and each document
opened is one or two at most. At the present rate it would take well over a
decade to fill.

### Dashboard settings

These settings live only in the Cloudflare Pages dashboard — nothing in the
repo sets them. They are for the builds Pages runs itself: production ones,
unless [Actions deploys the site](#who-deploys-the-site), and all previews.

- **Framework preset**: None
- **Build command**: `bash scripts/build.sh`
- **Root directory**: `/` (repo root)

The **build output directory** is *not* one of them: `pages_build_output_dir`
in the root [`wrangler.toml`](../wrangler.toml) is the source of truth, and the
dashboard shows that field read-only. Change it in the repo, not the dashboard.

#### Build watch paths

Under **Settings → Build → Build watch paths**. The `paths` in `deploy-site.yml`
hold the same list, so change both (`test_deploy_site.py` compares that file with
this one). The deploy's own files listed there don't belong here: Pages doesn't
use them, and each would cost a build. Include paths:

```
frontend/*
functions/*
data/processed/atproto_standard_site.json
atproto/identity.json
scripts/build.sh
scripts/generate/data_manifest.py
wrangler.toml
```

Between them these cover everything that reaches the deployed output: the SPA
and its committed JSON (`frontend/`), the Pages Function serving
`/mergers/{matter}/*.pdf` and the link-preview page for bots (`functions/`),
the record addresses `prerender.js` writes
into `/.well-known/site.standard.publication` and the quarterly reports' `<link>`
tags (`data/processed/atproto_standard_site.json`), the DID `build.sh` writes to
`/.well-known/atproto-did` (`atproto/identity.json` — see
[`atproto.md`](atproto.md) for both), the generator of the `data/manifest.json`
`build.sh` writes for the Android app (`scripts/generate/data_manifest.py` — a
change to it that deploys nothing leaves the live manifest in its old shape,
and `android-push.yml` waiting on it), and the two files that decide how the
build itself runs. (`data/raw/matters/*` is intentionally omitted while PDFs
are served from R2, since nothing under it enters the deployment.)

Two things to know before editing this list:

- A push matching none of the include paths **skips the build silently** —
  no failed deployment, no warning, just no deploy. A stale entry here
  therefore fails in the worst possible way, and data-pipeline commits keep
  deploying via `frontend/*` while a purely Function or config change quietly
  does not. Re-check this list whenever a top-level directory is renamed.
- Cloudflare's wildcard is not an ordinary glob: `*` matches zero or more
  characters **including `/`**, so `frontend/*` already covers
  `frontend/src/App.jsx` and `frontend/public/data/stats.json`. There is no
  need for the `dir`, `dir/*`, `dir/**` triples that accumulate if you assume
  otherwise, and `**` is not documented as supported.

### Custom domain

Configure your custom domain (e.g., `mergers.fyi`) in Cloudflare Pages settings.

### Browser caching

`frontend/public/_headers` is not the last word on `Cache-Control`. Two settings
on the `mergers.fyi` **zone** (not the Pages project) also decide it, and
nothing in the repo sets them. Both have been on since 24 December 2026.
`mergers-fyi.pages.dev` is outside the zone, so compare the two hosts to see
what the zone changes.

**1. A Cache Response Rule for the hashed chunks.** Pages answers a missing
chunk with `index.html` and a 200, so a `_headers` rule on `/static/*` would
cache that HTML as the chunk (it did, on 16 Dec 2026). A Cache Response Rule can
look at the response's type and skip it. Under **Caching → Cache Rules → Cache
Response Rules**, with this expression:

```
starts_with(http.request.uri.path, "/static/") and http.response.code eq 200 and (any(http.response.headers["content-type"][*] contains "javascript") or any(http.response.headers["content-type"][*] contains "text/css"))
```

and the action **Modify Cache-Control**: set `max-age` to `31536000`, set
`immutable`, remove `must-revalidate`.

**2. Browser Cache TTL: Respect Existing Headers** (**Caching →
Configuration**). The default, 4 hours, raises any lower `max-age` on the file
types Cloudflare caches (`.js`, `.css`, `.woff2`, images; not `.json` or HTML).
That includes the `index.html` served at a missing chunk's URL: the browser
keeps it for 4 hours, and the reloads in `src/utils/staleDeploy.js` get the same
cached copy each time. Set the rule in step 1 first, or chunks go back to being
revalidated on every visit.

To check, the first of these should say `max-age=0` and the second (any chunk
named in the page source) `max-age=31536000`:

```bash
curl -sI https://mergers.fyi/static/no-such-chunk.js | grep -i cache-control
curl -sI https://mergers.fyi/static/<chunk>.js | grep -i cache-control
```

The rule runs when Cloudflare fetches a file from Pages, so a copy it already
holds keeps its old header until it is purged or dropped. Add `?x=1` to the
chunk's URL to see a fresh fetch.

## Cloudflare Worker

Standalone Workers all live under [`workers/`](../workers/), one directory
per Worker, each named after the Worker it deploys. See
[`workers/README.md`](../workers/README.md) for the full index and the
layout convention.

`workers/mergers-digest-signup/` handles digest email signup form
submissions (validating Cloudflare Turnstile tokens) and stores feedback
submissions in D1. It is deployed by
[`deploy-workers.yml`](../.github/workflows/deploy-workers.yml) on a push to
`main` touching its directory (or on demand), or by hand via wrangler:

```bash
cd workers/mergers-digest-signup
npx wrangler deploy
```

## Cloudflare Email Worker — ACCC register watcher

`workers/accc-register-watcher/` is a separate Email Worker
that watches a mailbox subscribed to the ACCC's register update mailing
list. On each email it fires a `repository_dispatch` event
(`new_merger_detected`) so `pipeline.yml` runs immediately rather than
waiting for its next scheduled run. Like the signup Worker it is deployed by
`deploy-workers.yml`. See
[`workers/accc-register-watcher/README.md`](../workers/accc-register-watcher/README.md)
for setup (Cloudflare Email Routing configuration and the GitHub token
secret).

## GitHub workflows

The main ones are below; [`deploy-site.yml`](#who-deploys-the-site) and
[`sync-pdfs.yml`](#pdfs-in-r2) are described above. `quarterly-report.yml`, `post-milestones.yml`,
`publish-lexicons.yml`, `check-deploy-assets.yml`, `revert-auto-merge.yml` and
`publish-cli-sqlite.yml` are covered in the root
[`CLAUDE.md`](../CLAUDE.md#github-actions-workflows).

### `pipeline.yml` — Main pipeline (scheduled + on push to main)

The primary automated workflow. Runs end-to-end on a schedule and on every push to `main`:

1. **Scrape** — runs `python -m scripts.scrape.scrape` to fetch new/updated ACCC merger pages into `data/raw/matters/`
2. **Extract** — runs `extract_mergers.py --skip-pdf-enrich` to parse new/changed matters into `data/processed/mergers.json` and download their attachments
3. **Convert** — detects unconverted DOCX attachments, installs LibreOffice, converts to PDF
4. **Enrich and generate** — runs `enrich_pdfs.py`, `generate_similar_mergers.py`, `generate_static_data.py` (which also builds the CLI bundle), `generate_rss_feed.py`, `generate_sitemap.py`, then compresses oversized PDFs
5. **Publish** — publishes matters to the ATmosphere (see [`atproto.md`](atproto.md)); `continue-on-error`, and skips without its credentials. Bluesky and LinkedIn posts go out afterwards from `post-milestones.yml`, once the related-mergers review below has had its say on any new matter (see [`linkedin.md`](linkedin.md))
6. **Commit** — puts new PDFs in R2 ([if that is on](#pdfs-in-r2)), then commits all staged changes in a single commit, rebases, pushes, and starts the deploy ([if Actions does that](#who-deploys-the-site))
7. **Detect** — runs all four detectors, each opening, refreshing or auto-closing its own review PR (see below)

Also accepts a `workflow_dispatch` with an `all_mergers` boolean input to force full re-extraction, and a `repository_dispatch` event (`new_merger_detected`) fired by the `accc-register-watcher` Cloudflare Email Worker when the ACCC's register update mailing list sends an email.

#### The four detectors

All four run as the last steps of every pipeline run, via the shared
[`detection-pr`](../.github/actions/detection-pr/action.yml) composite action.
Each branches off the latest `main`, applies its own suggestions to its own
data file, force-pushes a well-known fix branch, and opens/refreshes — or
auto-closes — a review PR. Each writes and commits only its own file, so they
never collide with each other or with the pipeline's own commit.

| Detector | Fix branch | Data file |
|---|---|---|
| `detect_duplicates.py` — duplicate event entries within a merger record | `fix/duplicate-events` | `data/processed/mergers.json` |
| `detect_related_mergers.py` — re-filed merger pairs (declined waiver→notification, suspended→re-filed, or a same-kind resubmission) | `fix/related-mergers` | `data/processed/related_mergers.json` |
| `detect_related_parties.py` — parties that are the same real-world entity under different names/ABNs | `fix/related-parties` | `data/processed/related_parties.json` |
| `fix_missing_notification_dates.py` — mergers whose ACCC page never published a notification date | `fix/missing-notification-dates` | `data/known_notification_dates.json` |

Two detectors auto-merge a batch whose every suggestion is beyond reasonable
doubt, and open a `needs-verification` issue instead of waiting on review
(`.github/actions/auto-merge-detection`): an exact-match waiver refile from
`detect_related_mergers.py`, and a high-confidence group from
`detect_related_parties.py` (names identical apart from punctuation, or one
name extending another under the same ABN — `is_high_confidence`). A mixed
batch waits for review in its entirety.

The related-parties issue can be undone from the issue itself: commenting
`/revert` (as a repo owner, member or collaborator) runs
`revert-auto-merge.yml`, which moves the batch's groups from `groups` into
`related_parties.json`'s `rejected` list, pushes that to `main`, dispatches the
pipeline and closes the issue. A plain `git revert` would not stick — the next
run would re-detect the same groups and merge them straight back — which is
why `/revert` is offered only for a detector that keeps a rejection list.

These four previously had standalone workflows of their own
(`detect-duplicates.yml`, `detect-related-mergers.yml`,
`detect-related-parties.yml`, `fix-missing-notification-dates.yml`), which have
been deleted — they were exact duplicates of these steps, and a cron on a fresh
checkout only ever guessed when `mergers.json` last moved. To re-run a detector
by hand, `workflow_dispatch` the pipeline.

Because the fix branch is rebuilt from `main` on every run, nothing a detector
wrote last run survives into the next one. Three of them re-derive their
suggestions from the data and lose nothing. The fourth can't: a missing
notification date defaults to *today*, so re-deriving it would re-date every
unreviewed candidate on every run and discard any correction made on the
branch. The action therefore recovers the previous run's copy of the data file
from the fix branch and hands it to the detector as `$PREVIOUS_DATA_FILE`;
`fix_missing_notification_dates.py` reads it via `--previous-known-dates` and
carries each existing entry forward verbatim.

### `weekly-digest.yml` — Weekly digest generation (Sun 8:36 AM Sydney time)

Runs `generate_weekly_digest.py` to generate `digest.json` for the weekly summary: the latest week, or everything since the last digest emailed when weeks went unsent (the summer shutdown), going by `data/digest-archive/sent.json`.

### `send-weekly-email.yml` — Weekly email send (manual)

Sends the weekly digest email via the Cloudflare Worker using `send_weekly_email.py`. Its Monday schedule is currently commented out, so it runs only on `workflow_dispatch` (with `dry_run`, `audience` and `banner` inputs). A production send is logged in `data/digest-archive/sent.json` on `main`, whichever branch it ran from; the next digest reaches back to the day after it.

### `test.yml` — Python test suite

Runs `pytest scripts/tests/` on pull requests touching `scripts/**`,
`atproto/**`, `fixtures/*.json`, `wrangler.toml` or the workflows, and on demand
(`workflow_dispatch`).

### `frontend-test.yml` — Frontend tests

Runs the frontend test suite on pull requests touching
`frontend/**`, `functions/**` or `fixtures/*.json`, and on
demand (`workflow_dispatch`).

### `workers-test.yml` — Cloudflare Worker tests

Runs on pull requests touching `workers/**`, and on demand
(`workflow_dispatch`). For every directory under `workers/`, runs
`npm ci`, then `npm test --if-present`, then `npm run deploy:dry` to bundle
the Worker and validate its `wrangler.toml` without deploying, then
`workers/check-starts.sh` to start it locally and check that it answers.
Discovers Workers by globbing `workers/*/package.json`, so a new Worker is
covered automatically.

### `deploy-workers.yml` — Cloudflare Worker deploys

Deploys `accc-register-watcher` and `mergers-digest-signup` with
`wrangler deploy` on a push to `main` touching either directory (only the
one that changed), and on demand. Needs the `CLOUDFLARE_API_TOKEN` and
`CLOUDFLARE_ACCOUNT_ID` repository secrets — see
[`workers/README.md`](../workers/README.md#deploying-from-github).

### `scrape-tribunal.yml` — Tribunal matter scraper (scheduled + manual)

Runs hourly at :23 from 8am to 7pm Sydney time on weekdays, and on demand (`workflow_dispatch`, with an optional space-separated `merger_ids` input and a `save_pages` input that uploads each fetched matter page as an artifact). Runs `scrape_tribunal.py` to fill in `data/processed/tribunal_appeals.json`'s `documents[]` from the live Australian Competition Tribunal matter pages, mirrors the linked PDFs into `data/raw/matters/`, and commits the result.

The tribunal site is behind Cloudflare's managed challenge, so the scraper drives a real Chrome (headful, under Xvfb) via [nodriver](https://github.com/ultrafunkamsterdam/nodriver) to solve it — a genuine browser executing the challenge JS, which a plain `curl`/`requests` fetch can't do. That's what lets this run unattended in CI. If a matter's challenge doesn't clear within the timeout, that entry is left untouched and the run is flagged with a `::warning::` annotation (and a non-zero exit), while any matters that did scrape are still committed. See [Running the tribunal scraper](#running-the-tribunal-scraper) below.

## Static data files

All data files are pre-generated into `frontend/public/data/`:

| File | Description |
|------|-------------|
| `mergers/{id}.json` | Individual merger detail files |
| `mergers/list.json` | Lightweight list of every merger, one per line (the /mergers page and command palette) |
| `stats.json` | Aggregated statistics (counts, averages, medians) |
| `industries.json` | ANZSIC codes with merger counts |
| `industries/{division}.json` | Every ANZSIC node under that division, with its mergers |
| `parties.json` | Every party with merger counts |
| `parties/shard-{nn}.json` | Mergers per party, packed into 256 buckets by party id |
| `upcoming-events.json` | Future consultation/determination dates |
| `commentary.json` | Mergers with user commentary |
| `digest.json` | Weekly digest of merger activity |
| `analysis.json` | Pre-computed analysis data |

The root [`CLAUDE.md`](../CLAUDE.md#static-data-files) lists the rest.

Additional output:
- `frontend/public/feed.xml` — RSS (Atom) feed
- `frontend/public/sitemap.xml` — sitemap
- `data/processed/similar_mergers.json` — similarity pairs between mergers (an input to `generate_static_data.py`)
- `data/output/cli/` — CLI build inputs, written by `generate_static_data.py`.
  Only `cli-manifest.json` is tracked (version counter + bundle checksum);
  `cli-bundle.json` and `cli-merger-manifest.json` are gitignored.
- `data/output/mergers.json` — the full enriched dataset for offline
  analysis. Gitignored: each local run of `generate_static_data.py` writes it.

### Regenerating data locally

```bash
python -m scripts.extract_mergers
python -m scripts.generate.generate_similar_mergers
python -m scripts.generate.generate_static_data   # also the CLI bundle and data/output/mergers.json
python -m scripts.generate.generate_rss_feed
```

### Running the tribunal scraper

`scripts/scrape/scrape_tribunal.py` fills in tribunal filing documents in `data/processed/tribunal_appeals.json` from the live Australian Competition Tribunal matter pages. It normally runs unattended from the [`scrape-tribunal.yml`](#scrape-tribunalyml--tribunal-matter-scraper-scheduled--manual) workflow (hourly on weekdays + on demand), so there's usually nothing to do by hand — but it works anywhere a Chrome/Chromium binary is available if you want to run it yourself:

```bash
pip install -r scripts/requirements-tribunal.txt   # nodriver, requests, beautifulsoup4, lxml

python -m scripts.scrape.scrape_tribunal                # scrape every entry that has a tribunal_url
python -m scripts.scrape.scrape_tribunal MN-01068        # scrape just this merger_id
python -m scripts.scrape.scrape_tribunal --dry-run       # parse and report only, write nothing
python -m scripts.scrape.scrape_tribunal --no-download   # record metadata only, skip file downloads

git add data/processed/tribunal_appeals.json data/raw/matters
git commit -m "Update scraped tribunal data"
git push
```

The scraper drives a real Chrome via nodriver to get past the tribunal site's Cloudflare challenge. On a headless machine run it under an X server so Chrome runs headful (far less likely to be flagged than headless), exactly as the workflow does:

```bash
xvfb-run -a python -m scripts.scrape.scrape_tribunal
```

The linked PDFs are downloaded by that same browser, via a `fetch()` run inside the matter page once its challenge has cleared. Handing the browser's cookies to `requests` is *not* sufficient — Cloudflare ties the clearance to the client that earned it (down to its TLS fingerprint), so a Python-side download replaying those cookies comes back `403 Forbidden` and the document is recorded in `documents[]` with no `url_gh` mirror. The `requests` path is kept only as a fallback.

Cloudflare also judges each request on its own, and occasionally decides to challenge one of those document fetches. A `fetch()` is a subresource request with nowhere to display a challenge, so it is refused outright with a `403` carrying `cf-mitigated: challenge` — which is how, on 21 August 2026, a single new filing was recorded without a mirror while the seventeen documents alongside it downloaded fine. The scraper answers that in two steps: it retries the fetch a few seconds later (Cloudflare usually waves the next one through), and if it is still refused it *navigates* to the document — a top-level request can be challenged and cleared — then returns to the matter page and fetches it again.

A document that couldn't be mirrored raises a `::warning::` annotation naming it, so it shows on the run summary instead of hiding behind a green tick; it is retried on the next run, so a transient failure heals itself. Off-domain links are never mirrored by design and are not flagged. Unlike an uncleared challenge, a failed mirror doesn't fail the run — the document is still recorded and served from its tribunal URL.

New matters are still added to `tribunal_appeals.json` by hand (tribunal number, URL, appeal type, appellant) — the scraper only fills in the `documents[]` list for entries that already have a `tribunal_url`.

## Local development

```bash
cd frontend
npm install
npm run dev
```

The dev server serves static JSON from `public/data/`.

### Full pipeline (optional)

```bash
# 1. Scrape (or use existing matters/ data)
python -m scripts.scrape.scrape

# 2. Extract merger data
python -m scripts.extract_mergers

# 3. Generate static files
python -m scripts.generate.generate_similar_mergers
python -m scripts.generate.generate_static_data
python -m scripts.generate.generate_rss_feed

# 4. Run frontend
cd frontend
npm run dev
```

## Business day calculations

Business day calculations happen client-side using:
- `frontend/src/utils/dates.js`
- `frontend/src/data/act-public-holidays.json`

The static data includes raw dates; the frontend calculates business days at render time.

## Benefits

- **$0/month** hosting (Cloudflare Pages free tier)
- **Global CDN** with fast load times
- **No server maintenance**
- **Version controlled data** with full git history
- **Simple deployment** — just push to main

## Limitations

- **No real-time updates** — data refreshes on GitHub Actions schedule
- **No user-generated content** — all data is public/read-only

## Monitoring

1. **GitHub Actions**: Check workflow runs for pipeline success
2. **Cloudflare Pages**: Check deployment status in dashboard, or the Deploy Site runs if [Actions deploys the site](#who-deploys-the-site)
3. **Data freshness**: Compare `mergers.json` timestamps with ACCC website

## Troubleshooting

### Data not updating

1. Check `pipeline.yml` workflow completed successfully
2. Verify `data/processed/mergers.json` was updated (check git history)
3. Verify static data files were regenerated in `frontend/public/data/`
4. Check the deployment succeeded: the Pages dashboard, or the Deploy Site workflow
5. If Pages stopped building altogether, check the month's [build count](#who-deploys-the-site)

### Build failures

1. Check Node.js version matches `.node-version` / `frontend/.nvmrc` (26.13.0)
2. Run `npm install` locally to verify dependencies
3. Check for errors in build output
