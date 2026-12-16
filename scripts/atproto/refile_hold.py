"""Hold a new matter's arrival post while it may yet turn out to be a refile.

A notification that re-files a refused waiver or a suspended assessment is
posted as "Refiled with the ACCC" (``post_bluesky.REFILED_HEADLINE``), but only
once ``related_mergers.json`` records the pair and the site's data has been
regenerated with it. The pair is found by ``detect_related_mergers`` in the
same pipeline run that first scrapes the matter, and then either merged
straight away (an exact match) or left in a review PR for a person. Posting
the arrival before either settles would announce a refile as an ordinary
notification, and a post can't be taken back once LinkedIn has it.

So the posters (``post_bluesky``, ``linkedin.webhook``, ``linkedin.share_links``)
leave out the ``notified`` milestone of any matter in :func:`held`:

* **Recorded, not yet regenerated.** ``related_mergers.json`` names the matter
  as re-filed, but its detail file has no ``related_merger`` yet: an
  auto-merged pair, or one merged by hand while :func:`wait` was watching. The
  pipeline run that merge starts regenerates the data, and the posting
  workflow after it posts the refile.
* **Suggested, not yet reviewed.** The detector suggests the matter as a
  refile and the pair is neither recorded nor rejected. Held for
  :data:`HOLD_SECONDS` from when it was first seen (``refile_holds.json``), so
  a suggestion left unreviewed costs the post a short delay, not the post.
  Closing the PR without merging is how to say "not a refile, post it".

:func:`wait` is what makes the window useful: run before the posters, it
sleeps out the hold while watching ``origin/main`` for the review to land, so
a merge within the window is seen by this run rather than the next.

Usage:
    python -m scripts.atproto.refile_hold [--window SECONDS]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from scripts.detect import detect_related_mergers as detector
from scripts.generate.static_data.loaders import BACKWARD_REFILE_RELATIONSHIPS
from scripts.merger_filters import load_mergers
from scripts.paths import REPO_ROOT

#: How long an unreviewed refile suggestion holds a matter's arrival post.
#: ``REFILE_HOLD_SECONDS`` overrides it.
HOLD_SECONDS = 120

#: When each suggested refile was first held, so the window is measured from
#: the suggestion, not from each run that sees it.
HOLDS_PATH = REPO_ROOT / "data" / "processed" / "refile_holds.json"

#: How often :func:`wait` looks at ``origin/main`` for a review.
POLL_SECONDS = 15

_RELATED_PATH = detector.DEFAULT_RELATED
_RELATED_GIT_PATH = "data/processed/related_mergers.json"


def hold_seconds() -> float:
    raw = os.environ.get("REFILE_HOLD_SECONDS", "").strip()
    try:
        return float(raw) if raw else HOLD_SECONDS
    except ValueError:
        return HOLD_SECONDS


def load_holds(path: Path | None = None) -> dict[str, str]:
    path = Path(path) if path else HOLDS_PATH
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    holds = payload.get("holds") if isinstance(payload, dict) else None
    return {k: v for k, v in (holds or {}).items() if isinstance(v, str)}


def save_holds(holds: dict[str, str], path: Path | None = None) -> None:
    path = Path(path) if path else HOLDS_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"version": 1, "holds": holds}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def suggested(
    mergers_path: Path | None = None, related_path: Path | None = None
) -> dict[str, str]:
    """Re-filed matter -> its suggested earlier matter, for every unreviewed
    suggestion the detector would make."""
    mergers_path = Path(mergers_path) if mergers_path else detector.DEFAULT_MERGERS
    related_path = Path(related_path) if related_path else _RELATED_PATH
    if not mergers_path.exists():
        return {}
    candidates = detector.find_candidates(
        load_mergers(mergers_path),
        detector.load_related_pairs(related_path),
        detector.DEFAULT_THRESHOLD,
        detector.load_rejected_pairs(related_path),
    )
    return {c["target"]: c["source"] for c in candidates}


def unregenerated(matters: list[dict], related_path: Path | None = None) -> set[str]:
    """Matters recorded as re-filed whose generated data doesn't say so yet."""
    related_path = Path(related_path) if related_path else _RELATED_PATH
    try:
        pairs = json.loads(related_path.read_text(encoding="utf-8")).get("pairs", [])
    except (OSError, ValueError):
        return set()
    by_id = {m.get("merger_id"): m for m in matters}
    stale = set()
    for pair in pairs:
        target, source = pair.get("to"), pair.get("from")
        matter = by_id.get(target)
        if matter is None or not source:
            continue
        related = matter.get("related_merger") or {}
        if (
            related.get("merger_id") != source
            or related.get("relationship") not in BACKWARD_REFILE_RELATIONSHIPS
        ):
            stale.add(target)
    return stale


def held(
    matters: list[dict],
    *,
    now: datetime | None = None,
    holds: dict[str, str] | None = None,
    window: float | None = None,
    suggestions: dict[str, str] | None = None,
    related_path: Path | None = None,
) -> set[str]:
    """Matter ids whose arrival post must wait (see the module docstring).

    A suggestion with no recorded start is held too: whatever runs the
    posters without :func:`wait` first errs towards waiting.
    """
    now = now or datetime.now(timezone.utc)
    holds = load_holds() if holds is None else holds
    window = hold_seconds() if window is None else window
    suggestions = suggested(related_path=related_path) if suggestions is None else suggestions
    out = unregenerated(matters, related_path)
    for target in suggestions:
        since = _parse(holds.get(target))
        if since is None or (now - since).total_seconds() < window:
            out.add(target)
    return out


def wait(
    matters: list[dict],
    due_ids: set[str],
    *,
    window: float | None = None,
    poll: float = POLL_SECONDS,
    fetch_review=None,
    sleep=time.sleep,
    clock=None,
) -> set[str]:
    """Sit out the hold on the suggested refiles among ``due_ids``.

    Records when each was first held, then polls ``origin/main`` until every
    one is reviewed (its pair recorded or rejected there, written into the
    working tree so the posters read it) or its window has run out. Returns
    the matters still held at the end: recorded but not yet regenerated, for
    the next run to post as refiles.
    """
    window = hold_seconds() if window is None else window
    fetch_review = fetch_review or _fetch_related_from_main
    clock = clock or (lambda: datetime.now(timezone.utc))

    holds = load_holds()
    open_suggestions = suggested()
    suggestions = {t: s for t, s in open_suggestions.items() if t in due_ids}
    now = clock()
    for target, source in suggestions.items():
        if target not in holds:
            holds[target] = _iso(now)
            print(f"  holding {target}: suggested as a refile of {source}")
    # Only open suggestions keep an entry; a reviewed one has no use for it.
    holds = {t: since for t, since in holds.items() if t in open_suggestions}
    save_holds(holds)

    def left(target: str) -> float:
        return window - (clock() - _parse(holds[target])).total_seconds()

    while True:
        waiting = {t for t in suggestions if t in open_suggestions and left(t) > 0}
        if not waiting:
            break
        remaining = min(left(t) for t in waiting)
        print(f"  waiting on review of {', '.join(sorted(waiting))} ({int(remaining)}s left)")
        sleep(min(poll, remaining))
        if fetch_review():
            print("  related_mergers.json changed on main")
            open_suggestions = suggested()

    holds = {t: since for t, since in holds.items() if t in open_suggestions}
    save_holds(holds)
    for target in sorted(suggestions):
        if target in open_suggestions:
            print(f"  {target}: not reviewed in time; posting as a plain notification")
        else:
            print(f"  {target}: reviewed")
    return held(matters, holds=holds, window=window, suggestions=open_suggestions) & due_ids


def _fetch_related_from_main() -> bool:
    """Bring main's related_mergers.json into the working tree if it moved.

    Written to the working tree only, never staged, so the workflow's state
    commit can't carry it.
    """
    try:
        subprocess.run(["git", "fetch", "--quiet", "origin", "main"], check=True,
                       cwd=REPO_ROOT, timeout=60)
        latest = subprocess.run(
            ["git", "show", f"origin/main:{_RELATED_GIT_PATH}"],
            check=True, cwd=REPO_ROOT, capture_output=True, timeout=30,
        ).stdout
    except (subprocess.SubprocessError, OSError) as exc:
        print(f"  could not read main ({exc})", file=sys.stderr)
        return False
    if _RELATED_PATH.exists() and _RELATED_PATH.read_bytes() == latest:
        return False
    _RELATED_PATH.write_bytes(latest)
    return True


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def main(argv: list[str] | None = None) -> int:
    from scripts.atproto import config as atproto_config
    from scripts.atproto.post_bluesky import load_state, pending
    from scripts.atproto.records import load_matters
    from scripts.linkedin import config as linkedin_config

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window", type=float, default=None, metavar="SECONDS",
                        help=f"Hold window (default REFILE_HOLD_SECONDS, else {HOLD_SECONDS}).")
    args = parser.parse_args(argv)

    matters = load_matters()
    # Arrivals some poster still has to post. A poster that has never run
    # (no state) seeds rather than posts, so it has nothing due.
    due_ids: set[str] = set()
    for path in (atproto_config.POST_STATE_PATH, linkedin_config.POST_STATE_PATH):
        state = load_state(path)
        if state:
            due_ids |= {
                m.key.split(":")[0] for m in pending(matters, state)
                if m.key.split(":")[1] == "notified"
            }
    if not due_ids:
        print("No arrivals due; nothing to hold.")
        return 0
    still = wait(matters, due_ids, window=args.window)
    if still:
        print(
            f"Held for a later run: {', '.join(sorted(still))}. Recorded as a refile "
            "but not yet regenerated; the pipeline run that regenerates it starts "
            "this workflow again, which posts it as a refile."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
