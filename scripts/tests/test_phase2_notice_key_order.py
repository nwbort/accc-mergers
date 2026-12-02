"""A Phase 2 Notice event must serialise identically on the run that parses it
and on every steady-state run after.

The parse happens in the enrich phase (``extract_phase2_notice_data``) and the
result is carried forward on later runs by ``_scrape_events``' URL-keyed cache
(``_attach_document``). If the two paths leave the fields in different places
in the event dict, the run after each parse rewrites ``mergers.json`` and the
detail file with nothing but a key-order change: MN-01072's notice did this on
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


def _run(previous_events, draft):
    """One pipeline run over the page as it stands with ``draft`` uploaded.

    Returns the event list as it would be written to (and re-read from)
    ``mergers.json``: the JSON round trip keeps key order, which is the point.
    """
    existing = {'merger_id': MERGER_ID, 'events': previous_events} if previous_events else None
    scraped = _scrape_events(_page(draft), MERGER_ID, existing)
    merged = _merge_events(scraped, existing, MERGER_ID, set())
    extract_phase2_notice_data([{'merger_id': MERGER_ID, 'events': merged}])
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


def test_notice_fields_sit_before_url_gh_as_main_has_them(tmp_path, monkeypatch):
    # The steady-state order already in data/processed/mergers.json, so the
    # fix moves the parse run's order, not the carried-forward one.
    _setup(tmp_path, monkeypatch)

    keys = list(_notice(_run(_run(None, 5), 6)))
    assert keys == [
        'date', 'title', 'display_title', 'url',
        'determination_commission_division', 'determination_table_content',
        'phase2_notice_matters_to_investigate',
        'phase2_notice_commission_division',
        'phase2_notice_division_checked',
        'url_gh', 'status', 'previous_versions',
    ]
