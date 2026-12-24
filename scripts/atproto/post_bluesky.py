"""Post newly notified, referred, determined and appealed matters to Bluesky.

The records written by ``publish_matters`` are data: complete, addressable and
invisible unless somebody goes looking. This is the other half - the same
milestones as ordinary ``app.bsky.feed.post`` records, so the register shows
up in a feed.

What counts as worth posting is deliberately narrow: a matter arriving (or
being held materially incomplete, so it has not yet arrived, and its
assessment recommencing once the parties supply what was missing), being
referred to phase 2, being decided, the parties applying for a public benefit
determination and that being decided, having its assessment ceased, or going
to the Tribunal or the Federal Court (and the Tribunal deciding), or the
parties offering a remedy after filing (see ``_remedy_offer_dates``).
Questionnaires and timeline extensions are on the site and in the records, and
posting them would turn a useful account into a firehose. A waiver application's arrival is not
posted either: the ACCC only publishes a waiver once it has been determined,
so the notification date arrives already spent.

The link to the matter page travels as the post's link card rather than in
its text: the card is what people tap, and a URL in the text only repeated it,
truncated, in characters the matter name could have had.

Every post ends with ``POST_HASHTAGS``, faceted so Bluesky's tag search can
see them - it indexes tags from the facet, not from the ``#``.

Three safeguards, because this is the only part of the pipeline that speaks to
people rather than to files:

* Posting needs ``ATPROTO_POST_ENABLED`` on top of the credentials, so adding
  the step to a workflow is not the thing that starts posting.
* The first enabled run *seeds* - it records every milestone on the register
  as already seen and posts nothing - so switching it on cannot dump 673
  matters into a feed. Whatever happens next is what gets posted.
* Before posting, the account's own recent posts are read back, and a
  milestone already among them is recorded rather than posted again. The state
  file only reaches ``main`` if the workflow's commit does, and a run that
  loses its commit to a rebase conflict has already posted - the next run
  would otherwise post the same thing a second time.

A notification that re-files an earlier matter is announced as one
(:data:`REFILED_HEADLINE`), and its arrival is held while that is still being
settled (``refile_hold``). That is why this runs from ``post-milestones.yml``
after the pipeline rather than in it: the related-mergers review it waits for
only exists once the pipeline has committed.

Usage:
    python -m scripts.atproto.post_bluesky [--dry-run] [--max-posts N]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.atproto import config
from scripts.constants import tribunal
from scripts.atproto.card_image import render_card
from scripts.atproto.client import XrpcError
from scripts.atproto.connect import open_client
from scripts.atproto.records import load_matters
from scripts.atproto.refile_hold import held as refile_held

STATE_VERSION = 1

#: Bluesky's post limit, in graphemes.
MAX_POST_CHARS = 300

#: Posts per run. A day on the register rarely carries more; the cap is there
#: so a re-scrape that rediscovers a batch of matters cannot flood a feed.
DEFAULT_MAX_POSTS = 10

#: Hashtags every post carries, in order. They cost characters the title
#: would otherwise have, so keep the list short.
POST_HASHTAGS = ("accc",)

#: Longest description a link card carries, in characters.
CARD_DESCRIPTION_CHARS = 300

#: A first sentence shorter than this is usually only "The Principal Party is
#: …", so the second sentence - the one stating the deal - comes with it.
SHORT_SENTENCE_CHARS = 100

#: Abbreviations a party's name or a citation ends in. A full stop after one
#: is part of the name, not the end of the sentence: splitting there cut a
#: quarter of the register's descriptions off mid-name ("The Carlyle Group
#: Inc."). Compared lower-case, with the trailing full stop.
_ABBREVIATIONS = frozenset(
    {
        "inc.", "ltd.", "pty.", "co.", "corp.", "llc.", "plc.", "pte.", "ag.",
        "no.", "l.p.", "s.a.", "n.v.", "b.v.", "s.p.a.", "e.g.", "i.e.",
        # Seen on the register: "Vivax Metrotech Sdn. Bhd.", "Warner Bros.
        # Discovery", "Neon Merger Sub. Inc.".
        "sdn.", "bhd.", "bros.", "sub.", "st.", "mt.", "dr.",
    }
)

#: Sentence-ending punctuation (and any closing quote or bracket after it),
#: then whitespace, then what a sentence opens with.
_SENTENCE_END = re.compile(r"[.!?][\"'”’)\]]*\s+(?=[A-Z(\[\"'“‘])")

#: Initials and dotted abbreviations: "J.", "U.S.", "S.p.A.", "S.à.r.l.".
_DOTTED = re.compile(r"(?:[^\W\d_]\.)+")

#: How far back the account's own posts are checked for a milestone that went
#: out on a run whose state never reached ``main``. One page of the API; a lost
#: run posts at most ``DEFAULT_MAX_POSTS``, so this covers several of them.
RECENT_POSTS_CHECKED = 100

#: Stands in for the date in a milestone's key when the register has none
#: yet. Sorts after every real date, so an undated post drains last.
UNDATED = "undated"

#: Cleared-vs-blocked wording, keyed by the register's own determination value
#: and whether the matter is a waiver application.
_OUTCOME_HEADLINES = {
    ("Approved", False): "Cleared by the ACCC",
    ("Not opposed", False): "Cleared by the ACCC",
    ("Not approved", False): "Not approved by the ACCC",
    ("Declined", False): "Not approved by the ACCC",
    ("Approved", True): "Notification waiver granted",
    ("Not opposed", True): "Notification waiver granted",
    ("Not approved", True): "Notification waiver refused",
    ("Declined", True): "Notification waiver refused",
}

#: The Competition Tribunal's decision on review -> headline. The Tribunal can
#: affirm, vary or set aside the ACCC's determination (it cannot remit it), and
#: what the headline says depends on what now stands, the summary's
#: ``effective_determination``: affirming a refusal and affirming a clearance
#: are opposite news. Kept as constants so ``card_image.tone_for`` and
#: ``og_cards.CARDS`` can name them.
TRIBUNAL_AFFIRMS_REFUSAL = "Competition Tribunal affirms ACCC decision not to clear"
TRIBUNAL_AFFIRMS_CLEARANCE = "Competition Tribunal affirms ACCC decision to clear"
TRIBUNAL_CLEARS = "Competition Tribunal sets aside ACCC decision and clears acquisition"
TRIBUNAL_CLEARS_WITH_CONDITIONS = (
    "Competition Tribunal sets aside ACCC decision and clears acquisition with conditions"
)
TRIBUNAL_SETS_ASIDE_CLEARANCE = "Competition Tribunal sets aside ACCC decision to clear"
TRIBUNAL_SETS_ASIDE = "Competition Tribunal sets aside ACCC decision"
TRIBUNAL_VARIES = "Competition Tribunal varies ACCC determination"

#: Every headline :func:`tribunal_decision_headline` can return.
TRIBUNAL_DECISION_HEADLINES = (
    TRIBUNAL_AFFIRMS_REFUSAL,
    TRIBUNAL_AFFIRMS_CLEARANCE,
    TRIBUNAL_CLEARS,
    TRIBUNAL_CLEARS_WITH_CONDITIONS,
    TRIBUNAL_SETS_ASIDE_CLEARANCE,
    TRIBUNAL_SETS_ASIDE,
    TRIBUNAL_VARIES,
)

_TRIBUNAL_HEADLINES = {
    tribunal.DECISION_AFFIRMS_REFUSAL: TRIBUNAL_AFFIRMS_REFUSAL,
    tribunal.DECISION_AFFIRMS_CLEARANCE: TRIBUNAL_AFFIRMS_CLEARANCE,
    tribunal.DECISION_CLEARS: TRIBUNAL_CLEARS,
    tribunal.DECISION_CLEARS_WITH_CONDITIONS: TRIBUNAL_CLEARS_WITH_CONDITIONS,
    tribunal.DECISION_SETS_ASIDE_CLEARANCE: TRIBUNAL_SETS_ASIDE_CLEARANCE,
    tribunal.DECISION_SETS_ASIDE: TRIBUNAL_SETS_ASIDE,
    tribunal.DECISION_VARIES: TRIBUNAL_VARIES,
}


def tribunal_decision_headline(appeal: dict | None) -> str | None:
    """The headline for a concluded Tribunal review, or ``None`` while it runs
    or once withdrawn (see ``constants.tribunal.decision_kind``)."""
    return _TRIBUNAL_HEADLINES.get(tribunal.decision_kind(appeal))


#: The public benefit determination's outcome -> headline. It is not a second
#: go at the competition test but a different one, so the headline says which.
_PUBLIC_BENEFIT_HEADLINES = {
    "Approved": "Cleared by the ACCC on public benefit grounds",
    "Not opposed": "Cleared by the ACCC on public benefit grounds",
    "Not approved": "Not approved by the ACCC after public benefit review",
    "Declined": "Not approved by the ACCC after public benefit review",
}


#: A remedy offer published within this many calendar days of the original
#: notification was filed with it: the deal arrived with its fix attached, and
#: the "Notified" post already covers it. A real offer comes weeks later, once
#: the ACCC has said what worries it.
REMEDY_WITH_FILING_DAYS = 3

#: A remedy offer document's title. Whole words, so a timeline extension
#: "following remedy offered by parties" is not taken for the offer itself.
_REMEDY_OFFER = re.compile(r"\bremedy offer\b")


#: A notification's arrival, when it is a matter filed again: a waiver the
#: ACCC refused re-filed as a notification, a suspended assessment re-filed,
#: or an application resubmitted (``related_mergers.json``). Still the
#: ``notified`` milestone - one arrival per matter - with its own headline
#: (and so its own link card, ``og_cards.CARDS``) and a line saying what it
#: was filed as before (:data:`_REFILE_NOTES`).
NOTIFIED_HEADLINE = "Notified to the ACCC"
REFILED_HEADLINE = "Refiled with the ACCC"

#: The line a refile's post carries, keyed by the detail file's
#: ``related_merger.relationship`` on the re-filed side
#: (``loaders.BACKWARD_REFILE_RELATIONSHIPS``). ``{id}`` is the earlier
#: matter. The wording follows the detail page's own labels for each.
_REFILE_NOTES = {
    "refiled_from": "Filed after the ACCC refused a notification waiver for the deal ({id}).",
    "suspended_refiled_from": "Filed again after the ACCC's earlier assessment ({id}) was suspended.",
    "resubmitted_from": "An earlier application for the deal was filed as {id}.",
}

#: Headlines that announce the same milestone, for recognising a post
#: already made (``already_posted``): a matter recorded as a refile after
#: its arrival went out announced it as plainly notified.
_HEADLINE_ALIASES = {REFILED_HEADLINE: (NOTIFIED_HEADLINE,)}


@dataclass(frozen=True)
class Milestone:
    """One thing that happened, and the post it becomes."""

    key: str
    date: str
    headline: str
    title: str
    detail: str
    url: str
    summary: str
    #: A short line of context between the headline and the detail (a
    #: refile's earlier matter), or empty.
    note: str = ""


def milestones(matter: dict) -> list[Milestone]:
    """Everything on this matter that would be worth posting about."""
    merger_id = matter["merger_id"]
    title = matter.get("merger_name") or merger_id
    url = f"{config.SITE_URL}/mergers/{merger_id}"
    summary = (matter.get("merger_description") or "").strip()
    is_waiver = bool(matter.get("is_waiver"))
    found: list[Milestone] = []

    def add(
        kind: str, date: str | None, headline: str, detail: str, *,
        undated: bool = False, note: str = "",
    ) -> None:
        if not date and not undated:
            return
        found.append(
            Milestone(
                key=f"{merger_id}:{kind}:{date or UNDATED}",
                date=date or UNDATED,
                headline=headline,
                title=title,
                detail=detail,
                url=url,
                summary=summary,
                note=note,
            )
        )

    notified = _date(matter.get("effective_notification_datetime"))
    # A waiver application is not on the register until it has been decided,
    # so its notification date is only ever learned retrospectively - posting
    # it would announce as news something that was already over when it
    # became visible, seconds before the determination post says so.
    if not is_waiver:
        refile_note = _refile_note(matter)
        add(
            "notified",
            notified,
            REFILED_HEADLINE if refile_note else NOTIFIED_HEADLINE,
            _detail(merger_id, matter.get("stage"), notified),
            note=refile_note,
        )

    # The ACCC holding a notification materially incomplete (s 51ABZ). Only
    # while the matter is still waiting on an effective notification date:
    # once it has one, "Notified to the ACCC" is the news, and announcing the
    # earlier hold then (or for the matters that went through it before this
    # milestone existed) would report a resolved state as current.
    if matter.get("materially_incomplete"):
        held = _date(matter.get("materially_incomplete_date"))
        add(
            "incomplete",
            held,
            "Notification materially incomplete",
            _detail(merger_id, matter.get("stage"), held),
        )

    # The parties supplying what a materially incomplete notification lacked,
    # so the assessment runs again from a new effective notification date.
    # Only news for a matter already announced as notified before the hold:
    # ``pending`` drops it otherwise, since a matter held before it was ever
    # announced has only now arrived, and "Notified to the ACCC" says so.
    recommenced = _date(matter.get("assessment_recommenced_date"))
    add(
        "recommenced",
        recommenced,
        "Assessment recommenced",
        _detail(merger_id, matter.get("stage"), recommenced),
    )

    if matter.get("phase_1_determination") == "Referred to phase 2":
        referred = _date(matter.get("phase_1_determination_date"))
        add(
            "phase-2",
            referred,
            "Referred to Phase 2",
            _detail(merger_id, "Phase 2 - detailed assessment", referred),
        )

    # The competition determination: Phase 2's if there was one, else the
    # headline. Once the parties have applied for a public benefit
    # determination the headline is that application's (empty while it runs),
    # so the phase 1 determination it followed stands in for it.
    public_benefit = matter.get("public_benefits_determination")
    phase_2 = matter.get("phase_2_determination")
    outcome = (
        phase_2
        or (None if public_benefit else matter.get("accc_determination"))
        or matter.get("phase_1_determination")
    )
    # A phase 1 referral is a determination on the register, but it is posted
    # as the referral above; posting it twice would say the same thing in two
    # different voices.
    if outcome and outcome != "Referred to phase 2":
        # A referred matter's phase 1 date is the referral's, not this
        # determination's: falling back to it posts a phase 2 decision under
        # the day it was referred. The register can say a matter is decided a
        # run before it carries the date, so take the determination document's
        # date from the timeline, and failing that post without one: the news
        # is the outcome, and holding it back for a date delays it for nothing.
        referred = matter.get("phase_1_determination") == "Referred to phase 2"
        decided = (
            _date(matter.get("phase_2_determination_date"))
            or (None if referred else _date(matter.get("phase_1_determination_date")))
            or _date(matter.get("determination_publication_date"))
            or _determination_event_date(
                matter, after=_date(matter.get("phase_1_determination_date")) if referred else None
            )
        )
        headline = _OUTCOME_HEADLINES.get((outcome, is_waiver), outcome)
        # has_conditions describes whichever determination now stands, which
        # is only this one until a public benefit determination is made.
        if matter.get("has_conditions") and "Cleared" in headline and not public_benefit:
            headline = "Cleared with conditions by the ACCC"
        stage = "Phase 2 - detailed assessment" if phase_2 else matter.get("stage")
        if not phase_2 and (public_benefit or matter.get("public_benefit_in_progress")):
            stage = "Phase 1 - initial assessment"
        add("determined", decided, headline, _detail(merger_id, stage, decided), undated=True)

    applied = _date(matter.get("public_benefit_application_date"))
    add(
        "public-benefit",
        applied,
        "Public benefit determination sought",
        _detail(merger_id, "Public benefit phase", applied),
    )

    if public_benefit:
        decided = _date(matter.get("public_benefits_determination_date"))
        headline = _PUBLIC_BENEFIT_HEADLINES.get(public_benefit, public_benefit)
        if matter.get("has_conditions") and headline.startswith("Cleared"):
            headline = headline.replace("Cleared", "Cleared with conditions", 1)
        add("public-benefit-determined", decided, headline,
            _detail(merger_id, "Public benefit phase", decided))

    if matter.get("status") == "Assessment ceased":
        add(
            "ceased",
            _date(matter.get("ceased_date")) or notified,
            "Assessment ceased",
            _detail(merger_id, matter.get("stage"), None),
        )

    appeal = matter.get("appeal") or {}
    add(
        "tribunal",
        _date(appeal.get("filed_date")),
        "Under review in the Competition Tribunal",
        _detail(merger_id, appeal.get("tribunal_number"), _date(appeal.get("filed_date"))),
    )

    # The Tribunal's decision. Read off the merger-level summary, which only
    # concludes once every matter against the decision has, so two applicants
    # heard together are one post. A withdrawal is not a decision and is not
    # posted (the review's card simply falls back to the determination).
    headline = tribunal_decision_headline(appeal)
    if headline:
        decided = _date(appeal.get("concluded_date"))
        add(
            "tribunal-decided",
            decided,
            headline,
            _detail(merger_id, appeal.get("tribunal_number"), decided),
            undated=True,
        )

    review = matter.get("judicial_review") or {}
    add(
        "judicial-review",
        _date(review.get("filed_date")),
        "Under judicial review in the Federal Court",
        _detail(merger_id, review.get("case_number"), _date(review.get("filed_date"))),
    )

    # Numbered rather than dated, since a matter can see several offers (a
    # revised one, another in the public benefit phase) and ``pending``
    # matches on the matter and kind alone, so the register re-dating an
    # offer doesn't announce it twice.
    for n, offered in enumerate(_remedy_offer_dates(matter), start=1):
        add(
            f"remedy-offer-{n}",
            offered,
            "Remedy offered to the ACCC",
            _detail(merger_id, matter.get("stage"), offered),
        )

    return found


def post_text(milestone: Milestone) -> str:
    """Lay out the post, trimming the title rather than anything structural.

    The matter id has to survive intact, so the title is the one thing that
    gives if the 300-character budget is tight. The link is not in the text at
    all - it is the post's card (see ``post_record``).
    """
    tags = hashtag_line()
    note = f"\n\n{milestone.note}" if milestone.note else ""
    tail = note + f"\n\n{milestone.detail}" + (f"\n\n{tags}" if tags else "")
    budget = MAX_POST_CHARS - len(tail) - len(milestone.headline) - len(": ")
    title = milestone.title
    if budget < 1:
        # Nothing sensible left to trim to; drop the title entirely.
        return f"{milestone.headline}{tail}"
    if len(title) > budget:
        title = title[: budget - 1].rstrip() + "…"
    return f"{milestone.headline}: {title}{tail}"


def hashtag_line(tags: tuple[str, ...] | None = None) -> str:
    """The trailing hashtag line, e.g. ``#accc #mergers``."""
    tags = POST_HASHTAGS if tags is None else tags
    return " ".join(f"#{tag}" for tag in tags)


def tag_facets(text: str, tags: tuple[str, ...] | None = None) -> list[dict]:
    """One facet per hashtag, located as a line so a ``#`` in the title cannot
    be mistaken for one. The byte range covers the ``#``; the feature does not.
    """
    tags = POST_HASHTAGS if tags is None else tags
    line = hashtag_line(tags)
    encoded = text.encode("utf-8")
    start = encoded.rfind(line.encode("utf-8")) if line else -1
    if start < 0:
        return []

    found = []
    for tag in tags:
        hashtag = f"#{tag}"
        feature = {"$type": "app.bsky.richtext.facet#tag", "tag": tag}
        found.append(_facet(start, hashtag, feature))
        start += len(hashtag.encode("utf-8")) + 1
    return found


def post_record(milestone: Milestone, *, created_at: str, thumb: dict | None = None) -> dict:
    """The ``app.bsky.feed.post`` record for one milestone.

    ``thumb`` is an uploaded blob for the link card's image. Without one the
    card still renders, as text only.
    """
    text = post_text(milestone)
    record: dict = {
        "$type": config.POST_COLLECTION,
        "text": text,
        "createdAt": created_at,
        "langs": ["en-AU"],
    }
    found = tag_facets(text)
    if found:
        record["facets"] = found

    # Bluesky does not unfurl a link on its own: a post only gets a card if
    # the record carries one, which is what the app's composer does for you.
    external = {
        "uri": milestone.url,
        "title": milestone.title[:300],
        "description": first_sentence(plain_text(milestone.summary), CARD_DESCRIPTION_CHARS),
    }
    if thumb:
        external["thumb"] = thumb
    record["embed"] = {"$type": "app.bsky.embed.external", "external": external}
    return record


def plain_text(markdown: str) -> str:
    """The register's Markdown descriptions flattened to one line of prose.

    A card shows its description verbatim, so ``(**Coles**)`` would arrive
    with its asterisks. Only what the descriptions actually use is handled:
    emphasis, bullet and numbered lists, and the odd link.
    """
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", markdown)
    text = re.sub(r"^\s*(?:[-*+]|\d+\.)\s+", "", text, flags=re.M)
    text = re.sub(r"(\*\*|__)(.+?)\1", r"\2", text, flags=re.S)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", text, flags=re.S)
    # An unpaired ``**`` is a typo on the register ("3 September**2026").
    text = text.replace("**", " ")
    return " ".join(text.split())


def _ends_in_abbreviation(text: str) -> bool:
    """Whether the full stop ending ``text`` belongs to an abbreviation."""
    words = text.split()
    if not words:
        return False
    word = words[-1].lstrip("(\"'“‘[")
    return word.lower() in _ABBREVIATIONS or bool(_DOTTED.fullmatch(word))


def sentences(text: str) -> list[str]:
    """``text`` split into sentences, never after a name's "Pty." or "Inc."."""
    found, start = [], 0
    for match in _SENTENCE_END.finditer(text):
        end = match.start() + 1
        if text[match.start()] == "." and _ends_in_abbreviation(text[start:end]):
            continue
        found.append(text[start : match.end()].strip())
        start = match.end()
    rest = text[start:].strip()
    if rest:
        found.append(rest)
    return found


def first_sentence(text: str, max_chars: int) -> str:
    """The opening of a description, for a post or a card: its first sentence.

    The register's descriptions open by stating the deal, so the first
    sentence is the summary - better than a cut at a character count, which
    stops mid-clause. When that sentence is only a line naming the principal
    party, the next one comes too. Whatever is left over ``max_chars`` is cut
    with an ellipsis.
    """
    parts = sentences(text)
    if not parts:
        return ""
    summary = parts[0]
    if len(summary) < SHORT_SENTENCE_CHARS and len(parts) > 1:
        summary = f"{summary} {parts[1]}"
    if len(summary) > max_chars:
        summary = summary[: max_chars - 1].rstrip() + "…"
    return summary


def upload_card_image(client, path: Path | None = None) -> dict | None:
    """Upload the link card thumbnail once for the run, or ``None`` if it can't be.

    One upload serves every post in the run: a blob can be referenced by any
    number of records. A failure here costs the cards their picture, not the
    run its posts.
    """
    path = Path(path) if path else config.CARD_IMAGE_PATH
    try:
        data = path.read_bytes()
    except OSError as exc:
        print(f"  no card image ({exc}); posting text-only cards", file=sys.stderr)
        return None
    try:
        return client.upload_blob(data, "image/png")
    except XrpcError as exc:
        print(f"  card image upload failed ({exc}); posting text-only cards", file=sys.stderr)
        return None


def upload_milestone_card(client, milestone: Milestone, fallback: dict | None) -> dict | None:
    """Upload this milestone's own card image, or return ``fallback`` if it can't be.

    The image is drawn in memory and never touches disk. It is uploaded per
    post because it says something about that post; the PDS keeps the blob
    for as long as the post's record references it.
    """
    png = render_card(
        key=milestone.key,
        headline=milestone.headline,
        title=milestone.title,
        detail=milestone.detail,
    )
    if png is None:
        return fallback
    try:
        return client.upload_blob(png, "image/png")
    except XrpcError as exc:
        print(f"  card upload failed for {milestone.key} ({exc}); using the shared image", file=sys.stderr)
        return fallback


def already_posted(
    milestone: Milestone,
    recent: list[dict],
    claimed: set[str] | frozenset[str] = frozenset(),
) -> str | None:
    """The at:// URI of a recent post that already announced ``milestone``.

    A post is matched on its card's link (the matter) and the headline its
    text opens with (the kind of milestone). The headline is compared whole,
    up to the ``: `` before the title, since one headline can be a prefix of
    another ("Cleared by the ACCC" and "... on public benefit grounds"). A
    refile also matches a post announcing it as plainly notified.

    ``claimed`` holds the URIs already recorded against other milestones. Those
    posts are spoken for: a matter's remedy offers share a card link and a
    headline, so the first offer's post would otherwise pass for the second's.
    """
    headlines = (milestone.headline, *_HEADLINE_ALIASES.get(milestone.headline, ()))
    # listRecords returns newest first, while due milestones are handled
    # oldest first. Walking the posts oldest first pairs them in the same
    # order, so when two remedy offers both lost their state the first offer
    # recovers the first post rather than the two URIs being swapped.
    for post in reversed(recent):
        uri = post.get("uri", "")
        if uri in claimed:
            continue
        value = post.get("value") or {}
        card = ((value.get("embed") or {}).get("external") or {}).get("uri")
        first_line = (value.get("text") or "").split("\n", 1)[0]
        if card == milestone.url and any(
            first_line == headline or first_line.startswith(f"{headline}: ")
            for headline in headlines
        ):
            return uri
    return None


def load_state(path: Path | None = None) -> dict:
    path = Path(path) if path else config.POST_STATE_PATH
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("version") != STATE_VERSION:
        return {}
    payload.setdefault("posted", {})
    return payload


def save_state(state: dict, path: Path | None = None) -> None:
    path = Path(path) if path else config.POST_STATE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    state["version"] = STATE_VERSION
    path.write_text(
        json.dumps(state, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def pending(
    matters: list[dict], state: dict, held: set[str] | frozenset[str] = frozenset()
) -> list[Milestone]:
    """Milestones not yet posted, oldest first so a backlog drains in order.

    Each kind of milestone happens at most once per matter, so "already
    posted" is decided on the matter and the kind alone. The date stays in the
    key as a record of what was posted, but the register revises dates after
    the fact (a determination published on one day and re-dated to the next),
    and matching on it would announce the same decision again each time.

    ``held`` names matters whose arrival must wait while it may yet be a
    refile (``refile_hold.held``); their other milestones are unaffected.
    """
    posted = state.get("posted", {})
    seen = {_milestone_event(key) for key in posted}
    # When each matter's arrival was announced, to tell a recommencement worth
    # posting from a notification that is only now arriving.
    notified_on = {
        key.split(":")[0]: key.rsplit(":", 1)[1]
        for key in posted if key.split(":")[1:2] == ["notified"]
    }
    found = [
        m for matter in matters for m in milestones(matter)
        if _milestone_event(m.key) not in seen
        and not (_kind(m) == "notified" and matter["merger_id"] in held)
        and not (_kind(m) == "recommenced" and not _announced_before(m, notified_on))
    ]
    found.sort(key=lambda m: (m.date, m.key))
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the posts that are due. Needs no credentials and writes no state.",
    )
    parser.add_argument("--max-posts", type=int, default=DEFAULT_MAX_POSTS)
    args = parser.parse_args(argv)

    matters = load_matters()
    state = load_state()
    due = pending(matters, state, refile_held(matters))

    if args.dry_run:
        print(f"{len(due)} milestone(s) due:")
        for milestone in due[: args.max_posts]:
            print("-" * 60)
            print(post_text(milestone))
        return 0

    if not config.posting_enabled():
        print(
            "ATPROTO_POST_ENABLED is not set - skipping "
            f"({len(due)} milestone(s) would be due). See docs/atproto.md.",
            file=sys.stderr,
        )
        return 0

    # Seeding happens on the first *enabled* run, not the first run of any
    # kind, so switching posting on never replays the whole register.
    if not state:
        state = {"posted": {m.key: {"seeded": True} for matter in matters for m in milestones(matter)}}
        save_state(state)
        print(f"Seeded {len(state['posted'])} existing milestone(s); nothing posted.")
        return 0

    if not due:
        print("Nothing to post.")
        return 0

    opened = open_client(pause=1.0)
    if opened is None:
        return 0
    client, _ = opened
    try:
        recent = client.list_records(config.POST_COLLECTION, limit=RECENT_POSTS_CHECKED)
    except XrpcError as exc:
        # Without the check a lost run's posts would go out twice; waiting a
        # run costs a few hours at most.
        print(f"Could not read back recent posts ({exc}); posting nothing.", file=sys.stderr)
        return 1

    # Seeded entries have no post, so no URI.
    claimed = {entry["uri"] for entry in state["posted"].values() if entry.get("uri")}
    fresh = []
    for milestone in due:
        uri = already_posted(milestone, recent, claimed)
        if uri is None:
            fresh.append(milestone)
            continue
        state["posted"][milestone.key] = {"uri": uri, "recovered": True}
        claimed.add(uri)
        print(f"  already posted  {milestone.key}")
    if len(fresh) < len(due):
        save_state(state)
    due = fresh
    if not due:
        print("Nothing to post.")
        return 0

    # The shared image is the fallback for a card that can't be drawn or
    # uploaded, so it is uploaded once up front and reused by any such post.
    shared_thumb = upload_card_image(client)

    failures = 0
    try:
        for milestone in due[: args.max_posts]:
            created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            thumb = upload_milestone_card(client, milestone, shared_thumb)
            try:
                result = client.create_record(
                    config.POST_COLLECTION,
                    post_record(milestone, created_at=created_at, thumb=thumb),
                )
            except XrpcError as exc:
                print(f"  FAILED  {milestone.key}: {exc}", file=sys.stderr)
                failures += 1
                continue
            state["posted"][milestone.key] = {
                "uri": result.get("uri", ""),
                "postedAt": created_at,
            }
            print(f"  posted  {milestone.key}")
    finally:
        save_state(state)

    remaining = max(0, len(due) - args.max_posts)
    if remaining:
        print(f"{remaining} milestone(s) held over to the next run.")
    if failures:
        return 1
    return 0


def _refile_note(matter: dict) -> str:
    """The refile line for a matter filed again, or ``""`` for any other."""
    related = matter.get("related_merger") or {}
    template = _REFILE_NOTES.get(related.get("relationship"))
    if not template or not related.get("merger_id"):
        return ""
    return template.format(id=related["merger_id"])


def _determination_event_date(matter: dict, *, after: str | None = None) -> str | None:
    """The latest determination document's date on the timeline, if any.

    ``after`` skips anything on or before it - for a referred matter, the
    phase 1 determination that did the referring.
    """
    dates = [
        date
        for event in matter.get("events") or []
        if event.get("is_determination_event")
        or "determination" in (event.get("title") or "").lower()
        if (date := _date(event.get("date"))) and (after is None or date > after)
    ]
    return max(dates, default=None)


def _remedy_offer_dates(matter: dict) -> list[str]:
    """When each remedy offer made after filing was published, oldest first.

    One per offer, not per document: an offer and the draft s 87B undertaking
    beside it are one offer (the draft alone is not counted), as are the
    phase 2 and public benefit copies of the same offer published together,
    and a document the ACCC re-uploads under the same title days later. An
    offer filed with the notification (``REMEDY_WITH_FILING_DAYS``) is part of
    the arrival, not news of its own.
    """
    filed = _date(matter.get("original_notification_datetime")) or _date(
        matter.get("effective_notification_datetime")
    )
    cutoff = None
    if filed:
        cutoff = (
            datetime.strptime(filed, "%Y-%m-%d") + timedelta(days=REMEDY_WITH_FILING_DAYS)
        ).strftime("%Y-%m-%d")
    dates: set[str] = set()
    titles: set[str] = set()
    for event in sorted(matter.get("events") or [], key=lambda e: e.get("date") or ""):
        title = (event.get("title") or "").lower()
        if not _REMEDY_OFFER.search(title) or "questionnaire" in title:
            continue
        date = _date(event.get("date"))
        normalised = " ".join(title.split())
        if not date or normalised in titles:
            continue
        titles.add(normalised)
        if cutoff and date <= cutoff:
            continue
        dates.add(date)
    return sorted(dates)


def _kind(milestone: Milestone) -> str:
    return milestone.key.split(":")[1]


def _announced_before(milestone: Milestone, notified_on: dict[str, str]) -> bool:
    """Was this matter announced as notified before the assessment recommenced?

    Only then is "Assessment recommenced" news. A notification held materially
    incomplete before it was ever announced has no notified post until its
    effective date - the same day as the recommencement - so that post says
    all there is to say. So do the matters that went through a hold before
    this milestone existed (MN-30003, MN-95001): their notified key carries the
    recommencement's date too, so turning the milestone on announces nothing
    after the fact.
    """
    announced = notified_on.get(milestone.key.split(":")[0])
    return announced is not None and announced != UNDATED and announced < milestone.date


def _milestone_event(key: str) -> str:
    """``MN-01016:determined:2026-09-05`` -> ``MN-01016:determined``."""
    return key.rsplit(":", 1)[0]


def _facet(start: int, span: str, feature: dict) -> dict:
    """One facet over ``span``, measured in UTF-8 bytes rather than characters."""
    return {
        "index": {"byteStart": start, "byteEnd": start + len(span.encode("utf-8"))},
        "features": [feature],
    }


def _detail(merger_id: str, phase, date: str | None) -> str:
    parts = [merger_id]
    if phase:
        parts.append(str(phase))
    if date:
        parts.append(_pretty_date(date))
    return " · ".join(parts)


def _pretty_date(date: str) -> str:
    try:
        parsed = datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        return date
    return f"{parsed.day} {parsed.strftime('%b %Y')}"


def _date(value) -> str | None:
    if not isinstance(value, str) or len(value) < 10:
        return None
    return value[:10]


if __name__ == "__main__":
    sys.exit(main())
