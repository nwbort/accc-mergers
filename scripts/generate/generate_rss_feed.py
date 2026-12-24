#!/usr/bin/env python3
"""
Generate an RSS feed (Atom format) of recent merger activity.

Produces an Atom XML feed of the most recent merger events (determinations,
notifications, phase transitions) for consumption by RSS readers.

Output:
  frontend/public/feed.xml
"""

from datetime import datetime, timezone
from xml.sax.saxutils import escape

from scripts.generate.static_data.enrichment import (
    enrich_merger,
    link_foi_disclosures,
    link_judicial_reviews,
    link_tribunal_appeals,
)
from scripts.generate.static_data.loaders import (
    load_foi_disclosures,
    load_judicial_reviews,
    load_tribunal_appeals,
)
from scripts.merger_filters import filter_active, load_mergers
from scripts.paths import REPO_ROOT
from scripts.slug import merger_path

OUTPUT_PATH = REPO_ROOT / "frontend" / "public" / "feed.xml"

SITE_URL = "https://mergers.fyi"
FEED_TITLE = "Australian Merger Tracker"
FEED_SUBTITLE = "Recent ACCC merger notifications, determinations, and review events"
AUTHOR_NAME = "Nick Twort"
# About a fortnight of register activity. The feed is also submitted to
# Search Console as a sitemap, where it tells Google which pages just changed,
# so it should reach back further than Google's gaps between fetches.
MAX_ITEMS = 100


def load_enriched_mergers() -> list:
    """Load active mergers with enriched display titles and linked external events.

    ``collect_feed_entries`` reads ``display_title``, ``appeal_base_title``,
    ``tribunal_number`` and ``case_number`` — all produced by the static-data
    enrichment and external-source linkers (Tribunal appeals, Federal Court
    judicial reviews, FOI disclosures).
    """
    mergers = filter_active(load_mergers())
    enriched = [enrich_merger(m) for m in mergers]
    link_tribunal_appeals(enriched, load_tribunal_appeals())
    link_foi_disclosures(enriched, load_foi_disclosures())
    link_judicial_reviews(enriched, load_judicial_reviews())
    return enriched


def _foi_release_entry(
    events: list, reference: str, merger_id: str, merger_name: str, merger_url: str, link: str
) -> dict:
    """One feed entry for all the documents of one FOI release on one matter.

    The id is the release's reference, not its documents, so naming or adding
    a document later updates the entry rather than publishing a new one.
    """
    count = len(events)
    title = f"FOI release: {count} {'document' if count == 1 else 'documents'}"
    documents = '; '.join(event.get('title') or event['display_title'] for event in events)
    return {
        "title": f"{merger_name}: {title}",
        "link": link,
        "id": f"{merger_url}#foi-{reference}",
        "updated": max(event['date'] for event in events),
        "summary": f"Merger: {merger_name} ({merger_id}). Event: {title} ({documents}).",
    }


def collect_feed_entries(mergers: list) -> list:
    """Collect all events from mergers and return as feed entries.

    Each event is an entry of its own, except that the documents of an FOI
    release share one: a large release would otherwise push much of the
    merger news out of the feed's ``MAX_ITEMS``.
    """
    entries = []

    seen_ids: set[str] = set()
    for m in mergers:
        merger_id = m.get('merger_id', '')
        merger_name = m.get('merger_name', '')
        # The id keeps the bare /mergers/{id} form it has always had, so no
        # published entry's id moves (a reader would show it again). The link
        # is the page's canonical URL, slug included, which is what a sitemap
        # should list and what the page itself declares.
        merger_url = f"{SITE_URL}/mergers/{merger_id}"
        canonical_url = f"{SITE_URL}{merger_path(merger_id, merger_name)}"

        foi_releases: dict[str, list] = {}
        for event in m.get('events', []):
            date = event.get('date')
            title = event.get('display_title') or event.get('title', '')
            if not date or not title:
                continue

            if event.get('is_foi'):
                foi_releases.setdefault(event.get('foi_reference') or date, []).append(event)
                continue

            # A tribunal document's hand-added comment changes its title but
            # not the document, so the id is built from the uncommented title
            # and adding a comment doesn't republish the entry.
            id_title = event.get('appeal_base_title') or title
            entry_id = f"{merger_url}#{date}-{id_title[:50]}"
            # Two tribunal matters on one merger can each file the same
            # document on the same day (the ACCC's notice of address for
            # service, say), as can two Federal Court files. Only the later
            # of a clashing pair takes its matter's number, so no existing
            # entry's id moves.
            matter_number = event.get('tribunal_number') or event.get('case_number')
            if entry_id in seen_ids and matter_number:
                entry_id = f"{entry_id}-{matter_number}"
            # The number isn't always enough: three interveners can file
            # identically titled submissions in one matter on one day. Atom
            # ids must be unique (a reader drops the second of a pair), so
            # count the rest.
            if entry_id in seen_ids:
                n = 2
                while f"{entry_id}-{n}" in seen_ids:
                    n += 1
                entry_id = f"{entry_id}-{n}"
            seen_ids.add(entry_id)
            entries.append({
                "title": f"{merger_name}: {title}",
                "link": canonical_url,
                "id": entry_id,
                "updated": date,
                "summary": f"Merger: {merger_name} ({merger_id}). Event: {title}.",
            })

        entries.extend(
            _foi_release_entry(events, reference, merger_id, merger_name, merger_url, canonical_url)
            for reference, events in foi_releases.items()
        )

    # Sort by date descending, take the most recent
    entries.sort(key=lambda e: e['updated'], reverse=True)
    return entries[:MAX_ITEMS]


def generate_atom_xml(entries: list) -> str:
    """Generate an Atom XML feed string."""
    now = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    feed_updated = entries[0]['updated'] if entries else now

    # Ensure feed_updated is a full ISO timestamp
    if len(feed_updated) == 10:
        feed_updated += 'T12:00:00Z'

    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<feed xmlns="http://www.w3.org/2005/Atom">',
        f'  <title>{escape(FEED_TITLE)}</title>',
        f'  <subtitle>{escape(FEED_SUBTITLE)}</subtitle>',
        f'  <link href="{SITE_URL}/feed.xml" rel="self" type="application/atom+xml"/>',
        f'  <link href="{SITE_URL}" rel="alternate" type="text/html"/>',
        f'  <id>{SITE_URL}/</id>',
        f'  <updated>{feed_updated}</updated>',
        f'  <author><name>{escape(AUTHOR_NAME)}</name></author>',
        '  <generator>Australian Merger Tracker</generator>',
    ]

    for entry in entries:
        entry_updated = entry['updated']
        if len(entry_updated) == 10:
            entry_updated += 'T12:00:00Z'

        lines.extend([
            '  <entry>',
            f'    <title>{escape(entry["title"])}</title>',
            f'    <link href="{escape(entry["link"])}"/>',
            f'    <id>{escape(entry["id"])}</id>',
            f'    <updated>{entry_updated}</updated>',
            f'    <summary>{escape(entry["summary"])}</summary>',
            '  </entry>',
        ])

    lines.append('</feed>')
    return '\n'.join(lines) + '\n'


def main():
    print("Loading and enriching mergers...")
    mergers = load_enriched_mergers()
    print(f"Loaded {len(mergers)} enriched mergers (after filter_active)")

    print("Collecting feed entries...")
    entries = collect_feed_entries(mergers)
    print(f"Collected {len(entries)} entries for feed")

    print("Generating Atom XML...")
    xml = generate_atom_xml(entries)

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, 'w', encoding='utf-8') as f:
        f.write(xml)

    print(f"✓ Generated {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
