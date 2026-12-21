"""Generic Open Graph cards: one image per kind of milestone, not per matter.

A merger page's link preview (LinkedIn, Slack, iMessage...) used to show the
site's one shared ``og-image.png`` whatever had happened to the matter. A card
per matter would mean ~800 more files against Pages' 20,000-file cap, and
redrawing one on every status change; but the preview already prints the
page's title (the merger's name) under the image, so the image only has to say
*what happened*. That is a short, fixed list - the headlines the Bluesky and
LinkedIn posters announce (``post_bluesky.milestones``) - so each gets one
card, in the colour the site gives that outcome, and a page points at the one
for its latest milestone.

Two halves:

* :func:`current_card` names the card a matter's page should show. The
  generator stores it in each ``mergers/{id}.json`` as ``og_card``, so the
  Pages Function that answers link-preview bots, the prerenderer and the SPA
  all read one answer rather than each re-deriving the milestone rules.
* Running this module draws the cards into ``frontend/public/og/``. They are
  committed, and only need redrawing when :data:`CARDS` or the card design
  changes (a test fails if one is missing).

Usage:
    python -m scripts.generate.og_cards
"""

from __future__ import annotations

import sys
from pathlib import Path

from scripts.atproto.card_image import PHASE_2_ACCENT, render_status_card
from scripts.generate.merged_og import render as render_merged_card
from scripts.generate.merged_og import render_email_art as render_merged_email_art
from scripts.atproto.post_bluesky import TRIBUNAL_DECISION_HEADLINES, Milestone, milestones
from scripts.generate.static_data.prune import prune_stale_files
from scripts.paths import REPO_ROOT
from scripts.slug import slugify

OG_DIR = REPO_ROOT / "frontend" / "public" / "og"
#: Source images drawn into page cards; not deployed themselves.
ASSET_DIR = Path(__file__).parent / "og_assets"

#: Every headline ``milestones()`` emits, with the milestone kind that picks
#: its colour. A headline missing here (an outcome the register has never
#: used) gets no card, and its page keeps the shared image.
CARDS: tuple[tuple[str, str], ...] = (
    ("notified", "Notified to the ACCC"),
    ("notified", "Refiled with the ACCC"),
    ("incomplete", "Notification materially incomplete"),
    ("recommenced", "Assessment recommenced"),
    ("phase-2", "Referred to Phase 2"),
    ("determined", "Cleared by the ACCC"),
    ("determined", "Cleared with conditions by the ACCC"),
    ("determined", "Not approved by the ACCC"),
    ("determined", "Notification waiver granted"),
    ("determined", "Notification waiver refused"),
    ("public-benefit", "Public benefit determination sought"),
    ("public-benefit-determined", "Cleared by the ACCC on public benefit grounds"),
    ("public-benefit-determined", "Cleared with conditions by the ACCC on public benefit grounds"),
    ("public-benefit-determined", "Not approved by the ACCC after public benefit review"),
    ("ceased", "Assessment ceased"),
    ("remedy-offer", "Remedy offered to the ACCC"),
    ("tribunal", "Under review in the Competition Tribunal"),
    *(("tribunal-decided", headline) for headline in TRIBUNAL_DECISION_HEADLINES),
    ("judicial-review", "Under judicial review in the Federal Court"),
)

_FILES = {headline: f"{slugify(headline)}.png" for _, headline in CARDS}

#: Outcomes reached in Phase 2 that get a card of their own. The milestone's
#: headline is the same as phase 1's ("Cleared by the ACCC" either way, which
#: is what the posts say), but a clearance after an in-depth review is a
#: different story from a routine one, so its card says so: a Phase 2 kicker
#: and detail line, and phase 2's amber in place of the white rule.
PHASE_2_CARDS: tuple[str, ...] = (
    "Cleared by the ACCC",
    "Cleared with conditions by the ACCC",
)
PHASE_2_KICKER = "ACCC Phase 2 decision"
PHASE_2_DETAIL = "After an in-depth Phase 2 review"
_PHASE_2_FILES = {
    headline: f"{slugify(headline)}-after-phase-2.png" for headline in PHASE_2_CARDS
}

#: Cards for whole pages rather than milestones, keyed by file name: pages
#: people share on their own (the weekly digest on LinkedIn, the trackers in
#: a chat), where the shared image says nothing about what the page is. Drawn
#: with the milestone cards' layout; ``kind`` picks the colour as it does for
#: a milestone ("notified" is the site's primary, "phase-2" amber). The SPA and
#: prerenderer name the files in ``frontend/src/utils/pageMeta.js``
#: (``STATIC_PAGE_META``), whose test checks each is committed; the LinkedIn
#: digest post in ``scripts/linkedin/digest.py``.
DIGEST_CARD = "weekly-digest.png"
PAGE_CARDS: dict[str, dict[str, str | Path]] = {
    DIGEST_CARD: {
        "kind": "notified",
        "kicker": "Catch me up",
        "headline": "Your week in Australian mergers",
        "detail": "New deals, decisions and deadlines, weekly",
    },
    "current-status.png": {
        "kind": "notified",
        "kicker": "Current status",
        "headline": "How fast is the ACCC deciding right now?",
        "detail": "Recent decision times against the all-time baseline",
    },
    "phase-2-tracker.png": {
        "kind": "phase-2",
        "kicker": "Phase 2 tracker",
        "headline": "Every ACCC Phase 2 merger review",
        "detail": "Referrals, competition concerns and deadlines",
    },
    "statistics.png": {
        "kind": "notified",
        "kicker": "Statistics",
        "headline": "How the ACCC reviews mergers, in numbers",
        "detail": "Decision times, clearance rates and trends",
    },
    "nick-twort.png": {
        "kind": "notified",
        "kicker": "About the author",
        "headline": "Nick Twort",
        "detail": "Competition economist",
        "portrait": ASSET_DIR / "nick-twort.jpg",
    },
}

#: One card per quarterly report, in their own directory so the milestone and
#: page cards' pruning never touches them (and theirs never touches those).
#: Named by the quarter's ``url_key`` (``26Q3`` -> ``26q3.png``), which the
#: SPA derives the same way (``quarterlyMeta`` in pageMeta.js). Unlike the
#: rest these follow the data: quarterly.json gains a quarter once it ends, so
#: :func:`write_quarter_cards` runs with the quarterly PDFs
#: (``quarterly_pdf.main``, in quarterly-report.yml), which the pipeline
#: dispatches when quarterly.json changes.
QUARTER_DIR = OG_DIR / "quarterly"


def quarter_card(quarter: dict) -> str:
    """The card file name for one quarterly.json block (``26q3.png``)."""
    return f"{quarter['url_key'].lower()}.png"


#: Every file this module draws, milestone and page cards alike.
#: The one page card that is not a status card: /merged is a look rather
#: than a page, so it is drawn in the deck's own shapes (merged_og.py).
MERGED_CARD = "australia-merged.png"

#: The digest email's Australia Merged promo art (merged_og.render_email_art):
#: the same confetti, cut to the email card's right-hand column. Not a link
#: card, so it lives outside og/, whose PNGs are pruned to what this module
#: draws there; scripts/send_weekly_email.py links it from the live site.
EMAIL_DIR = REPO_ROOT / "frontend" / "public" / "email"
MERGED_EMAIL_ART = "australia-merged-promo.png"


def write_email_art(out_dir: Path = EMAIL_DIR) -> list[str]:
    """Draw the digest email's promo art into ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / MERGED_EMAIL_ART).write_bytes(render_merged_email_art())
    return [MERGED_EMAIL_ART]

ALL_FILES = (*_FILES.values(), *_PHASE_2_FILES.values(), *PAGE_CARDS, MERGED_CARD)


def card_for(milestone: Milestone, *, phase_2: bool = False) -> str | None:
    """The card file name (``cleared-by-the-accc.png``) for one milestone.

    ``phase_2`` says the matter's determination was made in Phase 2; a
    determination milestone then takes its Phase 2 card where there is one.
    """
    if phase_2 and _kind(milestone) == "determined":
        card = _PHASE_2_FILES.get(milestone.headline)
        if card:
            return card
    return _FILES.get(milestone.headline)


def current_card(matter: dict) -> str | None:
    """The card for a matter's latest milestone, or ``None`` for the shared image.

    Latest by date, ties going to the later milestone in ``milestones()``'s
    own order (ceased after notified on the same day); an undated
    determination sorts last, as it does in the posting queue. A Tribunal or
    Federal Court review only counts while it is still running: once it
    concludes, the card falls back to the determination it was about.
    """
    found = [
        m for m in milestones(matter)
        if not (_kind(m) in _LIVE_FLAGS and not matter.get(_LIVE_FLAGS[_kind(m)]))
    ]
    if not found:
        return None
    _, latest = max(enumerate(found), key=lambda pair: (pair[1].date, pair[0]))
    return card_for(latest, phase_2=bool(matter.get("phase_2_determination")))


# Milestones that only stand while a state lasts, and the flag that says it
# still does: a review still running, a notification still incomplete.
_LIVE_FLAGS = {
    "tribunal": "under_appeal",
    "judicial-review": "under_judicial_review",
    "incomplete": "materially_incomplete",
}


def _kind(milestone: Milestone) -> str:
    return milestone.key.split(":")[1]


def write_cards(out_dir: Path = OG_DIR) -> list[str]:
    """Draw every card into ``out_dir``, pruning any no longer in :data:`CARDS`
    or :data:`PAGE_CARDS`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for kind, headline in CARDS:
        png = render_status_card(kind=kind, headline=headline)
        if png is None:
            raise RuntimeError("no usable font found; cannot draw the cards")
        (out_dir / _FILES[headline]).write_bytes(png)
        written.append(_FILES[headline])
    for headline, name in _PHASE_2_FILES.items():
        png = render_status_card(
            kind="determined", headline=headline,
            kicker=PHASE_2_KICKER, detail=PHASE_2_DETAIL, accent=PHASE_2_ACCENT,
        )
        if png is None:
            raise RuntimeError("no usable font found; cannot draw the cards")
        (out_dir / name).write_bytes(png)
        written.append(name)
    for name, spec in PAGE_CARDS.items():
        png = render_status_card(**spec)
        if png is None:
            raise RuntimeError("no usable font found; cannot draw the cards")
        (out_dir / name).write_bytes(png)
        written.append(name)
    merged = render_merged_card()
    if merged is None:
        raise RuntimeError("no usable font found; cannot draw the cards")
    (out_dir / MERGED_CARD).write_bytes(merged)
    written.append(MERGED_CARD)
    prune_stale_files(out_dir, set(written), pattern="*.png", label="og cards")
    return written


def write_quarter_cards(payload: dict, out_dir: Path = QUARTER_DIR) -> list[str]:
    """Draw a card for every quarter in quarterly.json; prune the rest.

    A card is only rewritten when its bytes change, as with the PDFs, so a
    redraw with nothing new is not a diff.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for quarter in payload.get("quarters", []):
        png = render_status_card(
            kind="notified",
            kicker="Quarterly merger report",
            # Broken by hand, so the quarter ("in Q3 2026") is never split.
            headline=f"Australian mergers\nin {quarter['label']}",
            detail="Volumes, outcomes and ACCC decision times",
        )
        if png is None:
            raise RuntimeError("no usable font found; cannot draw the cards")
        name = quarter_card(quarter)
        target = out_dir / name
        if not target.exists() or target.read_bytes() != png:
            target.write_bytes(png)
        written.append(name)
    prune_stale_files(out_dir, set(written), pattern="*.png", label="quarterly og cards")
    return written


def main() -> int:
    for name in write_cards():
        print(f"wrote {OG_DIR.relative_to(REPO_ROOT) / name}")
    for name in write_email_art():
        print(f"wrote {EMAIL_DIR.relative_to(REPO_ROOT) / name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
