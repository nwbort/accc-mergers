#!/usr/bin/env python3
"""Generate static JSON data files for Cloudflare Pages deployment.

Thin orchestrator: loads source data, enriches mergers once, then calls the
generators in :mod:`static_data.outputs`. All heavy lifting lives in the
``static_data`` package.

Every merger is also given two derived fields before any file is written:
``phase_1_estimate`` (predicted review length, frozen at filing time) and
``pre_notification`` (bounds on how long it spent in pre-notification, inferred
from where its merger ID sits on the ACCC's per-group ID counter), with
``pre_notification_summary`` beside it (the condensed reading the detail page,
the API and the CLI show).

Output files:
  data/output/ (not deployed):
  - mergers.json      - All mergers wrapped in {mergers: [...]} (full enriched data),
                        for offline analysis. Gitignored: run this generator
                        locally to get one. Nothing in the pipeline reads it.
  - cli/cli-bundle.json, cli/cli-manifest.json, cli/cli-merger-manifest.json
                      - The accc-mergers-cli bundle, built from this run's
                        in-memory data (generate/cli_bundle.py). Only the
                        manifest is tracked; --cli-bundle picks its mode.

  frontend/public/data/ (deployed to Cloudflare Pages):
  - mergers/{id}.json           - Individual merger files (one per merger)
  - mergers/list.json           - Lightweight list of every merger (search/filter/sort)
  - api/v1/mergers.json         - The same list plus a condensed pre-notification
                                  estimate, served only with an API key (docs/api.md)
  - stats.json                  - Aggregated statistics
  - industries.json             - ANZSIC codes with merger counts
  - industries/{division}.json  - Every ANZSIC node in that division, with
                                  its mergers (see scripts/industry_division.py)
  - parties.json                - Every party (canonical group or single) with merger counts
  - parties/shard-{nn}.json     - Mergers per party, grouped by role, packed
                                  into fixed buckets (see scripts/shard.py)
  - upcoming-events.json        - Future consultation/determination dates
  - recent-events.json          - Register events from the last two weeks
  - commentary.json             - Mergers with user commentary
  - faq.json                    - Hand-written site questions (/faq)
  - analysis.json               - Pre-computed analysis data
  - merged.json                 - Australia Merged, the /merged year in review:
                                  the deck's cards, their figures and their copy
  - quarterly.json              - Quarter-by-quarter volume, outcomes, timing and milestones
  (reports/mergers-fyi-quarterly-merger-report-*.pdf are drawn from quarterly.json by
   generate/quarterly_pdf.py, in quarterly-report.yml rather than here)
  - serial-acquirers.json       - Serial-acquirer ("creeping acquisitions") detection
  - theories_of_harm.json       - Keyword-classified theory-of-harm taxonomy
  - phase2.json                 - Current + completed Phase 2 matters with statutory milestones
  - refiled-notifications.json  - Waivers declined then re-filed as notifications
  - questionnaires/{id}.json    - Lazy-loaded questionnaire files
  - referral-probability-by-day.json - P(Phase 2 referral | still undecided at
                        business day N) for a reference matter, plus log-odds
                        adjustments for questionnaire size and extensions
                        (static_data/referral_model.py); read by the detail
                        page's hidden press-and-hold odds
                        (components/Phase2OddsReveal.jsx)

Each per-item directory is self-pruning: a generator removes the files it no
longer writes (see static_data/prune.py), so pages retired by a data change —
a party folded into a canonical group, a deduped matter, a shrinking paginated
list — stop being served instead of lingering.
"""

import argparse
import json
import os
import sys

from scripts.generate import cli_bundle
from scripts.generate.static_data.business_days import check_holiday_horizon
from scripts.generate.static_data.enrichment import (
    enrich_merger,
    link_judicial_reviews,
    link_related_mergers,
    link_related_parties,
    link_similar_mergers,
    link_tribunal_appeals,
    link_foi_disclosures,
    strip_event_status,
)
from scripts.generate.static_data.phase1_estimate import attach_phase_1_estimates
from scripts.generate.static_data.prenotification import attach_prenotification_estimates
from scripts.generate.static_data.quarterly_versions import apply_versions as apply_quarterly_versions
from scripts.generate.static_data.loaders import (
    load_commentary,
    load_faq,
    load_mergers,
    load_nocc_data,
    load_quarterly_commentary,
    load_questionnaire_data,
    load_related_mergers,
    load_judicial_reviews,
    load_party_descriptions,
    load_related_parties,
    load_similar_mergers,
    load_tribunal_appeals,
    load_foi_disclosures,
)
from scripts.generate.static_data.referral_model import referral_probability_by_day
from scripts.generate.static_data.same_parties import link_same_party_mergers
from scripts.generate.static_data.outputs import (
    analysis,
    api as api_out,
    commentary as commentary_out,
    extensions,
    faq as faq_out,
    individual,
    industries,
    list as list_out,
    merged as merged_out,
    parties,
    phase2,
    questionnaires,
    quarterly,
    recent_events,
    refiled,
    serial_acquirers,
    stats,
    theories_of_harm,
    upcoming_events,
)
from scripts.paths import REPO_ROOT
from scripts.shard import SHARD_COUNT

OUTPUT_DIR = REPO_ROOT / "frontend" / "public" / "data"
DATA_OUTPUT_DIR = REPO_ROOT / "data" / "output"
# Read by pipeline.yml to open tracking issues, never committed.
MISSING_PARTY_DESCRIPTIONS_JSON = REPO_ROOT / "data" / "processed" / "missing_party_descriptions.json"


def _read_json(path):
    """A JSON file's contents, or None when it is missing or unreadable."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--cli-bundle",
        choices=cli_bundle.MODES,
        default="update",
        help=(
            "How the CLI bundle's version moves: 'update' bumps it when the "
            "bundle changed, 'force' bumps it regardless, 'republish' never "
            "touches the manifest (publish-cli-sqlite.yml). Default: %(default)s"
        ),
    )
    parser.add_argument(
        "--skip-full-output",
        action="store_true",
        help=(
            "Skip writing the gitignored data/output/mergers.json (used in CI "
            "where nothing downstream reads it)."
        ),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None):
    """Generate all static data files."""
    args = _parse_args(argv)
    horizon_warning = check_holiday_horizon()
    if horizon_warning:
        print(f"WARNING: {horizon_warning}", file=sys.stderr)
        if os.environ.get("CI"):
            sys.exit(1)

    print("Loading mergers.json...")
    mergers = load_mergers()
    print(f"Loaded {len(mergers)} mergers")

    print("Loading commentary.json...")
    commentary = load_commentary()
    print(f"Loaded commentary for {len(commentary)} merger(s)" if commentary else "No commentary found")

    print("Loading questionnaire_data.json...")
    questionnaire_data = load_questionnaire_data()
    print(
        f"Loaded questionnaire data for {len(questionnaire_data)} merger(s)"
        if questionnaire_data else "No questionnaire data found"
    )

    print("Loading nocc_data.json...")
    nocc_data = load_nocc_data()
    print(
        f"Loaded NOCC data for {len(nocc_data)} merger(s)"
        if nocc_data else "No NOCC data found"
    )

    related_mergers = load_related_mergers()
    if related_mergers:
        print(f"Loaded {len(related_mergers) // 2} related merger pair(s)")

    similar_mergers = load_similar_mergers()
    if similar_mergers:
        print(f"Loaded similar merger suggestions for {len(similar_mergers)} merger(s)")

    related_parties = load_related_parties()
    if related_parties:
        print(f"Loaded {len(related_parties)} related party group(s)")

    tribunal_appeals = load_tribunal_appeals()
    if tribunal_appeals:
        print(f"Loaded {len(tribunal_appeals)} tribunal appeal(s)")

    foi_disclosures = load_foi_disclosures()
    if foi_disclosures:
        print(f"Loaded FOI disclosures for {len(foi_disclosures)} merger(s)")

    judicial_reviews = load_judicial_reviews()
    if judicial_reviews:
        print(f"Loaded {len(judicial_reviews)} judicial review(s)")

    print("Enriching mergers...")
    enriched = [
        enrich_merger(m, commentary, questionnaire_data, nocc_data) for m in mergers
    ]
    linked = link_related_mergers(enriched, related_mergers)
    if linked:
        print(f"  Linked {linked} related merger pairs")
    similar_linked = link_similar_mergers(enriched, similar_mergers)
    if similar_linked:
        print(f"  Linked similar mergers for {similar_linked} merger(s)")
    party_linked = link_related_parties(enriched, related_parties)
    if party_linked:
        print(f"  Linked {party_linked} party record(s) to canonical groups")
    appeal_linked = link_tribunal_appeals(enriched, tribunal_appeals)
    if appeal_linked:
        print(f"  Linked {appeal_linked} tribunal appeal(s)")
    foi_linked = link_foi_disclosures(enriched, foi_disclosures)
    if foi_linked:
        print(f"  Linked FOI disclosures for {foi_linked} merger(s)")
    judicial_review_linked = link_judicial_reviews(enriched, judicial_reviews)
    if judicial_review_linked:
        print(f"  Linked {judicial_review_linked} judicial review(s)")
    # Freeze + attach filing-time phase-1 duration estimates. New notification
    # mergers get an estimate computed from the review history that had already
    # concluded by their filing date, frozen into
    # data/processed/phase1_estimates.json; existing entries are reused so each
    # estimate stays a filing-time snapshot rather than drifting, unless the
    # question count they were made from has been corrected.
    new_estimates, attached_estimates = attach_phase_1_estimates(
        enriched, questionnaire_data
    )
    print(
        f"  Phase-1 estimates: {attached_estimates} attached "
        f"({new_estimates} newly frozen)"
    )
    # Bound how long each notification spent in pre-notification, from where
    # its merger ID sits on the ACCC's per-group counter. Recomputed every run,
    # not frozen: the bounds tighten as later IDs surface.
    prenotification = attach_prenotification_estimates(enriched)
    print(f"  Pre-notification estimates: {prenotification} attached")
    print(f"✓ Enriched {len(enriched)} mergers")

    party_groups = parties.build_party_pages(enriched, related_parties)
    print(f"✓ Built {len(party_groups)} party page group(s)")
    party_descriptions = load_party_descriptions()
    for party_id in parties.attach_descriptions(party_groups, party_descriptions):
        print(f"::warning::party_descriptions.json: no party has the id {party_id!r}")
    if party_descriptions:
        with open(MISSING_PARTY_DESCRIPTIONS_JSON, 'w', encoding='utf-8') as f:
            json.dump(parties.missing_descriptions(party_groups), f, indent=2)
    else:
        # An unreadable file reads as no descriptions, which would open an
        # issue for every busy party at once.
        MISSING_PARTY_DESCRIPTIONS_JSON.unlink(missing_ok=True)
    # Other matters between the same acquirer and target (successive funding
    # rounds, several assets from one seller): reads the party_page ids just
    # attached, so it runs after build_party_pages.
    same_party_linked = link_same_party_mergers(enriched)
    if same_party_linked:
        print(f"  Linked other matters between the same parties for {same_party_linked} merger(s)")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    DATA_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # The full enriched records, as the CLI bundle and data/output/mergers.json
    # carry them. Event-level 'live'/'removed' status is stripped here too —
    # like the deployed UI files, these are generated, and only the backend
    # source keeps the flag.
    full_records = [strip_event_status(m) for m in enriched]

    # Full enriched mergers.json, for offline analysis (not deployed, and
    # gitignored: nothing in the pipeline reads it, and committing 10 MB on
    # every data run was most of the repository's growth).
    if not args.skip_full_output:
        mergers_json_path = DATA_OUTPUT_DIR / "mergers.json"
        with open(mergers_json_path, 'w', encoding='utf-8') as f:
            json.dump({"mergers": full_records}, f, indent=2)
        print(f"✓ Generated {mergers_json_path}")

    # Small single-file outputs: call generator → write result
    single_file_outputs = [
        ("stats.json", stats.generate(enriched)),
        ("industries.json", industries.generate_index(enriched)),
        ("parties.json", parties.generate_index(party_groups)),
        ("upcoming-events.json", upcoming_events.generate(enriched)),
        ("recent-events.json", recent_events.generate(enriched)),
        ("commentary.json", commentary_out.generate(enriched, commentary)),
        # Hand-written, like the commentary: this only checks and copies.
        ("faq.json", faq_out.generate(load_faq())),
        ("analysis.json", analysis.generate(enriched)),
        # Stamped with each quarter's report version (v1, v2, …), bumped when
        # its block changes; history in data/processed/quarterly_versions.json.
        ("quarterly.json", apply_quarterly_versions(
            quarterly.generate(enriched, commentary=load_quarterly_commentary()),
        )),
        ("serial-acquirers.json", serial_acquirers.generate(enriched)),
        ("theories_of_harm.json", theories_of_harm.generate(enriched, nocc_data)),
        ("phase2.json", phase2.generate(enriched)),
        ("refiled-notifications.json", refiled.generate(enriched)),
        ("extensions.json", extensions.generate(enriched)),
        # Australia Merged, the /merged year in review: every card's figures
        # and its wording, so no number is typed into the page by hand.
        # Past its FREEZE_AFTER date it hands back the frozen edition already
        # on disk, so it is given that file to hand back.
        ("merged.json", merged_out.generate(
            enriched, questionnaire_data, previous=_read_json(OUTPUT_DIR / "merged.json"),
        )),
        # P(Phase 2 referral | still undecided at business day N) and the
        # per-matter adjustments (static_data/referral_model.py), read by the
        # detail page's press-and-hold odds (frontend Phase2OddsReveal.jsx).
        ("referral-probability-by-day.json", referral_probability_by_day(enriched)),
    ]
    payloads = dict(single_file_outputs)
    for filename, payload in single_file_outputs:
        out_path = OUTPUT_DIR / filename
        with open(out_path, 'w', encoding='utf-8') as f:
            json.dump(payload, f, indent=2)
        print(f"✓ Generated {out_path}")

    print("\nGenerating individual merger files...")
    n = individual.generate(enriched, OUTPUT_DIR)
    print(f"✓ Generated {n} individual merger files in {OUTPUT_DIR / 'mergers'}")

    print("\nGenerating merger list file...")
    n = list_out.generate(enriched, OUTPUT_DIR)
    print(f"✓ Generated {OUTPUT_DIR / 'mergers' / 'list.json'} ({n} mergers)")

    print("\nGenerating API merger list...")
    n = api_out.generate(enriched, OUTPUT_DIR, store_path=api_out.UPDATED_STORE_PATH)
    print(f"✓ Generated {OUTPUT_DIR / api_out.API_DIR / api_out.API_FILE} ({n} mergers)")

    print("\nGenerating industry division files...")
    n = industries.generate_detail_files(enriched, OUTPUT_DIR)
    print(f"✓ Generated {n} industry division files in {OUTPUT_DIR / 'industries'}")

    print("\nGenerating party detail files...")
    n = parties.generate_detail_files(party_groups, OUTPUT_DIR)
    print(f"✓ Generated {n} party records in {OUTPUT_DIR / 'parties'} "
          f"({SHARD_COUNT} shard buckets)")

    questionnaire_records = questionnaires.build(questionnaire_data, mergers=enriched)
    if questionnaire_data:
        print("\nGenerating questionnaire files...")
        q_count = questionnaires.write(questionnaire_records, OUTPUT_DIR)
        print(f"✓ Generated {q_count} questionnaire files in {OUTPUT_DIR / 'questionnaires'}")

    # The CLI bundle, from what this run already holds in memory. NOCC
    # summaries go only here: the site never fetched them.
    print(f"\nBuilding CLI bundle ({args.cli_bundle})...")
    result = cli_bundle.write(
        full_records,
        questionnaire_records,
        cli_bundle.nocc_records(nocc_data),
        payloads["stats.json"],
        payloads["industries.json"],
        mode=args.cli_bundle,
    )
    if result.bumped:
        print(f"✓ CLI bundle updated: v{result.version - 1} -> v{result.version} "
              f"({result.merger_count} mergers, sha256 {result.bundle_sha256[:12]})")
    elif result.changed:
        print(f"✓ CLI bundle rewritten for v{result.version}; it differs from the "
              f"bundle that version was stamped on (manifest left as is)")
    else:
        print(f"✓ CLI bundle unchanged (matches v{result.version})")

    print("\nDone!")


if __name__ == "__main__":
    main()
