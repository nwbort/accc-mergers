# Scripts

Python and Bash entry points for the data pipeline. `scripts/` is a Python
package: modules are grouped into sub-packages by the verb in their name
(`scrape/`, `parse/`, `detect/`, `generate/`), and the shared library modules
(`merger_filters.py`, `date_utils.py`, etc.) stay at the top level where every
stage can reach them.

## Running a script

Entry points are run as modules from the repository root, not by file path:

```bash
python -m scripts.extract_mergers            # not: python scripts/extract_mergers.py
python -m scripts.generate.generate_static_data
```

Modules import each other absolutely (`from scripts.slug import slugify`), so
the repository root has to be on `sys.path`. `python -m` puts it there; a path
invocation puts the script's own directory there instead and the imports fail.

## Pipeline stages

```
scrape/scrape.py ──► extract_mergers.py ──► generate/generate_static_data.py ──► frontend
                                         │      └─► generate/cli_bundle.py (in-process) ──► generate/build_cli_sqlite.py
                                         └─► generate/generate_weekly_digest.py
                                         └─► generate/generate_rss_feed.py
                                         └─► generate/generate_sitemap.py
                                         └─► generate/generate_similar_mergers.py
```

### `scrape/` — fetching

| File | Purpose |
| --- | --- |
| `scrape/scrape.py` | Fetches the ACCC acquisitions register and individual matter pages into `data/raw/` (curl_cffi via `accc_http.py`, lxml), and cleans the per-request churn out of each saved page. `--clean-file PATH` cleans one file; `--all` ignores cutoff. |
| `scrape/scrape_targets.py` | Chooses which matter pages `scrape.py` fetches: applies `cutoff.py`, de-duplicates the listing, and recovers matters the register listing dropped (its pagination sort is unstable). |
| `scrape/scrape_summary.py` | Renders the Markdown run summary for a scrape (merger IDs fetched, which pages changed, what was skipped past cutoff) from the report `scrape.py` writes when `SCRAPE_REPORT_DIR` is set. |
| `scrape/scrape_tribunal.py` | Scrapes Australian Competition Tribunal matter pages into `tribunal_appeals.json`, driving a real Chrome via nodriver to get past the site's Cloudflare challenge. |

### `parse/` — reading the documents

| File | Purpose |
| --- | --- |
| `parse/parse_determination.py` | Extract structured info (decision, division, tables) from determination PDFs. |
| `parse/parse_nocc.py` | Extract structured sections (numbered paragraphs, headings, bullets) from Notice of Competition Concerns summary PDFs. |
| `parse/parse_phase2_notice.py` | Extract the referral details from a Phase 2 Notice PDF, with an OCR fallback for scanned notices. |
| `parse/parse_questionnaire.py` | Extract consultation deadlines and questions from questionnaire PDFs. |
| `parse/determination_text.py` | Flattens determination text for the CLI bundle. |

### `detect/` — cross-merger analysis

| File | Purpose |
| --- | --- |
| `detect/detect_duplicates.py` | Reports duplicate event entries within a merger record. Run as a detection step of `pipeline.yml` and imported by the resolver tool. |
| `detect/detect_related_mergers.py` | Suggests re-filed pairs not yet in `related_mergers.json`: declined waiver → notification, suspended → re-filed, and same-kind resubmissions (never auto-merged). |
| `detect/detect_related_parties.py` | Suggests party groupings for `related_parties.json`. |
| `detect/related_parties_batch.py` | Batch-review CLI over those suggestions. |
| `detect/party_matching.py` | Shared party name/identifier matching used by the detectors and the static-data outputs. |

### `generate/` — writing the published outputs

| File | Purpose |
| --- | --- |
| `generate/generate_static_data.py` | Thin orchestrator — emits all per-merger / list / stats JSON for the frontend. Heavy lifting lives in `generate/static_data/`. |
| `generate/generate_weekly_digest.py` | Weekly summary of new, cleared, phase-2, and declined deals. |
| `generate/generate_similar_mergers.py` | Per-merger suggestions of related mergers (party + ANZSIC overlap). |
| `generate/generate_rss_feed.py` | Atom feed of recent merger events. |
| `generate/generate_sitemap.py` | `sitemap.xml` for search-engine crawlers. |
| `generate/cli_bundle.py` | Bundles the full enriched records, questionnaires, NOCC summaries, stats and industries for the `accc-mergers-cli` consumer, and bumps the tracked `cli-manifest.json` only when the bundle changed. Called by `generate_static_data.py` with the data it holds in memory (`--cli-bundle update\|force\|republish`). |
| `generate/build_cli_sqlite.py` | Builds the SQLite database the CLI ships. |
| `generate/quarterly_pdf.py` | The quarterly report PDFs, drawn from the committed `quarterly.json` by `quarterly-report.yml` (not by the pipeline). |
| `generate/og_cards.py` | Draws the generic link-preview cards in `frontend/public/og/` and picks each merger page's `og_card`. Run by hand to redraw. |
| `generate/sitemap_lastmod.py` | Pinned sitemap `lastmod` dates for hand-edited pages (`sitemap_lastmod.json`), bumped by the `.githooks/pre-commit` hook. |

### Top level — extraction, shared helpers, maintenance

| File | Purpose |
| --- | --- |
| `extract_mergers.py` | Parse `data/raw/` HTML and supporting PDFs into `data/processed/mergers.json`. |
| `enrich_pdfs.py` | Second extraction phase — the PDF parsing `extract_mergers.py --skip-pdf-enrich` defers. |
| `stage_determinations.py` | Records the determination each phase reached, so the Phase 2 outcome survives the stage moving on to the public benefit phase. |
| `accc_http.py` | HTTP GETs to accc.gov.au, via `curl_cffi` with a Chrome fingerprint. |
| `questionnaire_probe.py` | Guesses a missing questionnaire's URL from recent filename shapes (HEAD probe); report-only. |
| `cutoff.py` | Determines which mergers are old enough to skip during scraping/extraction. Used as a module *and* as a CLI. |
| `normalization.py` | Shared string/value normalisation (e.g. determination labels). |
| `date_utils.py` | Date parsing helpers shared across the pipeline. |
| `merger_filters.py` | Canonical predicates and loaders over `mergers.json` (single source of truth for "active", "waiver", etc.). |
| `slug.py` | URL slugs for mergers, parties and industries. Pinned to `slug-cases.json`. |
| `shard.py` | Which `parties/shard-{nn}.json` bucket a party lives in. Pinned to `shard-cases.json`; mirrors `frontend/src/utils/shard.js`. |
| `industry_division.py` | Which `industries/{division}.json` file an ANZSIC code is packed into. Pinned to `industry-division-cases.json`; mirrors `frontend/src/utils/industryDivision.js`. |
| `paths.py` | `REPO_ROOT` / `SCRIPTS_DIR` anchors, so no module has to know how deep it sits. |
| `compress_pdfs.py` | Shrinks oversized PDFs so Cloudflare Pages will deploy them. |
| `check_deploy_assets.py` | Safety net: reports files still over the Pages asset limit. |
| `check_deployment.py` | Asks a deployment for the homepage, its data, the API and a PDF; run by `deploy-site.yml` after each upload. |
| `sync_pdfs_r2.py` | Mirrors `data/raw/matters`' PDFs into the R2 bucket the site can serve them from (see [`docs/deployment.md`](../docs/deployment.md#pdfs-in-r2)). |
| `r2_binding.py` | Whether `wrangler.toml` has the site reading PDFs from R2. |
| `check_phase2_notice_ocr_needed.py` | Tells `pipeline.yml` whether it needs to install Tesseract. |
| `check_watchlist.py` | Reports which merger IDs in `WATCHLIST_MATTER_IDS` changed this pipeline run, for a private ntfy push. |
| `fix_missing_notification_dates.py` | Suggests default notification dates for records missing one. |
| `unfreeze_mergers.py` | Removes a merger (or some of its event titles) from `data/frozen_events_mergers.json`, so its events are re-scraped. |
| `send_weekly_email.py` | Renders and sends the weekly digest via Resend. |
| `build.sh` | Builds the site (`bash scripts/build.sh`), for Cloudflare Pages and `deploy-site.yml` alike. |

## Subdirectories

- [`tools/`](tools/) — Interactive admin web UIs (`resolver.py`,
  `commentary.py`, `related_parties.py`, `advisors.py`). Not part of the
  automated pipeline; run by hand to edit the processed JSON.
- [`tests/`](tests/) — Pytest suite covering the pipeline,
  duplicate-detection, filters, and static-data generators.
- `constants/` — Canonical string constants (e.g. merger status
  values).
- `atproto/` — ATmosphere publishing: the lexicon and matter publishers and the
  Bluesky poster (see [`docs/atproto.md`](../docs/atproto.md)).
- `linkedin/` — LinkedIn posting via a Make.com webhook, and the ntfy
  share-link fallback (see
  [`docs/linkedin.md`](../docs/linkedin.md)).
- `generate/static_data/` — Building blocks for `generate_static_data.py`
  (loaders, filters, enrichment, per-merger estimators, individual output
  writers). Two estimators attach derived fields to every merger:
  `phase1_estimate.py` (`phase_1_estimate`, frozen at filing time) and
  `prenotification.py` (`pre_notification`, recomputed each run — how long a
  notification sat in pre-notification, read off the ACCC's merger ID counter,
  as a proven floor, a best estimate and a generous ceiling, each in days and
  as the date pre-notification started; plus `pre_notification_summary`, the
  condensed `{kind, start_date, confidence}` reading the detail page, the API
  and the CLI show).

## Requirements

- `requirements.txt` — base pipeline dependencies.
- `requirements-tribunal.txt` — extras for `scrape/scrape_tribunal.py`.

## Running the pipeline locally

```bash
pip install -r scripts/requirements.txt
python -m scripts.scrape.scrape                     # → data/raw/
python -m scripts.extract_mergers                   # → data/processed/mergers.json
python -m scripts.generate.generate_static_data     # → frontend public/data/
python -m pytest scripts/tests/                     # tests
```

To see which merger IDs a scrape touched — the same summary the pipeline
writes to its GitHub Actions run summary — point the scraper at a report
directory:

```bash
SCRAPE_REPORT_DIR=/tmp/scrape-report python -m scripts.scrape.scrape
git status --porcelain -- data/raw/matters/ | awk '{print $NF}' > /tmp/changed.txt
python -m scripts.scrape.scrape_summary --report-dir /tmp/scrape-report \
  --changed-paths /tmp/changed.txt
```
