#!/usr/bin/env python3
"""
Detect likely "related mergers" — an earlier application that was later
re-filed as a separate matter.

Background
----------
`data/processed/related_mergers.json` records pairs of merger IDs where one
matter was effectively re-filed as another. Three patterns are covered:

  * ``waiver_refiled`` — a `WA-*` waiver application was declined, then
    re-filed as an `MN-*` notification;
  * ``suspended_refiled`` — a matter whose assessment was suspended is
    re-filed later (often, but not necessarily, under a fresh `MN-*` ID); and
  * ``resubmitted`` — the same transaction filed again as the same kind of
    matter (`WA-*` → `WA-*`, `MN-*` → `MN-*`), after its acquiring entity or
    scope changed (WA-35048 → WA-10054: Kiwa's bid for CSA Group re-filed by
    a different Kiwa subsidiary).

This script looks through the processed merger data for likely new pairs and
reports any that aren't already recorded.

Matching heuristic
------------------
Each pass pairs a "source" merger with a later "target" merger that share at
least one acquirer or target identifier (ABN/etc.), or have very similar
acquirer- and target-name strings, and where the target was filed after the
source (soft check — missing dates don't disqualify a pair).

  * Waiver pass — source is a `WA-*` with `accc_determination == "Not
    approved"`; target is any `MN-*`.
  * Suspended pass — source is any merger with
    `status == "Assessment suspended"`; target is any other merger.
  * Resubmission pass — source and target share an ID prefix and the source
    was not suspended. Party overlap alone is useless here, since a serial
    acquirer's unrelated deals share it, so this pass also requires a shared
    *target* identifier and a near-identical target name. That still catches
    a venture fund's successive rounds in one company, which is what the
    `rejected` list is for. Its pairs are never treated as certain, so a
    batch carrying one always waits for review (see `is_certain_match`).

Each candidate gets a confidence score; only pairs above `--threshold`
(default 0.70) are reported. Existing pairs listed in `related_mergers.json`
are filtered out, as are pairs in its `rejected` list — pairs a person has
said are *not* a refile, so the detector never suggests them again.

Usage
-----
  python -m scripts.detect.detect_related_mergers [--threshold 0.70] [--summary]
  python -m scripts.detect.detect_related_mergers --apply-suggestions --pr-markdown pr_body.md

Exit code is 1 if new candidate pairs are found (useful in CI), 0 otherwise.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

from scripts.constants import merger_status
from scripts.constants.site import REPO as _REPO, mergers_fyi_url
from scripts.date_utils import parse_iso_datetime
from scripts.merger_filters import load_mergers
from scripts.detect.party_matching import normalise_name
from scripts.paths import REPO_ROOT


def parse_date(value: str | None) -> date | None:
    """Parse an ISO date or datetime down to its calendar date.

    A filing date is only ever a day: the register gives no time, and the
    pipeline stores it as midday UTC. Comparing days rather than instants means
    a bare ``YYYY-MM-DD`` (naive) and a ``...T12:00:00Z`` (aware) compare
    without a TypeError, and as equal when they are the same day. Read as
    midnight, the bare one would sort half a day before the other.
    """
    dt = parse_iso_datetime(value)
    return dt.date() if dt else None


DEFAULT_MERGERS = REPO_ROOT / "data" / "processed" / "mergers.json"
DEFAULT_RELATED = REPO_ROOT / "data" / "processed" / "related_mergers.json"

DEFAULT_THRESHOLD = 0.70
NAME_SIMILARITY_THRESHOLD = 0.75

# Pair types recorded in related_mergers.json (see its `_README`).
WAIVER_REFILED = "waiver_refiled"
SUSPENDED_REFILED = "suspended_refiled"
RESUBMITTED = "resubmitted"

# The resubmission pass's extra bar on top of score_pair: the two matters must
# share a target identifier and name the target near-identically.
RESUBMISSION_TARGET_NAME_SIM = 0.90

_RELATED_PATH = "data/processed/related_mergers.json"


# ---------------------------------------------------------------------------
# Normalisation helpers
#
# Name normalisation is shared with party_matching.normalise_name. The
# identifier normalisation below is deliberately looser than
# party_matching.normalise_identifier (whitespace-only stripping, no
# placeholder filtering) because it feeds set-intersection matching between
# a waiver's and a notification's own recorded entities.
# ---------------------------------------------------------------------------


def normalise_identifier(identifier: str) -> str:
    """Strip whitespace/punctuation from an ABN/ACN-style identifier."""
    if not identifier:
        return ""
    return re.sub(r"\s+", "", identifier).upper()


def extract_identifiers(entities: list[dict]) -> set[str]:
    return {
        normalise_identifier(e.get("identifier", ""))
        for e in entities
        if e.get("identifier")
    }


def extract_names(entities: list[dict]) -> list[str]:
    return [normalise_name(e.get("name", "")) for e in entities if e.get("name")]


def best_name_similarity(a_names: list[str], b_names: list[str]) -> float:
    if not a_names or not b_names:
        return 0.0
    best = 0.0
    for a in a_names:
        for b in b_names:
            if not a or not b:
                continue
            s = SequenceMatcher(None, a, b).ratio()
            if s > best:
                best = s
    return best


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------

def score_pair(waiver: dict, notification: dict) -> tuple[float, dict]:
    """
    Compute a confidence score for a WA/MN pair and return diagnostic info.

    The score is in [0.0, 1.0]:
      * Shared identifier on both acquirer and target → 1.00
      * Shared identifier on one side only            → 0.80
      * No shared identifier, but strong name overlap → up to 0.75
    """
    wa_acq_ids = extract_identifiers(waiver.get("acquirers", []))
    wa_tgt_ids = extract_identifiers(waiver.get("targets", []))
    mn_acq_ids = extract_identifiers(notification.get("acquirers", []))
    mn_tgt_ids = extract_identifiers(notification.get("targets", []))

    acq_id_overlap = bool(wa_acq_ids & mn_acq_ids)
    tgt_id_overlap = bool(wa_tgt_ids & mn_tgt_ids)

    wa_acq_names = extract_names(waiver.get("acquirers", []))
    wa_tgt_names = extract_names(waiver.get("targets", []))
    mn_acq_names = extract_names(notification.get("acquirers", []))
    mn_tgt_names = extract_names(notification.get("targets", []))

    acq_name_sim = best_name_similarity(wa_acq_names, mn_acq_names)
    tgt_name_sim = best_name_similarity(wa_tgt_names, mn_tgt_names)

    merger_name_sim = SequenceMatcher(
        None,
        normalise_name(waiver.get("merger_name", "")),
        normalise_name(notification.get("merger_name", "")),
    ).ratio()

    if acq_id_overlap and tgt_id_overlap:
        score = 1.00
    elif acq_id_overlap or tgt_id_overlap:
        # Require the non-overlapping side to at least plausibly match by name
        other_side_sim = tgt_name_sim if acq_id_overlap else acq_name_sim
        if other_side_sim >= NAME_SIMILARITY_THRESHOLD or merger_name_sim >= NAME_SIMILARITY_THRESHOLD:
            score = 0.85
        else:
            score = 0.65
    else:
        if (
            acq_name_sim >= NAME_SIMILARITY_THRESHOLD
            and tgt_name_sim >= NAME_SIMILARITY_THRESHOLD
        ):
            score = min(0.75, (acq_name_sim + tgt_name_sim) / 2)
        elif merger_name_sim >= 0.90:
            score = 0.70
        else:
            score = 0.0

    diag = {
        "acq_id_overlap": acq_id_overlap,
        "tgt_id_overlap": tgt_id_overlap,
        "acq_name_sim": round(acq_name_sim, 3),
        "tgt_name_sim": round(tgt_name_sim, 3),
        "merger_name_sim": round(merger_name_sim, 3),
    }
    return score, diag


# ---------------------------------------------------------------------------
# Detection driver
# ---------------------------------------------------------------------------

def load_related_pairs(path: Path) -> set[tuple[str, str]]:
    """Return the set of (source, target) pairs already recorded.

    Each pair has the ``{"from", "to", "type"}`` shape (see
    ``related_mergers.json``).
    """
    if not path.exists():
        return set()
    with path.open() as fh:
        data = json.load(fh)
    pairs: set[tuple[str, str]] = set()
    for p in data.get("pairs", []):
        source = p.get("from")
        target = p.get("to")
        if source and target:
            pairs.add((source, target))
    return pairs


def load_rejected_pairs(path: Path) -> set[tuple[str, str]]:
    """Return the (source, target) pairs in the file's ``rejected`` list.

    These are candidates a person reviewed and found are *not* a refile (a
    serial acquirer's unrelated deals, say). Same ``{"from", "to"}`` shape as
    ``pairs``; anything else on an entry (a ``note``) is ignored.
    """
    if not path.exists():
        return set()
    with path.open() as fh:
        data = json.load(fh)
    return {
        (p["from"], p["to"])
        for p in data.get("rejected", [])
        if p.get("from") and p.get("to")
    }


def _build_candidate(
    source: dict, target: dict, pair_type: str, score: float, diag: dict
) -> dict:
    """Assemble a candidate dict shared by both detection passes."""
    return {
        "type": pair_type,
        "source": source.get("merger_id"),
        "target": target.get("merger_id"),
        "source_name": source.get("merger_name", ""),
        "target_name": target.get("merger_name", ""),
        "source_filed": source.get("effective_notification_datetime"),
        "target_filed": target.get("effective_notification_datetime"),
        "source_determination": source.get("accc_determination"),
        "source_status": source.get("status"),
        "target_status": target.get("status"),
        "score": round(score, 3),
        "signals": diag,
    }


def find_waiver_candidates(
    mergers: list[dict],
    known_pairs: set[tuple[str, str]],
    threshold: float,
) -> list[dict]:
    """Declined waiver (WA, "Not approved") → later notification (MN)."""
    known_sources = {s for s, _ in known_pairs}
    known_targets = {t for _, t in known_pairs}

    waivers = [
        m
        for m in mergers
        if m.get("merger_id", "").startswith("WA")
        and m.get("accc_determination") == "Not approved"
        and m.get("merger_id") not in known_sources
    ]
    notifications = [
        m
        for m in mergers
        if m.get("merger_id", "").startswith("MN")
        and m.get("merger_id") not in known_targets
    ]

    candidates: list[dict] = []
    for wa in waivers:
        wa_date = parse_date(wa.get("effective_notification_datetime"))
        for mn in notifications:
            mn_date = parse_date(mn.get("effective_notification_datetime"))
            # Soft ordering check: if both dates are known, MN should be after WA
            if wa_date and mn_date and mn_date < wa_date:
                continue
            score, diag = score_pair(wa, mn)
            if score >= threshold:
                candidates.append(
                    _build_candidate(wa, mn, WAIVER_REFILED, score, diag)
                )
    return candidates


def find_suspended_candidates(
    mergers: list[dict],
    known_pairs: set[tuple[str, str]],
    threshold: float,
) -> list[dict]:
    """Suspended merger (any ID) → a later, separately-filed merger.

    Mirrors the waiver pass but keys off ``status == "Assessment suspended"``
    rather than the WA/"Not approved" combination, and is deliberately
    prefix-agnostic on both sides — a suspended matter may be refiled under a
    fresh ``MN`` (or any other) identifier.
    """
    known_sources = {s for s, _ in known_pairs}
    known_targets = {t for _, t in known_pairs}

    suspended = [
        m
        for m in mergers
        if m.get("status") == merger_status.ASSESSMENT_SUSPENDED
        and m.get("merger_id")
        and m.get("merger_id") not in known_sources
    ]
    others = [m for m in mergers if m.get("merger_id")]

    candidates: list[dict] = []
    for src in suspended:
        src_id = src.get("merger_id")
        src_date = parse_date(src.get("effective_notification_datetime"))
        for tgt in others:
            tgt_id = tgt.get("merger_id")
            # Never link a merger to itself, and skip already-recorded refiles.
            if tgt_id == src_id or tgt_id in known_targets:
                continue
            tgt_date = parse_date(tgt.get("effective_notification_datetime"))
            # Soft ordering check: a refile should be filed after the suspension.
            if src_date and tgt_date and tgt_date < src_date:
                continue
            score, diag = score_pair(src, tgt)
            if score >= threshold:
                candidates.append(
                    _build_candidate(src, tgt, SUSPENDED_REFILED, score, diag)
                )
    return candidates


def _id_prefix(merger_id: str) -> str:
    """The register's ID prefix (``WA`` / ``MN``): which kind of matter it is."""
    return merger_id.split("-", 1)[0]


def find_resubmission_candidates(
    mergers: list[dict],
    known_pairs: set[tuple[str, str]],
    threshold: float,
) -> list[dict]:
    """A matter → a later matter of the same kind for the same transaction.

    Pairs only matters with the same ID prefix, so a waiver resubmitted as a
    waiver or a notification as a notification (a waiver re-filed as a
    notification is the waiver pass's). A suspended source is left to the
    suspended pass. A merger can carry only one related-merger link, so
    anything already in a recorded pair, on either side, is skipped.
    """
    recorded = {mid for pair in known_pairs for mid in pair}
    eligible = [
        m
        for m in mergers
        if m.get("merger_id") and m.get("merger_id") not in recorded
    ]

    # A shared target identifier is required below, so only pairs that share
    # one are worth scoring. Indexing by it first keeps this pass from running
    # score_pair (its SequenceMatcher calls) over every same-kind pair in the
    # register: ~400k pairs, which took the detector from about a second to
    # 30-60s per pipeline run. Nothing it could match is skipped.
    position = {m["merger_id"]: i for i, m in enumerate(eligible)}
    dates = {
        m["merger_id"]: parse_date(m.get("effective_notification_datetime"))
        for m in eligible
    }
    target_ids = {
        m["merger_id"]: extract_identifiers(m.get("targets", [])) for m in eligible
    }
    by_target_id: dict[str, set[str]] = {}
    for merger_id, identifiers in target_ids.items():
        for identifier in identifiers:
            by_target_id.setdefault(identifier, set()).add(merger_id)

    candidates: list[dict] = []
    for src in eligible:
        if src.get("status") == merger_status.ASSESSMENT_SUSPENDED:
            continue
        src_id = src["merger_id"]
        src_date = dates[src_id]
        partners = set().union(*(by_target_id[i] for i in target_ids[src_id]))
        # In register order, as a scan of every pair would meet them.
        for tgt_id in sorted(partners, key=position.__getitem__):
            tgt = eligible[position[tgt_id]]
            if tgt_id == src_id or _id_prefix(tgt_id) != _id_prefix(src_id):
                continue
            tgt_date = dates[tgt_id]
            # Hard ordering check, unlike the other passes: with both sides
            # the same kind, a pair filed the wrong way round is otherwise
            # indistinguishable from the right one. Strictly later, too: two
            # matters filed the same day are parallel filings (Gold Fields'
            # two Kambalda waivers), or one replacing another outright
            # (Journey Beyond's SeaLink Rottnest notification, abandoned for
            # the wider Kelsian portfolio), never a resubmission.
            if not (src_date and tgt_date) or tgt_date <= src_date:
                continue
            score, diag = score_pair(src, tgt)
            if (
                score >= threshold
                and diag["tgt_id_overlap"]
                and diag["tgt_name_sim"] >= RESUBMISSION_TARGET_NAME_SIM
            ):
                candidates.append(
                    _build_candidate(src, tgt, RESUBMITTED, score, diag)
                )
    return candidates


def _dedupe(
    candidates: list[dict],
    claimed: set[str] | None = None,
) -> list[dict]:
    """Keep only the best-scored candidate per merger, on either side.

    A merger can carry only one related-merger link, so once a merger is in a
    kept candidate (or in ``claimed``) it can't appear in another. Secondary
    sort keys keep the output stable across runs.
    """
    claimed = set(claimed or ())
    candidates = sorted(candidates, key=lambda c: (-c["score"], c["source"], c["target"]))
    deduped: list[dict] = []
    for c in candidates:
        if c["source"] in claimed or c["target"] in claimed:
            continue
        claimed.update((c["source"], c["target"]))
        deduped.append(c)
    return deduped


def find_candidates(
    mergers: list[dict],
    known_pairs: set[tuple[str, str]],
    threshold: float,
    rejected_pairs: set[tuple[str, str]] | None = None,
) -> list[dict]:
    """Return candidate pair dicts from every detection pass, best-scored first."""
    rejected_pairs = rejected_pairs or set()

    def unrejected(cands: list[dict]) -> list[dict]:
        # Drop rejected pairs before deduping, so a rejected match can't crowd
        # out a genuine partner for either matter.
        return [c for c in cands if (c["source"], c["target"]) not in rejected_pairs]

    refiles = find_waiver_candidates(mergers, known_pairs, threshold)
    refiles += find_suspended_candidates(mergers, known_pairs, threshold)
    # If one merger matches several partners, keep only the best per side.
    # Only within these two passes, as before: a target may be suggested for
    # two sources, which is for the reviewer to settle.
    refiles.sort(key=lambda c: (-c["score"], c["source"], c["target"]))
    seen_sources: set[str] = set()
    seen_targets: set[str] = set()
    deduped: list[dict] = []
    for c in unrejected(refiles):
        if c["source"] in seen_sources or c["target"] in seen_targets:
            continue
        seen_sources.add(c["source"])
        seen_targets.add(c["target"])
        deduped.append(c)

    # The resubmission pass is the loosest, so it only gets the matters the
    # other two passes left unclaimed: a declined waiver's notification must
    # never lose out to a same-kind lookalike.
    claimed = {mid for c in deduped for mid in (c["source"], c["target"])}
    resubmissions = _dedupe(
        unrejected(find_resubmission_candidates(mergers, known_pairs, threshold)),
        claimed,
    )

    return sorted(
        deduped + resubmissions,
        key=lambda c: (-c["score"], c["source"], c["target"]),
    )


# ---------------------------------------------------------------------------
# Reporting helpers
# ---------------------------------------------------------------------------

def _format_signals(signals: dict) -> str:
    bits = []
    if signals["acq_id_overlap"]:
        bits.append("shared acquirer ID")
    if signals["tgt_id_overlap"]:
        bits.append("shared target ID")
    bits.append(f"acquirer name sim {signals['acq_name_sim']:.2f}")
    bits.append(f"target name sim {signals['tgt_name_sim']:.2f}")
    bits.append(f"merger name sim {signals['merger_name_sim']:.2f}")
    return "; ".join(bits)


def pair_id(candidate: dict) -> str:
    """Canonical, parseable identifier for a candidate pair."""
    return f"{candidate['source']}/{candidate['target']}"


def is_certain_match(candidate: dict) -> bool:
    """True for a waiver refile with an exact (1.0) name match on every side.

    An exact match on acquirer, target, *and* merger name leaves essentially
    no room for a false positive, so these are safe to merge without a human
    reviewing the PR first (a follow-up issue still asks for a sanity check).
    Suspended-refile pairs are excluded — that pattern is looser (any
    ID/prefix), so it always waits for manual review — and so are
    resubmissions: a fund's successive rounds in one company match exactly
    on every name too, so only a person can tell a resubmission apart.
    """
    if candidate["type"] != WAIVER_REFILED:
        return False
    signals = candidate["signals"]
    return (
        signals["acq_name_sim"] == 1.0
        and signals["tgt_name_sim"] == 1.0
        and signals["merger_name_sim"] == 1.0
    )


def _relationship_blurb(candidate: dict) -> str:
    """One-line description of the relationship pattern for the PR body."""
    if candidate["type"] == SUSPENDED_REFILED:
        return (
            "A matter whose assessment was **suspended** and which appears to "
            "have been **re-filed** as a separate matter."
        )
    if candidate["type"] == RESUBMITTED:
        return (
            "The same transaction apparently **resubmitted** as the same kind "
            "of matter (a changed acquiring entity or scope?). Check it isn't "
            "a separate deal in the same target, such as a later funding round. "
            "If it's right, consider adding `from_label` / `to_label` saying "
            "what changed; if not, move it to `rejected`."
        )
    return (
        "A matter initially filed as a **waiver** application, declined, then "
        "re-filed as a formal **notification**."
    )


# ---------------------------------------------------------------------------
# Applying suggestions to related_mergers.json
# ---------------------------------------------------------------------------

def _pair_from_candidate(candidate: dict) -> dict:
    """Render a candidate as a pair entry for related_mergers.json.

    Never carries ``from_label`` / ``to_label``: those are written by hand.
    """
    return {
        "from": candidate["source"],
        "to": candidate["target"],
        "type": candidate["type"],
    }


def _pair_line(pair: dict) -> str:
    """One pair as a single line: from, to, type first, then any other field
    (a hand-written ``from_label`` / ``to_label``) in the order it was given."""
    fields = {"from": pair["from"], "to": pair["to"], "type": pair.get("type", WAIVER_REFILED)}
    fields.update((k, v) for k, v in pair.items() if k not in fields)
    body = ", ".join(
        f"{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in fields.items()
    )
    return f"{{ {body} }}"


def write_related_mergers(path: Path, data: dict) -> None:
    """Write related_mergers.json, preserving the compact one-line-per-pair style."""
    pairs = data.get("pairs", [])
    lines = ["{"]
    if "_README" in data:
        lines.append(f"  {json.dumps('_README')}: {json.dumps(data['_README'])},")
    lines.append('  "pairs": [')
    for i, p in enumerate(pairs):
        trailing = "," if i < len(pairs) - 1 else ""
        lines.append(f"    {_pair_line(p)}{trailing}")
    if "rejected" in data:
        lines.append("  ],")
        lines.append('  "rejected": [')
        rejected = data["rejected"]
        for i, p in enumerate(rejected):
            trailing = "," if i < len(rejected) - 1 else ""
            lines.append(f"    {json.dumps(p)}{trailing}")
    lines.append("  ]")
    lines.append("}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")


def apply_suggestions(related_path: Path, candidates: list[dict]) -> int:
    """Append candidate pairs to related_mergers.json in-place. Returns count added."""
    if related_path.exists():
        with related_path.open() as fh:
            data = json.load(fh)
    else:
        data = {"pairs": []}
    data.setdefault("pairs", [])
    data["pairs"].extend(_pair_from_candidate(c) for c in candidates)
    write_related_mergers(related_path, data)
    return len(candidates)


# ---------------------------------------------------------------------------
# PR body construction
# ---------------------------------------------------------------------------

def build_pr_body(candidates: list[dict], date: str, auto_merge: bool = False) -> str:
    """Build a markdown PR body recommending the candidate pairs."""
    related_blob = f"https://github.com/{_REPO}/blob/main/{_RELATED_PATH}"
    lines = [
        f"The daily detector found **{len(candidates)}** candidate related-merger "
        f"pair(s) on **{date}** that aren't yet recorded in "
        f"[`{_RELATED_PATH}`]({related_blob}).",
        "",
        "Each pair below is one matter that appears to have been re-filed as "
        "another. The change in this PR adds them to `related_mergers.json`; once "
        "merged, each merger detail page links to its related matter.",
        "",
    ]
    if auto_merge:
        lines += [
            "Every pair here is a refiled waiver with an **exact (100%) name "
            "match** on acquirer, target, and merger name, so this PR is merged "
            "automatically. A follow-up issue tracks manual verification.",
            "",
        ]
    else:
        lines += [
            "Review each pair, **edit or remove any that are wrong**, then merge.",
            "",
        ]
    lines += [
        "---",
        "",
    ]
    for c in candidates:
        src, tgt = c["source"], c["target"]
        if c["type"] == SUSPENDED_REFILED:
            source_label = "Suspended matter"
            source_detail = f"status: {c['source_status'] or 'unknown'}"
            target_label = "Re-filed as"
            target_detail = f"status: {c['target_status'] or 'unknown'}"
        elif c["type"] == RESUBMITTED:
            source_label = "Earlier matter"
            source_detail = f"determination: {c['source_determination'] or c['source_status'] or 'unknown'}"
            target_label = "Resubmitted as"
            target_detail = f"status: {c['target_status'] or 'unknown'}"
        else:
            source_label = "Waiver"
            source_detail = f"determination: {c['source_determination'] or 'unknown'}"
            target_label = "Notification"
            target_detail = f"status: {c['target_status'] or 'unknown'}"

        lines.append(f"### `{src}` ↔ `{tgt}`  ·  `type: {c['type']}`")
        lines.append("")
        lines.append(
            f"_{_relationship_blurb(c)} (confidence {c['score']:.2f})._"
        )
        lines.append("")
        lines.append(
            f"- **{source_label}:** [{src} — {c['source_name']}]({mergers_fyi_url(src)}) "
            f"· filed {c['source_filed'] or 'unknown'} · {source_detail}"
        )
        lines.append(
            f"- **{target_label}:** [{tgt} — {c['target_name']}]({mergers_fyi_url(tgt)}) "
            f"· filed {c['target_filed'] or 'unknown'} · {target_detail}"
        )
        lines.append("")
        lines.append(f"**Signals:** {_format_signals(c['signals'])}")
        lines.append("")
    lines.extend([
        "---",
        "",
        f"*Generated automatically by the related-mergers step of the "
        f"[merger pipeline](https://github.com/{_REPO}/actions/workflows/pipeline.yml).*",
    ])
    return "\n".join(lines)


def build_issue_body(candidates: list[dict], date: str) -> str:
    """Build a markdown issue body asking for manual verification of pairs
    that were merged automatically because they matched exactly (see
    ``is_certain_match``)."""
    related_blob = f"https://github.com/{_REPO}/blob/main/{_RELATED_PATH}"
    lines = [
        f"The daily detector found **{len(candidates)}** refiled-waiver pair(s) "
        f"on **{date}** with an exact (100%) name match on acquirer, target, and "
        f"merger name, and merged them into [`{_RELATED_PATH}`]({related_blob}) "
        "automatically.",
        "",
        "Please double-check each pair below is correct. Edit or remove the "
        "entry in `related_mergers.json` if not.",
        "",
        "---",
        "",
    ]
    for c in candidates:
        src, tgt = c["source"], c["target"]
        lines.append(f"### `{src}` ↔ `{tgt}`")
        lines.append("")
        lines.append(
            f"- **Waiver:** [{src} — {c['source_name']}]({mergers_fyi_url(src)}) "
            f"· filed {c['source_filed'] or 'unknown'} "
            f"· determination: {c['source_determination'] or 'unknown'}"
        )
        lines.append(
            f"- **Notification:** [{tgt} — {c['target_name']}]({mergers_fyi_url(tgt)}) "
            f"· filed {c['target_filed'] or 'unknown'}"
        )
        lines.append("")
    lines.extend([
        "---",
        "",
        f"*Generated automatically by the related-mergers step of the "
        f"[merger pipeline](https://github.com/{_REPO}/actions/workflows/pipeline.yml).*",
    ])
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def print_summary(candidates: list[dict], threshold: float) -> None:
    if not candidates:
        print("No new related-merger candidates found.")
        return
    print(f"Found {len(candidates)} candidate pair(s) above threshold {threshold}:")
    print()
    for c in candidates:
        print(f"  {c['source']} ↔ {c['target']}  (score {c['score']:.2f}, {c['type']})")
        print(f"    source : {c['source_name']}")
        print(f"    target : {c['target_name']}")
        print(f"    signals: {_format_signals(c['signals'])}")
        print()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mergers", type=Path, default=DEFAULT_MERGERS)
    parser.add_argument("--related", type=Path, default=DEFAULT_RELATED)
    parser.add_argument(
        "--threshold",
        type=float,
        default=DEFAULT_THRESHOLD,
        help=f"Minimum confidence score to report (default {DEFAULT_THRESHOLD})",
    )
    parser.add_argument(
        "--summary",
        action="store_true",
        help="Print a human-readable summary to stdout",
    )
    parser.add_argument(
        "--apply-suggestions",
        action="store_true",
        dest="apply_suggestions",
        help="Append candidate pairs to the related_mergers.json file in-place",
    )
    parser.add_argument(
        "--pr-markdown",
        type=Path,
        default=None,
        dest="pr_markdown",
        help="Write a PR body (markdown) recommending the candidates to this path",
    )
    parser.add_argument(
        "--issue-markdown",
        type=Path,
        default=None,
        dest="issue_markdown",
        help=(
            "Write a verification-issue body (markdown) to this path, if every "
            "candidate found is an exact-match refiled waiver (see "
            "is_certain_match)"
        ),
    )
    parser.add_argument(
        "--meta-json",
        type=Path,
        default=None,
        dest="meta_json",
        help=(
            "Write JSON metadata ({count, certain_count, all_certain}) so CI "
            "can decide whether to auto-merge the suggestion PR"
        ),
    )
    args = parser.parse_args()

    if not args.mergers.exists():
        print(f"ERROR: mergers file not found: {args.mergers}", file=sys.stderr)
        return 2

    mergers = load_mergers(args.mergers)

    known = load_related_pairs(args.related)
    rejected = load_rejected_pairs(args.related)
    candidates = find_candidates(mergers, known, args.threshold, rejected)
    certain = [c for c in candidates if is_certain_match(c)]
    all_certain = bool(candidates) and len(certain) == len(candidates)

    if args.summary or not (args.apply_suggestions or args.pr_markdown):
        print_summary(candidates, args.threshold)

    today = None
    if args.pr_markdown or args.issue_markdown:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    if args.pr_markdown and candidates:
        args.pr_markdown.parent.mkdir(parents=True, exist_ok=True)
        with args.pr_markdown.open("w") as fh:
            fh.write(build_pr_body(candidates, today, auto_merge=all_certain))

    if args.issue_markdown and all_certain and certain:
        args.issue_markdown.parent.mkdir(parents=True, exist_ok=True)
        with args.issue_markdown.open("w") as fh:
            fh.write(build_issue_body(certain, today))

    if args.meta_json:
        args.meta_json.parent.mkdir(parents=True, exist_ok=True)
        with args.meta_json.open("w") as fh:
            json.dump(
                {
                    "count": len(candidates),
                    "certain_count": len(certain),
                    "all_certain": all_certain,
                },
                fh,
                indent=2,
            )

    if args.apply_suggestions and candidates:
        added = apply_suggestions(args.related, candidates)
        print(f"Added {added} candidate pair(s) to {args.related}", file=sys.stderr)

    return 1 if candidates else 0


if __name__ == "__main__":
    sys.exit(main())
