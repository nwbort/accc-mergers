#!/usr/bin/env python3
"""Scrape Australian Competition Tribunal matter pages into tribunal_appeals.json.

Background
----------
When an ACCC merger decision is taken to the Australian Competition Tribunal,
the tribunal publishes a matter page listing the documents filed in the
review. ``data/processed/tribunal_appeals.json`` holds, per merger (keyed by
ACCC merger_id), a list of hand-maintained records — one per tribunal matter,
since each applicant can lodge its own (both parties to MN-65005 did) — with
the tribunal number, URL, appeal type, appellant, status and a ``documents[]``
list that is folded into the merger's event timeline (see
``static_data.enrichment.link_tribunal_appeals``).

Until now the ``documents[]`` list was maintained by hand. This script fills
it in from the live tribunal pages. The "list of pages to scrape" is simply the
set of records in tribunal_appeals.json that carry a ``tribunal_url`` — that
file is the manual list, maintained by hand when a new matter is added. Each
matter page's documents go to its own record, never to a sibling matter's.
A matter marked ``concluded`` is skipped once every document on it is mirrored
and :data:`CONCLUDED_GRACE_DAYS` have passed since its ``concluded_date``,
unless only a summary of the decision has been published (:func:`is_settled`); name its merger_id, or pass ``--include-concluded``, to
scrape it anyway.

Getting past Cloudflare — a real browser, in CI
-----------------------------------------------
The tribunal site sits behind Cloudflare's "managed challenge": a plain curl
or ``requests.get()`` only ever sees the "Just a moment..." interstitial,
because the challenge requires a real browser to run JavaScript (and sometimes
click a Turnstile checkbox). That is why the old curl-based scraper could not
run from GitHub Actions at all.

This version drives a real Chrome via `nodriver <https://github.com/ultrafunkamsterdam/nodriver>`_,
waits for the challenge to clear, then parses the filings table(s). Because a
genuine (headful, under Xvfb) browser solves the challenge, this runs
unattended in CI — see ``.github/workflows/scrape-tribunal.yml``. We launch
Chrome ourselves with a remote-debugging port and wait until the DevTools
endpoint is actually ready before attaching nodriver (nodriver's own launcher
only waits ~2.5s, which loses a race against Chrome's cold start on CI runners).

The browser is launched once and reused across every matter page in one run,
so the Cloudflare cookies obtained solving the first challenge carry over to
the rest.

Linked documents are downloaded *by the browser itself*, via a ``fetch()``
evaluated in the matter page's own context (``download_document_via_browser``).
Handing the browser's cookies and User-Agent to ``requests`` is not enough:
Cloudflare ties the clearance to the client that earned it, down to its TLS
fingerprint, so a Python-side fetch carrying those cookies is still answered
with 403. That requests-based path survives only as a fallback.

Cloudflare judges each request on its own, and now and then it decides to
challenge one of those document fetches. A subresource request has nowhere to
display a challenge, so it is refused with a 403 (``cf-mitigated: challenge``)
that no amount of cookie-passing can satisfy — which is how a single document
ended up recorded but unmirrored while the seventeen alongside it downloaded
fine. Two things answer that: the fetch is retried a few seconds apart
(Cloudflare usually waves the next one through), and if it is still refused the
scraper *navigates* to the document, because a top-level request can be
challenged and cleared, and then comes back and fetches it again.

Page format
-----------
Each matter page contains one or more document tables:

  * the **first** table is the main set of documents and is not preceded by a
    heading; and
  * any **later** tables are each preceded by an ``<h3>`` naming the group
    (e.g. "Submissions by interested party"). That heading is stored on each of
    that table's documents as ``section``.

Columns are matched by header text (date / document / filed by / confidential),
so column order can vary. The document link is taken from the ``<a>`` in the row.

Each linked document is also downloaded into ``data/raw/matters/{merger_id}/``
(the same tree the ACCC scraper uses) and its local serve path recorded as
``url_gh`` (``/mergers/{merger_id}/{file}``), so tribunal filings are mirrored
and served exactly like ACCC attachments. Files already present are not
re-downloaded; off-domain links are kept but not mirrored.

The tribunal's own decisions (directions, determinations) are the exception:
they link to a ``/decisions/tribunal-decisions?sq_content_src=...`` page that
wraps a Federal Court judgment, not to a file. Those are followed to the
judgment's "Original Word Document" on the Federal Court's site and the DOCX is
mirrored instead (``download_judgment``); the pipeline's DOCX→PDF step then
converts it like any ACCC attachment.

Usage
-----
Normally this runs from CI on a schedule (the "Scrape Tribunal" workflow), but
it works anywhere a Chrome/Chromium binary is available::

  pip install -r scripts/requirements-tribunal.txt   # nodriver, requests, bs4, lxml
  python -m scripts.scrape.scrape_tribunal                 # scrape + download every matter with a tribunal_url
  python -m scripts.scrape.scrape_tribunal MN-01068 ...    # scrape only these merger_ids' matters (even if concluded)
  python -m scripts.scrape.scrape_tribunal --include-concluded  # concluded matters too
  python -m scripts.scrape.scrape_tribunal --no-download   # record metadata only, skip file downloads
  python -m scripts.scrape.scrape_tribunal --dry-run       # parse and report, don't write or download
  git add data/processed/tribunal_appeals.json data/raw/matters
  git commit -m "Update scraped tribunal data" && git push

On a headless machine (a CI runner) run it under an X server so Chrome runs
headful, which is far less likely to be flagged than headless::

  xvfb-run -a python -m scripts.scrape.scrape_tribunal

The merge is additive. Existing ``url_gh`` local-mirror paths are preserved
across a re-scrape (matched by document URL), and so is any document the
tribunal has since removed from its table — it keeps its place in the list
relative to the filings around it. The tribunal does prune its own tables (a
superseded documentary index, say), but those filings remain part of the
matter's history, are still mirrored under ``data/raw/matters/`` and are still
rendered as merger timeline events, so dropping them would silently erase
events from the site. Removals are reported on each run; to drop a document for
good, delete it from ``tribunal_appeals.json`` by hand.

If a page yields no rows (e.g. the layout changed) or its Cloudflare challenge
never clears, that entry is left untouched rather than wiped.

A document whose file can't be downloaded is still recorded (with its tribunal
``url``, just no ``url_gh``) and raises a ``::warning::`` annotation, so it is
visible on the run summary rather than hiding behind a green run. The next run
retries it, since anything without a local file is re-fetched.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import binascii
import itertools
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.request
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from pathlib import Path
from shutil import which
from urllib.parse import parse_qs, unquote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from scripts.constants.tribunal import appeal_records, is_current_appeal
from scripts.paths import REPO_ROOT

# nodriver is only needed to actually fetch pages (it drives Chrome). Import it
# lazily so the parsing/download helpers below stay importable — and unit
# testable — in environments that only install requests + bs4 + lxml (e.g. the
# main test job), without pulling in a browser-automation dependency.
try:
    import nodriver as uc
except ImportError:  # pragma: no cover - exercised only where nodriver is absent
    uc = None

TRIBUNAL_APPEALS_JSON = REPO_ROOT / "data" / "processed" / "tribunal_appeals.json"
# Downloaded documents are mirrored under data/raw/matters/{merger_id}/, the same
# tree the ACCC scraper uses, so the DOCX→PDF convert workflow and the Cloudflare
# /mergers/{id}/{file} route pick them up with no extra wiring.
MATTERS_DIR = REPO_ROOT / "data" / "raw" / "matters"

USER_AGENT = "Mozilla/5.0 (compatible; mergers-fyi/1.0; +https://mergers.fyi)"
REQUEST_TIMEOUT = 60

# Header-text keyword → document field. Matched case-insensitively as a
# substring of the (stripped) column header, so slight wording changes on the
# tribunal site don't break the mapping. Order matters: the first field whose
# keyword matches wins for a given column.
_COLUMN_KEYWORDS = [
    ("date", "date"),
    ("filed_by", "filed"),
    ("filed_by", "lodged"),
    ("filed_by", "submitted"),
    ("filed_by", "party"),
    ("filed_by", "author"),
    ("confidentiality", "confiden"),
    ("description", "document"),
    ("description", "description"),
    ("description", "title"),
    ("description", "name"),
]

# Trailing file annotation the tribunal appends to a document link's text, e.g.
# "Application for review (PDF, 537.8 KB)" or "... (PDF 1.01 MB)". Stripped from
# the description so it reads like the hand-curated entries ("Application for
# review"). The link URL is kept regardless.
_FILE_ANNOTATION_RE = re.compile(
    r"\s*\((?:PDF|DOCX?|XLSX?|PPTX?|RTF|ZIP|TXT|HTML?)\b[^)]*\)\s*$",
    re.IGNORECASE,
)

# Common date formats seen on tribunal pages, normalised to YYYY-MM-DD.
_DATE_FORMATS = [
    "%d %B %Y",   # 15 July 2026
    "%d %b %Y",   # 15 Jul 2026
    "%d/%m/%Y",   # 15/07/2026
    "%d-%m-%Y",   # 15-07-2026
    "%Y-%m-%d",   # 2026-07-15
]

# --- Cloudflare challenge / browser handling ---------------------------------

# Markers that indicate we're still looking at the Cloudflare challenge rather
# than the real matter page.
CHALLENGE_MARKERS = (
    "Just a moment",
    "challenge-platform",
    "cf_chl_opt",
    "Enable JavaScript and cookies to continue",
    "Verifying you are human",
)

# How long to wait for a single page's challenge to clear before giving up.
MAX_WAIT_SECONDS = 90

# Ceiling on any single nodriver/CDP call (navigate, get_content, evaluate, ...).
# The 2026-08-26 run got stuck on exactly this: tab.get_content() inside
# fetch_page()'s wait loop never returned, so the loop's own MAX_WAIT_SECONDS
# deadline (only checked *between* iterations) was never reached, and the job
# ran until GitHub's 6-hour default job timeout killed it. Every awaited
# nodriver call is wrapped in _with_timeout() below so a stalled CDP round-trip
# raises instead of hanging forever.
CDP_CALL_TIMEOUT_SECONDS = 30

# Ceiling on a single tab.find() looking for the Turnstile checkbox, which
# needs to be far tighter than CDP_CALL_TIMEOUT_SECONDS. nodriver's own
# ``timeout=`` argument does not bound the call: find() only checks the
# deadline *after* a full get_frames() + per-frame search + second
# document-wide pass, and on a challenge page carrying a cross-origin
# Turnstile iframe one such iteration runs well past any small timeout. So a
# find() that matches nothing runs until the outer ceiling here, not until
# nodriver's. The search below is best-effort (the challenge usually clears on
# its own, with no checkbox to click at all), so a miss must be cheap.
TURNSTILE_FIND_TIMEOUT_SECONDS = 5


async def _with_timeout(coro, what: str, seconds: float = CDP_CALL_TIMEOUT_SECONDS):
    """Await ``coro``, converting a hang into a TimeoutError after ``seconds``."""
    try:
        return await asyncio.wait_for(coro, timeout=seconds)
    except asyncio.TimeoutError:
        raise TimeoutError(f"{what} did not respond within {seconds}s")


# How many times to ask the browser for one document, and how long to wait
# between tries. Cloudflare decides per request: the same file that downloads
# first go on one run is sometimes answered with a 403 carrying
# ``cf-mitigated: challenge`` on the next. A challenge can only be *solved* by
# a request that can display it, so a fetch() answered that way is simply
# refused — but the refusal is transient, and asking again a few seconds later
# usually goes straight through.
BROWSER_FETCH_ATTEMPTS = 3
BROWSER_FETCH_RETRY_SECONDS = 5

# Statuses worth another try. 403 is here because that is how Cloudflare turns
# away a request it wanted to challenge, not because these public documents are
# actually forbidden. 404/410 are deliberately absent: a link that points at
# nothing will still point at nothing in five seconds.
RETRYABLE_FETCH_STATUSES = frozenset({403, 408, 425, 429, 500, 502, 503, 504})

# nodriver's default args, which help the browser look like a normal user
# session rather than an automated one.
CHROME_ARGS = [
    "--remote-allow-origins=*",
    "--no-first-run",
    "--no-service-autorun",
    "--no-default-browser-check",
    "--homepage=about:blank",
    "--no-pings",
    "--password-store=basic",
    "--disable-infobars",
    "--disable-breakpad",
    "--disable-dev-shm-usage",
    "--disable-session-crashed-bubble",
    "--disable-search-engine-choice-screen",
    "--disable-features=IsolateOrigins,site-per-process",
    "--disable-gpu",
    "--window-size=1920,1080",
    "--no-sandbox",  # CI runs as root
]


# --- Attachment download helpers ---------------------------------------------
# These mirror the ACCC scraper's conventions in extract_mergers.py (filename
# safety, DOCX→PDF serve name, /mergers/{id}/{file} url_gh) so tribunal
# documents live in the same tree and are served the same way. They're copied
# rather than imported to keep this script's dependencies to requests + bs4.


# Mirrors extract_mergers._ALLOWED_FILENAME_CHARS.
_ALLOWED_FILENAME_CHARS = r"\wÀ-ÿ-–—'’. (),"
_DISALLOWED_FILENAME_CHARS = f"[^{_ALLOWED_FILENAME_CHARS}]"


def is_safe_filename(filename: str) -> bool:
    """Validate a filename to prevent path traversal (see extract_mergers)."""
    if not filename or not isinstance(filename, str) or not filename.strip():
        return False
    if ".." in filename or "/" in filename or "\\" in filename:
        return False
    if "  " in filename:
        return False
    if not re.match(
        r"^[a-zA-Z0-9À-ÿ][" + _ALLOWED_FILENAME_CHARS + r"]*\.[a-zA-Z0-9]+$",
        filename,
    ):
        return False
    return len(filename) <= 255


def sanitize_filename(filename: str) -> str | None:
    """Make a filename safe, preserving the extension, or None if impossible."""
    if not filename or not isinstance(filename, str):
        return None
    filename = unicodedata.normalize("NFKC", filename)
    if not filename.strip():
        return None
    if ".." in filename or "/" in filename or "\\" in filename:
        return None
    sanitized = filename.replace(":", " -").replace("&", "and").replace("%", "pct")
    # Drop anything else the allow-list won't take (e.g. "!"), rather than
    # failing the whole filename and skipping the download.
    sanitized = re.sub(_DISALLOWED_FILENAME_CHARS, "", sanitized)
    sanitized = re.sub(r"^[^a-zA-Z0-9À-ÿ]+", "", sanitized)
    while "  " in sanitized:
        sanitized = sanitized.replace("  ", " ")
    sanitized = sanitized.strip()
    if len(sanitized) > 255:
        name, ext = os.path.splitext(sanitized)
        sanitized = name[: 255 - len(ext)] + ext
    return sanitized if is_safe_filename(sanitized) else None


def get_serve_filename(original_filename: str) -> str:
    """DOCX files are served as the PDF the convert workflow produces."""
    if original_filename.lower().endswith(".docx"):
        return os.path.splitext(original_filename)[0] + ".pdf"
    return original_filename


def is_safe_document_url(url: str) -> bool:
    """Only download from the tribunal's own domain (SSRF guard)."""
    parsed = urlparse(url)
    host = parsed.hostname
    return (
        parsed.scheme in ("http", "https")
        and host is not None
        and (
            host == "competitiontribunal.gov.au"
            or host.endswith(".competitiontribunal.gov.au")
        )
    )


def _document_local_path(merger_id: str, url: str) -> tuple[Path, str] | None:
    """Derive (local_path, url_gh) for a document URL, or None if no safe
    filename can be derived. Shared by download_document and the browser
    session download path."""
    decoded = unquote(urlparse(url).path)
    original = os.path.basename(decoded).strip()
    filename = original if is_safe_filename(original) else sanitize_filename(original)
    if not filename:
        return None
    matter_dir = MATTERS_DIR / merger_id
    return matter_dir / filename, f"/mergers/{merger_id}/{get_serve_filename(filename)}"


def save_file(local_path: Path, chunks: Iterable[bytes]) -> None:
    """Write ``chunks`` to ``local_path``, all of it or nothing.

    A file already on disk is taken as mirrored and never fetched again, so one
    cut off part-way must not be left under the final name. The temporary name
    is fixed rather than derived from ``local_path``, whose name can already be
    as long as the filesystem allows.
    """
    local_path.parent.mkdir(parents=True, exist_ok=True)
    part_path = local_path.with_name(".download.part")
    try:
        with open(part_path, "wb") as f:
            for chunk in chunks:
                f.write(chunk)
        part_path.replace(local_path)
    finally:
        part_path.unlink(missing_ok=True)


def _is_challenge_payload(data: bytes) -> bool:
    """True if downloaded bytes are a Cloudflare interstitial, not the file.

    A challenge comes back as 200 text/html, so without this check it would be
    saved under the document's .pdf name.
    """
    return b"Just a moment" in data[:2048] or b"challenge-platform" in data


def _resolve_download_target(merger_id: str, url: str) -> tuple[Path, str] | None:
    """Shared preflight for both download paths.

    Returns (local_path, url_gh) when the URL should be fetched, or None when it
    must be skipped — off-domain, an unsafe filename, or already mirrored (in
    which case the caller's ``already_have`` check applies).
    """
    if not is_safe_document_url(url):
        # Off-domain link (e.g. a party's own site) — keep the url, no mirror.
        return None

    result = _document_local_path(merger_id, url)
    if result is None:
        print(f"    Warning: unsafe document filename for {url}", file=sys.stderr)
        return None
    return result


# Fetches a document from inside the page's own JS context and hands the bytes
# back base64-encoded. %s is the JSON-quoted URL. Same-origin with the matter
# page, so the browser attaches its Cloudflare cookies automatically.
#
# The result is a single prefixed *string* rather than an object on purpose:
# nodriver asks CDP for deep serialization, which (per the protocol) overrides
# returnByValue, so an object comes back as a nested RemoteObject tree instead
# of a dict. A plain string passes through Tab.evaluate untouched.
_BROWSER_FETCH_OK = "ok:"
_BROWSER_FETCH_ERROR = "error:"
_BROWSER_FETCH_JS = """
(async () => {
  try {
    const resp = await fetch(%s, {credentials: 'include', redirect: 'follow'});
    if (!resp.ok) {
      const mitigated = resp.headers.get('cf-mitigated');
      return 'error:HTTP ' + resp.status + (mitigated ? ' (cf-mitigated: ' + mitigated + ')' : '');
    }
    const bytes = new Uint8Array(await resp.arrayBuffer());
    let binary = '';
    const CHUNK = 0x8000;
    for (let i = 0; i < bytes.length; i += CHUNK) {
      binary += String.fromCharCode.apply(null, bytes.subarray(i, i + CHUNK));
    }
    return 'ok:' + btoa(binary);
  } catch (e) {
    return 'error:' + String(e);
  }
})()
"""


def _retryable_fetch_failure(detail: str) -> bool:
    """True if a failed in-page fetch is worth repeating.

    ``detail`` is whatever the page reported — ``HTTP 403 (cf-mitigated:
    challenge)``, a network-level ``TypeError: Failed to fetch``, or a note that
    evaluate() handed back something unexpected. Only a status we know to be
    durable (a 404 for a link that points at nothing) stops the retries.
    """
    status = re.match(r"HTTP (\d{3})", detail)
    if status:
        return int(status.group(1)) in RETRYABLE_FETCH_STATUSES
    # A network error or a CDP hiccup: no status to judge, so try again.
    return True


async def _browser_fetch(tab, url: str) -> tuple[bytes | None, str]:
    """Run one in-page fetch. Returns ``(bytes, "")`` or ``(None, detail)``."""
    try:
        payload = await _with_timeout(
            tab.evaluate(_BROWSER_FETCH_JS % json.dumps(url), await_promise=True),
            "tab.evaluate (document fetch)",
            seconds=REQUEST_TIMEOUT,
        )
    except Exception as e:
        return None, f"evaluate raised {e}"

    if not isinstance(payload, str) or not payload.startswith(_BROWSER_FETCH_OK):
        # Either the page reported a failure ("error:HTTP 403") or evaluate gave
        # back something other than our string (a CDP ExceptionDetails, say).
        if isinstance(payload, str) and payload.startswith(_BROWSER_FETCH_ERROR):
            return None, payload[len(_BROWSER_FETCH_ERROR):]
        return None, f"unexpected result {type(payload).__name__}"

    try:
        data = base64.b64decode(payload[len(_BROWSER_FETCH_OK):], validate=True)
    except (ValueError, binascii.Error) as e:
        return None, f"undecodable payload: {e}"

    if not data:
        return None, "no bytes returned"
    if _is_challenge_payload(data):
        # A challenge served with a 200, which the status check can't catch.
        return None, "Cloudflare challenge instead of the file"
    return data, ""


async def _browser_fetch_with_retries(tab, url: str) -> bytes | None:
    """:func:`_browser_fetch`, repeated while the failure looks transient.

    See :func:`download_document_via_browser` for why a refusal is retried.
    """
    for attempt in range(1, BROWSER_FETCH_ATTEMPTS + 1):
        data, detail = await _browser_fetch(tab, url)
        if data is not None:
            return data

        retryable = _retryable_fetch_failure(detail)
        last = attempt == BROWSER_FETCH_ATTEMPTS
        print(
            f"    Warning: browser fetch of {url} failed"
            f" (attempt {attempt}/{BROWSER_FETCH_ATTEMPTS}): {detail}",
            file=sys.stderr,
        )
        if last or not retryable:
            return None
        await asyncio.sleep(BROWSER_FETCH_RETRY_SECONDS)
    return None


async def download_document_via_browser(tab, merger_id: str, url: str) -> str | None:
    """Download a tribunal document by fetching it from inside the live browser.

    This is the primary download path. Cloudflare binds the clearance it issues
    to the client that solved the challenge — its TLS/HTTP fingerprint, not just
    the ``cf_clearance`` cookie — so replaying that cookie from ``requests`` is
    still answered with 403 even when the browser's User-Agent is sent along.
    Running the fetch in the page's own context means the request comes from
    Chrome itself, and is served normally.

    Cloudflare still turns a fetch away now and then: it answers with a 403
    carrying ``cf-mitigated: challenge``, a challenge no subresource request can
    display and therefore none can solve. That verdict is per request and not
    sticky, so the fetch is simply repeated (:data:`BROWSER_FETCH_ATTEMPTS`
    times, :data:`BROWSER_FETCH_RETRY_SECONDS` apart) before giving up. Without
    that, one unlucky request left a document recorded but unmirrored for a
    whole day, until the next scheduled run happened to be luckier.

    Returns the ``url_gh`` serve path on success, or None so the caller can fall
    back to :func:`download_document`.
    """
    result = _resolve_download_target(merger_id, url)
    if result is None:
        return None
    local_path, url_gh = result

    if local_path.exists():
        return url_gh

    data = await _browser_fetch_with_retries(tab, url)
    if data is None:
        return None

    try:
        save_file(local_path, [data])
    except OSError as e:
        print(f"    Warning: failed to save {local_path}: {e}", file=sys.stderr)
        return None

    print(f"    Downloaded {local_path.name}")
    return url_gh


def download_document(
    merger_id: str, url: str, extra_headers: dict | None = None
) -> str | None:
    """Download a tribunal document into data/raw/matters/{merger_id}/.

    Fallback for :func:`download_document_via_browser`, used when the in-page
    fetch is unavailable or fails. Returns the ``url_gh`` serve path
    (``/mergers/{id}/{file}``) on success, or None if the link is off-domain,
    unsafe, or the download fails. Existing files are left in place (never
    re-downloaded).

    ``extra_headers`` carries the live browser's Cookie + User-Agent (see
    ``browser_session_headers``). Note that these are not always enough on their
    own: Cloudflare fingerprints the client, so a document fetch replaying the
    browser's cookies from ``requests`` can still be answered with 403 — which
    is exactly why the browser path above is tried first.
    """
    result = _resolve_download_target(merger_id, url)
    if result is None:
        return None
    local_path, url_gh = result

    if local_path.exists():
        return url_gh

    headers = {"User-Agent": USER_AGENT}
    if extra_headers:
        headers.update(extra_headers)

    try:
        # ``with`` so the streamed connection goes back to the pool (or is
        # closed) on every early return below, not just after a full read.
        with requests.get(
            url, headers=headers, stream=True, timeout=REQUEST_TIMEOUT
        ) as resp:
            resp.raise_for_status()
            # A challenge page comes back as 200 text/html, not the PDF we asked
            # for — peek at the first chunk and don't save it under a .pdf name.
            chunks = resp.iter_content(chunk_size=8192)
            # iter_content can yield empty keep-alive chunks; skip them so a
            # real body isn't mistaken for "no bytes" and the challenge sniff
            # sees actual content.
            first = next((c for c in chunks if c), b"")
            if not first:
                print(f"    Warning: {url} returned no bytes, not saving", file=sys.stderr)
                return None
            if _is_challenge_payload(first):
                print(
                    f"    Warning: {url} returned a Cloudflare challenge, not saving",
                    file=sys.stderr,
                )
                return None
            save_file(local_path, itertools.chain([first], chunks))
    except requests.RequestException as e:
        print(f"    Warning: failed to download {url}: {e}", file=sys.stderr)
        return None
    except OSError as e:
        print(f"    Warning: failed to save {local_path}: {e}", file=sys.stderr)
        return None

    print(f"    Downloaded {local_path.name}")
    return url_gh


def load_appeals() -> tuple[dict, dict]:
    """Return (full raw dict incl. metadata keys, records-only dict).

    The raw dict is kept so metadata keys (``_comment``) and key order survive a
    round-trip; the records-only view drops keys starting with ``_``.
    """
    with open(TRIBUNAL_APPEALS_JSON, "r", encoding="utf-8") as f:
        raw = json.load(f)
    records = {k: v for k, v in raw.items() if not k.startswith("_")}
    return raw, records


def clean_description(value: str | None) -> str | None:
    """Strip the trailing '(PDF, 537.8 KB)'-style file annotation from a title."""
    if not value:
        return None
    text = " ".join(value.split())
    return _FILE_ANNOTATION_RE.sub("", text).strip() or None


def normalise_date(value: str | None) -> str | None:
    """Normalise a human date string to YYYY-MM-DD, or return it unchanged."""
    if not value:
        return None
    text = " ".join(value.split())
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return text or None


def normalise_confidentiality(value: str | None) -> str | None:
    """Map free text to 'Confidential' / 'Non-confidential', else pass through."""
    if not value:
        return None
    text = " ".join(value.split()).lower()
    if "non" in text and "confiden" in text:
        return "Non-confidential"
    if "confiden" in text:
        return "Confidential"
    return " ".join(value.split()) or None


def _content_root(soup: BeautifulSoup):
    """Best-effort main-content container, to avoid header/footer tables."""
    for selector in ("main", '[role="main"]', ".region-content", "#content"):
        node = soup.select_one(selector)
        if node is not None:
            return node
    return soup


def _header_row(table):
    """Return the row whose cells are the column headers.

    Prefers an explicit ``<thead>`` row; otherwise the table's first ``<tr>``,
    which on the tribunal site lives inside ``<tbody>`` (there's no separate
    ``<thead>``). Returned so the caller can both read the header for column
    mapping and exclude that exact row from the data rows.
    """
    thead = table.find("thead")
    if thead is not None:
        tr = thead.find("tr")
        if tr is not None:
            return tr
    return table.find("tr")


def _header_field_map(table) -> tuple[dict[int, str], object]:
    """Return (column index → document field name, header row element)."""
    header_row = _header_row(table)
    field_map: dict[int, str] = {}
    if header_row is None:
        return field_map, None
    for idx, cell in enumerate(header_row.find_all(["th", "td"])):
        header = " ".join(cell.get_text(" ", strip=True).split()).lower()
        for field, keyword in _COLUMN_KEYWORDS:
            if keyword in header and idx not in field_map:
                field_map[idx] = field
                break
    return field_map, header_row


def _body_rows(table, header_row=None):
    """Yield a table's data rows, excluding the header row.

    The header row is excluded by identity, which matters on the tribunal site:
    its header row sits inside ``<tbody>`` (no ``<thead>``), so a naive "all
    tbody rows" would return the header as a bogus data row.
    """
    body = table.find("tbody")
    rows = body.find_all("tr") if body is not None else table.find_all("tr")
    return [row for row in rows if row is not header_row]


def parse_document_row(row, field_map: dict[int, str], base_url: str) -> dict | None:
    """Parse one table row into a document dict, or None if it's empty."""
    cells = row.find_all(["td", "th"])
    if not cells:
        return None

    doc: dict = {
        "date": None,
        "filed_by": None,
        "description": None,
        "confidentiality": None,
        "url": None,
    }

    for idx, cell in enumerate(cells):
        field = field_map.get(idx)
        text = " ".join(cell.get_text(" ", strip=True).split())
        # The document link can live in any cell; take the first one we see.
        if doc["url"] is None:
            link = cell.find("a", href=True)
            if link is not None:
                doc["url"] = urljoin(base_url, link["href"])
                if not text:
                    text = " ".join(link.get_text(" ", strip=True).split())
        if field and not doc.get(field):
            doc[field] = text

    doc["date"] = normalise_date(doc["date"])
    doc["description"] = clean_description(doc["description"])
    doc["confidentiality"] = normalise_confidentiality(doc["confidentiality"])

    # A row with no link and no description is noise (spacer / empty row).
    if not doc["url"] and not doc["description"]:
        return None
    return doc


def parse_matter_page(html: str, base_url: str) -> list[dict]:
    """Parse a tribunal matter page into an ordered list of document dicts.

    The first table's documents have ``section`` = None; each later table's
    documents carry the text of the nearest preceding ``<h3>`` as ``section``.
    """
    soup = BeautifulSoup(html, "lxml")
    root = _content_root(soup)

    documents: list[dict] = []
    current_section: str | None = None
    table_index = 0

    for node in root.find_all(["h3", "table"]):
        if node.name == "h3":
            current_section = " ".join(node.get_text(" ", strip=True).split()) or None
            continue

        # node is a <table>. The first table is always the main document set.
        section = None if table_index == 0 else current_section
        table_index += 1

        field_map, header_row = _header_field_map(node)
        if not field_map:
            # Not a recognisable document table (no matching headers); skip it.
            continue

        for row in _body_rows(node, header_row):
            doc = parse_document_row(row, field_map, base_url)
            if doc is None:
                continue
            if section is not None:
                doc["section"] = section
            documents.append(doc)

    return documents


# A link to a filed document rather than to another page: the tribunal serves
# its files from ``/__data/assets/`` (``pdf_file``, ``word_doc``, ...), and a
# bare file extension catches anything linked from elsewhere.
_DOCUMENT_LINK_RE = re.compile(
    r"/__data/assets/|\.(?:pdf|docx?|xlsx?|pptx?|rtf|zip)(?:$|[?#])",
    re.IGNORECASE,
)


def unparsed_document_links(
    html: str, base_url: str, documents: list[dict]
) -> list[tuple[str, str]]:
    """Document links on the page that ``parse_matter_page`` didn't pick up.

    The parser only reads tables whose headers it recognises, so a filing the
    tribunal lists anywhere else — a table with unfamiliar headers, a link
    under a new heading, a bulleted list — is silently skipped, and the run
    reports "No changes" with the document never downloaded. Returns
    ``(url, link text)`` pairs, in page order, so the run can say so.
    """
    root = _content_root(BeautifulSoup(html, "lxml"))
    parsed = {doc["url"] for doc in documents if doc.get("url")}
    seen: set[str] = set()
    missed: list[tuple[str, str]] = []
    for link in root.find_all("a", href=True):
        url = urljoin(base_url, link["href"])
        if url in parsed or url in seen or not _DOCUMENT_LINK_RE.search(url):
            continue
        seen.add(url)
        missed.append((url, " ".join(link.get_text(" ", strip=True).split())))
    return missed


def save_page_snapshot(name: str, html: str) -> None:
    """Write the fetched page to ``$TRIBUNAL_PAGE_SNAPSHOT_DIR/{name}.html``, if set.

    The page sits behind Cloudflare, so when a run and the live site disagree
    this snapshot (uploaded as a workflow artifact) is the only record of what
    the scraper actually saw.
    """
    snapshot_dir = os.environ.get("TRIBUNAL_PAGE_SNAPSHOT_DIR")
    if not snapshot_dir:
        return
    path = Path(snapshot_dir)
    path.mkdir(parents=True, exist_ok=True)
    (path / f"{name}.html").write_text(html, encoding="utf-8")


def fresh_page_url(url: str) -> str:
    """``url`` with a throwaway query parameter, so no cache can answer it.

    The matter page is cached upstream of the tribunal's CMS: on 24 Sep 2026
    the scraper was served the same stale copy (newest filing 21 Sep) on runs
    two hours apart, byte for byte, while a phone loading the page at the same
    minute saw the 24 Sep filing. A query string the cache has never seen
    forces it back to the origin. Only the navigation uses this URL; documents
    are still resolved against, and recorded under, the canonical one.
    """
    separator = "&" if urlparse(url).query else "?"
    return f"{url}{separator}_={int(time.time())}"


# Response headers that say whether, and for how long, a cache served the page.
_CACHE_HEADERS = ("cf-cache-status", "age", "cache-control", "last-modified", "x-cache")

_CACHE_HEADERS_JS = """
(async () => {
  try {
    const r = await fetch(%s, {cache: "no-store", credentials: "include"});
    return JSON.stringify(Object.fromEntries(
      %s.map(h => [h, r.headers.get(h)]).filter(([, v]) => v !== null)));
  } catch (e) {
    return "error:" + e;
  }
})()
"""


async def log_cache_headers(tab, url: str) -> None:
    """Print the cache headers the canonical page URL is served with.

    Diagnostic only, so a stale copy shows up in the run log as an ``age`` or a
    cache HIT rather than as a run that quietly reports "No changes".
    """
    try:
        result = await _with_timeout(
            tab.evaluate(
                _CACHE_HEADERS_JS % (json.dumps(url), json.dumps(list(_CACHE_HEADERS))),
                await_promise=True,
            ),
            "tab.evaluate (cache headers)",
        )
    except Exception as e:
        result = f"error:{e}"
    print(f"    cache headers for the canonical URL: {result}", flush=True)


def looks_like_challenge(html: str) -> bool:
    return any(marker in html for marker in CHALLENGE_MARKERS)


def summarise_urls(urls: list[str], limit: int = 5) -> str:
    """Render document URLs as a short, readable list for a warning message.

    Uses just the filename — the tribunal's ``/__data/assets/pdf_file/0008/...``
    URLs are far too long to read in a run annotation — and truncates so one
    badly-broken matter can't flood the summary.
    """
    names = [os.path.basename(unquote(urlparse(url).path)) or url for url in urls]
    shown = ", ".join(names[:limit])
    if len(names) > limit:
        shown += f", and {len(names) - limit} more"
    return shown


def gha_warning(message: str) -> None:
    """Emit a GitHub Actions warning annotation (visible on the run summary).

    A no-op outside Actions (GITHUB_ACTIONS unset) so local runs aren't spammed
    with workflow-command syntax.
    """
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::warning::{message}")


def find_chrome() -> str:
    """Locate a Chrome/Chromium binary (CHROME_PATH env wins)."""
    env = os.environ.get("CHROME_PATH")
    if env and os.path.exists(env):
        return env
    for candidate in (
        "google-chrome",
        "google-chrome-stable",
        "chromium-browser",
        "chromium",
    ):
        path = which(candidate)
        if path:
            return path
    raise FileNotFoundError("Could not find a Chrome/Chromium binary")


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def launch_chrome(chrome_path: str, port: int, user_data_dir: str):
    args = [
        chrome_path,
        *CHROME_ARGS,
        f"--user-data-dir={user_data_dir}",
        "--remote-debugging-host=127.0.0.1",
        f"--remote-debugging-port={port}",
        "about:blank",
    ]
    print(f"Launching Chrome: {chrome_path} (port {port})", flush=True)
    return subprocess.Popen(
        args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )


def wait_for_devtools(port: int, timeout: float = 30.0) -> bool:
    """Wait until Chrome's DevTools endpoint answers before attaching nodriver.

    nodriver's own launcher only waits ~2.5s for the port, which loses a race
    against Chrome's ~3s cold start on CI runners, so we manage the readiness
    wait ourselves.
    """
    deadline = time.time() + timeout
    url = f"http://127.0.0.1:{port}/json/version"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                data = json.load(r)
                print(f"DevTools ready: {data.get('Browser')}", flush=True)
                return True
        except Exception:
            time.sleep(0.5)
    return False


async def try_click_turnstile(tab) -> bool:
    """Best-effort click of the Cloudflare Turnstile / 'Verify you are human'
    checkbox. Managed challenges often auto-clear, but some render a checkbox
    that must be clicked.

    Only "human" is searched for. nodriver matches text with
    ``DOM.performSearch``, which is substring-based, so "human" matches every
    element the longer phrasings ("Verify you are human", "Verify you are a
    human") would — searching for those as well could only ever repeat a search
    that had already missed, at the cost of a full timeout each. That is not
    hypothetical: run 35188870193 spent 60 of its 77 scraper seconds on two
    such searches before the third, for "human", matched instantly.
    """
    try:
        el = await _with_timeout(
            tab.find("human", best_match=True, timeout=3),
            "tab.find",
            seconds=TURNSTILE_FIND_TIMEOUT_SECONDS,
        )
        if el:
            await _with_timeout(el.mouse_click(), "mouse_click")
            print("    clicked element matching 'human'", flush=True)
            return True
    except Exception:
        pass
    try:
        iframe = await _with_timeout(
            tab.find("challenges.cloudflare.com", best_match=True, timeout=3),
            "tab.find",
            seconds=TURNSTILE_FIND_TIMEOUT_SECONDS,
        )
        if iframe:
            await _with_timeout(iframe.mouse_click(), "mouse_click")
            print("    clicked cloudflare iframe", flush=True)
            return True
    except Exception:
        pass
    return False


async def fetch_page(browser, url: str, tab=None):
    """Navigate the browser to ``url`` and wait for the Cloudflare challenge to
    clear. Returns ``(tab, html)`` — both None if the page couldn't even be
    navigated to; ``html`` alone is None if the challenge never cleared within
    ``MAX_WAIT_SECONDS``.

    ``tab`` navigates that tab rather than the browser's main one, so a side
    trip (see :func:`download_judgment`) leaves the matter page where it was.
    """
    try:
        if tab is None:
            tab = await _with_timeout(browser.get(url), "browser.get")
        else:
            await _with_timeout(tab.get(url), "tab.get")
    except Exception as e:
        print(f"    browser.get failed: {e}", flush=True)
        return None, None

    deadline = time.time() + MAX_WAIT_SECONDS
    html = ""
    cleared = False
    attempt = 0
    while time.time() < deadline:
        attempt += 1
        try:
            await _with_timeout(tab.sleep(3), "tab.sleep")
            html = await _with_timeout(tab.get_content(), "tab.get_content")
        except Exception as e:
            print(f"    get_content failed: {e}", flush=True)
            continue

        title = ""
        m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
        if m:
            title = m.group(1).strip()
        print(
            f"    attempt {attempt}: {len(html)} bytes, title={title!r}",
            flush=True,
        )

        if not looks_like_challenge(html):
            cleared = True
            break

        await try_click_turnstile(tab)

    if not cleared:
        return tab, None

    try:
        html = await _with_timeout(tab.get_content(), "tab.get_content")
    except Exception:
        pass
    return tab, html


async def clear_challenge_by_visiting(browser, doc_url: str, matter_url: str):
    """Visit a document directly so Cloudflare can challenge a request that is
    able to answer, then come back to the matter page.

    A fetch() issued from the matter page is a subresource request: when
    Cloudflare decides to challenge it there is nowhere to render the challenge,
    so it is refused outright with a 403. A top-level navigation to the same URL
    *can* be challenged — and cleared, by the same wait-and-click loop that gets
    us onto the matter pages — after which the fetch is served normally.

    Returns the tab showing the matter page again, or None if that page could
    not be re-loaded, in which case the caller keeps the tab it already had.
    """
    print(f"    Visiting {doc_url} directly to clear the challenge", flush=True)
    try:
        _, doc_html = await fetch_page(browser, doc_url)
        if doc_html is None:
            print(
                f"    Warning: the challenge on {doc_url} did not clear either",
                file=sys.stderr,
            )
        tab, html = await fetch_page(browser, fresh_page_url(matter_url))
    except Exception as e:
        # Navigating to a document is best-effort: some of them are served as a
        # download rather than a page, which Chrome reports as an aborted
        # navigation. Never let that take the rest of the matter down with it.
        print(f"    Warning: visiting {doc_url} failed: {e}", file=sys.stderr)
        return None

    if html is None:
        print(
            f"    Warning: could not return to {matter_url} after visiting the "
            f"document",
            file=sys.stderr,
        )
        return None
    return tab


# --- Tribunal decisions (Federal Court judgments) ----------------------------
# The tribunal's own decisions — directions, determinations, reasons — are not
# uploaded to its site like the parties' filings. They are published as
# judgments on the Federal Court's site, and the matter page links to a
# ``/decisions/tribunal-decisions?sq_content_src=...`` page that re-renders the
# judgment inside the tribunal's template. ``sq_content_src`` is Squiz Matrix's
# remote-content parameter: a ``+`` followed by base64 of ``url=<judgment page
# URL, percent-encoded>&all=1``.
#
# That wrapper is an HTML page, not a file, and it cannot relay the file either:
# its "Original Word Document" link is another wrapper URL, which answers
# "Content cannot be accessed". The file has to come from the Federal Court:
#
#   www.judgments.fedcourt.gov.au/judgments/Judgments/tribunals/acompt/2026/2026acompt0002
#     -> "Original Word Document" -> .../2026acompt0002/2026acompt0002
#     -> 302 to www.fedcourt.gov.au/file-store/Judgments/Tribunals/
#              Australian Competition Tribunal/2026/2026ACOMPT0002/2026ACOMPT0002.docx
#
# Both Federal Court hosts sit behind Cloudflare's managed challenge too, each
# cleared separately, and the redirect crosses between them — so a fetch() from
# the judgment page is refused (CORS), and the destination is read from the
# browser's network events instead. See download_judgment.

# The only domain a judgment page or its file is fetched from (SSRF guard, as
# is_safe_document_url is for the tribunal's own documents). The page is on
# www.judgments.fedcourt.gov.au and the file on www.fedcourt.gov.au.
JUDGMENT_DOMAIN = "fedcourt.gov.au"

# What a judgment's file link says. The Word document is the Federal Court's
# original; anything else it offers is a rendering of it.
_JUDGMENT_FILE_LINK_RE = re.compile(r"\b(?:word document|pdf|rtf)\b", re.IGNORECASE)

# How long to wait for the judgment page to finish rendering its file link, and
# for the browser to report where that link redirects. Both are a few seconds
# in practice; the page is a few KB until its body arrives.
JUDGMENT_LINK_WAIT_SECONDS = 15
JUDGMENT_REDIRECT_WAIT_SECONDS = 20

# Filename a downloaded judgment is given when the final URL carries no usable
# extension, keyed by the file's leading bytes.
_SNIFFED_EXTENSIONS = (
    (b"PK\x03\x04", ".docx"),
    (b"%PDF", ".pdf"),
    (b"{\\rtf", ".rtf"),
    (b"\xd0\xcf\x11\xe0", ".doc"),
)
_JUDGMENT_EXTENSIONS = {".docx", ".doc", ".pdf", ".rtf"}


def is_judgment_host_url(url: str) -> bool:
    """True if ``url`` is https on :data:`JUDGMENT_DOMAIN` or a subdomain."""
    parsed = urlparse(url)
    host = parsed.hostname
    return (
        parsed.scheme == "https"
        and host is not None
        and (host == JUDGMENT_DOMAIN or host.endswith("." + JUDGMENT_DOMAIN))
    )


def judgment_page_url(url: str) -> str | None:
    """The Federal Court judgment page behind a tribunal-decisions wrapper URL.

    Returns None for anything that isn't a tribunal-hosted ``sq_content_src``
    wrapper of a Federal Court URL, so it doubles as the "is this a decision
    wrapper?" test.
    """
    if not is_safe_document_url(url):
        return None
    values = parse_qs(urlparse(url).query).get("sq_content_src")
    if not values:
        return None
    encoded = values[0].strip().lstrip("+")
    try:
        decoded = base64.b64decode(
            encoded + "=" * (-len(encoded) % 4), validate=True
        ).decode("utf-8")
    except (ValueError, binascii.Error, UnicodeDecodeError):
        return None
    target = parse_qs(decoded).get("url")
    if not target:
        return None
    target = target[0].strip()
    return target if is_judgment_host_url(target) else None


def judgment_file_link(html: str, page_url: str) -> str | None:
    """The judgment's file link on its Federal Court page, preferring Word.

    The file sits beneath the judgment's own path
    (``.../2026acompt0002/2026acompt0002``), which is what tells it apart from
    the site's other links.
    """
    soup = BeautifulSoup(html, "lxml")
    base_path = urlparse(page_url).path.rstrip("/") + "/"
    candidates = []
    for a in soup.find_all("a", href=True):
        href = urljoin(page_url, a["href"])
        if not is_judgment_host_url(href):
            continue
        if not urlparse(href).path.startswith(base_path):
            continue
        text = a.get_text(" ", strip=True)
        if _JUDGMENT_FILE_LINK_RE.search(text):
            candidates.append((0 if "word" in text.lower() else 1, href))
    return min(candidates)[1] if candidates else None


def sniff_extension(data: bytes) -> str | None:
    """A document extension for ``data`` by its leading bytes, or None if it
    isn't one (an HTML page, say)."""
    return next((e for magic, e in _SNIFFED_EXTENSIONS if data.startswith(magic)), None)


def judgment_filename(final_url: str, data: bytes) -> str | None:
    """Local filename for a downloaded judgment: the file-store basename
    (``2026ACOMPT0002.docx``), with an extension sniffed from the bytes when
    the URL doesn't carry a usable one."""
    name = os.path.basename(unquote(urlparse(final_url).path)).strip()
    stem, ext = os.path.splitext(name)
    if ext.lower() not in _JUDGMENT_EXTENSIONS:
        ext = sniff_extension(data)
        if not ext:
            return None
        stem = name
    filename = stem + ext
    return filename if is_safe_filename(filename) else sanitize_filename(filename)


def existing_mirror(merger_id: str, url_gh: str | None) -> str | None:
    """``url_gh`` if its file is on disk (as served, or as the DOCX it was
    converted from), else None — so a decision mirrored on an earlier run isn't
    re-resolved through three Cloudflare-fronted hosts every hour."""
    if not url_gh:
        return None
    name = os.path.basename(url_gh)
    if not name or not is_safe_filename(name):
        return None
    stem = os.path.splitext(name)[0]
    matter_dir = MATTERS_DIR / merger_id
    for candidate in (name, stem + ".docx", stem + ".doc"):
        if (matter_dir / candidate).exists():
            return url_gh
    return None


async def _wait_for_judgment_link(tab, page_url: str, html: str) -> str | None:
    """The page's file link, re-reading the page until it has rendered."""
    deadline = time.time() + JUDGMENT_LINK_WAIT_SECONDS
    while True:
        link = judgment_file_link(html, page_url)
        if link or time.time() >= deadline:
            return link
        await _with_timeout(tab.sleep(1), "tab.sleep")
        try:
            html = await _with_timeout(tab.get_content(), "tab.get_content")
        except Exception:
            pass


def follow_redirects(url: str, hops: dict[str, str]) -> str:
    """Where ``url`` ends up, given the redirect ``hops`` (from -> to) seen."""
    seen = {url}
    while url in hops and hops[url] not in seen:
        url = hops[url]
        seen.add(url)
    return url


async def _resolve_redirect(tab, link: str) -> str | None:
    """Where ``link`` redirects to, read from the browser's network events.

    A fetch() of it from the page is refused once the redirect leaves the
    host (CORS), but not before Chrome has issued the redirected request, and
    DevTools reports that request along with the response that redirected it.
    Navigating to the link instead only shows the destination while that host
    is still challenged: once cleared, the file is a download, and the tab
    never leaves the judgment page.
    """
    hops: dict[str, str] = {}

    def on_request(event):
        if event.redirect_response is not None:
            hops[event.redirect_response.url] = event.request.url

    tab.add_handler(uc.cdp.network.RequestWillBeSent, on_request)
    await _with_timeout(tab.send(uc.cdp.network.enable()), "network.enable")
    await _browser_fetch(tab, link)
    deadline = time.time() + JUDGMENT_REDIRECT_WAIT_SECONDS
    while link not in hops and time.time() < deadline:
        await _with_timeout(tab.sleep(0.5), "tab.sleep")
    final_url = follow_redirects(link, hops)
    return final_url if final_url != link else None


async def download_judgment(browser, merger_id: str, url: str) -> str | None:
    """Mirror the file behind a tribunal-decisions wrapper ``url``.

    The wrapper names a Federal Court judgment page; see
    :func:`download_judgment_page`, which does the work. Returns ``url_gh``,
    or None if ``url`` isn't a wrapper or the file couldn't be fetched.
    """
    page_url = judgment_page_url(url)
    if page_url is None:
        return None
    print(f"    Following decision {url} to {page_url}", flush=True)
    return await download_judgment_page(browser, merger_id, page_url)


async def download_judgment_page(browser, merger_id: str, page_url: str) -> str | None:
    """Mirror the file behind a Federal Court judgment page.

    Shared with :mod:`scripts.scrape.scrape_federal_court`, whose judgments
    are linked straight to the page rather than through a tribunal wrapper.

    Works in a tab of its own, so the matter page the other documents are
    fetched from is left as it was:

    1. load the Federal Court judgment page (clearing that host's challenge)
       and find its file link;
    2. fetch that link from the page, which works if the file is served from
       the same host;
    3. otherwise learn where it redirects (:func:`_resolve_redirect`), clear
       the challenge on *that* host by loading its home page, and fetch the
       file from there.

    Saved under ``data/raw/matters/{merger_id}/`` like any other document; a
    DOCX is converted to PDF by the pipeline, so ``url_gh`` names the PDF.
    Returns ``url_gh``, or None if the file couldn't be fetched (including a
    judgment that isn't published yet, which the next run retries).
    """
    if not is_judgment_host_url(page_url):
        print(f"    Warning: {page_url} is not a Federal Court https URL", file=sys.stderr)
        return None

    side_tab = None
    try:
        side_tab = await _with_timeout(
            browser.get("about:blank", new_tab=True), "browser.get"
        )
        tab, html = await fetch_page(browser, page_url, tab=side_tab)
        if html is None:
            print(
                f"    Warning: challenge did not clear on {page_url}",
                file=sys.stderr,
            )
            return None

        link = await _wait_for_judgment_link(tab, page_url, html)
        if link is None:
            print(f"    Warning: no file link on {page_url}", file=sys.stderr)
            return None

        # Same host, no redirect: the page can fetch it directly. Anything but
        # a document (an HTML page) means the file lives elsewhere.
        final_url = link
        data, _ = await _browser_fetch(tab, link)
        if data is None or sniff_extension(data) is None:
            final_url = await _resolve_redirect(tab, link)
            if final_url is None:
                print(
                    f"    Warning: {link} is neither a file nor a redirect "
                    f"to one",
                    file=sys.stderr,
                )
                return None
            if not is_judgment_host_url(final_url):
                print(
                    f"    Warning: {link} redirects to {final_url}, which is "
                    f"not a Federal Court host",
                    file=sys.stderr,
                )
                return None
            origin = f"https://{urlparse(final_url).hostname}/"
            tab, home_html = await fetch_page(browser, origin, tab=tab)
            if home_html is None:
                print(
                    f"    Warning: challenge did not clear on {origin}",
                    file=sys.stderr,
                )
                return None
            data = await _browser_fetch_with_retries(tab, final_url)
            if data is None:
                return None
            if sniff_extension(data) is None:
                print(
                    f"    Warning: {final_url} is not a document", file=sys.stderr
                )
                return None

        filename = judgment_filename(final_url, data)
        if filename is None:
            print(
                f"    Warning: no safe filename for {final_url}", file=sys.stderr
            )
            return None
        local_path = MATTERS_DIR / merger_id / filename
        if not local_path.exists():
            save_file(local_path, [data])
            print(f"    Downloaded {filename}")
        return f"/mergers/{merger_id}/{get_serve_filename(filename)}"
    except Exception as e:
        print(f"    Warning: following {page_url} failed: {e}", file=sys.stderr)
        return None
    finally:
        if side_tab is not None:
            try:
                await _with_timeout(side_tab.close(), "tab.close")
            except Exception:
                pass


async def browser_session_headers(browser, tab) -> dict:
    """Build the Cookie + User-Agent headers from the live browser session.

    Reused for the document downloads so they carry the same Cloudflare
    clearance the browser obtained solving the challenge.
    """
    headers: dict = {}
    try:
        cookies = await _with_timeout(browser.cookies.get_all(), "cookies.get_all")
        cookie_header = "; ".join(
            f"{c.name}={c.value}" for c in cookies if getattr(c, "name", None)
        )
        if cookie_header:
            headers["Cookie"] = cookie_header
    except Exception as e:
        print(f"    could not read cookies: {e}", flush=True)
    try:
        user_agent = await _with_timeout(
            tab.evaluate("navigator.userAgent"), "tab.evaluate (user agent)"
        )
        if user_agent:
            headers["User-Agent"] = user_agent
    except Exception:
        pass
    return headers


def document_key(doc: dict) -> tuple:
    """Identity of a tribunal document, for matching across runs.

    The document URL is the identity where there is one — the tribunal's
    ``/__data/assets/pdf_file/0008/...`` paths are stable once published. A row
    without a link (rare, but the tables do carry the occasional link-less
    entry) falls back to the text fields that describe it.
    """
    url = doc.get("url")
    if url:
        return ("url", url)
    return (
        "text",
        doc.get("date"),
        doc.get("filed_by"),
        doc.get("description"),
    )


def _apply_scraped(existing: dict, scraped: dict) -> dict:
    """Fold a freshly scraped row onto the document already on file.

    The page is authoritative for the fields it publishes, but a blank cell
    never wipes a value we already hold, and keys the parser does not produce
    (``url_gh``, anything hand-added) are carried through. ``section`` is the
    exception: the parser only sets it for documents under a later table, so
    its absence is meaningful and it is dropped when the page no longer files
    the document under a heading.
    """
    merged = dict(existing)
    for key, value in scraped.items():
        if value is not None and value != "":
            merged[key] = value
    if "section" not in scraped:
        merged.pop("section", None)
    return merged


def merge_documents(
    existing: list[dict], scraped: list[dict], key=document_key
) -> list[dict]:
    """Merge a freshly scraped document list onto the one already on file.

    The scraped list drives the contents and ordering, but the merge is
    **additive**: a document that has dropped off the tribunal's table is kept,
    re-inserted where it used to sit relative to the documents that remain.
    The tribunal routinely prunes its filings table — superseded indexes, say —
    and those filings are still part of the matter's history, still mirrored
    under ``data/raw/matters/`` and still linked from the merger timeline, so
    losing them from the record would silently erase timeline events.

    Documents that survive on the page are refreshed from the scrape (see
    :func:`_apply_scraped`), which is what carries hand-added local mirror
    paths (``url_gh``) over a re-scrape.

    To drop a document for good, delete it from ``tribunal_appeals.json`` by
    hand — it will not come back unless the tribunal republishes it.

    ``key`` identifies a document across runs; the Federal Court scraper
    passes its own, since the portal's documents filed carry no link.
    """
    existing = list(existing or [])
    scraped_by_key = {key(doc): doc for doc in scraped}

    # Start from the scraped list, refreshed with anything we already held.
    existing_by_key = {key(doc): doc for doc in existing}
    merged = [
        _apply_scraped(existing_by_key[key(doc)], doc)
        if key(doc) in existing_by_key
        else doc
        for doc in scraped
    ]
    merged_index = {key(doc): i for i, doc in enumerate(merged)}

    # Walk the old list backwards re-inserting whatever the page dropped, each
    # one immediately before the nearest document that followed it and is still
    # listed (or at the end, when nothing after it survived). Going backwards
    # keeps runs of consecutive dropped documents in their original order,
    # since each insert lands at the same index as the one before it.
    anchor = len(merged)
    for doc in reversed(existing):
        doc_key = key(doc)
        if doc_key in scraped_by_key:
            anchor = merged_index[doc_key]
            continue
        merged.insert(anchor, doc)
        merged_index = {key(d): i for i, d in enumerate(merged)}

    return merged


def dropped_documents(
    existing: list[dict], scraped: list[dict], key=document_key
) -> list[dict]:
    """Return the documents on file that the scraped page no longer lists."""
    scraped_keys = {key(doc) for doc in scraped}
    return [doc for doc in (existing or []) if key(doc) not in scraped_keys]


def matter_label(merger_id: str, record: dict) -> str:
    """How a run's output names one tribunal matter, e.g. ``MN-65005 (ACT 3 of 2026)``.

    A merger can have more than one matter, so the merger_id alone doesn't say
    which page a line is about.
    """
    number = record.get("tribunal_number")
    return f"{merger_id} ({number})" if number else merger_id


def snapshot_name(merger_id: str, url: str) -> str:
    """File stem for a page snapshot: the merger_id plus the matter's URL slug.

    ``MN-65005-act-3-of-2026`` — unique per matter, where the merger_id alone
    would let a merger's second matter overwrite its first.
    """
    slug = urlparse(url).path.rstrip("/").rsplit("/", 1)[-1]
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", slug).strip("-")
    return f"{merger_id}-{slug}" if slug else merger_id


# How long after a matter's concluded_date it is still scraped. Its status is
# set by hand, usually on the day the Tribunal decides, and the reasons (or a
# corrected version) can be published on the matter page some days later.
CONCLUDED_GRACE_DAYS = 45

# What a document has to be called to be the Tribunal's decision, and a filer
# that means the Tribunal itself (blank or a placeholder dash). Mirrors
# decisionDocumentRank / isTribunalIssued in frontend/src/utils/mergerOutcome.js.
_DECISION_TITLE = re.compile(r"\b(determination|decision|reasons|judgment)\b", re.IGNORECASE)
_SUMMARY_TITLE = re.compile(r"\bsummary\b", re.IGNORECASE)
_TRIBUNAL_FILER = re.compile(r"^[\s\-–—]*$|tribunal", re.IGNORECASE)


def awaiting_full_decision(record: dict) -> bool:
    """True while a summary is all the Tribunal has published of its decision.

    The full reasons follow once the parties have had confidential material
    redacted, which has no set timetable. Only documents dated from the
    ``concluded_date`` count, since rulings made along the way are titled
    "Determination" too.
    """
    concluded = normalise_date(record.get("concluded_date"))
    if not concluded:
        return False
    titles = [
        doc.get("description") or ""
        for doc in record.get("documents") or []
        if (doc.get("date") or "")[:10] >= concluded
        and _TRIBUNAL_FILER.search(doc.get("filed_by") or "")
        and _DECISION_TITLE.search(doc.get("description") or "")
    ]
    return bool(titles) and all(_SUMMARY_TITLE.search(title) for title in titles)


def unmirrored_documents(record: dict) -> list[str]:
    """Every mirrorable document on file with a link but no local copy yet.

    Off-domain links are deliberately never mirrored (see ``is_safe_document_url``),
    so they must not keep a concluded matter unsettled forever.
    """
    return [
        doc["url"]
        for doc in record.get("documents") or []
        if doc.get("url")
        and not doc.get("url_gh")
        and is_safe_document_url(doc["url"])
    ]


def is_settled(record: dict, today: date | None = None) -> bool:
    """A concluded matter with nothing left to fetch, which a scheduled run
    skips: ``status`` is ``concluded`` (set by hand; see
    :func:`scripts.constants.tribunal.is_current_appeal`), more than
    :data:`CONCLUDED_GRACE_DAYS` have passed since its ``concluded_date``
    (when it has one), every document we mirror has been, and the decision
    isn't still only a summary (:func:`awaiting_full_decision`)."""
    if (
        is_current_appeal(record)
        or unmirrored_documents(record)
        or awaiting_full_decision(record)
    ):
        return False
    concluded = normalise_date(record.get("concluded_date"))
    if concluded:
        try:
            concluded_on = date.fromisoformat(concluded)
        except ValueError:
            return False
        if (today or date.today()) <= concluded_on + timedelta(days=CONCLUDED_GRACE_DAYS):
            return False
    return True


def matter_key(merger_id: str, record: dict) -> tuple[str, str]:
    """Identify one tribunal matter across a run: ``(merger_id, tribunal_url)``."""
    return (merger_id, record.get("tribunal_url") or "")


async def scrape_matters(
    targets: list[tuple[str, dict]], do_download: bool
) -> tuple[dict[tuple[str, str], list[dict]], list[str], list[tuple[str, str]]]:
    """Drive one Chrome across every target matter page.

    ``targets`` holds ``(merger_id, record)`` for each tribunal matter to
    scrape; a merger appears once per matter. Returns ``(scraped, failed,
    unmirrored)`` where ``scraped`` maps :func:`matter_key` → parsed document
    list (already carrying ``url_gh`` for anything downloaded), ``failed``
    labels the matters whose page couldn't be fetched (:func:`matter_label`),
    and ``unmirrored`` holds ``(merger_id, url)`` for each tribunal-hosted
    document that was recorded but couldn't be downloaded. Matters whose page
    parsed to zero documents are omitted from all three (left untouched).

    Documents are mirrored into the *merger's* directory whichever matter they
    came from, since that is where the detail page serves them from.
    """
    if uc is None:
        raise RuntimeError(
            "nodriver is not installed; run "
            "`pip install -r scripts/requirements-tribunal.txt`"
        )

    chrome_path = find_chrome()
    port = free_port()
    user_data_dir = tempfile.mkdtemp(prefix="cf-tribunal-")
    proc = launch_chrome(chrome_path, port, user_data_dir)

    if not wait_for_devtools(port):
        print("ERROR: Chrome DevTools endpoint never became ready", flush=True)
        try:
            proc.terminate()
        except Exception:
            pass
        # Nothing could be fetched — every target is a failure.
        return {}, [matter_label(mid, rec) for mid, rec in targets], []

    try:
        browser = await _with_timeout(
            uc.start(host="127.0.0.1", port=port, browser_executable_path=chrome_path),
            "uc.start",
        )
    except Exception as e:
        print(f"ERROR: could not attach to Chrome: {e}", flush=True)
        try:
            proc.terminate()
        except Exception:
            pass
        # Nothing could be fetched — every target is a failure.
        return {}, [matter_label(mid, rec) for mid, rec in targets], []

    scraped_by_key: dict[tuple[str, str], list[dict]] = {}
    failed: list[str] = []
    unmirrored: list[tuple[str, str]] = []
    session_headers: dict | None = None
    # (merger_id, decision URL) -> url_gh, so a decision filed in two matters
    # of one merger (MN-65005's ACT 3 and ACT 4 share their directions) is
    # followed once.
    judgments: dict[tuple[str, str], str] = {}

    try:
        for mid, record in targets:
            label = matter_label(mid, record)
            url = record.get("tribunal_url")
            if not url:
                print(f"Skipping {label}: no tribunal_url")
                continue

            print(f"Scraping {label}: {url}", flush=True)
            tab, html = await fetch_page(browser, fresh_page_url(url))
            if html is None:
                print(
                    f"  FAILED: challenge did not clear for {label} ({url})",
                    file=sys.stderr,
                )
                gha_warning(
                    f"scrape_tribunal: Cloudflare challenge did not clear for "
                    f"{label} ({url})"
                )
                failed.append(label)
                continue

            await log_cache_headers(tab, url)
            save_page_snapshot(snapshot_name(mid, url), html)
            scraped = parse_matter_page(html, url)
            missed = unparsed_document_links(html, url, scraped)
            if missed:
                print(
                    f"  Warning: {len(missed)} document link(s) on the page "
                    f"are outside any recognised document table and were "
                    f"not recorded:",
                    file=sys.stderr,
                )
                for link_url, text in missed:
                    print(f"    {text or '(no link text)'}: {link_url}", file=sys.stderr)
                gha_warning(
                    f"scrape_tribunal: {len(missed)} document link(s) for {label} "
                    f"were not parsed (outside a recognised document table): "
                    f"{summarise_urls([u for u, _ in missed])}"
                )
            if not scraped:
                print(
                    f"  Warning: no documents parsed for {label}; leaving existing "
                    f"entry untouched (the page layout may have changed).",
                    file=sys.stderr,
                )
                continue

            # Mirror each document into data/raw/matters/{mid}/. The fetch runs
            # inside the page that just cleared the challenge, so Cloudflare
            # serves it as an ordinary browser request; the requests-based path
            # is only a fallback, since replaying the browser's cookies from
            # Python is fingerprinted and answered with 403.
            if do_download:
                missing: list[str] = []
                # Visiting a document to clear a challenge costs a page load
                # each way, and one clearance covers the whole origin, so it is
                # worth doing at most once per matter: if it doesn't help the
                # first document it won't help the next.
                visited_to_clear = False
                # The tribunal's own decisions link to a Federal Court judgment
                # rather than a file (see download_judgment). Following one
                # costs several page loads, so a decision mirrored on an
                # earlier run is taken from the record instead.
                on_file = {
                    d["url"]: d.get("url_gh")
                    for d in record.get("documents") or []
                    if d.get("url")
                }
                for doc in scraped:
                    if not doc.get("url"):
                        continue
                    if judgment_page_url(doc["url"]):
                        url_gh = existing_mirror(
                            mid, on_file.get(doc["url"])
                        ) or judgments.get((mid, doc["url"]))
                        if url_gh is None:
                            url_gh = await download_judgment(browser, mid, doc["url"])
                            if url_gh:
                                judgments[(mid, doc["url"])] = url_gh
                        if url_gh:
                            doc["url_gh"] = url_gh
                        else:
                            missing.append(doc["url"])
                        continue
                    url_gh = await download_document_via_browser(tab, mid, doc["url"])
                    if (
                        url_gh is None
                        and not visited_to_clear
                        and is_safe_document_url(doc["url"])
                    ):
                        visited_to_clear = True
                        tab = (
                            await clear_challenge_by_visiting(
                                browser, doc["url"], url
                            )
                            or tab
                        )
                        # The visit may have earned new clearance cookies, so
                        # the ones read for an earlier matter are out of date.
                        session_headers = None
                        url_gh = await download_document_via_browser(
                            tab, mid, doc["url"]
                        )
                    if url_gh is None:
                        if session_headers is None:
                            session_headers = await browser_session_headers(
                                browser, tab
                            )
                        url_gh = download_document(mid, doc["url"], session_headers)
                    if url_gh:
                        doc["url_gh"] = url_gh
                    elif is_safe_document_url(doc["url"]):
                        # Off-domain links are deliberately never mirrored, so
                        # only a tribunal-hosted file that didn't land counts.
                        missing.append(doc["url"])

                if missing:
                    unmirrored.extend((mid, url) for url in missing)
                    gha_warning(
                        f"scrape_tribunal: {len(missing)} document(s) for {label} "
                        f"were recorded without a local mirror: "
                        f"{summarise_urls(missing)}"
                    )

            scraped_by_key[matter_key(mid, record)] = scraped
            sections = sorted({d["section"] for d in scraped if d.get("section")})
            summary = f"  Parsed {len(scraped)} document(s)"
            if sections:
                summary += f" across sections: {', '.join(sections)}"
            print(summary, flush=True)
    finally:
        try:
            browser.stop()
        except Exception:
            pass
        try:
            proc.terminate()
        except Exception:
            pass

    return scraped_by_key, failed, unmirrored


def scrape(
    merger_ids: list[str] | None,
    dry_run: bool,
    download: bool = True,
    include_concluded: bool = False,
) -> int:
    raw, records = load_appeals()

    if merger_ids:
        unknown = [mid for mid in merger_ids if mid not in records]
        for mid in unknown:
            print(f"Warning: {mid} is not in tribunal_appeals.json", file=sys.stderr)
        selected = [mid for mid in merger_ids if mid in records]
    else:
        selected = list(records)

    # One target per tribunal matter. The records are the raw dict's own
    # objects (appeal_records doesn't copy), so updating one updates ``raw``.
    # A concluded matter is skipped once settled (see is_settled); naming its
    # merger_id, or --include-concluded, still scrapes it.
    targets = []
    for mid in selected:
        for record in appeal_records(records[mid]):
            if not record.get("tribunal_url"):
                continue
            if not (merger_ids or include_concluded) and is_settled(record):
                print(f"Skipping {matter_label(mid, record)}: concluded")
                continue
            targets.append((mid, record))

    if not targets:
        print("No tribunal matters with a tribunal_url to scrape.")
        return 0

    # nodriver wants the loop uc.loop() makes (and sets as current). The
    # Runner closes it afterwards as asyncio.run would: leftover tasks
    # cancelled, async generators shut down, loop closed.
    with asyncio.Runner(loop_factory=uc.loop) as runner:
        scraped_by_key, failed, unmirrored = runner.run(
            scrape_matters(targets, do_download=download and not dry_run)
        )

    changed = 0
    delisted: list[tuple[str, dict]] = []
    for mid, record in targets:
        scraped = scraped_by_key.get(matter_key(mid, record))
        if scraped is None:
            continue
        label = matter_label(mid, record)
        dropped = dropped_documents(record.get("documents"), scraped)
        delisted.extend((label, doc) for doc in dropped)
        if dropped:
            gha_warning(
                f"scrape_tribunal: {len(dropped)} document(s) for {label} are no "
                f"longer listed on the tribunal page and have been kept: "
                f"{summarise_urls([d['url'] for d in dropped if d.get('url')])}"
            )
        merged = merge_documents(record.get("documents"), scraped)
        if merged != record.get("documents"):
            record["documents"] = merged
            changed += 1

    if dry_run:
        print(f"\nDry run: {changed} entr(y/ies) would change; nothing written.")
    elif changed:
        with open(TRIBUNAL_APPEALS_JSON, "w", encoding="utf-8") as f:
            json.dump(raw, f, indent=2, ensure_ascii=False)
            f.write("\n")
        print(f"\nUpdated {changed} entr(y/ies) in {TRIBUNAL_APPEALS_JSON}")
    else:
        print("\nNo changes.")

    if delisted:
        # Kept, not dropped — see merge_documents. Reported so a document
        # disappearing from the tribunal's table is a visible event rather than
        # something only a diff of the raw JSON would reveal (there won't be
        # one: the record is unchanged).
        print(
            f"\n{len(delisted)} document(s) are no longer listed on the "
            f"tribunal page and were kept on file:",
            file=sys.stderr,
        )
        for matter, doc in delisted:
            label = doc.get("description") or doc.get("url") or "(untitled)"
            print(f"  {matter}: {doc.get('date') or '?'} — {label}", file=sys.stderr)

    if unmirrored:
        # Not fatal: the document is still recorded with its tribunal ``url``,
        # and the next run retries anything without a local file. Surfaced so a
        # persistently unmirrored document doesn't sit unnoticed behind a green
        # run — each one also raised a ::warning:: annotation above.
        print(
            f"\n{len(unmirrored)} document(s) recorded without a local mirror "
            f"(will be retried next run):",
            file=sys.stderr,
        )
        for mid, url in unmirrored:
            print(f"  {mid}: {url}", file=sys.stderr)

    if failed:
        # A distinct, non-zero exit so callers (the workflow, in particular)
        # can tell "ran clean, genuinely nothing new" apart from "one or more
        # fetches failed". See the FAILED lines above (and any GitHub Actions
        # ::warning:: annotations) for per-matter diagnostics.
        print(
            f"\n{len(failed)} of {len(targets)} matter(s) failed to fetch: "
            f"{', '.join(failed)}",
            file=sys.stderr,
        )
        return 2

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "merger_ids",
        nargs="*",
        help="Optional merger_ids whose matters to scrape (default: every matter with a tribunal_url).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse and report changes without writing the JSON or downloading files.",
    )
    parser.add_argument(
        "--no-download",
        action="store_true",
        help="Record document metadata only; do not download the linked files.",
    )
    parser.add_argument(
        "--include-concluded",
        action="store_true",
        help=(
            "Also scrape concluded matters (by default skipped once every document "
            f"is mirrored and {CONCLUDED_GRACE_DAYS} days have passed since concluded_date, "
            "unless only a summary of the decision is out)."
        ),
    )
    args = parser.parse_args()

    if uc is None:
        print(
            "ERROR: nodriver is not installed; run "
            "`pip install -r scripts/requirements-tribunal.txt`",
            file=sys.stderr,
        )
        return 1

    return scrape(
        args.merger_ids or None,
        args.dry_run,
        download=not args.no_download,
        include_concluded=args.include_concluded,
    )


if __name__ == "__main__":
    raise SystemExit(main())
