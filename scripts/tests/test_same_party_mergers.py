"""Tests for the 'other matters between these parties' links (same_parties.py)."""

import json

from scripts.generate.static_data.same_parties import (
    FIELD,
    find_pairs,
    link_same_party_mergers,
    load_overrides,
)

NO_OVERRIDES = {'added': set(), 'excluded': set(), 'labels': {}}


def _party(page_id):
    return {'name': page_id.title(), 'party_page': {'id': page_id, 'name': page_id.title()}}


def _merger(mid, acquirers, targets, name=None, filed='2026-01-01T12:00:00Z', **extra):
    m = {
        'merger_id': mid,
        'merger_name': name or f'{mid} deal',
        'acquirers': [_party(p) for p in acquirers],
        'targets': [_party(p) for p in targets],
        'effective_notification_datetime': filed,
        'status': 'Assessment completed',
        'accc_determination': 'Approved',
        'is_waiver': mid.startswith('WA'),
    }
    m.update(extra)
    return m


def _pair(a, b):
    return frozenset((a, b))


def test_shared_acquirer_and_target_links():
    ms = [
        _merger('WA-1', ['blackbird'], ['baseten']),
        _merger('WA-2', ['blackbird'], ['baseten']),
    ]
    assert find_pairs(ms, NO_OVERRIDES) == {_pair('WA-1', 'WA-2')}


def test_sharing_only_one_side_does_not_link():
    ms = [
        _merger('MN-1', ['coles'], ['landlord-a']),
        _merger('MN-2', ['coles'], ['landlord-b']),
        _merger('MN-3', ['woolworths'], ['landlord-a']),
    ]
    assert find_pairs(ms, NO_OVERRIDES) == set()


def test_party_named_on_both_sides_is_not_a_shared_target():
    # A register slip: the acquirer is also listed as the target.
    ms = [
        _merger('WA-1', ['vets-central'], ['vets-central']),
        _merger('WA-2', ['vets-central'], ['vets-central']),
    ]
    assert find_pairs(ms, NO_OVERRIDES) == set()


def test_same_name_links_without_shared_party_pages():
    ms = [
        _merger('WA-1', ['airtree-fund-v-lp'], ['hotdoc'], name='Airtree – HotDoc'),
        _merger('WA-2', ['airtree-fund-v-trusco'], ['hotdoc-holdco'], name='Airtree - HotDoc'),
    ]
    assert find_pairs(ms, NO_OVERRIDES) == {_pair('WA-1', 'WA-2')}


def test_refile_partner_is_left_out():
    ms = [
        _merger('WA-1', ['uber'], ['delivery-hero'],
                related_merger={'merger_id': 'MN-1', 'relationship': 'refiled_as'}),
        _merger('MN-1', ['uber'], ['delivery-hero'],
                related_merger={'merger_id': 'WA-1', 'relationship': 'refiled_from'}),
    ]
    assert find_pairs(ms, NO_OVERRIDES) == set()


def test_overrides_add_and_exclude():
    ms = [
        _merger('WA-1', ['a'], ['b']),
        _merger('WA-2', ['a'], ['b']),
        _merger('WA-3', ['x'], ['y']),
    ]
    overrides = {
        'added': {_pair('WA-1', 'WA-3'), _pair('WA-1', 'WA-404')},
        'excluded': {_pair('WA-1', 'WA-2')},
        'labels': {},
    }
    # A pair naming a matter not in the data is ignored.
    assert find_pairs(ms, overrides) == {_pair('WA-1', 'WA-3')}


def test_links_are_pairwise_not_transitive():
    ms = [
        _merger('WA-1', ['a'], ['b']),
        _merger('WA-2', ['a'], ['b', 'c']),
        _merger('WA-3', ['d'], ['c'], name='WA-2 deal'),
    ]
    link_same_party_mergers(ms, NO_OVERRIDES)
    by_id = {m['merger_id']: m for m in ms}
    assert [c['merger_id'] for c in by_id['WA-1'][FIELD]] == ['WA-2']
    assert [c['merger_id'] for c in by_id['WA-3'][FIELD]] == ['WA-2']


def test_cards_are_in_filing_order_with_labels():
    ms = [
        _merger('WA-3', ['a'], ['b'], filed='2026-11-04T12:00:00Z', accc_determination=None,
                status='Under assessment'),
        _merger('WA-1', ['a'], ['b'], filed='2026-01-29T12:00:00Z'),
        _merger('WA-2', ['a'], ['b'], filed='2026-06-19T12:00:00Z'),
        _merger('WA-9', ['z'], ['q']),
    ]
    overrides = dict(NO_OVERRIDES, labels={'WA-1': 'Series E', 'WA-3': 'Series G'})
    assert link_same_party_mergers(ms, overrides) == 3

    by_id = {m['merger_id']: m for m in ms}
    assert by_id['WA-2'][FIELD] == [
        {
            'merger_id': 'WA-1', 'merger_name': 'WA-1 deal', 'is_waiver': True,
            'effective_notification_datetime': '2026-01-29T12:00:00Z',
            'accc_determination': 'Approved', 'label': 'Series E',
        },
        {
            'merger_id': 'WA-3', 'merger_name': 'WA-3 deal', 'is_waiver': True,
            'effective_notification_datetime': '2026-11-04T12:00:00Z',
            'status': 'Under assessment', 'label': 'Series G',
        },
    ]
    assert FIELD not in by_id['WA-9']


def test_load_overrides(tmp_path):
    path = tmp_path / 'same_party_mergers.json'
    path.write_text(json.dumps({
        'added': [{'from': 'WA-1', 'to': 'WA-2', 'note': 'x'}, {'from': 'WA-1'}],
        'excluded': [{'from': 'MN-2', 'to': 'MN-1'}],
        'labels': {'WA-1': ' Series E ', 'WA-2': ''},
    }))
    assert load_overrides(path) == {
        'added': {_pair('WA-1', 'WA-2')},
        'excluded': {_pair('MN-1', 'MN-2')},
        'labels': {'WA-1': 'Series E'},
    }
    assert load_overrides(tmp_path / 'missing.json') == NO_OVERRIDES


def test_committed_overrides_parse():
    overrides = load_overrides()
    assert overrides['labels'], "the committed file's labels should load"
