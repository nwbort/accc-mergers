"""Records for the Standard.site lexicons (https://standard.site).

Standard.site is the network's shared vocabulary for things people *read*: one
``site.standard.publication`` per website and one ``site.standard.document``
per article. The register is not that - a matter is a database row, and is
published as ``fyi.mergers.matter`` - but the quarterly reports are.

This module says what is a document. ``publish_standard_site`` writes them and
knows nothing about quarters, so publishing another kind (dated digest pages,
say) means adding a function to ``SOURCES`` that returns ``Document``s.

A document needs a page of its own whose address never shows something else:
readers verify a record by fetching ``publication url + path`` and looking for
a link back. ``/quarterly/26Q3`` qualifies; ``/quarterly`` and ``/digest``,
which move on to the next edition, do not.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from scripts.atproto import config
from scripts.paths import REPO_ROOT

PUBLICATION_COLLECTION = "site.standard.publication"
DOCUMENT_COLLECTION = "site.standard.document"

#: The whole site, not one series: a document's address is this url plus its
#: path, so any page on the site can join later. Changing the record's key
#: would orphan every document and subscription pointing at it.
PUBLICATION_NAME = "Australian Merger Tracker"
PUBLICATION_DESCRIPTION = (
    "Tracking the ACCC's merger reviews: how many, how fast, and how they end."
)
PUBLICATION_CREATED = "2026-12-22"
PUBLICATION_ICON = REPO_ROOT / "frontend" / "public" / "android-chrome-512x512.png"

QUARTERLY_DATA_PATH = REPO_ROOT / "frontend" / "public" / "data" / "quarterly.json"
QUARTERLY_CARD_DIR = REPO_ROOT / "frontend" / "public" / "og" / "quarterly"
THEME_PATH = REPO_ROOT / "frontend" / "src" / "theme" / "m3-theme.json"

#: The lexicon's cap on an icon or cover image, in bytes.
MAX_IMAGE_BYTES = 1_000_000

_TID_ALPHABET = "234567abcdefghijklmnopqrstuvwxyz"
_DAY_MICROSECONDS = 24 * 60 * 60 * 1_000_000


@dataclass(frozen=True)
class Document:
    """One article on the site, as Standard.site describes it.

    Dates are ``YYYY-MM-DD``. ``path`` identifies the document: the record key
    is minted from it and the build matches it to the page that gets the
    verification tag.
    """

    path: str
    title: str
    published: str
    description: str = ""
    text: str = ""
    updated: str = ""
    tags: tuple[str, ...] = ()
    cover: Path | None = None


def mint_rkey(path: str, date: str) -> str:
    """A record key for ``path``, the same one every time.

    The lexicons require a TID (a base32 microsecond timestamp plus a clock
    id), so ``26Q3`` can't be the key. A clock-made TID would be lost with the
    state file, and the next run would publish a duplicate of everything;
    instead the day comes from ``date`` and the rest from a hash of the path.
    """
    digest = int.from_bytes(hashlib.sha256(path.encode("utf-8")).digest(), "big")
    midnight = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    micros = int(midnight.timestamp()) * 1_000_000 + (digest >> 10) % _DAY_MICROSECONDS
    value = (micros << 10) | (digest & 0x3FF)
    return "".join(_TID_ALPHABET[(value >> shift) & 31] for shift in range(60, -1, -5))


def publication_rkey() -> str:
    return mint_rkey("/", PUBLICATION_CREATED)


def at_uri(did: str, collection: str, rkey: str) -> str:
    return f"at://{did}/{collection}/{rkey}"


def publication_record() -> dict:
    """The site itself. The icon blob is added when it is uploaded."""
    colours = json.loads(THEME_PATH.read_text(encoding="utf-8"))["colors"]
    return {
        "$type": PUBLICATION_COLLECTION,
        "url": config.SITE_URL,
        "name": PUBLICATION_NAME,
        "description": PUBLICATION_DESCRIPTION,
        "basicTheme": {
            "$type": "site.standard.theme.basic",
            "background": _rgb(colours["surface-container-lowest"]),
            "foreground": _rgb(colours["on-surface"]),
            "accent": _rgb(colours["primary"]),
            "accentForeground": _rgb(colours["on-primary"]),
        },
        "preferences": {"showInDiscover": True},
    }


def document_record(document: Document, *, publication_uri: str) -> dict:
    """One document. The cover blob is added when it is uploaded."""
    record = {
        "$type": DOCUMENT_COLLECTION,
        "site": publication_uri,
        "path": document.path,
        "title": document.title,
        "publishedAt": _datetime(document.published),
    }
    if document.description:
        record["description"] = document.description
    if document.text:
        record["textContent"] = document.text
    if document.updated and document.updated != document.published:
        record["updatedAt"] = _datetime(document.updated)
    if document.tags:
        record["tags"] = list(document.tags)
    return record


def quarterly_documents(path: Path | None = None) -> list[Document]:
    """One document per published quarterly report, at ``/quarterly/26Q3``."""
    path = path or QUARTERLY_DATA_PATH
    if not path.exists():
        return []
    quarters = json.loads(path.read_text(encoding="utf-8")).get("quarters") or []

    documents = []
    for quarter in quarters:
        key = quarter["url_key"]
        findings = quarter.get("findings") or []
        documents.append(
            Document(
                path=f"/quarterly/{key}",
                title=f"Quarterly merger report – {quarter['label']}",
                published=quarter["first_published"],
                updated=quarter.get("version_date") or "",
                description=" ".join(findings[:2]),
                text=_quarter_text(quarter),
                tags=("quarterly report", "mergers", "ACCC", "Australia"),
                cover=QUARTERLY_CARD_DIR / f"{key.lower()}.png",
            )
        )
    return documents


#: Everything on the site that is a document.
SOURCES = (quarterly_documents,)


def load_documents() -> list[Document]:
    return [document for source in SOURCES for document in source()]


def _quarter_text(quarter: dict) -> str:
    """The report's words, as the lexicon's plain text: brief, then milestones."""
    paragraphs = list(quarter.get("findings") or [])
    paragraphs += [
        _plain(point["commentary"]) for point in quarter.get("commentary") or []
    ]
    paragraphs += [
        f"{_long_date(item['date'])}: {item['merger_name']} – {item['label']}"
        for item in quarter.get("milestones") or []
        if item.get("date")
    ]
    return "\n\n".join(paragraphs)


def _plain(markdown: str) -> str:
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", markdown)
    # Emphasis markers only count at word edges, as in CommonMark: without the
    # lookarounds an identifier like ``foo_bar_baz`` lost its underscores
    # ("foobarbaz") in the plain-text copy.
    return re.sub(
        r"(?<![\w*])(\*\*|__|\*|_)(\S(?:.*?\S)?)\1(?![\w*])", r"\2", text
    )


def _long_date(date: str) -> str:
    parsed = datetime.strptime(date, "%Y-%m-%d")
    return f"{parsed.day} {parsed:%B %Y}"


def _datetime(date: str) -> str:
    """A date as the datetime the lexicon insists on.

    Midnight UTC is mid-morning in Sydney, so it reads as the same day in both,
    where the pipeline's usual midday UTC would often still be in the future
    when the record is written.
    """
    return f"{date}T00:00:00.000Z"


def _rgb(colour: str) -> dict:
    red, green, blue = bytes.fromhex(colour.lstrip("#"))
    return {"$type": "site.standard.theme.color#rgb", "r": red, "g": green, "b": blue}
