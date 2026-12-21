"""Hand each new milestone to a Make.com webhook that posts it to the LinkedIn page.

A Make.com scenario holds the LinkedIn connection, and this POSTs it one JSON
object per milestone. Make's free plan is enough, because a webhook only
spends credits when it is called, where an RSS watcher spends one on every
poll whether or not anything is new.

The milestones are ``post_bluesky``'s, chosen by the same ``milestones()``,
and the post is offered in the shapes a scenario might want (see
``payload``): plain text with the link in it, for a text post; the commentary
without the link plus the link, title, description and card image, for a link
post; and the commentary in LinkedIn's "little" format (``scripts.linkedin.text``),
for Make's LinkedIn module, which passes its text to LinkedIn unchanged, where
an unescaped ``(`` can truncate a post.

The post's card image travels in the payload too (``image_base64``): the
milestone's own card, drawn by the same ``card_image.render_card`` as the
Bluesky posts' (headline, matter name, identifier, on the outcome's colour),
in memory and never written to disk or deployed. Make uploads it with the post
as the article's thumbnail, so the site keeps its generic per-milestone Open
Graph cards and only the LinkedIn post wears the custom one. ``image_url``,
the generic card, stays for a scenario that downloads its image instead.

It runs in ``post-milestones.yml`` beside ``share_links``, after the
pipeline, with ``--wait-for-deploy``: a milestone goes out only once
mergers.fyi serves its matter's detail file as checked out here, so a link
LinkedIn does scrape gets this run's card rather than last week's.

It shares ``data/processed/linkedin_posts.json`` with ``share_links``: the
first run seeds it if it doesn't exist, and a milestone is recorded once the
webhook accepts it. Accepted is all this can know - a scenario that fails
afterwards (an expired LinkedIn connection, say) is Make's to report and
retry, not this run's. ``share_links`` stands down while
``LINKEDIN_WEBHOOK_URL`` is set, so only one of the two handles a milestone.

Usage:
    python -m scripts.linkedin.webhook [--dry-run] [--max-posts N]
        [--wait-for-deploy SECONDS]
    python -m scripts.linkedin.webhook --sample    # teach a scenario the shape
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
import time
from datetime import datetime, timezone

import requests

from scripts.atproto import config as atproto_config
from scripts.atproto.card_image import STATUS_CARD_SCALE, render_card
from scripts.atproto.post_bluesky import (
    CARD_DESCRIPTION_CHARS,
    DEFAULT_MAX_POSTS,
    Milestone,
    first_sentence,
    load_state,
    milestones,
    pending,
    plain_text,
    save_state,
)
from scripts.atproto.records import load_matters
from scripts.atproto.refile_hold import held as refile_held
from scripts.linkedin import config
from scripts.linkedin.share_links import _matter_id, page_link, share_text, wait_for_deploy
from scripts.linkedin.text import post_text, preview
from scripts.paths import REPO_ROOT

#: Gap between posts when several are due, so the page doesn't publish a
#: burst at once.
POST_SPACING_SECONDS = 5

#: The site-wide card, for a matter whose detail file names none.
FALLBACK_IMAGE = "og-image.png"


def image_url(matter: dict) -> str:
    """The generic card for the matter's latest milestone, as the site serves it."""
    card = matter.get("og_card")
    path = f"og/{card}" if card else FALLBACK_IMAGE
    return f"{atproto_config.SITE_URL}/{path}"


#: Where the site's generic cards are committed, the fallback when a post's
#: own card can't be drawn.
PUBLIC_DIR = REPO_ROOT / "frontend" / "public"


def card_png(milestone: Milestone, matter: dict) -> bytes:
    """The post's card image as PNG bytes.

    The milestone's own card, as Bluesky's posts carry, drawn at the site's
    generic cards' scale since LinkedIn re-encodes what it is given. Failing
    that (no font on the runner), the generic card ``image_url`` names, read
    from the checkout; failing that too, nothing, and the scenario's download
    of ``image_url`` is left to fill in.
    """
    png = render_card(
        key=milestone.key,
        headline=milestone.headline,
        title=milestone.title,
        detail=milestone.detail,
        scale=STATUS_CARD_SCALE,
    )
    if png is not None:
        return png
    card = matter.get("og_card")
    path = PUBLIC_DIR / (f"og/{card}" if card else FALLBACK_IMAGE)
    try:
        return path.read_bytes()
    except OSError:
        return b""


def image_file_name(milestone: Milestone) -> str:
    """A file name for the uploaded card: the milestone's key, made path-safe."""
    return milestone.key.replace(":", "-") + ".png"


def payload(milestone: Milestone, matter: dict) -> dict:
    """What the webhook receives for one milestone.

    The keys are what a scenario maps from, so renaming one breaks the
    scenario: add rather than rename.
    """
    commentary = post_text(milestone)
    return {
        "key": milestone.key,
        "matter_id": _matter_id(milestone),
        "date": milestone.date,
        "headline": milestone.headline,
        "title": milestone.title,
        # A text post: the whole post, link included, for LinkedIn to unfurl.
        "text": share_text(milestone),
        # A link post: the link travels as the card, so it isn't in the text.
        "commentary": preview(commentary),
        "commentary_little": commentary,
        "url": page_link(milestone),
        "description": first_sentence(plain_text(milestone.summary), CARD_DESCRIPTION_CHARS),
        "image_url": image_url(matter),
        # The post's own card, for the scenario to upload as the thumbnail
        # (Make: toBinary(image_base64; "base64")). Empty if none could be
        # had, in which case the scenario falls back to image_url.
        "image_base64": base64.b64encode(card_png(milestone, matter)).decode("ascii"),
        "image_file_name": image_file_name(milestone),
    }


def printable(body: dict) -> dict:
    """``body`` for a dry run's output: the image's size, not its bytes."""
    shown = dict(body)
    encoded = shown.get("image_base64") or ""
    shown["image_base64"] = f"<{len(base64.b64decode(encoded))} bytes of PNG>" if encoded else ""
    return shown


#: The header a Make webhook with API key authentication reads.
API_KEY_HEADER = "x-make-apikey"


def deliver(body: dict, *, url: str, api_key: str = "") -> bool:
    """POST one payload. ``True`` if the webhook accepted it."""
    headers = {API_KEY_HEADER: api_key} if api_key else {}
    try:
        response = requests.post(url, json=body, headers=headers, timeout=30)
    except requests.RequestException as exc:
        # requests puts the URL in the message, and the URL is the secret.
        print(f"  webhook failed for {body['key']}: {type(exc).__name__}", file=sys.stderr)
        return False
    if response.status_code >= 300:
        print(f"  webhook refused {body['key']} (HTTP {response.status_code})", file=sys.stderr)
        return False
    return True


def send_sample(matters: list[dict], by_id: dict[str, dict]) -> int:
    """Send the latest milestone on the register, recording nothing."""
    url = config.webhook_url()
    if not url:
        print("LINKEDIN_WEBHOOK_URL is not set - nowhere to send the sample.", file=sys.stderr)
        return 1
    every = [m for matter in matters for m in milestones(matter)]
    if not every:
        print("No milestones on the register to sample.", file=sys.stderr)
        return 1
    latest = max(every, key=lambda m: m.date)
    if not deliver(payload(latest, by_id[_matter_id(latest)]), url=url,
                   api_key=config.webhook_api_key()):
        return 1
    print(f"Sent {latest.key} as a sample; nothing recorded.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the payloads that are due. Sends nothing and writes no state.",
    )
    parser.add_argument("--max-posts", type=int, default=DEFAULT_MAX_POSTS)
    parser.add_argument(
        "--wait-for-deploy",
        type=float,
        default=0,
        metavar="SECONDS",
        help="Send a milestone only once mergers.fyi serves this run's data for "
        "its matter, waiting up to this long. 0 (the default) sends straight away.",
    )
    parser.add_argument(
        "--sample",
        action="store_true",
        help="Send the register's latest milestone to LINKEDIN_WEBHOOK_URL, "
        "whether or not it has been posted, and record nothing - so a scenario "
        "can learn the payload's shape (Make's \"Redetermine data structure\").",
    )
    args = parser.parse_args(argv)

    matters = load_matters()
    by_id = {matter["merger_id"]: matter for matter in matters}

    if args.sample:
        return send_sample(matters, by_id)
    state = load_state(config.POST_STATE_PATH)
    due = pending(matters, state, refile_held(matters))

    if args.dry_run:
        print(f"{len(due)} milestone(s) due:")
        for milestone in due[: args.max_posts]:
            print("-" * 60)
            print(json.dumps(printable(payload(milestone, by_id[_matter_id(milestone)])),
                             indent=2, ensure_ascii=False))
        return 0

    url = config.webhook_url()
    if not url:
        print("LINKEDIN_WEBHOOK_URL is not set - skipping. See docs/linkedin.md.",
              file=sys.stderr)
        return 0

    if not state:
        state = {"posted": {m.key: {"seeded": True} for matter in matters for m in milestones(matter)}}
        save_state(state, config.POST_STATE_PATH)
        print(f"Seeded {len(state['posted'])} existing milestone(s); nothing sent.")
        return 0

    if not due:
        print("Nothing to post.")
        return 0

    api_key = config.webhook_api_key()
    batch = due[: args.max_posts]
    if args.wait_for_deploy > 0:
        batch = wait_for_deploy(batch, by_id, timeout=args.wait_for_deploy)
    failures = 0
    spacing_due = False
    try:
        for milestone in batch:
            if spacing_due:
                time.sleep(POST_SPACING_SECONDS)
                spacing_due = False
            if not deliver(payload(milestone, by_id[_matter_id(milestone)]), url=url,
                           api_key=api_key):
                failures += 1
                continue
            spacing_due = True
            state["posted"][milestone.key] = {
                "webhook": True,
                "sentAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            print(f"  sent  {milestone.key}")
    finally:
        save_state(state, config.POST_STATE_PATH)

    remaining = max(0, len(due) - args.max_posts)
    if remaining:
        print(f"{remaining} milestone(s) held over to the next run.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
