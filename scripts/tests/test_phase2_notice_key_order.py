"""A Phase 2 Notice event must serialise identically on the run that parses it
and on every steady-state run after.

The parse happens in the enrich phase (``extract_phase2_notice_data``) and the
result is carried forward on later runs by ``_scrape_events``' URL-keyed cache
(``_attach_document``), which rebuilds the event. If the rebuild leaves the
fields somewhere other than where the parse put them, the run after each parse
rewrites ``mergers.json`` and the detail file with nothing but a key-order
change: MN-01072's notice did this on
every re-upload (Determination DRAFT_6 in c2e0af2, flipped back in ecfb897;
DRAFT_7 in 41c160c, flipped back in 2a2420b), each flip also bumping the CLI
bundle version.

Driven through the real ``_scrape_events`` / ``_merge_events`` /
``extract_phase2_notice_data`` path, with only the two PDF parsers stubbed and
the documents pre-placed in ``MATTERS_DIR`` so nothing is fetched.
"""

import json
from urllib.parse import quote

from bs4 import BeautifulSoup

from scripts import extract_mergers
from scripts.extract_mergers import (
    _merge_events,
    _scrape_events,
    extract_phase2_notice_data,
)

MERGER_ID = 'MN-01072'
TITLE = 'ACCC decided notification is subject to Phase 2 review'
BASE = 'https://www.accc.gov.au/system/files/moderated_files/'


def _filename(draft):
    return f'Saipem - Subsea7 - Determination DRAFT_{draft}.pdf'


def _page(draft):
    url = BASE + quote(_filename(draft))
    return BeautifulSoup(f'''
<div class="table-responsive"><table><tbody>
  <tr>
    <td class="acccgov-timeline__date"><time datetime="2026-07-02T12:00:00Z">2 Jul 2026</time></td>
    <td>{TITLE}</td>
    <td class="acccgov-timeline__file-link"><a href="{url}">PDF</a></td>
  </tr>
</tbody></table></div>''', 'html.parser')


def _run(previous_events, draft, new_field=False):
    """One pipeline run over the page as it stands with ``draft`` uploaded.

    Returns the event list as it would be written to (and re-read from)
    ``mergers.json``: the JSON round trip keeps key order, which is the point.

    ``new_field`` stands in for the parser growing a field no other code
    names yet: whenever the notice is parsed, it also gets one.
    """
    existing = {'merger_id': MERGER_ID, 'events': previous_events} if previous_events else None
    scraped = _scrape_events(_page(draft), MERGER_ID, existing)
    merged = _merge_events(scraped, existing, MERGER_ID, set())
    parsed = extract_phase2_notice_data([{'merger_id': MERGER_ID, 'events': merged}])
    if new_field and parsed:
        _notice(merged)['phase2_notice_new_field'] = f'parsed from DRAFT_{draft}'
    return json.loads(json.dumps(merged))


def _notice(events):
    (event,) = [e for e in events if e['title'] == TITLE]
    return event


def _setup(tmp_path, monkeypatch):
    monkeypatch.setattr(extract_mergers, 'MATTERS_DIR', str(tmp_path))
    matter_dir = tmp_path / MERGER_ID
    matter_dir.mkdir()
    for draft in (5, 6):
        (matter_dir / _filename(draft)).write_bytes(b'%PDF-1.4 fake')

    def _no_fetch(url, path):  # every document is already on disk
        raise AssertionError(f'unexpected download of {url}')

    monkeypatch.setattr(extract_mergers, '_fetch_to_file', _no_fetch)
    # The notice's filename says "Determination", so download_attachment
    # parses it as one too, as it did for MN-01072.
    monkeypatch.setattr(extract_mergers, 'parse_determination_pdf', lambda path: {
        'commission_division': 'Decision made by a division of the Commission',
        'table_content': None,
    })
    monkeypatch.setattr(extract_mergers, 'parse_phase2_notice_pdf', lambda path: {
        'matters_to_investigate': [
            {'heading': 'Relevant areas of competition', 'items': ['SURF services.']},
        ],
        'commission_division': 'Decision made by a division of the Commission',
    })


def test_reupload_run_and_the_run_after_write_the_same_event(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)

    first_seen = _run(None, 5)        # notice first scraped and parsed
    steady = _run(first_seen, 5)      # parse carried forward by the URL cache
    reupload = _run(steady, 6)        # re-uploaded: re-bound, cache misses, re-parsed
    after = _run(reupload, 6)         # steady state again

    assert 'previous_versions' in _notice(reupload)
    # Same content throughout: only the order could differ.
    assert _notice(reupload) == _notice(after)

    for parsed_run, next_run in ((first_seen, steady), (reupload, after)):
        assert list(_notice(parsed_run)) == list(_notice(next_run))
        assert json.dumps(_notice(parsed_run)) == json.dumps(_notice(next_run))


def test_an_event_stored_in_mains_order_keeps_it(tmp_path, monkeypatch):
    # data/processed/mergers.json has the notice fields before url_gh (the
    # order the cache used to rebuild them in), so landing this must not
    # move them: no one-off churn of the stored data or the detail files.
    _setup(tmp_path, monkeypatch)
    main_order = [
        'date', 'title', 'display_title', 'url',
        'determination_commission_division', 'determination_table_content',
        'phase2_notice_matters_to_investigate',
        'phase2_notice_commission_division',
        'phase2_notice_division_checked',
        'url_gh', 'status', 'previous_versions',
    ]
    event = _notice(_run(_run(None, 5), 6))
    stored = [dict({k: event[k] for k in main_order})]

    assert list(_notice(_run(stored, 6))) == main_order


def test_a_field_the_parser_adds_later_is_carried_and_stays_put(tmp_path, monkeypatch):
    # Nothing names the field: the cache carries the phase2_notice_* family
    # and the re-read keeps the stored order, so neither needs editing.
    _setup(tmp_path, monkeypatch)

    first_seen = _run(None, 5, new_field=True)
    steady = _run(first_seen, 5, new_field=True)
    reupload = _run(steady, 6, new_field=True)
    after = _run(reupload, 6, new_field=True)

    assert _notice(steady)['phase2_notice_new_field'] == 'parsed from DRAFT_5'
    assert _notice(after)['phase2_notice_new_field'] == 'parsed from DRAFT_6'
    for parsed_run, next_run in ((first_seen, steady), (reupload, after)):
        assert json.dumps(_notice(parsed_run)) == json.dumps(_notice(next_run))
