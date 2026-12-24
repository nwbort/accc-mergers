"""Tests for scripts/scrape/scrape_tribunal.py's parsing and download helpers.

The browser-driving half (nodriver → Chrome, Cloudflare challenge) can only be
exercised end-to-end from CI against the live site; these cover the pure logic
that turns a fetched matter page into document records and mirrors the linked
files: parse_matter_page (including the multiple-table / section handling) and
download_document's url_gh derivation, and the in-page fetch that
download_document_via_browser decodes into a mirrored file — including how a
fetch Cloudflare refuses is retried, and the visit that clears a challenge a
fetch cannot. Tribunal decisions, which link to a wrapped Federal Court
judgment rather than a file, are covered from the URL decoding through to how
the download loop routes them to download_judgment.
"""

import asyncio
import base64
import json
import types

import pytest

from scripts.scrape import scrape_tribunal


BASE_URL = 'https://www.competitiontribunal.gov.au/current-matters/act-1-of-2026'


class TestParseMatterPageSingleTable:
    def test_columns_matched_by_header(self):
        html = """
        <main>
          <table class="table-bordered">
            <thead><tr>
              <th>Date filed</th><th>Filed by</th>
              <th>Document</th><th>Confidentiality</th>
            </tr></thead>
            <tbody>
              <tr>
                <td>15 July 2026</td>
                <td>Coles Supermarkets</td>
                <td><a href="/x/Application-for-Review.pdf">Application for review (PDF, 537.8 KB)</a></td>
                <td>Non-confidential</td>
              </tr>
            </tbody>
          </table>
        </main>
        """
        docs = scrape_tribunal.parse_matter_page(html, BASE_URL)
        assert len(docs) == 1
        doc = docs[0]
        assert doc['date'] == '2026-07-15'
        assert doc['filed_by'] == 'Coles Supermarkets'
        # The trailing "(PDF, 537.8 KB)" annotation is stripped from the title.
        assert doc['description'] == 'Application for review'
        assert doc['confidentiality'] == 'Non-confidential'
        # Relative hrefs are resolved against the page URL.
        assert doc['url'] == (
            'https://www.competitiontribunal.gov.au/x/Application-for-Review.pdf'
        )
        # The first (main) table's documents carry no section.
        assert 'section' not in doc

    def test_header_row_inside_tbody_is_not_parsed_as_document(self):
        # The live tribunal table has no <thead>: its header row sits inside
        # <tbody> as the first <tr>. That row must drive column mapping without
        # also being returned as a bogus "Date filed / Description" document.
        html = """
        <main>
          <table class="table-bordered">
            <tbody>
              <tr>
                <th>Date filed</th><th>Filed by</th>
                <th>Document</th><th>Confidentiality</th>
              </tr>
              <tr>
                <td>21 July 2026</td><td>-</td>
                <td><a href="/x/Directions.pdf">Directions</a></td>
                <td>Non-confidential</td>
              </tr>
            </tbody>
          </table>
        </main>
        """
        docs = scrape_tribunal.parse_matter_page(html, BASE_URL)
        assert len(docs) == 1
        assert docs[0]['description'] == 'Directions'
        assert docs[0]['date'] == '2026-07-21'

    def test_reordered_columns_still_matched(self):
        # Column order varies across matter pages; matching is by header text.
        html = """
        <table class="table-bordered">
          <tr><th>Document</th><th>Confidentiality</th><th>Date</th></tr>
          <tr>
            <td><a href="/x/Directions.pdf">Directions</a></td>
            <td>Confidential</td>
            <td>21/07/2026</td>
          </tr>
        </table>
        """
        docs = scrape_tribunal.parse_matter_page(html, BASE_URL)
        assert len(docs) == 1
        assert docs[0]['description'] == 'Directions'
        assert docs[0]['confidentiality'] == 'Confidential'
        assert docs[0]['date'] == '2026-07-21'


class TestParseMatterPageMultipleTables:
    def test_second_table_documents_carry_section_from_h3(self):
        html = """
        <main>
          <table class="table-bordered">
            <thead><tr><th>Date</th><th>Document</th></tr></thead>
            <tbody>
              <tr><td>15 July 2026</td>
                  <td><a href="/x/Application.pdf">Application for review</a></td></tr>
            </tbody>
          </table>
          <h3>Submissions by interested party</h3>
          <table class="table-bordered">
            <thead><tr><th>Date</th><th>Document</th></tr></thead>
            <tbody>
              <tr><td>20 July 2026</td>
                  <td><a href="/x/Intervene.pdf">Application for Leave to Intervene</a></td></tr>
            </tbody>
          </table>
        </main>
        """
        docs = scrape_tribunal.parse_matter_page(html, BASE_URL)
        assert len(docs) == 2

        main_doc = docs[0]
        assert main_doc['description'] == 'Application for review'
        # First table → no section.
        assert 'section' not in main_doc

        grouped_doc = docs[1]
        assert grouped_doc['description'] == 'Application for Leave to Intervene'
        # Later table → tagged with the nearest preceding <h3>.
        assert grouped_doc['section'] == 'Submissions by interested party'

    def test_each_later_table_gets_its_own_preceding_heading(self):
        html = """
        <main>
          <table class="table-bordered">
            <tr><th>Date</th><th>Document</th></tr>
            <tr><td>1 July 2026</td><td><a href="/a.pdf">Main doc</a></td></tr>
          </table>
          <h3>Group A</h3>
          <table class="table-bordered">
            <tr><th>Date</th><th>Document</th></tr>
            <tr><td>2 July 2026</td><td><a href="/b.pdf">Doc B</a></td></tr>
          </table>
          <h3>Group B</h3>
          <table class="table-bordered">
            <tr><th>Date</th><th>Document</th></tr>
            <tr><td>3 July 2026</td><td><a href="/c.pdf">Doc C</a></td></tr>
          </table>
        </main>
        """
        docs = scrape_tribunal.parse_matter_page(html, BASE_URL)
        sections = [d.get('section') for d in docs]
        assert sections == [None, 'Group A', 'Group B']

    def test_non_document_tables_are_skipped(self):
        # A layout/table with no recognisable document headers is ignored, and
        # it does not consume the "first table" slot for section tagging.
        html = """
        <main>
          <table class="table-bordered">
            <tr><th>Foo</th><th>Bar</th></tr>
            <tr><td>nope</td><td>nothing here</td></tr>
          </table>
          <table class="table-bordered">
            <tr><th>Date</th><th>Document</th></tr>
            <tr><td>15 July 2026</td><td><a href="/x/App.pdf">Application</a></td></tr>
          </table>
        </main>
        """
        docs = scrape_tribunal.parse_matter_page(html, BASE_URL)
        assert len(docs) == 1
        assert docs[0]['description'] == 'Application'


class TestUnparsedDocumentLinks:
    def test_reports_document_links_outside_a_recognised_table(self):
        # A filing listed anywhere but a recognised document table is skipped
        # by the parser; it must be reported, not silently dropped.
        html = """
        <main>
          <table class="table-bordered">
            <tr><th>Date</th><th>Document</th></tr>
            <tr><td>21 September 2026</td>
                <td><a href="/__data/assets/pdf_file/0011/607367/Directions.pdf">Directions</a></td></tr>
          </table>
          <table><tr><th>Item</th></tr>
            <tr><td><a href="/__data/assets/pdf_file/0001/608000/Orders.pdf">Orders (PDF, 1 MB)</a></td></tr>
          </table>
          <ul><li><a href="/x/Outline.docx">Outline</a></li></ul>
          <p><a href="/hearings">Hearing list</a></p>
        </main>
        """
        docs = scrape_tribunal.parse_matter_page(html, BASE_URL)
        missed = scrape_tribunal.unparsed_document_links(html, BASE_URL, docs)
        assert missed == [
            ('https://www.competitiontribunal.gov.au/__data/assets/pdf_file/0001/608000/Orders.pdf',
             'Orders (PDF, 1 MB)'),
            ('https://www.competitiontribunal.gov.au/x/Outline.docx', 'Outline'),
        ]

    def test_nothing_reported_when_every_link_was_parsed(self):
        html = """
        <main><table>
          <tr><th>Date</th><th>Document</th></tr>
          <tr><td>15 July 2026</td><td><a href="/x/App.pdf">Application</a></td></tr>
        </table></main>
        """
        docs = scrape_tribunal.parse_matter_page(html, BASE_URL)
        assert scrape_tribunal.unparsed_document_links(html, BASE_URL, docs) == []


class TestFreshPageUrl:
    def test_adds_a_cache_busting_query(self, monkeypatch):
        monkeypatch.setattr(scrape_tribunal.time, 'time', lambda: 1790000000.5)
        assert scrape_tribunal.fresh_page_url(BASE_URL) == BASE_URL + '?_=1790000000'

    def test_appends_to_an_existing_query(self, monkeypatch):
        monkeypatch.setattr(scrape_tribunal.time, 'time', lambda: 1790000000)
        assert scrape_tribunal.fresh_page_url(BASE_URL + '?a=1') == BASE_URL + '?a=1&_=1790000000'


class TestSavePageSnapshot:
    def test_writes_page_when_dir_is_set(self, tmp_path, monkeypatch):
        monkeypatch.setenv('TRIBUNAL_PAGE_SNAPSHOT_DIR', str(tmp_path / 'pages'))
        scrape_tribunal.save_page_snapshot('MN-0001', '<html>x</html>')
        assert (tmp_path / 'pages' / 'MN-0001.html').read_text() == '<html>x</html>'

    def test_noop_when_dir_is_unset(self, tmp_path, monkeypatch):
        monkeypatch.delenv('TRIBUNAL_PAGE_SNAPSHOT_DIR', raising=False)
        monkeypatch.chdir(tmp_path)
        scrape_tribunal.save_page_snapshot('MN-0001', '<html>x</html>')
        assert list(tmp_path.iterdir()) == []


class TestDownloadDocument:
    def test_off_domain_url_is_not_mirrored(self, tmp_path, monkeypatch):
        monkeypatch.setattr(scrape_tribunal, 'MATTERS_DIR', tmp_path)
        url_gh = scrape_tribunal.download_document(
            'MN-0001', 'https://example.com/doc.pdf'
        )
        assert url_gh is None
        assert not (tmp_path / 'MN-0001').exists()

    def test_existing_file_returns_url_gh_without_redownloading(self, tmp_path, monkeypatch):
        monkeypatch.setattr(scrape_tribunal, 'MATTERS_DIR', tmp_path)
        matter_dir = tmp_path / 'MN-0001'
        matter_dir.mkdir(parents=True)
        (matter_dir / 'Application.pdf').write_bytes(b'original')

        def _fail(*args, **kwargs):  # requests.get must not be called
            raise AssertionError('should not re-download an existing file')

        monkeypatch.setattr(scrape_tribunal.requests, 'get', _fail)

        url_gh = scrape_tribunal.download_document(
            'MN-0001',
            'https://www.competitiontribunal.gov.au/x/Application.pdf',
        )
        assert url_gh == '/mergers/MN-0001/Application.pdf'
        assert (matter_dir / 'Application.pdf').read_bytes() == b'original'

    def test_docx_served_as_pdf(self, tmp_path, monkeypatch):
        monkeypatch.setattr(scrape_tribunal, 'MATTERS_DIR', tmp_path)
        matter_dir = tmp_path / 'MN-0001'
        matter_dir.mkdir(parents=True)
        # Pretend it's already mirrored so we exercise only the url_gh mapping.
        (matter_dir / 'Submission.docx').write_bytes(b'docx-bytes')

        url_gh = scrape_tribunal.download_document(
            'MN-0001',
            'https://www.competitiontribunal.gov.au/x/Submission.docx',
        )
        # DOCX is served as the PDF the convert workflow produces.
        assert url_gh == '/mergers/MN-0001/Submission.pdf'


async def _async_value(value):
    """Wrap a plain value so it can be awaited, standing in for an async API."""
    return value


class FakeTab:
    """Stands in for a nodriver Tab: records the JS it was asked to evaluate
    and replays a canned result (or raises).

    ``results`` takes a list to answer successive calls with — the last entry
    stands for every call after it — so a retry that recovers can be set up.
    """

    def __init__(self, result=None, error=None, results=None):
        self.results = list(results) if results is not None else [result]
        self.error = error
        self.expressions = []

    async def evaluate(self, expression, await_promise=False):
        self.expressions.append(expression)
        if self.error is not None:
            raise self.error
        index = min(len(self.expressions), len(self.results)) - 1
        return self.results[index]


class NotAString:
    """What nodriver hands back when evaluate() can't return a plain value —
    e.g. a RemoteObject or a CDP ExceptionDetails."""


class TestDownloadDocumentViaBrowser:
    @pytest.fixture(autouse=True)
    def _no_retry_delay(self, monkeypatch):
        """Keep the retry backoff out of the suite's runtime."""
        monkeypatch.setattr(scrape_tribunal, 'BROWSER_FETCH_RETRY_SECONDS', 0)

    def test_base64_payload_is_written_to_disk(self, tmp_path, monkeypatch):
        monkeypatch.setattr(scrape_tribunal, 'MATTERS_DIR', tmp_path)
        tab = FakeTab('ok:' + base64.b64encode(b'%PDF-1.7 body').decode())

        url_gh = asyncio.run(scrape_tribunal.download_document_via_browser(
            tab,
            'MN-0001',
            'https://www.competitiontribunal.gov.au/x/Application.pdf',
        ))

        assert url_gh == '/mergers/MN-0001/Application.pdf'
        assert (tmp_path / 'MN-0001' / 'Application.pdf').read_bytes() == b'%PDF-1.7 body'
        # The URL must reach the page as a JSON string literal, not interpolated raw.
        assert '"https://www.competitiontribunal.gov.au/x/Application.pdf"' in tab.expressions[0]

    def test_http_error_returns_none_so_caller_can_fall_back(self, tmp_path, monkeypatch):
        monkeypatch.setattr(scrape_tribunal, 'MATTERS_DIR', tmp_path)
        tab = FakeTab('error:HTTP 403')

        url_gh = asyncio.run(scrape_tribunal.download_document_via_browser(
            tab,
            'MN-0001',
            'https://www.competitiontribunal.gov.au/x/Application.pdf',
        ))

        assert url_gh is None
        assert not (tmp_path / 'MN-0001' / 'Application.pdf').exists()
        # Every attempt was spent before giving up.
        assert len(tab.expressions) == scrape_tribunal.BROWSER_FETCH_ATTEMPTS

    def test_a_challenged_fetch_is_retried_and_recovers(self, tmp_path, monkeypatch):
        # Cloudflare refuses a fetch it wanted to challenge with a 403, but the
        # verdict is per request: the next one is usually served. This is the
        # case that left a document recorded without a local mirror.
        monkeypatch.setattr(scrape_tribunal, 'MATTERS_DIR', tmp_path)
        tab = FakeTab(results=[
            'error:HTTP 403 (cf-mitigated: challenge)',
            'ok:' + base64.b64encode(b'%PDF-1.7 body').decode(),
        ])

        url_gh = asyncio.run(scrape_tribunal.download_document_via_browser(
            tab,
            'MN-0001',
            'https://www.competitiontribunal.gov.au/x/Application.pdf',
        ))

        assert url_gh == '/mergers/MN-0001/Application.pdf'
        assert (tmp_path / 'MN-0001' / 'Application.pdf').read_bytes() == b'%PDF-1.7 body'
        assert len(tab.expressions) == 2

    def test_missing_document_is_not_retried(self, tmp_path, monkeypatch):
        # A 404 will still be a 404 in five seconds; don't spend the attempts.
        monkeypatch.setattr(scrape_tribunal, 'MATTERS_DIR', tmp_path)
        tab = FakeTab('error:HTTP 404')

        url_gh = asyncio.run(scrape_tribunal.download_document_via_browser(
            tab,
            'MN-0001',
            'https://www.competitiontribunal.gov.au/x/Application.pdf',
        ))

        assert url_gh is None
        assert len(tab.expressions) == 1

    def test_challenge_html_is_not_saved_under_the_document_name(self, tmp_path, monkeypatch):
        monkeypatch.setattr(scrape_tribunal, 'MATTERS_DIR', tmp_path)
        challenge = b'<html><title>Just a moment...</title><body>checking</body></html>'
        tab = FakeTab('ok:' + base64.b64encode(challenge).decode())

        url_gh = asyncio.run(scrape_tribunal.download_document_via_browser(
            tab,
            'MN-0001',
            'https://www.competitiontribunal.gov.au/x/Application.pdf',
        ))

        assert url_gh is None
        assert not (tmp_path / 'MN-0001' / 'Application.pdf').exists()

    def test_off_domain_url_is_not_fetched(self, tmp_path, monkeypatch):
        monkeypatch.setattr(scrape_tribunal, 'MATTERS_DIR', tmp_path)
        tab = FakeTab('ok:' + base64.b64encode(b'x').decode())

        url_gh = asyncio.run(scrape_tribunal.download_document_via_browser(
            tab, 'MN-0001', 'https://example.com/doc.pdf'
        ))

        assert url_gh is None
        assert tab.expressions == []

    def test_existing_file_is_not_refetched(self, tmp_path, monkeypatch):
        monkeypatch.setattr(scrape_tribunal, 'MATTERS_DIR', tmp_path)
        matter_dir = tmp_path / 'MN-0001'
        matter_dir.mkdir(parents=True)
        (matter_dir / 'Application.pdf').write_bytes(b'original')
        tab = FakeTab('ok:' + base64.b64encode(b'replacement').decode())

        url_gh = asyncio.run(scrape_tribunal.download_document_via_browser(
            tab,
            'MN-0001',
            'https://www.competitiontribunal.gov.au/x/Application.pdf',
        ))

        assert url_gh == '/mergers/MN-0001/Application.pdf'
        assert tab.expressions == []
        assert (matter_dir / 'Application.pdf').read_bytes() == b'original'

    def test_non_string_result_returns_none(self, tmp_path, monkeypatch):
        # The JS deliberately returns a string, not an object: nodriver asks CDP
        # for deep serialization, which overrides returnByValue, so an object
        # would arrive as a RemoteObject tree and silently never download.
        monkeypatch.setattr(scrape_tribunal, 'MATTERS_DIR', tmp_path)
        tab = FakeTab(NotAString())

        url_gh = asyncio.run(scrape_tribunal.download_document_via_browser(
            tab,
            'MN-0001',
            'https://www.competitiontribunal.gov.au/x/Application.pdf',
        ))

        assert url_gh is None
        assert not (tmp_path / 'MN-0001' / 'Application.pdf').exists()

    def test_evaluate_raising_returns_none(self, tmp_path, monkeypatch):
        monkeypatch.setattr(scrape_tribunal, 'MATTERS_DIR', tmp_path)
        tab = FakeTab(error=RuntimeError('devtools connection lost'))

        url_gh = asyncio.run(scrape_tribunal.download_document_via_browser(
            tab,
            'MN-0001',
            'https://www.competitiontribunal.gov.au/x/Application.pdf',
        ))

        assert url_gh is None


class TestSummariseUrls:
    def test_uses_filenames_not_full_urls(self):
        summary = scrape_tribunal.summarise_urls([
            'https://www.competitiontribunal.gov.au/__data/assets/pdf_file/0008/601001/Documentary-Index.pdf',
        ])
        assert summary == 'Documentary-Index.pdf'

    def test_percent_encoding_is_decoded(self):
        summary = scrape_tribunal.summarise_urls([
            'https://www.competitiontribunal.gov.au/x/Notice%20of%20address.pdf',
        ])
        assert summary == 'Notice of address.pdf'

    def test_long_lists_are_truncated(self):
        urls = [f'https://www.competitiontribunal.gov.au/x/doc{i}.pdf' for i in range(8)]
        summary = scrape_tribunal.summarise_urls(urls, limit=3)
        assert summary == 'doc0.pdf, doc1.pdf, doc2.pdf, and 5 more'


class FakeBrowser:
    def stop(self):
        pass


class FakeProc:
    def terminate(self):
        pass


class TestScrapeMattersUnmirroredReporting:
    """The download loop must tell a failed mirror apart from an off-domain link
    that is never meant to be mirrored."""

    MATTER_URL = 'https://www.competitiontribunal.gov.au/m/1'

    MATTER_HTML = """
    <main>
      <table class="table-bordered">
        <tr><th>Date</th><th>Document</th></tr>
        <tr><td>1 July 2026</td>
            <td><a href="https://www.competitiontribunal.gov.au/x/Good.pdf">Good</a></td></tr>
        <tr><td>2 July 2026</td>
            <td><a href="https://www.competitiontribunal.gov.au/x/Blocked.pdf">Blocked</a></td></tr>
        <tr><td>3 July 2026</td>
            <td><a href="https://example.com/Elsewhere.pdf">Elsewhere</a></td></tr>
      </table>
    </main>
    """

    def _run(self, monkeypatch, warnings):
        monkeypatch.setattr(scrape_tribunal, 'uc', types.SimpleNamespace(
            start=lambda **kwargs: _async_value(FakeBrowser()),
        ))
        monkeypatch.setattr(scrape_tribunal, 'find_chrome', lambda: '/usr/bin/chrome')
        monkeypatch.setattr(scrape_tribunal, 'free_port', lambda: 9999)
        monkeypatch.setattr(scrape_tribunal, 'launch_chrome', lambda *a, **k: FakeProc())
        monkeypatch.setattr(scrape_tribunal, 'wait_for_devtools', lambda port: True)

        async def _fetch_page(browser, url):
            return FakeTab(), self.MATTER_HTML

        monkeypatch.setattr(scrape_tribunal, 'fetch_page', _fetch_page)

        async def _via_browser(tab, mid, url):
            # Only the first tribunal document mirrors successfully.
            if url.endswith('Good.pdf'):
                return f'/mergers/{mid}/Good.pdf'
            return None

        monkeypatch.setattr(scrape_tribunal, 'download_document_via_browser', _via_browser)
        # The requests fallback fails too (that is the 403 case).
        monkeypatch.setattr(scrape_tribunal, 'download_document', lambda *a, **k: None)
        monkeypatch.setattr(scrape_tribunal, 'gha_warning', warnings.append)

        targets = [('MN-0001', {'tribunal_url': self.MATTER_URL})]
        return asyncio.run(
            scrape_tribunal.scrape_matters(targets, do_download=True)
        )

    def test_only_tribunal_hosted_failures_are_reported(self, monkeypatch):
        warnings = []
        scraped, failed, unmirrored = self._run(monkeypatch, warnings)

        assert failed == []
        # The off-domain link is not a mirror failure — it is never mirrored.
        assert unmirrored == [
            ('MN-0001', 'https://www.competitiontribunal.gov.au/x/Blocked.pdf')
        ]

        docs = {d['description']: d for d in scraped[('MN-0001', self.MATTER_URL)]}
        assert docs['Good']['url_gh'] == '/mergers/MN-0001/Good.pdf'
        assert 'url_gh' not in docs['Blocked']
        assert 'url_gh' not in docs['Elsewhere']

    def test_a_warning_annotation_is_raised(self, monkeypatch):
        warnings = []
        self._run(monkeypatch, warnings)

        assert len(warnings) == 1
        assert 'MN-0001' in warnings[0]
        assert 'Blocked.pdf' in warnings[0]
        # The off-domain document must not be named in the warning.
        assert 'Elsewhere.pdf' not in warnings[0]

    def test_no_warning_when_downloads_are_skipped(self, monkeypatch):
        warnings = []
        monkeypatch.setattr(scrape_tribunal, 'uc', types.SimpleNamespace(
            start=lambda **kwargs: _async_value(FakeBrowser()),
        ))
        monkeypatch.setattr(scrape_tribunal, 'find_chrome', lambda: '/usr/bin/chrome')
        monkeypatch.setattr(scrape_tribunal, 'free_port', lambda: 9999)
        monkeypatch.setattr(scrape_tribunal, 'launch_chrome', lambda *a, **k: FakeProc())
        monkeypatch.setattr(scrape_tribunal, 'wait_for_devtools', lambda port: True)

        async def _fetch_page(browser, url):
            return FakeTab(), self.MATTER_HTML

        monkeypatch.setattr(scrape_tribunal, 'fetch_page', _fetch_page)
        monkeypatch.setattr(scrape_tribunal, 'gha_warning', warnings.append)

        targets = [('MN-0001', {'tribunal_url': self.MATTER_URL})]
        _, failed, unmirrored = asyncio.run(
            scrape_tribunal.scrape_matters(targets, do_download=False)
        )

        # --no-download / --dry-run skipped them deliberately; not a failure.
        assert failed == []
        assert unmirrored == []
        assert warnings == []


class TestClearChallengeByVisiting:
    """A fetch() can't display Cloudflare's challenge; a navigation can."""

    MATTER_URL = 'https://www.competitiontribunal.gov.au/m/1'
    DOC_URL = 'https://www.competitiontribunal.gov.au/x/Blocked.pdf'

    def _patch_fetch_page(self, monkeypatch, matter_html):
        visited = []
        monkeypatch.setattr(scrape_tribunal, 'fresh_page_url', lambda url: url)

        async def _fetch_page(browser, url):
            visited.append(url)
            if url == self.MATTER_URL:
                return FakeTab(), matter_html
            # A PDF navigation lands on Chrome's viewer, not a challenge.
            return FakeTab(), '<html><body></body></html>'

        monkeypatch.setattr(scrape_tribunal, 'fetch_page', _fetch_page)
        return visited

    def test_visits_the_document_then_returns_to_the_matter_page(self, monkeypatch):
        visited = self._patch_fetch_page(monkeypatch, '<main></main>')

        tab = asyncio.run(scrape_tribunal.clear_challenge_by_visiting(
            FakeBrowser(), self.DOC_URL, self.MATTER_URL
        ))

        assert visited == [self.DOC_URL, self.MATTER_URL]
        assert tab is not None

    def test_returns_none_when_the_matter_page_cannot_be_reloaded(self, monkeypatch):
        # html None means the challenge never cleared; the caller keeps its tab.
        self._patch_fetch_page(monkeypatch, None)

        tab = asyncio.run(scrape_tribunal.clear_challenge_by_visiting(
            FakeBrowser(), self.DOC_URL, self.MATTER_URL
        ))

        assert tab is None


class TestScrapeMattersChallengeRecovery:
    """A document refused once is retried after the challenge is cleared, and
    only counts as unmirrored if that fails too."""

    MATTER_URL = 'https://www.competitiontribunal.gov.au/m/1'
    MATTER_HTML = """
    <main>
      <table class="table-bordered">
        <tr><th>Date</th><th>Document</th></tr>
        <tr><td>1 July 2026</td>
            <td><a href="https://www.competitiontribunal.gov.au/x/Blocked.pdf">Blocked</a></td></tr>
      </table>
    </main>
    """

    def test_the_document_is_mirrored_after_a_visit_clears_the_challenge(
        self, monkeypatch
    ):
        warnings = []
        visited = []
        monkeypatch.setattr(scrape_tribunal, 'fresh_page_url', lambda url: url)
        monkeypatch.setattr(scrape_tribunal, 'uc', types.SimpleNamespace(
            start=lambda **kwargs: _async_value(FakeBrowser()),
        ))
        monkeypatch.setattr(scrape_tribunal, 'find_chrome', lambda: '/usr/bin/chrome')
        monkeypatch.setattr(scrape_tribunal, 'free_port', lambda: 9999)
        monkeypatch.setattr(scrape_tribunal, 'launch_chrome', lambda *a, **k: FakeProc())
        monkeypatch.setattr(scrape_tribunal, 'wait_for_devtools', lambda port: True)

        async def _fetch_page(browser, url):
            visited.append(url)
            if url == self.MATTER_URL:
                return FakeTab(), self.MATTER_HTML
            return FakeTab(), '<html><body></body></html>'

        monkeypatch.setattr(scrape_tribunal, 'fetch_page', _fetch_page)

        attempts = []

        async def _via_browser(tab, mid, url):
            attempts.append(url)
            # Refused the first time, served once the challenge has been cleared.
            return None if len(attempts) == 1 else f'/mergers/{mid}/Blocked.pdf'

        monkeypatch.setattr(scrape_tribunal, 'download_document_via_browser', _via_browser)
        monkeypatch.setattr(scrape_tribunal, 'download_document', lambda *a, **k: None)
        monkeypatch.setattr(scrape_tribunal, 'gha_warning', warnings.append)

        targets = [('MN-0001', {'tribunal_url': self.MATTER_URL})]
        scraped, failed, unmirrored = asyncio.run(
            scrape_tribunal.scrape_matters(targets, do_download=True)
        )

        assert failed == []
        assert unmirrored == []
        assert warnings == []
        assert scraped[('MN-0001', self.MATTER_URL)][0]['url_gh'] == '/mergers/MN-0001/Blocked.pdf'
        # The document itself was visited, then the matter page re-loaded.
        assert visited == [
            self.MATTER_URL,
            'https://www.competitiontribunal.gov.au/x/Blocked.pdf',
            self.MATTER_URL,
        ]


def _doc(date, description, url=None, **extra):
    doc = {
        'date': date,
        'filed_by': 'Australian Competition and Consumer Commission',
        'description': description,
        'confidentiality': 'Non-confidential',
        'url': url or f'https://www.competitiontribunal.gov.au/x/{description}.pdf',
    }
    doc.update(extra)
    return doc


class TestMergeDocuments:
    """The tribunal prunes its own filings table; the record must not follow it."""

    def test_scraped_documents_are_recorded_in_page_order(self):
        scraped = [_doc('2026-08-20', 'B'), _doc('2026-08-13', 'A')]
        merged = scrape_tribunal.merge_documents([], scraped)
        assert [d['description'] for d in merged] == ['B', 'A']

    def test_url_gh_is_carried_over(self):
        existing = [_doc('2026-08-13', 'A', url_gh='/mergers/MN-1/A.pdf')]
        merged = scrape_tribunal.merge_documents(existing, [_doc('2026-08-13', 'A')])
        assert merged[0]['url_gh'] == '/mergers/MN-1/A.pdf'

    def test_hand_added_comment_is_carried_over(self):
        existing = [_doc('2026-08-13', 'A', comment='re application under s100S')]
        merged = scrape_tribunal.merge_documents(existing, [_doc('2026-08-13', 'A')])
        assert merged[0]['comment'] == 're application under s100S'

    def test_document_deleted_from_the_page_is_kept_in_place(self):
        existing = [
            _doc('2026-08-20', 'B'),
            _doc('2026-08-14', 'Amended index'),
            _doc('2026-08-13', 'A'),
        ]
        scraped = [_doc('2026-08-24', 'C'), _doc('2026-08-20', 'B'), _doc('2026-08-13', 'A')]
        merged = scrape_tribunal.merge_documents(existing, scraped)
        assert [d['description'] for d in merged] == ['C', 'B', 'Amended index', 'A']

    def test_consecutive_deletions_keep_their_order(self):
        existing = [
            _doc('2026-08-20', 'B'),
            _doc('2026-08-16', 'gone 1'),
            _doc('2026-08-15', 'gone 2'),
            _doc('2026-08-13', 'A'),
        ]
        merged = scrape_tribunal.merge_documents(
            existing, [_doc('2026-08-20', 'B'), _doc('2026-08-13', 'A')]
        )
        assert [d['description'] for d in merged] == ['B', 'gone 1', 'gone 2', 'A']

    def test_deletion_with_nothing_surviving_after_it_lands_at_the_end(self):
        existing = [_doc('2026-08-20', 'B'), _doc('2026-07-28', 'oldest, gone')]
        merged = scrape_tribunal.merge_documents(existing, [_doc('2026-08-20', 'B')])
        assert [d['description'] for d in merged] == ['B', 'oldest, gone']

    def test_deletion_with_nothing_surviving_before_it_stays_at_the_front(self):
        existing = [_doc('2026-08-24', 'newest, gone'), _doc('2026-08-20', 'B')]
        merged = scrape_tribunal.merge_documents(existing, [_doc('2026-08-20', 'B')])
        assert [d['description'] for d in merged] == ['newest, gone', 'B']

    def test_whole_page_emptied_of_known_documents_keeps_them_all(self):
        existing = [_doc('2026-08-20', 'B'), _doc('2026-08-13', 'A')]
        merged = scrape_tribunal.merge_documents(existing, [_doc('2026-08-24', 'C')])
        assert [d['description'] for d in merged] == ['C', 'B', 'A']

    def test_republished_document_is_matched_by_url_not_description(self):
        existing = [_doc('2026-08-13', 'A', url_gh='/mergers/MN-1/A.pdf')]
        rescraped = _doc('2026-08-13', 'A (public version)')
        rescraped['url'] = existing[0]['url']
        merged = scrape_tribunal.merge_documents(existing, [rescraped])
        assert len(merged) == 1
        assert merged[0]['description'] == 'A (public version)'
        assert merged[0]['url_gh'] == '/mergers/MN-1/A.pdf'

    def test_link_less_rows_are_matched_on_their_text(self):
        row = {
            'date': '2026-08-13',
            'filed_by': 'Tribunal',
            'description': 'Directions hearing',
            'confidentiality': None,
            'url': None,
        }
        merged = scrape_tribunal.merge_documents([dict(row)], [dict(row)])
        assert len(merged) == 1

    def test_blank_cell_does_not_wipe_a_recorded_value(self):
        existing = [_doc('2026-08-13', 'A')]
        thinner = _doc('2026-08-13', 'A')
        thinner['filed_by'] = None
        merged = scrape_tribunal.merge_documents(existing, [thinner])
        assert merged[0]['filed_by'] == 'Australian Competition and Consumer Commission'

    def test_section_follows_the_page(self):
        existing = [_doc('2026-08-13', 'A', section='Submissions by interested party')]
        merged = scrape_tribunal.merge_documents(existing, [_doc('2026-08-13', 'A')])
        assert 'section' not in merged[0]

    def test_unchanged_page_leaves_the_record_untouched(self):
        existing = [_doc('2026-08-13', 'A', url_gh='/mergers/MN-1/A.pdf')]
        merged = scrape_tribunal.merge_documents(existing, [_doc('2026-08-13', 'A')])
        assert merged == existing


class TestDroppedDocuments:
    def test_lists_only_what_the_page_no_longer_carries(self):
        existing = [_doc('2026-08-20', 'B'), _doc('2026-08-14', 'gone')]
        dropped = scrape_tribunal.dropped_documents(existing, [_doc('2026-08-20', 'B')])
        assert [d['description'] for d in dropped] == ['gone']

    def test_empty_when_nothing_was_removed(self):
        existing = [_doc('2026-08-20', 'B')]
        assert scrape_tribunal.dropped_documents(existing, existing) == []
        assert scrape_tribunal.dropped_documents(None, []) == []


class FakeChallengeTab:
    """Stands in for a nodriver Tab on a Cloudflare challenge page.

    ``find`` records every text it was searched for. It answers with a
    clickable element only for the texts in ``matches``; anything else *hangs*,
    the way a real find() does on a challenge page carrying a cross-origin
    Turnstile iframe (its own ``timeout=`` is only consulted between whole
    search iterations, so it does not bound the call).
    """

    class _Element:
        def __init__(self):
            self.clicked = False

        async def mouse_click(self):
            self.clicked = True

    def __init__(self, matches=()):
        self.matches = set(matches)
        self.searched_for = []
        self.element = self._Element()

    async def find(self, text, best_match=True, timeout=10):
        self.searched_for.append(text)
        if text in self.matches:
            return self.element
        await asyncio.sleep(3600)   # never returns on its own


class TestTryClickTurnstile:
    """The checkbox search is best-effort and runs inside fetch_page's wait
    loop, so a miss has to be cheap. Run 35188870193 spent 60 of its 77 scraper
    seconds here, searching three phrasings of the same substring."""

    @pytest.fixture(autouse=True)
    def _fast_timeout(self, monkeypatch):
        """Keep the ceiling this class is about out of the suite's runtime: a
        deliberate miss below would otherwise wait the real 5s."""
        monkeypatch.setattr(
            scrape_tribunal, 'TURNSTILE_FIND_TIMEOUT_SECONDS', 0.05
        )

    def test_clicks_the_checkbox_and_searches_once(self):
        tab = FakeChallengeTab(matches={'human'})

        assert asyncio.run(scrape_tribunal.try_click_turnstile(tab)) is True
        assert tab.element.clicked
        assert tab.searched_for == ['human']

    def test_longer_phrasings_are_not_searched_for(self):
        """DOM.performSearch matches substrings, so 'human' already covers
        'Verify you are human' — searching those too could only repeat a search
        that had just missed, at the cost of a full timeout each."""
        tab = FakeChallengeTab(matches={'challenges.cloudflare.com'})

        assert asyncio.run(scrape_tribunal.try_click_turnstile(tab)) is True
        assert 'Verify you are human' not in tab.searched_for
        assert 'Verify you are a human' not in tab.searched_for

    def test_a_miss_is_bounded_by_the_turnstile_timeout(self, monkeypatch):
        """A find() that matches nothing must be cut off by the tight
        Turnstile ceiling, not left to run to CDP_CALL_TIMEOUT_SECONDS."""
        monkeypatch.setattr(scrape_tribunal, 'CDP_CALL_TIMEOUT_SECONDS', 3600)
        tab = FakeChallengeTab()   # nothing matches; every find hangs

        async def run():
            started = asyncio.get_running_loop().time()
            clicked = await scrape_tribunal.try_click_turnstile(tab)
            return clicked, asyncio.get_running_loop().time() - started

        clicked, elapsed = asyncio.run(run())

        assert clicked is False
        # Two searches (the text, then the iframe), each capped.
        assert elapsed < 1


class TestScrapeSeveralMattersPerMerger:
    """A merger with two tribunal matters scrapes both pages, and each page's
    documents land on its own record."""

    ACT3 = 'https://www.competitiontribunal.gov.au/current-matters/act-3-of-2026'
    ACT4 = 'https://www.competitiontribunal.gov.au/current-matters/act-4-of-2026'

    def _run(self, tmp_path, monkeypatch, entry, scraped):
        path = tmp_path / 'tribunal_appeals.json'
        path.write_text(json.dumps({'_comment': 'x', 'MN-0001': entry}))
        monkeypatch.setattr(scrape_tribunal, 'TRIBUNAL_APPEALS_JSON', path)
        monkeypatch.setattr(scrape_tribunal, 'uc', types.SimpleNamespace(
            loop=asyncio.new_event_loop,
        ))
        seen = []

        async def _scrape_matters(targets, do_download):
            seen.extend((mid, rec['tribunal_url']) for mid, rec in targets)
            return {('MN-0001', url): docs for url, docs in scraped.items()}, [], []

        monkeypatch.setattr(scrape_tribunal, 'scrape_matters', _scrape_matters)
        assert scrape_tribunal.scrape(None, dry_run=False) == 0
        return seen, json.loads(path.read_text())

    def test_documents_go_to_their_own_matter(self, tmp_path, monkeypatch):
        entry = [
            {'tribunal_number': 'ACT 3 of 2026', 'tribunal_url': self.ACT3, 'documents': []},
            {'tribunal_number': 'ACT 4 of 2026', 'tribunal_url': self.ACT4, 'documents': []},
        ]
        seen, written = self._run(tmp_path, monkeypatch, entry, {
            self.ACT3: [_doc('2026-10-01', 'IAG application')],
            self.ACT4: [_doc('2026-10-05', 'RACWA application')],
        })

        assert seen == [('MN-0001', self.ACT3), ('MN-0001', self.ACT4)]
        act3, act4 = written['MN-0001']
        assert [d['description'] for d in act3['documents']] == ['IAG application']
        assert [d['description'] for d in act4['documents']] == ['RACWA application']
        assert written['_comment'] == 'x'

    def test_a_bare_record_keeps_its_shape(self, tmp_path, monkeypatch):
        entry = {'tribunal_number': 'ACT 1 of 2026', 'tribunal_url': self.ACT3, 'documents': []}
        _, written = self._run(tmp_path, monkeypatch, entry, {
            self.ACT3: [_doc('2026-07-15', 'Application')],
        })
        assert [d['description'] for d in written['MN-0001']['documents']] == ['Application']

    def test_a_matter_whose_page_failed_is_left_alone(self, tmp_path, monkeypatch):
        held = [_doc('2026-10-05', 'RACWA application')]
        entry = [
            {'tribunal_number': 'ACT 3 of 2026', 'tribunal_url': self.ACT3, 'documents': []},
            {'tribunal_number': 'ACT 4 of 2026', 'tribunal_url': self.ACT4, 'documents': held},
        ]
        _, written = self._run(tmp_path, monkeypatch, entry, {
            self.ACT3: [_doc('2026-10-01', 'IAG application')],
        })
        assert written['MN-0001'][1]['documents'] == held


class TestConcludedMatters:
    """A concluded matter is skipped once its documents are all mirrored and
    the grace period after concluded_date has run."""

    URL = 'https://www.competitiontribunal.gov.au/current-matters/act-1-of-2026'
    TODAY = __import__('datetime').date(2026, 11, 4)

    def _record(self, **extra):
        record = {
            'tribunal_number': 'ACT 1 of 2026',
            'tribunal_url': self.URL,
            'status': 'concluded',
            'concluded_date': '2026-09-01',
            'documents': [_doc('2026-07-15', 'Application', url=f'{self.URL}/a.pdf',
                               url_gh='/mergers/MN-0001/a.pdf')],
        }
        record.update(extra)
        return record

    def test_concluded_and_mirrored_is_settled(self):
        assert scrape_tribunal.is_settled(self._record(), today=self.TODAY)

    def test_current_is_not_settled(self):
        assert not scrape_tribunal.is_settled(self._record(status='current'), today=self.TODAY)

    def test_no_status_reads_as_current(self):
        record = self._record()
        del record['status']
        assert not scrape_tribunal.is_settled(record, today=self.TODAY)

    def test_within_grace_period_is_not_settled(self):
        assert not scrape_tribunal.is_settled(
            self._record(concluded_date='2026-10-20'), today=self.TODAY
        )

    def test_grace_period_boundary(self):
        record = self._record(concluded_date='2026-09-20')   # 45 days before TODAY
        assert not scrape_tribunal.is_settled(record, today=self.TODAY)
        record['concluded_date'] = '2026-09-19'
        assert scrape_tribunal.is_settled(record, today=self.TODAY)

    def test_no_concluded_date_has_no_grace(self):
        assert scrape_tribunal.is_settled(self._record(concluded_date=None), today=self.TODAY)

    def test_only_a_summary_is_never_settled(self):
        record = self._record(concluded_date='2026-01-10')
        ruling = {'date': '2025-12-01', 'filed_by': '-', 'description': 'Determination'}
        summary = {'date': '2026-01-10', 'filed_by': '-', 'description': 'Summary of Determination'}
        party = {'date': '2026-01-20', 'filed_by': 'Coles', 'description': 'Submissions on reasons'}
        record['documents'] = [party, summary, ruling]
        assert not scrape_tribunal.is_settled(record, today=self.TODAY)
        record['documents'].append(
            {'date': '2026-03-01', 'filed_by': None, 'description': 'Reasons for Determination'})
        assert scrape_tribunal.is_settled(record, today=self.TODAY)

    def test_unmirrored_document_is_not_settled(self):
        record = self._record()
        record['documents'].append(_doc('2026-08-01', 'Reasons', url=f'{self.URL}/r.pdf'))
        assert scrape_tribunal.unmirrored_documents(record) == [f'{self.URL}/r.pdf']
        assert not scrape_tribunal.is_settled(record, today=self.TODAY)

    def _run(self, tmp_path, monkeypatch, merger_ids=None, **kwargs):
        path = tmp_path / 'tribunal_appeals.json'
        path.write_text(json.dumps({'MN-0001': [self._record()]}))
        monkeypatch.setattr(scrape_tribunal, 'TRIBUNAL_APPEALS_JSON', path)
        monkeypatch.setattr(scrape_tribunal, 'uc', types.SimpleNamespace(loop=asyncio.new_event_loop))
        seen = []

        async def _scrape_matters(targets, do_download):
            seen.extend(mid for mid, _ in targets)
            return {}, [], []

        monkeypatch.setattr(scrape_tribunal, 'scrape_matters', _scrape_matters)
        assert scrape_tribunal.scrape(merger_ids, dry_run=True, **kwargs) == 0
        return seen

    def test_scheduled_run_skips_settled_matter(self, tmp_path, monkeypatch):
        assert self._run(tmp_path, monkeypatch) == []

    def test_named_merger_is_scraped(self, tmp_path, monkeypatch):
        assert self._run(tmp_path, monkeypatch, ['MN-0001']) == ['MN-0001']

    def test_include_concluded(self, tmp_path, monkeypatch):
        assert self._run(tmp_path, monkeypatch, include_concluded=True) == ['MN-0001']


class TestMatterNaming:
    def test_label_names_the_matter(self):
        assert scrape_tribunal.matter_label(
            'MN-65005', {'tribunal_number': 'ACT 3 of 2026'}
        ) == 'MN-65005 (ACT 3 of 2026)'
        assert scrape_tribunal.matter_label('MN-65005', {}) == 'MN-65005'

    def test_snapshot_name_is_unique_per_matter(self):
        assert scrape_tribunal.snapshot_name(
            'MN-65005', 'https://www.competitiontribunal.gov.au/current-matters/act-4-of-2026'
        ) == 'MN-65005-act-4-of-2026'


# The Directions in ACT 1 of 2026 as the matter page links them: a wrapper
# around [2026] ACompT 2 on the Federal Court's judgments site.
DECISION_URL = (
    'https://www.competitiontribunal.gov.au/decisions/tribunal-decisions'
    '?sq_content_src=%2BdXJsPWh0dHBzJTNBJTJGJTJGd3d3Lmp1ZGdtZW50cy5mZWRjb3Vy'
    'dC5nb3YuYXUlMkZqdWRnbWVudHMlMkZKdWRnbWVudHMlMkZ0cmlidW5hbHMlMkZhY29tcHQl'
    'MkYyMDI2JTJGMjAyNmFjb21wdDAwMDImYWxsPTE%3D'
)
JUDGMENT_URL = (
    'https://www.judgments.fedcourt.gov.au/judgments/Judgments/tribunals/'
    'acompt/2026/2026acompt0002'
)


def _wrapper(target: str) -> str:
    """A tribunal-decisions wrapper URL around ``target``."""
    from urllib.parse import quote
    payload = base64.b64encode(f'url={quote(target, safe="")}&all=1'.encode()).decode()
    return (
        'https://www.competitiontribunal.gov.au/decisions/tribunal-decisions'
        '?sq_content_src=' + quote('+' + payload, safe='')
    )


class TestJudgmentPageUrl:
    def test_decodes_the_wrapped_judgment(self):
        assert scrape_tribunal.judgment_page_url(DECISION_URL) == JUDGMENT_URL

    def test_round_trips_any_federal_court_url(self):
        target = 'https://www.judgments.fedcourt.gov.au/judgments/Judgments/x/y'
        assert scrape_tribunal.judgment_page_url(_wrapper(target)) == target

    def test_ordinary_documents_are_not_decisions(self):
        assert scrape_tribunal.judgment_page_url(
            'https://www.competitiontribunal.gov.au/__data/assets/pdf_file/0007/1/A.pdf'
        ) is None

    def test_a_wrapper_of_anywhere_else_is_refused(self):
        # SSRF guard: only the Federal Court is followed.
        assert scrape_tribunal.judgment_page_url(_wrapper('https://example.com/x')) is None
        assert scrape_tribunal.judgment_page_url(
            _wrapper('https://fedcourt.gov.au.example.com/x')
        ) is None
        assert scrape_tribunal.judgment_page_url(
            _wrapper('http://www.fedcourt.gov.au/x')
        ) is None

    def test_a_wrapper_hosted_off_the_tribunal_is_refused(self):
        assert scrape_tribunal.judgment_page_url(
            DECISION_URL.replace('www.competitiontribunal.gov.au', 'example.com')
        ) is None

    def test_garbage_payload(self):
        assert scrape_tribunal.judgment_page_url(
            'https://www.competitiontribunal.gov.au/decisions/tribunal-decisions'
            '?sq_content_src=%2B!!!'
        ) is None


class TestJudgmentFileLink:
    PAGE = f"""
    <html><body>
      <a href="https://www.fedcourt.gov.au/">Home</a>
      <a href="{JUDGMENT_URL}/2026acompt0002.pdf">PDF version</a>
      <a href="{JUDGMENT_URL}/2026acompt0002">Original Word Document (78.8 KB)</a>
      <a href="https://www.judgments.fedcourt.gov.au/judgments/Judgments/other/x">Original Word Document</a>
    </body></html>
    """

    def test_prefers_the_word_document_under_the_judgment(self):
        assert scrape_tribunal.judgment_file_link(self.PAGE, JUDGMENT_URL) == (
            f'{JUDGMENT_URL}/2026acompt0002'
        )

    def test_falls_back_to_another_rendering(self):
        page = f'<a href="{JUDGMENT_URL}/2026acompt0002.pdf">PDF version</a>'
        assert scrape_tribunal.judgment_file_link(page, JUDGMENT_URL) == (
            f'{JUDGMENT_URL}/2026acompt0002.pdf'
        )

    def test_none_while_the_page_is_still_rendering(self):
        assert scrape_tribunal.judgment_file_link('<html><head></head></html>', JUDGMENT_URL) is None


class TestJudgmentFilename:
    FILE_STORE = (
        'https://www.fedcourt.gov.au/file-store/Judgments/Tribunals/'
        'Australian%20Competition%20Tribunal/2026/2026ACOMPT0002/2026ACOMPT0002.docx'
    )

    def test_uses_the_file_store_name(self):
        assert scrape_tribunal.judgment_filename(self.FILE_STORE, b'PK\x03\x04') == (
            '2026ACOMPT0002.docx'
        )

    def test_sniffs_an_extension_the_url_lacks(self):
        assert scrape_tribunal.judgment_filename(
            f'{JUDGMENT_URL}/2026acompt0002', b'PK\x03\x04rest'
        ) == '2026acompt0002.docx'
        assert scrape_tribunal.judgment_filename(
            f'{JUDGMENT_URL}/2026acompt0002', b'%PDF-1.7'
        ) == '2026acompt0002.pdf'

    def test_an_html_page_is_not_a_judgment(self):
        assert scrape_tribunal.judgment_filename(
            f'{JUDGMENT_URL}/2026acompt0002', b'<!DOCTYPE html>'
        ) is None


class TestExistingMirror:
    def test_found_as_served_or_as_its_docx_source(self, tmp_path, monkeypatch):
        monkeypatch.setattr(scrape_tribunal, 'MATTERS_DIR', tmp_path)
        url_gh = '/mergers/MN-0001/2026ACOMPT0002.pdf'
        assert scrape_tribunal.existing_mirror('MN-0001', url_gh) is None

        (tmp_path / 'MN-0001').mkdir()
        (tmp_path / 'MN-0001' / '2026ACOMPT0002.docx').write_bytes(b'PK')
        assert scrape_tribunal.existing_mirror('MN-0001', url_gh) == url_gh

    def test_nothing_on_file(self):
        assert scrape_tribunal.existing_mirror('MN-0001', None) is None


class TestScrapeMattersFollowsDecisions:
    """A decision wrapper is followed to its judgment, not fetched as a file."""

    MATTER_URL = 'https://www.competitiontribunal.gov.au/m/1'

    MATTER_HTML = f"""
    <main>
      <table class="table-bordered">
        <tr><th>Date</th><th>Document</th></tr>
        <tr><td>1 July 2026</td>
            <td><a href="https://www.competitiontribunal.gov.au/x/Good.pdf">Good</a></td></tr>
        <tr><td>2 July 2026</td>
            <td><a href="{DECISION_URL.replace('&', '&amp;')}">Directions</a></td></tr>
      </table>
    </main>
    """

    def _run(self, monkeypatch, record, judgment_result, matters=1):
        monkeypatch.setattr(scrape_tribunal, 'uc', types.SimpleNamespace(
            start=lambda **kwargs: _async_value(FakeBrowser()),
        ))
        monkeypatch.setattr(scrape_tribunal, 'find_chrome', lambda: '/usr/bin/chrome')
        monkeypatch.setattr(scrape_tribunal, 'free_port', lambda: 9999)
        monkeypatch.setattr(scrape_tribunal, 'launch_chrome', lambda *a, **k: FakeProc())
        monkeypatch.setattr(scrape_tribunal, 'wait_for_devtools', lambda port: True)
        monkeypatch.setattr(scrape_tribunal, 'gha_warning', lambda message: None)

        async def _fetch_page(browser, url):
            return FakeTab(), self.MATTER_HTML

        monkeypatch.setattr(scrape_tribunal, 'fetch_page', _fetch_page)

        fetched = []

        async def _via_browser(tab, mid, url):
            fetched.append(url)
            return f'/mergers/{mid}/Good.pdf'

        monkeypatch.setattr(scrape_tribunal, 'download_document_via_browser', _via_browser)
        monkeypatch.setattr(scrape_tribunal, 'download_document', lambda *a, **k: None)

        followed = []

        async def _judgment(browser, mid, url):
            followed.append(url)
            return judgment_result

        monkeypatch.setattr(scrape_tribunal, 'download_judgment', _judgment)

        targets = [
            ('MN-0001', dict(record, tribunal_url=f'{self.MATTER_URL}/{i}'))
            for i in range(matters)
        ]
        scraped, _, unmirrored = asyncio.run(
            scrape_tribunal.scrape_matters(targets, do_download=True)
        )
        docs = {
            d['description']: d
            for d in scraped[('MN-0001', f'{self.MATTER_URL}/0')]
        }
        return docs, unmirrored, fetched, followed

    def test_the_decision_is_followed_and_mirrored(self, monkeypatch):
        docs, unmirrored, fetched, followed = self._run(
            monkeypatch, {}, '/mergers/MN-0001/2026ACOMPT0002.pdf'
        )
        assert followed == [DECISION_URL]
        assert DECISION_URL not in fetched
        assert docs['Directions']['url_gh'] == '/mergers/MN-0001/2026ACOMPT0002.pdf'
        assert unmirrored == []

    def test_a_decision_shared_by_two_matters_is_followed_once(self, monkeypatch):
        _, _, _, followed = self._run(
            monkeypatch, {}, '/mergers/MN-0001/2026ACOMPT0002.pdf', matters=2
        )
        assert followed == [DECISION_URL]

    def test_a_decision_mirrored_earlier_is_not_followed_again(self, tmp_path, monkeypatch):
        monkeypatch.setattr(scrape_tribunal, 'MATTERS_DIR', tmp_path)
        (tmp_path / 'MN-0001').mkdir()
        (tmp_path / 'MN-0001' / '2026ACOMPT0002.docx').write_bytes(b'PK')
        record = {'documents': [
            {'url': DECISION_URL, 'url_gh': '/mergers/MN-0001/2026ACOMPT0002.pdf'},
        ]}
        docs, _, _, followed = self._run(monkeypatch, record, None)
        assert followed == []
        assert docs['Directions']['url_gh'] == '/mergers/MN-0001/2026ACOMPT0002.pdf'

    def test_a_decision_that_cannot_be_followed_is_reported(self, monkeypatch):
        docs, unmirrored, _, _ = self._run(monkeypatch, {}, None)
        assert 'url_gh' not in docs['Directions']
        assert unmirrored == [('MN-0001', DECISION_URL)]


class TestFollowRedirects:
    def test_follows_the_chain(self):
        hops = {'a': 'b', 'b': 'c'}
        assert scrape_tribunal.follow_redirects('a', hops) == 'c'

    def test_no_redirect(self):
        assert scrape_tribunal.follow_redirects('a', {}) == 'a'

    def test_a_loop_terminates(self):
        assert scrape_tribunal.follow_redirects('a', {'a': 'b', 'b': 'a'}) == 'b'


class TestOffDomainSettlement:
    def test_off_domain_link_does_not_block_settlement(self):
        from datetime import date

        record = {
            'status': 'concluded',
            'concluded_date': '2026-01-01',
            'documents': [
                {
                    'url': 'https://www.fedcourt.gov.au/file-store/Competition-Tribunal/bundle.pdf',
                    'description': 'Joint document bundle of authorities',
                },
            ],
        }
        assert scrape_tribunal.unmirrored_documents(record) == []
        assert scrape_tribunal.is_settled(record, today=date(2026, 6, 1)) is True

    def test_mirrorable_tribunal_and_judgment_links_still_block_settlement(self):
        record = {
            'status': 'concluded',
            'concluded_date': '2026-01-01',
            'documents': [
                {'url': 'https://www.competitiontribunal.gov.au/__data/assets/pdf_file/0001/1/doc.pdf'},
                {'url': DECISION_URL},
            ],
        }
        assert len(scrape_tribunal.unmirrored_documents(record)) == 2



class TestAtomicDownload:
    """Whatever goes wrong, nothing is left where the next run would take it
    for a finished download."""

    URL = 'https://www.competitiontribunal.gov.au/__data/assets/pdf_file/0001/1/doc.pdf'

    class DroppedConnection(Exception):
        pass

    def _serve(self, monkeypatch, tmp_path, chunks):
        """Have requests.get answer with ``chunks``; an exception is raised."""
        def _iter_content(chunk_size):
            for chunk in chunks:
                if isinstance(chunk, Exception):
                    raise chunk
                yield chunk

        class _Response:
            """Enough of requests.Response, including its context manager
            (download_document closes the stream on every exit path)."""
            closed = False

            def raise_for_status(self):
                pass

            iter_content = staticmethod(_iter_content)

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                self.closed = True

        response = _Response()
        self.response = response
        monkeypatch.setattr(scrape_tribunal, 'MATTERS_DIR', tmp_path)
        # The whole module, not just its get(): other suites leave a MagicMock
        # in sys.modules['requests'], whose RequestException can't be caught.
        monkeypatch.setattr(scrape_tribunal, 'requests', types.SimpleNamespace(
            get=lambda *args, **kwargs: response,
            RequestException=self.DroppedConnection,
        ))

    def _files(self, tmp_path):
        return [p.name for p in tmp_path.rglob('*') if p.is_file()]

    def test_a_complete_download_is_saved_whole(self, tmp_path, monkeypatch):
        self._serve(monkeypatch, tmp_path, [b'%PDF-1.7 ', b'body'])
        assert scrape_tribunal.download_document('MN-0001', self.URL) == '/mergers/MN-0001/doc.pdf'
        assert (tmp_path / 'MN-0001' / 'doc.pdf').read_bytes() == b'%PDF-1.7 body'
        assert self._files(tmp_path) == ['doc.pdf']
        assert self.response.closed

    def test_empty_keepalive_chunks_before_the_body_are_skipped(self, tmp_path, monkeypatch):
        self._serve(monkeypatch, tmp_path, [b'', b'%PDF-1.7 ', b'body'])
        assert scrape_tribunal.download_document('MN-0001', self.URL) == '/mergers/MN-0001/doc.pdf'
        assert (tmp_path / 'MN-0001' / 'doc.pdf').read_bytes() == b'%PDF-1.7 body'

    def test_a_connection_dropped_mid_stream_leaves_nothing(self, tmp_path, monkeypatch):
        self._serve(monkeypatch, tmp_path, [b'%PDF-1.7 ', self.DroppedConnection()])
        assert scrape_tribunal.download_document('MN-0001', self.URL) is None
        assert self._files(tmp_path) == []

    def test_an_empty_response_is_not_saved(self, tmp_path, monkeypatch):
        self._serve(monkeypatch, tmp_path, [])
        assert scrape_tribunal.download_document('MN-0001', self.URL) is None
        assert self._files(tmp_path) == []

    def test_the_longest_filename_allowed_is_saved(self, tmp_path, monkeypatch):
        name = 'a' * 251 + '.pdf'
        assert scrape_tribunal.is_safe_filename(name)
        self._serve(monkeypatch, tmp_path, [b'%PDF-1.7'])
        url = f'https://www.competitiontribunal.gov.au/x/{name}'
        assert scrape_tribunal.download_document('MN-0001', url) == f'/mergers/MN-0001/{name}'

    def test_a_browser_download_that_cannot_be_written_leaves_nothing(self, tmp_path, monkeypatch):
        async def _fetch(tab, url):
            return b'%PDF-1.7'

        def _disk_full(self, target):
            raise OSError('No space left on device')

        monkeypatch.setattr(scrape_tribunal, 'MATTERS_DIR', tmp_path)
        monkeypatch.setattr(scrape_tribunal, '_browser_fetch_with_retries', _fetch)
        monkeypatch.setattr(type(tmp_path), 'replace', _disk_full)
        assert asyncio.run(
            scrape_tribunal.download_document_via_browser(None, 'MN-0001', self.URL)
        ) is None
        assert self._files(tmp_path) == []


def test_clearing_a_challenge_refreshes_the_fallback_cookies(monkeypatch):
    """Each matter's requests fallback uses the cookies of its own clearance,
    not those read for an earlier matter."""
    monkeypatch.setattr(scrape_tribunal, 'fresh_page_url', lambda url: url)
    monkeypatch.setattr(scrape_tribunal, 'uc', types.SimpleNamespace(
        start=lambda **kwargs: _async_value(FakeBrowser()),
    ))
    monkeypatch.setattr(scrape_tribunal, 'find_chrome', lambda: '/usr/bin/chrome')
    monkeypatch.setattr(scrape_tribunal, 'free_port', lambda: 9999)
    monkeypatch.setattr(scrape_tribunal, 'launch_chrome', lambda *a, **k: FakeProc())
    monkeypatch.setattr(scrape_tribunal, 'wait_for_devtools', lambda port: True)
    monkeypatch.setattr(scrape_tribunal, 'gha_warning', lambda message: None)

    async def _fetch_page(browser, url):
        return FakeTab(), TestScrapeMattersChallengeRecovery.MATTER_HTML

    clearances = []

    async def _clear(browser, doc_url, matter_url):
        clearances.append(matter_url)
        return FakeTab()

    async def _headers(browser, tab):
        return {'Cookie': f'cf_clearance={len(clearances)}'}

    sent = []
    monkeypatch.setattr(scrape_tribunal, 'fetch_page', _fetch_page)
    monkeypatch.setattr(scrape_tribunal, 'clear_challenge_by_visiting', _clear)
    monkeypatch.setattr(scrape_tribunal, 'browser_session_headers', _headers)
    monkeypatch.setattr(
        scrape_tribunal, 'download_document_via_browser',
        lambda tab, mid, url: _async_value(None),
    )
    monkeypatch.setattr(
        scrape_tribunal, 'download_document',
        lambda mid, url, headers: sent.append(headers['Cookie']),
    )

    base = 'https://www.competitiontribunal.gov.au/m/'
    targets = [('MN-0001', {'tribunal_url': base + '1'}), ('MN-0002', {'tribunal_url': base + '2'})]
    asyncio.run(scrape_tribunal.scrape_matters(targets, do_download=True))

    assert sent == ['cf_clearance=1', 'cf_clearance=2']
