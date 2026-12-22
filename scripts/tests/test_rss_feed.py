"""Tests for scripts/generate/generate_rss_feed.py's entry ids."""

from scripts.generate.generate_rss_feed import collect_feed_entries


def _appeal_event(date, number):
    return {
        'date': date,
        'title': 'Notice of Address for Service',
        'display_title': 'Tribunal appeal – Notice of Address for Service',
        'appeal_base_title': 'Tribunal appeal – Notice of Address for Service',
        'is_appeal': True,
        'tribunal_number': number,
    }


def test_same_document_in_two_matters_on_one_day_gets_two_ids():
    merger = {
        'merger_id': 'MN-65005',
        'merger_name': 'IAG – RAC Insurance',
        'events': [
            _appeal_event('2026-10-05T12:00:00Z', 'ACT 3 of 2026'),
            _appeal_event('2026-10-05T12:00:00Z', 'ACT 4 of 2026'),
        ],
    }
    ids = [e['id'] for e in collect_feed_entries([merger])]
    assert len(set(ids)) == 2
    # The first keeps the id it would have had alone.
    assert 'https://mergers.fyi/mergers/MN-65005#2026-10-05T12:00:00Z-Tribunal appeal – Notice of Address for Service' in ids
    assert any(i.endswith('-ACT 4 of 2026') for i in ids)


def test_links_are_canonical_but_ids_keep_the_bare_form():
    merger = {
        'merger_id': 'MN-01016',
        'merger_name': 'Acme Corp - Widget Co',
        'events': [{'date': '2026-10-05T12:00:00Z', 'title': 'Merger notified'}],
    }
    [entry] = collect_feed_entries([merger])
    assert entry['link'] == 'https://mergers.fyi/mergers/MN-01016/acme-corp-widget-co'
    assert entry['id'].startswith('https://mergers.fyi/mergers/MN-01016#')


def test_load_enriched_mergers_surfaces_tribunal_and_foi_events(monkeypatch):
    from scripts.generate import generate_rss_feed as rss

    raw_merger = {
        'merger_id': 'MN-01068',
        'merger_name': 'Woolworths – Coles Kalgoorlie',
        'status': 'Determined',
        'stage': 'Phase 2 - detailed assessment',
        'accc_determination': 'Not approved',
        'effective_notification_datetime': '2026-01-10T12:00:00Z',
        'events': [{'date': '2026-01-10T12:00:00Z', 'title': 'Merger notified'}],
    }
    monkeypatch.setattr(rss, 'load_mergers', lambda: [raw_merger])
    monkeypatch.setattr(rss, 'load_tribunal_appeals', lambda: {
        'MN-01068': {
            'tribunal_number': 'ACT 1 of 2026',
            'status': 'current',
            'filed_date': '2026-12-01',
            'documents': [
                {'date': '2026-12-22', 'description': 'Summary of Determination', 'section': 'Decisions'},
            ],
        },
    })
    monkeypatch.setattr(rss, 'load_foi_disclosures', lambda: {
        'MN-01068': [{
            'reference': 'FOI-1',
            'published_date': '2026-12-10',
            'documents': [{'title': 'FOI release'}],
        }],
    })
    monkeypatch.setattr(rss, 'load_judicial_reviews', lambda: {})

    entries = collect_feed_entries(rss.load_enriched_mergers())
    titles = [e['title'] for e in entries]
    assert any('Summary of Determination' in t for t in titles)
    assert any('FOI release' in t for t in titles)
