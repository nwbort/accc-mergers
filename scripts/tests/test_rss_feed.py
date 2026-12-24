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


def _foi_event(title, reference, date='2026-10-20T12:00:00Z'):
    return {
        'date': date,
        'title': title,
        'display_title': f'FOI release – {title}',
        'is_foi': True,
        'foi_reference': reference,
    }


def test_repeats_within_one_matter_get_their_own_ids():
    # MN-01068: ALDI, Metcash and Woolworths each filed the same-titled
    # submissions in one matter on one day.
    merger = {
        'merger_id': 'MN-01068',
        'merger_name': 'Coles – Kalgoorlie',
        'events': [
            _appeal_event('2026-10-05T12:00:00Z', 'ACT 1 of 2026') for _ in range(4)
        ],
    }
    ids = [e['id'] for e in collect_feed_entries([merger])]
    appeal = ('https://mergers.fyi/mergers/MN-01068#2026-10-05T12:00:00Z-'
              'Tribunal appeal – Notice of Address for Service')
    assert ids == [
        appeal,
        f'{appeal}-ACT 1 of 2026',
        f'{appeal}-ACT 1 of 2026-2',
        f'{appeal}-ACT 1 of 2026-3',
    ]


def test_an_foi_release_is_one_entry():
    merger = {
        'merger_id': 'WA-80019',
        'merger_name': 'Acme – Widget',
        'events': [
            _foi_event('Waiver application', '100473/2026-2027'),
            _foi_event('Declaration', '100473/2026-2027'),
            _foi_event('Declaration', '100473/2026-2027'),
        ],
    }
    [entry] = collect_feed_entries([merger])
    assert entry == {
        'title': 'Acme – Widget: FOI release: 3 documents',
        'link': 'https://mergers.fyi/mergers/WA-80019/acme-widget',
        'id': 'https://mergers.fyi/mergers/WA-80019#foi-100473/2026-2027',
        'updated': '2026-10-20T12:00:00Z',
        'summary': (
            'Merger: Acme – Widget (WA-80019). Event: FOI release: 3 documents '
            '(Waiver application; Declaration; Declaration).'
        ),
    }

    # Another document on file, or one renamed, is the same entry to a reader.
    merger['events'][0]['title'] = 'Waiver application – Part A'
    merger['events'].append(_foi_event('Map', '100473/2026-2027'))
    [updated] = collect_feed_entries([merger])
    assert updated['id'] == entry['id']
    assert updated['title'].endswith('FOI release: 4 documents')


def test_foi_releases_are_grouped_per_matter_and_reference():
    def matter(merger_id, *references):
        return {
            'merger_id': merger_id,
            'merger_name': merger_id,
            'events': [_foi_event('Declaration', r) for r in references],
        }

    # Two requests on one matter, and one request covering two matters.
    ids = [e['id'] for e in collect_feed_entries([
        matter('WA-1', '1/2026-2027', '2/2026-2027'), matter('WA-2', '1/2026-2027'),
    ])]
    assert ids == [
        'https://mergers.fyi/mergers/WA-1#foi-1/2026-2027',
        'https://mergers.fyi/mergers/WA-1#foi-2/2026-2027',
        'https://mergers.fyi/mergers/WA-2#foi-1/2026-2027',
    ]


def test_links_are_canonical_but_ids_keep_the_bare_form():
    merger = {
        'merger_id': 'MN-01016',
        'merger_name': 'Acme Corp - Widget Co',
        'events': [{'date': '2026-10-05T12:00:00Z', 'title': 'Merger notified'}],
    }
    [entry] = collect_feed_entries([merger])
    assert entry['link'] == 'https://mergers.fyi/mergers/MN-01016/acme-corp-widget-co'
    assert entry['id'].startswith('https://mergers.fyi/mergers/MN-01016#')


def test_load_enriched_mergers_surfaces_tribunal_court_and_foi_events(monkeypatch):
    from scripts.generate import generate_rss_feed as rss

    raw_merger = {
        'merger_id': 'MN-01068',
        'merger_name': 'Coles – Kalgoorlie',
        'status': 'Assessment completed',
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
            'documents': [{'display_title': 'Declaration', 'file': 'a.pdf'}],
        }],
    })
    monkeypatch.setattr(rss, 'load_judicial_reviews', lambda: {
        'MN-01068': [{
            'case_number': 'NSD1310/2026',
            'filed_date': '2026-07-17',
            'portal': {'applications': [{
                'documents': [{'date': '2026-07-17', 'title': 'Originating Application'}],
            }]},
        }],
    })

    entries = collect_feed_entries(rss.load_enriched_mergers())
    titles = [e['title'] for e in entries]
    # Newest first, each labelled with where it came from.
    assert titles == [
        'Coles – Kalgoorlie: Tribunal appeal – Summary of Determination',
        'Coles – Kalgoorlie: FOI release: 1 document',
        'Coles – Kalgoorlie: Federal Court – Originating Application',
        'Coles – Kalgoorlie: Merger notified',
    ]
