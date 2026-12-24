import os
import json
import sys
import argparse
from concurrent.futures import ProcessPoolExecutor
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse, unquote
import unicodedata
import re
import time
from datetime import datetime, timedelta, timezone
from markdownify import markdownify as md
from scripts.parse.parse_determination import parse_determination_pdf
from scripts.parse.parse_phase2_notice import parse_phase2_notice_pdf
from scripts.parse.parse_nocc import (
    process_all_noccs,
    _build_caches_from_existing as _build_nocc_caches,
    _DEFAULT_CACHE_PATH as _NOCC_CACHE_PATH,
)
from scripts.parse.parse_questionnaire import (
    process_all_questionnaires,
    build_cache_payload as _build_q_cache_payload,
    _build_caches_from_existing as _build_q_caches,
    _DEFAULT_CACHE_PATH as _Q_CACHE_PATH,
)
from scripts.normalization import clean_merger_name, normalize_determination, normalize_dashes
from scripts.constants.site import REPO, mergers_fyi_url
# Aliased: main() keeps the result in a local of the bare name.
from scripts.cutoff import (
    CASE_NUMBER,
    is_waiver_merger,
    parse_matter_ids,
    skipped_merger_ids as cutoff_skipped_merger_ids,
)
from scripts import document_versions
from scripts.merger_filters import load_mergers, save_mergers
from scripts.date_utils import parse_text_to_iso, parse_iso_datetime
from scripts.generate.static_data.enrichment import is_phase_2_referral_event
from scripts.constants import merger_status
from scripts import accc_http, stage_determinations
from scripts.questionnaire_probe import probe_questionnaire

BASE_URL = "https://www.accc.gov.au"
MATTERS_DIR = "./data/raw/matters"


# Every character is_safe_filename() accepts after the first: word characters,
# accented Latin, the three dash forms, both apostrophes, and ". (),". Kept
# beside that regex so the validator and the sanitiser can never drift apart.
_ALLOWED_FILENAME_CHARS = r"\w\u00C0-\u00FF\u002D\u2013\u2014\u0027\u2019. (),"
_DISALLOWED_FILENAME_CHARS = f"[^{_ALLOWED_FILENAME_CHARS}]"


def is_safe_filename(filename):
    """
    Validate filename to prevent path traversal attacks.
    Only allows alphanumeric characters, spaces, dots, hyphens, and underscores.
    Rejects filenames with path traversal sequences or suspicious patterns.
    """
    if not filename or not isinstance(filename, str):
        return False

    # Reject empty or whitespace-only filenames
    if not filename.strip():
        return False

    # Reject path traversal sequences
    if '..' in filename or '/' in filename or '\\' in filename:
        return False

    # Reject consecutive spaces (should be normalized by sanitize_filename)
    if '  ' in filename:
        return False

    # Allow hyphens, en-dashes, em-dashes, apostrophes, and accented Latin chars
    if not re.match(r'^[a-zA-Z0-9\u00C0-\u00FF][' + _ALLOWED_FILENAME_CHARS + r']*\.[a-zA-Z0-9]+$', filename):
        return False

    # Filename should not exceed reasonable length
    if len(filename) > 255:
        return False

    return True


def sanitize_filename(filename):
    """
    Sanitize a filename by replacing problematic characters with safe alternatives.
    Preserves the file extension and returns a filename that passes is_safe_filename().

    Characters replaced:
    - Colons (:) -> hyphen (-) - problematic on Windows
    - Ampersands (&) -> 'and' - not allowed in safe filename regex
    - Percent signs (%) -> 'pct' - not allowed in safe filename regex
    - Anything else is_safe_filename() rejects -> dropped

    Returns None if the filename cannot be sanitized (e.g., path traversal attempts).
    """
    if not filename or not isinstance(filename, str):
        return None

    # Normalize Unicode to prevent bypass via homoglyphs or decomposed characters
    filename = unicodedata.normalize('NFKC', filename)

    # Reject empty or whitespace-only filenames
    if not filename.strip():
        return None

    # Reject path separators - a name carrying one can't be sanitised safely.
    # Runs of dots are collapsed further down instead of rejected: without a
    # separator they cannot traverse anywhere, and the ACCC ships names that
    # end an abbreviation right before the extension (MN-30030's "... -
    # AtaiBeckley Inc..docx"), which is a full stop, not an attack.
    if '/' in filename or '\\' in filename:
        return None

    # Replace colons with hyphens (common in document titles like "Company: Document")
    sanitized = filename.replace(':', ' -')

    # Replace ampersands with 'and' (common in company names like "Toyota & Ford")
    sanitized = sanitized.replace('&', 'and')

    # Replace percent signs with 'pct' (common in titles like "50% acquisition")
    sanitized = sanitized.replace('%', 'pct')

    # Drop anything else is_safe_filename() won't accept, rather than giving up
    # on the whole filename. The ACCC names attachments after the parties, so a
    # company name carrying punctuation the allow-list doesn't cover reaches
    # here: MN-75054's "I Squared Capital - oOh!media - third-party
    # questionnaire.pdf" failed to sanitise over the "!" alone, which silently
    # skipped the download and left the consultation event with no PDF behind
    # it. There is no sensible word to substitute for a stray "!" or "?" the way
    # there is for "&", so drop it and keep the rest of the name.
    sanitized = re.sub(_DISALLOWED_FILENAME_CHARS, '', sanitized)

    # The first character has its own, narrower allow-list, so a name left
    # starting with "-" or "_" (or with a space, after the removals above) is
    # still not safe; trim until it is.
    sanitized = re.sub(r'^[^a-zA-Z0-9\u00C0-\u00FF]+', '', sanitized)

    # Clean up any double spaces that might result
    while '  ' in sanitized:
        sanitized = sanitized.replace('  ', ' ')

    sanitized = sanitized.strip()

    # Filename should not exceed reasonable length
    if len(sanitized) > 255:
        # Truncate but preserve extension
        name, ext = os.path.splitext(sanitized)
        max_name_len = 255 - len(ext)
        sanitized = name[:max_name_len] + ext

    # Collapse runs of dots to one, last of all: this is what keeps
    # is_safe_filename()'s ".." rejection from throwing away a legitimate name
    # ("Inc..docx" becomes "Inc.docx"), and every step above can push two dots
    # together — dropping a disallowed character ("Inc.!.docx"), or truncating
    # a long name back to a trailing dot before the extension is re-appended.
    sanitized = re.sub(r'\.{2,}', '.', sanitized)

    # Verify the sanitized filename is safe
    if not is_safe_filename(sanitized):
        return None

    return sanitized


def is_safe_url(url):
    """Validate that a URL points to an allowed domain to prevent SSRF attacks."""
    parsed = urlparse(url)
    hostname = parsed.hostname
    return (parsed.scheme in ('http', 'https')
            and hostname is not None
            and (hostname == 'accc.gov.au' or hostname.endswith('.accc.gov.au')))


def _is_determination_attachment(event_title: str | None, filename: str) -> bool:
    """Whether an attachment is a determination PDF worth parsing for a
    commission-division sentence and table content.

    The event title doesn't always say "determination" — some are titled
    with just the merger name (e.g. "Carlyle - BASF Coatings") even though
    the attached PDF plainly is one — so this also falls back to the
    attachment's own filename, which reliably does (e.g. "Foo -
    Determination - 1 Jan 2026.pdf").
    """
    if not filename.lower().endswith('.pdf'):
        return False
    if event_title and 'determination' in event_title.lower():
        return True
    return 'determination' in filename.lower()


# Delays before each retry of an attachment download. The ACCC answers 503 for
# a few moments while a newly published document propagates (WA-90039's
# determination did, on the run triggered by the register email announcing it),
# and a download that fails on that run is not retried until extraction next
# runs, which a quiet scheduled run skips.
DOWNLOAD_RETRY_DELAYS = (5, 15, 30)


def _is_transient_download_error(error) -> bool:
    """Whether a failed attachment download is worth retrying.

    A server error or a dropped connection may clear on its own; a 4xx (the
    link is wrong, or Akamai has refused us) will not.
    """
    response = getattr(error, 'response', None)
    status = getattr(response, 'status_code', None)
    return status is None or status >= 500


def _fetch_to_file(url, local_filepath):
    """Download ``url`` to ``local_filepath``, retrying transient failures.

    Written to a temporary file and renamed into place, so a download cut off
    part-way never leaves a truncated file behind: an existing file is taken as
    already downloaded and would never be fetched again. Raises the last
    ``accc_http.RequestException`` once the retries are spent.
    """
    temp_filepath = f"{local_filepath}.part"
    for attempt, delay in enumerate((*DOWNLOAD_RETRY_DELAYS, None)):
        try:
            response = accc_http.get(url, stream=True, timeout=30)
            response.raise_for_status()
            with open(temp_filepath, 'wb') as f_out:
                for chunk in response.iter_content(chunk_size=8192):
                    f_out.write(chunk)
            os.replace(temp_filepath, local_filepath)
            return
        except accc_http.RequestException as e:
            if os.path.exists(temp_filepath):
                os.remove(temp_filepath)
            if delay is None or not _is_transient_download_error(e):
                raise
            print(f"Retrying {url} in {delay}s (attempt {attempt + 1} failed: {e})",
                  file=sys.stderr)
            time.sleep(delay)


def download_attachment(merger_id, attachment_url, event_title=None, cached_determination_data=None):
    """
    Downloads an attachment if it doesn't already exist locally.
    If it's a determination PDF, also parses it to extract commission division and table content.

    Phase 2 Notice PDFs are downloaded here too but parsed later, in the
    enrich phase (see ``extract_phase2_notice_data``) — unlike determinations,
    parsing one can require the Tesseract OCR fallback (see
    parse_phase2_notice.py), so it's kept out of this always-runs download
    path to avoid making that a hard dependency of every scrape.

    Args:
        merger_id: The merger ID
        attachment_url: URL to download
        event_title: Title of the event (used to detect determination PDFs)
        cached_determination_data: Previously-parsed determination data for this
            attachment. When provided, parse_determination_pdf() is skipped and
            this value is returned as-is for determination PDFs.

    Returns:
        Dictionary with parsed determination data if applicable, None otherwise
    """
    if not merger_id or not attachment_url:
        return None

    if not is_safe_url(attachment_url):
        print(f"Warning: Rejecting URL with disallowed domain: {attachment_url}", file=sys.stderr)
        return None

    determination_data = None

    try:
        # Create a directory for the merger's attachments
        attachment_dir = os.path.join(MATTERS_DIR, merger_id)
        os.makedirs(attachment_dir, exist_ok=True)

        # Get filename from URL and construct local path
        # Security: Decode URL first, then extract basename, then sanitize
        parsed_url = urlparse(attachment_url)
        decoded_path = unquote(parsed_url.path)
        original_filename = os.path.basename(decoded_path).strip()  # Strip accidental leading/trailing whitespace

        # Security: Sanitize filename to prevent path traversal and handle problematic characters
        if is_safe_filename(original_filename):
            filename = original_filename
        else:
            filename = sanitize_filename(original_filename)
            if filename is None:
                print(f"Warning: Unsafe filename could not be sanitized: {original_filename}", file=sys.stderr)
                return None

        local_filepath = os.path.join(attachment_dir, filename)

        # Check if the file already exists before downloading
        if not os.path.exists(local_filepath):
            _fetch_to_file(attachment_url, local_filepath)

        # Check if this is a determination PDF and parse it.
        is_determination = _is_determination_attachment(event_title, filename)

        if is_determination and os.path.exists(local_filepath):
            if cached_determination_data is not None:
                determination_data = cached_determination_data
            else:
                try:
                    determination_data = parse_determination_pdf(local_filepath)
                except Exception as e:
                    print(f"Error parsing determination PDF {filename}: {e}", file=sys.stderr)
                    determination_data = None

    except accc_http.RequestException as e:
        print(f"Error downloading {attachment_url}: {e}", file=sys.stderr)
    except IOError as e:
        print(f"Error saving file {local_filepath}: {e}", file=sys.stderr)

    return determination_data


def get_serve_filename(original_filename: str) -> str:
    """
    Determine the filename to serve to users.
    For DOCX files, returns the PDF filename (conversion handled by separate workflow).
    For other files, returns the original filename.
    """
    if original_filename.lower().endswith('.docx'):
        # Return PDF filename - conversion workflow will create it
        return os.path.splitext(original_filename)[0] + '.pdf'
    return original_filename


FROZEN_EVENTS_MERGERS_PATH = 'data/frozen_events_mergers.json'

# Known determination dates for mergers where the ACCC page is unlikely to be corrected
KNOWN_DETERMINATION_DATES = {
    'MN-15002': '2026-02-19T12:00:00Z',  # Google - Wiz: approved 19 Feb 2026, date never added to page
}

# Known notification dates for mergers whose ACCC page never publishes one.
# Loaded from data/known_notification_dates.json, which fix_missing_notification_dates.py
# keeps up to date via an automated PR (the missing-notification-dates detection
# step at the end of .github/workflows/pipeline.yml).
KNOWN_NOTIFICATION_DATES_PATH = 'data/known_notification_dates.json'


def _load_known_notification_dates():
    try:
        with open(KNOWN_NOTIFICATION_DATES_PATH, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return {
            merger_id: entry['date']
            for merger_id, entry in data.items()
            if isinstance(entry, dict) and entry.get('date')
        }
    except FileNotFoundError:
        return {}
    except Exception as e:
        print(f"Warning: could not load {KNOWN_NOTIFICATION_DATES_PATH}: {e}", file=sys.stderr)
        return {}


KNOWN_NOTIFICATION_DATES = _load_known_notification_dates()


def _parse_freeze_spec(value):
    """Interpret a frozen_events_mergers.json entry's freeze setting.

    Returns:
        True       -> freeze every event for the merger (existing behaviour).
        set[str]   -> freeze only the events whose ``title`` is in the set; all
                      other events are still merged/updated from the scraped page.
        None       -> not frozen (the entry only carries field overrides / a comment).
    """
    if not isinstance(value, dict):
        # A bare/empty value (e.g. ``{}`` shorthand) freezes all events.
        return True
    if not value:
        return True
    freeze = value.get('freeze_events')
    if isinstance(freeze, list):
        # Selective freeze: a list of event titles to preserve.
        titles = {t for t in freeze if isinstance(t, str) and t}
        return titles or None
    if freeze:
        return True
    return None


def _freeze_spec_for(frozen_events_mergers, merger_id):
    """Return the freeze spec for ``merger_id`` (True, a set of titles, or None).

    Accepts either the dict returned by :func:`_load_frozen_events_mergers`
    (merger_id -> spec) or a plain collection of merger IDs, in which case
    membership means "freeze all events" (legacy behaviour used by tests).
    """
    if not frozen_events_mergers:
        return None
    if isinstance(frozen_events_mergers, dict):
        return frozen_events_mergers.get(merger_id)
    return True if merger_id in frozen_events_mergers else None


def _load_frozen_events_mergers():
    """Load frozen-events and field-override data from frozen_events_mergers.json.

    Returns:
        tuple: (frozen_specs, field_overrides)
            frozen_specs: dict mapping merger IDs to a freeze spec. The spec is
                ``True`` to freeze every event, or a set of event titles to freeze
                only those specific events while still updating the rest from the
                scraped page. An entry with an empty dict, ``freeze_events: true``,
                or a bare value freezes all events; ``freeze_events: ["title", ...]``
                freezes only the listed events.
            field_overrides: dict mapping merger IDs to dicts of field values that should
                replace whatever the scraper finds.  Any key other than ``freeze_events``
                (and keys starting with ``_``) is treated as a field override.
    """
    try:
        with open(FROZEN_EVENTS_MERGERS_PATH, 'r', encoding='utf-8') as f:
            data = json.load(f)
        frozen_specs = {}
        field_overrides = {}
        for k, v in data.items():
            if k.startswith('_'):
                continue
            spec = _parse_freeze_spec(v)
            if spec is not None:
                frozen_specs[k] = spec
            if isinstance(v, dict):
                overrides = {fk: fv for fk, fv in v.items()
                             if fk != 'freeze_events' and not fk.startswith('_')}
                if overrides:
                    field_overrides[k] = overrides
        return frozen_specs, field_overrides
    except FileNotFoundError:
        return {}, {}
    except Exception as e:
        print(f"Warning: could not load {FROZEN_EVENTS_MERGERS_PATH}: {e}", file=sys.stderr)
        return {}, {}


def _extract_basic_info(soup):
    """Extract URL, name, status, and merger ID from the parsed HTML."""
    data = {}

    canonical_link = soup.find('link', rel='canonical')
    if canonical_link and canonical_link.has_attr('href'):
        data['url'] = canonical_link['href']

    name_tag = soup.find('h1', class_='page-title')
    data['merger_name'] = clean_merger_name(name_tag.get_text(strip=True)) if name_tag else None

    status_tag = soup.select_one('.field--name-field-acccgov-merger-status .field__item')
    data['status'] = status_tag.get_text(strip=True) if status_tag else None

    id_tag = soup.select_one('.field--name-dynamic-token-fieldnode-acccgov-merger-id .field__item')
    data['merger_id'] = id_tag.get_text(strip=True) if id_tag else None

    quick_code = _extract_quick_code(soup)
    if quick_code:
        data['quick_code'] = quick_code

    return data


_QUICK_CODE_PATTERN = re.compile(r'\bQC\s*(\d+)\b')


def _extract_quick_code(soup):
    """The ACCC's "Quick Code" for the page, e.g. ``'181771'`` for "QC 181771".

    Every accc.gov.au page carries one in a block below the article; searching
    the ACCC site for it goes straight to the page. Returned as the digits
    only (a string, since it is an identifier, not a quantity), or None when
    the block is missing.
    """
    block = soup.select_one('.accc-quick-code')
    if not block:
        return None
    match = _QUICK_CODE_PATTERN.search(block.get_text(' ', strip=True))
    return match.group(1) if match else None


def _extract_dates_and_status(soup, merger_id, existing_merger_data):
    """Extract dates, stage, determination info, and page modification time."""
    data = {}

    date_tag = soup.find('div', class_='field--name-field-acccgov-pub-reg-date')
    if date_tag and date_tag.find('time'):
        data['effective_notification_datetime'] = date_tag.find('time')['datetime']

    # Use known hardcoded date if the page is missing the notification date
    if not data.get('effective_notification_datetime') and merger_id in KNOWN_NOTIFICATION_DATES:
        data['effective_notification_datetime'] = KNOWN_NOTIFICATION_DATES[merger_id]

    # Preserve original_notification_datetime from existing data if already set,
    # otherwise initialise it from the current effective_notification_datetime.
    if existing_merger_data and existing_merger_data.get('original_notification_datetime'):
        data['original_notification_datetime'] = existing_merger_data['original_notification_datetime']
    else:
        data['original_notification_datetime'] = data.get('effective_notification_datetime')

    stage_tag = soup.find('div', class_='field--name-field-acquisition-stage')
    data['stage'] = stage_tag.get_text(strip=True, separator=' ',).replace('Stage ', '') if stage_tag else None
    if not data['stage'] and existing_merger_data:
        # Keep the last known stage if the tag disappears, like the deadline
        # below: a Phase 2 determination would otherwise be filed as Phase 1.
        data['stage'] = existing_merger_data.get('stage')

    end_date_tag = soup.find('div', class_='field--name-field-acccgov-end-determination')
    if end_date_tag and end_date_tag.find('time'):
        data['end_of_determination_period'] = end_date_tag.find('time')['datetime']
    elif existing_merger_data and 'end_of_determination_period' in existing_merger_data:
        # Preserve from existing data (often removed from HTML after assessment completes)
        data['end_of_determination_period'] = existing_merger_data['end_of_determination_period']

    # The date the public benefit application was made, shown once a matter
    # reaches the public benefit phase (MN-65005 was the first). Kept from
    # existing data if the field later disappears, like the deadline above.
    pb_application_tag = soup.find('div', class_='field--name-field-acccgov-pub-benefit-date')
    if pb_application_tag and pb_application_tag.find('time'):
        data['public_benefit_application_date'] = pb_application_tag.find('time')['datetime']
    elif existing_merger_data and existing_merger_data.get('public_benefit_application_date'):
        data['public_benefit_application_date'] = existing_merger_data['public_benefit_application_date']

    determination_date_tag = soup.find('div', class_='field--name-field-acccgov-pub-reg-end-date')
    if determination_date_tag and determination_date_tag.find('time'):
        data['determination_publication_date'] = determination_date_tag.find('time')['datetime']

    determination_tag = soup.find('div', class_='field--name-field-acccgov-acquisition-deter')
    if determination_tag:
        raw_determination = determination_tag.get_text(strip=True)
        data['accc_determination'] = normalize_determination(raw_determination)
        if raw_determination and raw_determination != data['accc_determination']:
            data['accc_determination_raw'] = raw_determination

    # Use known hardcoded date if the page is missing the determination date
    if data.get('accc_determination') and not data.get('determination_publication_date'):
        if merger_id in KNOWN_DETERMINATION_DATES:
            data['determination_publication_date'] = KNOWN_DETERMINATION_DATES[merger_id]

    modified_meta = soup.find('meta', attrs={'name': 'dcterms.modified'})
    if modified_meta and modified_meta.has_attr('content'):
        data['page_modified_datetime'] = modified_meta['content']

    return data


# --- Consultation section: two ACCC page formats ----------------------------
#
# Old format: a free-text blurb (field_acccgov_consultation_text) stating the
# response deadline in prose, followed by a table of consultation documents
# using the same markup as the "Decisions and key events" table — so
# _scrape_events picked the questionnaire up as an ordinary attachment row.
#
# New format (rolled out page by page from Aug 2026; MN-40039 was among the
# first pages to be published with it): a structured consultation paragraph
# carrying its own header, description, status, open/closing dates and a
# questionnaire file reference. The document table is gone, so the questionnaire
# has to be read out of this section instead, and the deadline now comes from
# the "Closing date" field rather than from prose.
#
# Both formats must keep working while the rollout completes.

_CONSULTATION_HEADING = 'consultation'


def _has_class(tag, class_name):
    return tag.name == 'div' and class_name in (tag.get('class') or [])


def _class_matcher(class_name):
    return lambda tag: _has_class(tag, class_name)


def _consultation_section(soup):
    """Return the div wrapping the page's "Consultation" section, if present."""
    for heading in soup.find_all('h3', class_='border-bottom'):
        if heading.get_text(strip=True).lower() == _CONSULTATION_HEADING:
            return heading.parent
    return None


def _group_find(group, matcher):
    """First tag in ``group`` (a flat list of sibling tags) matching ``matcher``,
    searching each sibling itself and then its descendants."""
    for node in group:
        if matcher(node):
            return node
        found = node.find(matcher)
        if found:
            return found
    return None


def _group_field_time(group, field_name):
    """ISO datetime from a ``field--name-<field_name>`` field holding a <time>."""
    field = _group_find(group, _class_matcher(f'field--name-{field_name}'))
    time_tag = field.find('time') if field else None
    if time_tag and time_tag.has_attr('datetime'):
        return time_tag['datetime']
    return None


def _group_inline_field(group, label):
    """Value of a label/value pair rendered without a ``field--name-*`` class.

    The new consultation markup renders "Status" as a bare
    ``<div class="field field--label-inline">`` holding a ``field__label`` and a
    ``field__item``, so it can only be located by its label text.
    """
    def is_labelled_field(tag):
        if not _has_class(tag, 'field'):
            return False
        label_tag = tag.find('div', class_='field__label')
        return bool(label_tag) and label_tag.get_text(strip=True).lower() == label.lower()

    field = _group_find(group, is_labelled_field)
    if field is None:
        return None
    item = field.find('div', class_='field__item')
    return item.get_text(strip=True) if item else None


def _extract_consultations(soup):
    """Parse a new-format consultation section into a list of consultations.

    Each entry has ``title``, ``status``, ``open_date``, ``close_date`` and
    ``document_url`` (the questionnaire attachment, absolute).

    Returns ``[]`` for old-format pages, and for pages with no consultation at
    all — the ACCC now drops the whole section once a consultation closes,
    where it previously left behind a "the period ... has concluded" blurb.

    The section's children are flat: a consultation's fields are siblings of its
    ``<h4>`` header rather than being wrapped per consultation, so they are
    grouped by splitting the children at each header.
    """
    section = _consultation_section(soup)
    if section is None:
        return []

    groups = []
    current = None
    for child in section.children:
        if getattr(child, 'name', None) is None or child.name == 'h3':
            continue
        if child.name == 'h4':
            current = [child]
            groups.append(current)
        elif current is not None:
            current.append(child)

    consultations = []
    for group in groups:
        header = _group_find(group, _class_matcher('field--name-field-accc-header'))
        description = _group_find(
            group, _class_matcher('field--name-field-acccgov-description'))
        questionnaire = _group_find(
            group, _class_matcher('paragraph--type--acccgov-questionnaire'))
        link = questionnaire.find('a', href=True) if questionnaire else None

        consultations.append({
            'title': header.get_text(strip=True) if header else None,
            'description': description.get_text(strip=True) if description else None,
            'status': _group_inline_field(group, 'Status'),
            'open_date': _group_field_time(group, 'field-acccgov-consult-open-date'),
            'close_date': _group_field_time(group, 'field-acccgov-consult-close-date'),
            'document_url': urljoin(BASE_URL, link['href']) if link else None,
        })

    return consultations


def _extract_consultation_date(soup, existing_merger_data):
    """Extract consultation response due date, preserving existing data as fallback."""
    # New format: the closing date is a structured field. Take the latest when a
    # page carries more than one consultation, falling back to the deadline
    # stated in the consultation's own prose if the field is ever left empty.
    consultations = _extract_consultations(soup)
    close_dates = [c['close_date'] for c in consultations if c['close_date']]
    if not close_dates:
        close_dates = [
            iso for iso in (
                parse_text_to_iso(c['description'], include_time=True)
                for c in consultations if c['description']
            )
            if iso
        ]
    consultation_due_date = max(close_dates) if close_dates else None

    # Old format: the deadline is stated in prose in the consultation blurb.
    if not consultation_due_date:
        consultation_tag = soup.find('div', class_='field--name-field-acccgov-consultation-text')
        if consultation_tag:
            consultation_text = consultation_tag.get_text(strip=True)
            consultation_due_date = parse_text_to_iso(consultation_text, include_time=True)

    if consultation_due_date:
        return {'consultation_response_due_date': consultation_due_date}
    elif existing_merger_data and 'consultation_response_due_date' in existing_merger_data:
        # Preserve from existing data (often removed after consultation period ends)
        return {'consultation_response_due_date': existing_merger_data['consultation_response_due_date']}

    return {}


def _extract_parties(soup):
    """Extract acquirers, targets, and other parties."""
    def get_parties(field_name):
        parties = []
        container = soup.find('div', class_=field_name)
        if not container:
            return parties

        for item in container.find_all('div', class_='paragraph--type--acccgov-trader'):
            name = item.find('span', class_='field_acccgov_name').get_text(strip=True)
            acn_span = item.find_all('span')[-1]
            acn_text = acn_span.get_text(strip=True).replace('-', '').strip()
            party_type, number = (('ACN', acn_text.replace('ACN', '').strip()) if 'ACN' in acn_text else
                                ('ABN', acn_text.replace('ABN', '').strip()) if 'ABN' in acn_text else
                                (None, acn_text))
            parties.append({'name': name, 'identifier_type': party_type, 'identifier': number})
        return parties

    return {
        'acquirers': get_parties('field--name-field-acccgov-applicants'),
        'targets': get_parties('field--name-field-acccgov-pub-reg-targets'),
        'other_parties': get_parties('field--name-field-acccgov-other-parties'),
    }


def _extract_anzsic_codes(soup):
    """Extract ANZSIC industry classification codes."""
    codes = []
    # The ACCC renamed this field from 'field-acquisition-anzsic-code' to
    # 'field-acccgov-anzsic-code'; accept either so we can parse old and new pages.
    container = soup.find(
        'div',
        class_=lambda c: c and (
            'field--name-field-acquisition-anzsic-code' in c
            or 'field--name-field-acccgov-anzsic-code' in c
        ),
    )
    if container:
        for code_div in container.find_all('div', class_='field__item'):
            text = code_div.get_text(strip=True)
            for code_entry in text.split(';'):
                code_entry = code_entry.strip()
                if code_entry:
                    parts = code_entry.split(maxsplit=1)
                    if len(parts) >= 2:
                        codes.append({'code': parts[0], 'name': parts[1]})
    return codes


def _extract_description(soup):
    """Extract merger description, converting HTML to Markdown."""
    description_tag = soup.find('div', class_='field--name-field-accc-body')
    if not description_tag:
        return None

    full_text_div = description_tag.find('div', class_='full-text')
    if full_text_div:
        description_html = str(full_text_div)
        description_md = md(description_html, heading_style="ATX", strip=['a'])
        return description_md.strip()

    field_item = description_tag.find('div', class_='field__item')
    if field_item:
        description_html = str(field_item)
        description_md = md(description_html, heading_style="ATX", strip=['a'])
        return description_md.replace('### Description', '').strip()

    return description_tag.get_text('\n', strip=True).replace('Description', '').strip()


def _scrape_events(soup, merger_id, existing_merger_data=None):
    """Scrape timeline events from the HTML, downloading attachments as needed.

    Reuses previously-parsed determination data from ``existing_merger_data``
    (matched by attachment URL) to avoid re-parsing PDFs on every run. A
    Phase 2 Notice result computed by a previous ``extract_phase2_notice_data``
    (enrich-phase) run is carried forward the same way, but without
    triggering a re-parse here — that parse can require the OCR fallback
    (see parse_phase2_notice.py), so it's kept out of this always-runs path.
    """
    cached_determination_by_url = {}
    cached_phase2_notice_by_url = {}
    if existing_merger_data:
        for existing_event in existing_merger_data.get('events', []):
            url = existing_event.get('url')
            if not url:
                continue
            # 'determination_commission_division' is always written when a
            # determination PDF parse has previously succeeded, so use its
            # presence as the signal that we have cached data to reuse.
            if 'determination_commission_division' in existing_event:
                cached_determination_by_url[url] = {
                    'commission_division': existing_event.get('determination_commission_division'),
                    'table_content': existing_event.get('determination_table_content'),
                    'statement_of_reasons': existing_event.get('determination_statement_of_reasons'),
                }
            # 'phase2_notice_matters_to_investigate' is always written (even
            # as an empty list) once extract_phase2_notice_data has parsed
            # this event, so use its presence as the cache signal. Carry the
            # whole phase2_notice_* family rather than a list of names, so a
            # field the parser starts writing is carried without editing this.
            if 'phase2_notice_matters_to_investigate' in existing_event:
                cached_phase2_notice_by_url[url] = {
                    k: v for k, v in existing_event.items()
                    if k.startswith('phase2_notice_')
                }

    scraped_events = []
    attachment_tables = soup.find_all('div', class_='table-responsive')

    for table in attachment_tables:
        for row in table.find_all('tr'):
            date_cell = row.find('td', class_='acccgov-timeline__date')
            link_cell = row.find('td', class_='acccgov-timeline__file-link')
            title_cell = next((c for c in row.find_all('td') if c not in [date_cell, link_cell]), None)

            if not (date_cell and title_cell):
                continue

            title = title_cell.get_text(strip=True)
            link_tag = link_cell.find('a') if link_cell else None
            url = (urljoin(BASE_URL, link_tag['href'])
                   if link_tag and link_tag.has_attr('href') else None)

            # The ACCC occasionally publishes an attachment in a row whose date
            # and title cells are both blank (MN-90027's questionnaire was
            # re-uploaded that way). An event with no title renders as an empty
            # timeline row and is invisible to every title-based check
            # downstream (questionnaire detection, the missing-date auto-fix),
            # so name it after the document it links to.
            if not title:
                title = _title_from_attachment_url(url)
            if not title:
                # Nothing to show and nothing to download: not an event.
                continue

            event = {
                'date': date_cell.find('time')['datetime'] if date_cell.find('time') else date_cell.get_text(strip=True),
                'title': title,
                'display_title': title,
            }

            if url and _is_repeated_row(event, url, scraped_events):
                # Not downloaded: the copy already scraped stands for both.
                continue

            if url:
                _attach_document(
                    event, merger_id, url,
                    cached_determination_by_url, cached_phase2_notice_by_url,
                )

            scraped_events.append(event)

    scraped_events.extend(_scrape_consultation_events(
        soup, merger_id, scraped_events,
        cached_determination_by_url, cached_phase2_notice_by_url,
    ))

    return scraped_events


def _is_repeated_row(event, url, scraped_events):
    """True if the page already listed this document in an earlier row.

    The ACCC sometimes publishes the same document twice on one page: the same
    title and date, the second copy uploaded under a CMS "_N" suffix (MN-55024's
    remedy offer, as "...4 November 2026.pdf" and "..._0.pdf", byte-identical).
    Scraping both yields two events that detect_duplicates removes, only for the
    next scrape to add the second one back, which the auto-merged duplicates PR
    then removes again, every pipeline run. Keep the first row only.

    Both the event's identity and its attachment's name must match, so two
    distinct documents that happen to share a title and date are both kept.
    """
    name = _normalize_attachment_name(url)
    if not name:
        return False
    return any(
        _normalize_attachment_name(earlier.get('url')) == name
        and _same_event_identity(earlier, event)
        for earlier in scraped_events
    )


def _attach_document(event, merger_id, url, cached_determination_by_url,
                     cached_phase2_notice_by_url):
    """Download ``url`` and record it (and anything parsed from it) on ``event``."""
    event['url'] = url

    determination_data = download_attachment(
        merger_id, url, event.get('title'),
        cached_determination_data=cached_determination_by_url.get(url),
    )
    if determination_data:
        event['determination_commission_division'] = determination_data.get('commission_division')
        event['determination_table_content'] = determination_data.get('table_content')
        statement = determination_data.get('statement_of_reasons')
        if statement:
            event['determination_statement_of_reasons'] = statement

    event.update(cached_phase2_notice_by_url.get(url, {}))

    parsed_url = urlparse(url)
    original_filename = unquote(os.path.basename(parsed_url.path)).strip()
    if is_safe_filename(original_filename):
        safe_filename = original_filename
    else:
        safe_filename = sanitize_filename(original_filename)

    if safe_filename:
        serve_filename = get_serve_filename(safe_filename)
        event['url_gh'] = f"/mergers/{merger_id}/{serve_filename}"
    event['status'] = 'live'


def _scrape_consultation_events(soup, merger_id, table_events,
                                cached_determination_by_url,
                                cached_phase2_notice_by_url):
    """Build timeline events for questionnaires held in the new consultation section.

    On old-format pages the questionnaire was a row in the consultation document
    table, which _scrape_events already picks up; on new-format pages that table
    is gone and the questionnaire hangs off the structured consultation instead
    (see _extract_consultations). Turning it back into an ordinary attachment
    event keeps the download, the DOCX→PDF conversion, questionnaire parsing and
    the frontend timeline working exactly as before.

    ``is_questionnaire_event`` marks these events as questionnaires structurally:
    the consultation header the ACCC now uses as the title does not always say
    "questionnaire" (e.g. MN-45024's "OEConnection-Epyx - Phase 1 consultation"),
    which the title-based checks downstream rely on.
    """
    already_scraped = {
        _normalize_attachment_name(e.get('url')) for e in table_events if e.get('url')
    }
    already_scraped.discard(None)

    events = []
    for consultation in _extract_consultations(soup):
        url = consultation['document_url']
        if not url:
            continue
        # A page carrying both formats at once (should not happen, but the
        # rollout is page by page) must not yield the document twice.
        if _normalize_attachment_name(url) in already_scraped:
            continue

        title = consultation['title'] or 'Questionnaire'
        event = {
            'date': consultation['open_date'] or '',
            'title': title,
            'display_title': title,
            'is_questionnaire_event': True,
        }
        _attach_document(
            event, merger_id, url,
            cached_determination_by_url, cached_phase2_notice_by_url,
        )
        events.append(event)

    return events


def _in_existing_key_order(updated_event, existing_event):
    """``updated_event`` with its keys in ``existing_event``'s order.

    Re-scraping a document the event already has rebuilds the event from
    scratch, so any field another step wrote onto it (a parse result carried
    forward by a cache, a flag carried over in _merge_events) lands wherever
    the rebuild happens to put it, which need not be where that step put it on
    the run that first wrote it. MN-01072's Phase 2 Notice moved on the run
    after every re-upload that way, a commit with nothing but a key-order
    change. Keys keep the order the stored event already has; any key new to
    this run goes last. Key order carries no meaning, so this changes no
    value, and it names no field, so a field added later is covered too.
    """
    ordered = {k: updated_event[k] for k in existing_event if k in updated_event}
    ordered.update(updated_event)
    return ordered


def _merge_events(scraped_events, existing_merger_data, merger_id, frozen_events_mergers):
    """Merge scraped events with existing events, handling frozen mergers and display_title preservation.

    ``frozen_events_mergers`` controls which existing events are protected from
    the scraped page. The spec for a merger is either ``True`` (freeze every
    event) or a set of event titles (freeze only those events, still updating the
    rest). See :func:`_load_frozen_events_mergers`.
    """
    spec = _freeze_spec_for(frozen_events_mergers, merger_id)

    if existing_merger_data and 'events' in existing_merger_data and spec is True:
        # Events are frozen: preserve existing events exactly as-is, only add genuinely new ones
        existing_urls = {e['url'] for e in existing_merger_data['events'] if 'url' in e}
        new_events = [e for e in scraped_events if e.get('url') not in existing_urls and 'url' in e]
        return existing_merger_data['events'] + new_events

    if not (existing_merger_data and 'events' in existing_merger_data):
        return scraped_events

    existing_events = existing_merger_data['events']

    # Selective freeze: keep the listed events exactly as-is. Drop the scraped
    # copies up front so they can neither overwrite (in the loop below) nor be
    # re-appended (in the trailing loops) as duplicates.
    frozen_titles = spec if isinstance(spec, (set, frozenset)) else frozenset()
    if frozen_titles:
        scraped_events = [e for e in scraped_events
                          if e.get('title') not in frozen_titles]

    existing_urls = {e['url'] for e in existing_events if 'url' in e}

    scraped_by_url = {}
    scraped_without_url = []
    for event in scraped_events:
        if 'url' in event:
            scraped_by_url[event['url']] = event
        else:
            scraped_without_url.append(event)

    merged_events = []
    existing_urls_processed = set()

    for existing_event in existing_events:
        if existing_event.get('title') in frozen_titles:
            # Frozen event: keep the existing version verbatim (its scraped
            # counterpart was already dropped above).
            merged_events.append(existing_event)
            if 'url' in existing_event:
                existing_urls_processed.add(existing_event['url'])
            continue
        if 'url' in existing_event:
            url = existing_event['url']
            if url in scraped_by_url and url not in existing_urls_processed:
                updated_event = scraped_by_url[url].copy()
                if 'display_title' in existing_event:
                    updated_event['display_title'] = existing_event['display_title']
                # Carried forward like the display title, as the re-bind paths
                # below do. _add_synthetic_events re-flags every determination
                # it knows of, but a re-scrape shouldn't drop the flag first.
                if existing_event.get('is_determination_event'):
                    updated_event['is_determination_event'] = existing_event['is_determination_event']
                if existing_event.get(document_versions.FIELD):
                    updated_event[document_versions.FIELD] = existing_event[document_versions.FIELD]
                merged_events.append(_in_existing_key_order(updated_event, existing_event))
                existing_urls_processed.add(url)
            else:
                # The document link is gone from the scraped page. The ACCC
                # sometimes re-uploads the same document under a new URL (the
                # CMS appends a fresh _N suffix to the filename, e.g.
                # "...March 2026_9.pdf" -> "...March 2026_5.pdf"). Without this
                # match the existing event would be flagged 'removed' AND the
                # new URL appended as a separate event, duplicating the whole
                # timeline entry (e.g. MN-01068's Phase 2 documents). Re-bind
                # the existing event to the re-uploaded document instead.
                reuploaded = next(
                    (e for e in scraped_by_url.values()
                     if e['url'] not in existing_urls
                     and e['url'] not in existing_urls_processed
                     and _matches_existing_event(e, existing_event)),
                    None,
                )
                if reuploaded is not None:
                    updated_event = reuploaded.copy()
                    if 'display_title' in existing_event:
                        updated_event['display_title'] = existing_event['display_title']
                    if existing_event.get('is_determination_event'):
                        updated_event['is_determination_event'] = existing_event['is_determination_event']
                    # Keep the replaced document's URL and title on record, so
                    # prune_superseded can retire its file if the bytes match.
                    document_versions.record_superseded(existing_event, updated_event)
                    merged_events.append(updated_event)
                    existing_urls_processed.add(updated_event['url'])
                    continue

                # The ACCC also sometimes drops an event's attachment but keeps
                # the event itself as a plain (URL-less) timeline row. Without
                # this match the existing event would be flagged 'removed' AND
                # the URL-less row appended as a separate event, producing a
                # duplicate that reappears on every scrape (e.g. MN-30003's
                # "subject to Phase 2 review"). Re-bind that timeline row to the
                # existing event so we keep the attachment we previously
                # captured.
                replacement_row = next(
                    (e for e in scraped_without_url
                     if _titles_match_ignoring_party_prefix(e.get('title'), existing_event.get('title'))
                     and _dates_within_one_day(
                         e.get('date', ''), existing_event.get('date', ''))),
                    None,
                )
                if replacement_row is not None:
                    existing_event['status'] = 'live'
                    merged_events.append(existing_event)
                    scraped_without_url.remove(replacement_row)
                else:
                    existing_event['status'] = 'removed'
                    merged_events.append(existing_event)
        else:
            matching_scraped = next(
                (e for e in scraped_without_url
                 if _normalize_event_title(e['title']) == _normalize_event_title(existing_event['title'])),
                None
            )
            if matching_scraped:
                if 'display_title' in existing_event:
                    matching_scraped['display_title'] = existing_event['display_title']
                elif 'display_title' not in matching_scraped:
                    matching_scraped['display_title'] = matching_scraped['title']
                if existing_event.get('is_determination_event'):
                    matching_scraped['is_determination_event'] = existing_event['is_determination_event']
                merged_events.append(matching_scraped)
                scraped_without_url.remove(matching_scraped)
                continue

            # The ACCC sometimes attaches a document to an event that was
            # previously a plain (URL-less) timeline row — e.g. it flips a
            # matter's determination to "Not approved" and adds a dated
            # "... determination" row before the instrument PDF is uploaded
            # (MN-65005). Without this match the URL-less row survives
            # unchanged and the newly url'd row is appended alongside it as a
            # duplicate of the same timeline entry.
            newly_linked = next(
                (e for e in scraped_by_url.values()
                 if e['url'] not in existing_urls_processed
                 and _same_event_identity(e, existing_event)),
                None
            )
            if newly_linked is not None:
                updated_event = newly_linked.copy()
                if 'display_title' in existing_event:
                    updated_event['display_title'] = existing_event['display_title']
                if existing_event.get('is_determination_event'):
                    updated_event['is_determination_event'] = existing_event['is_determination_event']
                merged_events.append(updated_event)
                existing_urls_processed.add(updated_event['url'])
                continue

            if 'display_title' not in existing_event:
                existing_event['display_title'] = existing_event['title']
            merged_events.append(existing_event)

    for url, event in scraped_by_url.items():
        if url not in existing_urls_processed:
            merged_events.append(event)

    for event in scraped_without_url:
        if 'display_title' not in event:
            event['display_title'] = event['title']
        merged_events.append(event)

    return _drop_superseded_removed_events(merged_events)


def _drop_superseded_removed_events(events):
    """Drop 'removed' document events that a live event has superseded.

    Data written before re-uploaded documents were re-bound to their existing
    event (see _merge_events) can contain both a 'removed' copy of an event and
    a 'live' copy under the document's new URL. The document was never actually
    removed, so drop the stale copy, moving any flags it carried onto the live
    event.
    """
    live_url_events = [e for e in events if e.get('status') == 'live' and 'url' in e]
    kept_events = []
    for event in events:
        if event.get('status') == 'removed' and 'url' in event:
            successor = next(
                (live for live in live_url_events if _matches_existing_event(live, event)),
                None,
            )
            if successor is not None:
                if event.get('is_determination_event') and not successor.get('is_determination_event'):
                    successor['is_determination_event'] = event['is_determination_event']
                if (event.get('display_title', event['title']) != event['title']
                        and successor.get('display_title', successor['title']) == successor['title']):
                    successor['display_title'] = event['display_title']
                document_versions.record_superseded(event, successor)
                continue
        kept_events.append(event)
    return kept_events


def _normalize_event_title(title):
    """Whitespace-, dash-, and case-insensitive form of an event title, for
    matching the same timeline entry across scrapes (the ACCC occasionally
    re-cases titles, e.g. "Summary of Reasons" vs "Summary of reasons", or
    swaps the dash character used, e.g. an en dash '–' becoming a hyphen
    '-')."""
    return ' '.join(normalize_dashes(title or '').split()).casefold()


def _titles_match_ignoring_party_prefix(title_a, title_b):
    """True if two event titles are the same, or differ only by a leading
    "<parties> - " prefix.

    When the ACCC strips an event's attachment it sometimes renames the row
    too, dropping the parties' short name: MN-65005's "IAG-RACI - Phase 2
    determination" came back as a plain "Phase 2 determination" row. Matching
    on a whole " - "-separated suffix keeps "Phase 2 determination" from
    matching "... Phase 2 determination - Summary of reasons".
    """
    a, b = _normalize_event_title(title_a), _normalize_event_title(title_b)
    if not a or not b:
        return False
    return a == b or a.endswith(' - ' + b) or b.endswith(' - ' + a)


def _mentions_reasons(event):
    """True if an event looks like a "Summary of reasons"/"Statement of
    reasons" document rather than the determination instrument itself."""
    return 'reasons' in f"{event.get('title', '')} {event.get('url', '')}".lower()


def _same_event_identity(event_a, event_b):
    """Return True if two events describe the same timeline entry: the same
    normalized title on the same date (with the usual ±1 day tolerance)."""
    return (
        _normalize_event_title(event_a.get('title')) == _normalize_event_title(event_b.get('title'))
        and _dates_within_one_day(event_a.get('date', ''), event_b.get('date', ''))
    )


def _normalize_attachment_name(url):
    """Comparable form of an attachment's filename, or None when there isn't one.

    Strips the CMS re-upload suffix (_0, _1 …) and every non-alphanumeric
    character, so the same document still matches after the ACCC re-uploads it
    under a different directory and tweaks the spacing or punctuation of its
    name (e.g. "L'Oréal Gucci Beauty Licence -Questionnaire.docx" versus
    "L'Oréal Gucci Beauty Licence - Questionnaire_4.docx"). The extension is
    kept, so a DOCX never matches its converted PDF.
    """
    if not url:
        return None
    name = unquote(os.path.basename(urlparse(url).path)).strip()
    if not name:
        return None
    name = re.sub(r'_\d+(\.[^.]+)$', r'\1', name)
    normalized = re.sub(r'[^0-9a-z]+', '', name.casefold())
    return normalized or None


def _attachment_directory(url):
    """The directory an attachment is served from, for spotting a relocation.

    The Aug 2026 template change moves documents out of
    /system/files/public-merger-register/documents/ and into
    /system/files/moderated_files/; a plain re-upload leaves them where they
    were and only changes the CMS suffix on the filename.
    """
    return unquote(urlparse(url or '').path).rsplit('/', 1)[0]


def _title_from_attachment_url(url):
    """Human-readable event title derived from an attachment's filename.

    Used when the ACCC publishes a document in a row with an empty title cell.
    The extension and the CMS re-upload suffix are dropped, so
    ".../AbbVie%20-%20Apogee%20-%20Questionnaire_0.docx" becomes
    "AbbVie - Apogee - Questionnaire" — the title the same document carried
    before it was re-uploaded.
    """
    if not url:
        return ''
    name = unquote(os.path.basename(urlparse(url).path)).strip()
    name = re.sub(r'\.[^.]+$', '', name)
    name = re.sub(r'_\d+$', '', name)
    return ' '.join(name.split())


def _same_consultation_document(scraped_event, existing_event):
    """True when a consultation-section questionnaire event is the page's new
    home for an existing event's document.

    The Aug 2026 template change moved questionnaires out of the consultation
    document table and into the structured consultation section, re-uploading
    the file under /system/files/moderated_files/ and sometimes re-titling or
    re-dating the entry (e.g. MN-45024's "Questionnaire - OEConnection - Epyx"
    became "OEConnection-Epyx - Phase 1 consultation", and MN-05046's open date
    moved two days). Neither the title nor the date survives, so these events
    are matched on the attachment's own name instead. Scoped to consultation
    events so ordinary timeline documents keep their stricter title+date rule.
    """
    if not scraped_event.get('is_questionnaire_event'):
        return False
    name = _normalize_attachment_name(scraped_event.get('url'))
    return name is not None and name == _normalize_attachment_name(existing_event.get('url'))


def _same_relocated_document(scraped_event, existing_event):
    """True when a scraped row carries an existing event's document under a
    title that no longer matches.

    The Aug 2026 template change re-uploads documents under
    /system/files/moderated_files/ and sometimes re-titles them in the same
    move: MN-90008's "Black Rhino - Club Hotel - Remedy Offer - 9 July 2026"
    came back as "Black Rhino - Club Hotel Motel Roma - Remedy Offer". The ACCC
    also re-uploads a document into a row it leaves undated (and, before
    _scrape_events names such rows after their attachment, untitled) —
    MN-90027's questionnaire came back as "... - Questionnaire_0.docx" that way.

    Either way the title is gone as a way to recognise the event, so the
    attachment's own name identifies it instead. Without this the existing
    event is flagged 'removed' and the row appended as a duplicate of it.

    The filename alone is too weak a signal to spend on every timeline
    document — the CMS suffix means "X.pdf" and "X_5.pdf" normalise alike — so
    it is only reached when the row has given up its own identity: an undated
    row has none to begin with, and a dated one must have actually moved
    directory, which is what the Aug 2026 relocation does and what an ordinary
    re-upload within the same directory does not.
    """
    name = _normalize_attachment_name(scraped_event.get('url'))
    if name is None or name != _normalize_attachment_name(existing_event.get('url')):
        return False
    if not scraped_event.get('date'):
        return True
    return (_attachment_directory(scraped_event.get('url'))
            != _attachment_directory(existing_event.get('url'))
            and _dates_within_one_day(scraped_event.get('date', ''),
                                      existing_event.get('date', '')))


def _matches_existing_event(scraped_event, existing_event):
    """True when a scraped event is a re-publication of an existing event.

    The title may also have lost its "<parties> - " prefix: MN-65005's
    "IAG-RACI - Phase 2 determination" was re-uploaded under a new URL as a
    plain "Phase 2 determination".
    """
    return (_same_event_identity(scraped_event, existing_event)
            or (_titles_match_ignoring_party_prefix(
                    scraped_event.get('title'), existing_event.get('title'))
                and _dates_within_one_day(
                    scraped_event.get('date', ''), existing_event.get('date', '')))
            or _same_consultation_document(scraped_event, existing_event)
            or _same_relocated_document(scraped_event, existing_event)
            or _same_renamed_party_document(scraped_event, existing_event))


def _same_renamed_party_document(scraped_event, existing_event):
    """True when a re-upload kept its file and date but renamed the parties.

    MN-20048's "Endeavour - retail liquor site in Darch, WA - Phase 1
    Determination" was replaced by a corrected PDF under the same name with a
    fresh CMS suffix (_0), in a row now titled "Endeavour Group - ...". The
    directory didn't move, so _same_relocated_document doesn't apply, and the
    title changed rather than lost its prefix. Everything after the parties'
    name must still match, as must the attachment's name and the date, so two
    different documents of the same matter can't pair up.
    """
    name = _normalize_attachment_name(scraped_event.get('url'))
    if name is None or name != _normalize_attachment_name(existing_event.get('url')):
        return False
    if not _dates_within_one_day(scraped_event.get('date', ''), existing_event.get('date', '')):
        return False
    rest_a = _normalize_event_title(scraped_event.get('title')).split(' - ', 1)
    rest_b = _normalize_event_title(existing_event.get('title')).split(' - ', 1)
    return len(rest_a) == 2 and len(rest_b) == 2 and rest_a[1] == rest_b[1]


def _dates_within_one_day(date1, date2):
    """Return True if two ISO date strings are on the same date or one day apart.

    The ACCC website sometimes shows a determination publication date that is
    one day later than the date recorded in the events table (e.g. the page
    field says 10 April but the timeline row says 9 April).  Allowing a ±1 day
    tolerance prevents a duplicate synthetic event from being created when the
    PDF event already exists under a slightly different date.
    """
    dt1 = parse_iso_datetime(date1)
    dt2 = parse_iso_datetime(date2)
    if dt1 is None or dt2 is None:
        return date1 == date2
    return abs((dt1.date() - dt2.date()).days) <= 1


def _determination_pdf_precedes_registration(event_date, det_date, max_days_before=4):
    """Return True if event_date falls within max_days_before days before det_date.

    The ACCC sometimes records a determination_publication_date on the register
    page that is later than the actual decision date on the PDF event (e.g.
    MN-30008: decision made 11 Jun, registered on the page 15 Jun).  This helper
    identifies those PDF events so they can be promoted as the canonical
    determination event rather than creating a URL-less synthetic event.
    """
    dt_event = parse_iso_datetime(event_date)
    dt_det = parse_iso_datetime(det_date)
    if dt_event is None or dt_det is None:
        return False
    diff = (dt_det.date() - dt_event.date()).days  # positive when event is before det
    return 0 < diff <= max_days_before


def _infer_determination_date_from_events(merger_data):
    """Set determination_publication_date from linked determination events when absent.

    The ACCC sometimes publishes the determination outcome and document links
    before populating the structured date field on the page.  When accc_determination
    is set but the HTML date field was absent, use the latest linked determination
    event's date as the publication date.

    Using the latest (not earliest) date is important for Phase 1 → Phase 2 mergers:
    both phases can have linked determination documents in the events list, and the
    Phase 2 determination is always dated after the Phase 1 referral document.
    Taking the earliest would wrongly pick the Phase 1 date in that scenario.
    """
    if not merger_data.get('accc_determination') or merger_data.get('determination_publication_date'):
        return
    det_events = [
        e for e in merger_data.get('events', [])
        if 'determination' in e.get('title', '').lower() and e.get('url')
    ]
    if det_events:
        merger_data['determination_publication_date'] = max(
            det_events, key=lambda e: e.get('date', '')
        )['date']


def _infer_determination_date_from_unlinked_event(merger_data):
    """Last-resort fallback: set determination_publication_date from a determination
    event that has no document link yet.

    The ACCC sometimes flips the "ACCC determination" field to a final outcome
    and adds a row to the events table for it before linking any document to
    that row at all (e.g. MN-65005: "Not approved" was published on the page
    with a dated "IAG-RACI - Phase 2 determination" events-table row, but no
    PDF attached) -- so _infer_determination_date_from_events, which only
    trusts url-linked events, finds nothing either. Without this, the merger's
    determination_publication_date stays unset until the ACCC gets around to
    attaching the document, silently dropping it from the dashboard's Recent
    determinations and from the phase 1/2 determination stats in the meantime.
    """
    if not merger_data.get('accc_determination') or merger_data.get('determination_publication_date'):
        return
    det_events = [
        e for e in merger_data.get('events', [])
        if 'determination' in e.get('title', '').lower()
    ]
    if det_events:
        merger_data['determination_publication_date'] = max(
            det_events, key=lambda e: e.get('date', '')
        )['date']


def _calculate_missing_end_of_determination_period(merger_data, merger_id):
    """Calculate end_of_determination_period as effective_notification_datetime + 30 business days.

    Fallback for when the ACCC register page hasn't yet populated the field.
    Skipped for WA- (waiver) mergers which follow different rules.
    """
    if merger_data.get('end_of_determination_period'):
        return
    if (merger_id or '').startswith('WA-'):
        return
    start_dt = parse_iso_datetime(merger_data.get('effective_notification_datetime'))
    if start_dt:
        from scripts.generate.static_data.business_days import add_business_days
        # BD 1 of the review period is the day after notification (day 0), but
        # add_business_days counts its start date as day 1 - so shift the start
        # forward one day before adding 30 business days.
        end_dt = add_business_days(start_dt + timedelta(days=1), 30)
        merger_data['end_of_determination_period'] = end_dt.strftime('%Y-%m-%dT%H:%M:%SZ')


def _add_synthetic_events(merger_data, records=None):
    """Add notification and determination synthetic events if not already present.

    ``records`` is the matter's per-phase determinations
    (:func:`stage_determinations.resolve`). It decides which phase the headline
    determination is titled with: once a matter has moved on to the public
    benefit phase, a headline still showing the Phase 2 outcome keeps its Phase
    2 title rather than being relabelled as a public benefit determination.
    Every other phase's recorded determination is flagged too, so the Phase 2
    determination stays the determination event (MN-65005) after the register
    clears its headline while the public benefit application runs.
    """
    events = merger_data['events']

    # Notification event
    if merger_data.get('effective_notification_datetime'):
        notification_title = 'Merger notified to ACCC'
        if not any(e['title'] == notification_title for e in events):
            events.append({
                'date': merger_data['effective_notification_datetime'],
                'title': notification_title,
                'display_title': notification_title,
            })

    # Determination events: the headline, then every other phase's recorded
    # determination. Once a matter moves on to the public benefit phase the
    # headline is cleared (or still shows the Phase 2 outcome), so the Phase 2
    # determination would otherwise only keep its flag and title for as long
    # as each re-scrape happened to carry them forward.
    flagged_phases = set()
    if merger_data.get('determination_publication_date'):
        # The stage is None when the page carries no stage tag.
        phase = merger_data.get('stage') or (
            merger_status.WAIVER_STAGE if is_waiver_merger(merger_data)
            else merger_status.PHASE_1
        )
        if records:
            owner = stage_determinations.headline_phase(merger_data, records)
            if owner and owner != merger_status.stage_phase(phase) and records.get(owner, {}).get('stage'):
                phase = records[owner]['stage']
        _flag_determination_event(
            merger_data, phase,
            merger_data.get('accc_determination') or 'Decision made',
            merger_data['determination_publication_date'],
        )
        flagged_phases.add(merger_status.stage_phase(phase))

    for recorded_phase, record in (records or {}).items():
        if recorded_phase in flagged_phases or not all(
                record.get(k) for k in ('determination', 'date', 'stage')):
            continue
        _flag_determination_event(
            merger_data, record['stage'], record['determination'], record['date'],
        )


def _flag_determination_event(merger_data, phase, determination, det_date):
    """Mark the event holding ``phase``'s determination, or add one.

    ``phase`` is the register's stage label the determination was made in;
    it titles the event "<phase> determination: <determination>".
    """
    events = merger_data['events']
    determination_title = f"{phase} determination: {determination}"

    # Remove old format determination events to avoid duplicates
    merger_data['events'] = [
        e for e in events
        if not (e['title'].startswith('Determination published:') and e['date'] == det_date)
    ]
    events = merger_data['events']

    # Look for an existing determination document event on the same date (or
    # ±1 day to handle cases where the ACCC publication date field and the
    # events table date differ by one day, e.g. MN-01090).
    # Also check the URL in case the event title is just the parties' names
    # while the attached PDF filename contains "determination".
    # The ACCC publishes the determination instrument alongside "Summary of
    # reasons"/"Statement of reasons" documents on the same date; attach the
    # determination outcome to the instrument itself, not its reasons.
    candidate_events = [
        e for e in events
        if _dates_within_one_day(e.get('date'), det_date)
        and ('determination' in e.get('title', '').lower()
             or 'determination' in e.get('url', '').lower())
        and e.get('url')
    ]
    existing_det_event = min(candidate_events, key=_mentions_reasons, default=None)

    # Fallback: the ACCC sometimes records a determination_publication_date that
    # is later than the actual decision date on the PDF event (e.g. MN-30008:
    # decision 11 Jun, registered on the page 15 Jun).  If no event was found
    # within ±1 day, look for a determination PDF event up to 4 days earlier.
    if not existing_det_event:
        prior_pdf_events = sorted(
            (e for e in events
             if ('determination' in e.get('title', '').lower()
                 or 'determination' in e.get('url', '').lower())
             and e.get('url')
             and _determination_pdf_precedes_registration(e.get('date'), det_date)),
            key=lambda e: (e.get('date', ''), not _mentions_reasons(e)),
            reverse=True,
        )
        if prior_pdf_events:
            existing_det_event = prior_pdf_events[0]

    # The ACCC sometimes lists the determination as a plain row before its PDF
    # is up ("Notification waiver determination published", WA-70056). Flag
    # that row rather than adding a synthetic determination event beside it;
    # once the PDF arrives _merge_events binds it to the same row.
    if not existing_det_event:
        existing_det_event = next(
            (e for e in events
             if not e.get('url')
             and e.get('title') != determination_title
             and 'determination' in e.get('title', '').lower()
             and not _mentions_reasons(e)
             and _dates_within_one_day(e.get('date'), det_date)),
            None,
        )

    if existing_det_event:
        existing_det_event['display_title'] = determination_title
        existing_det_event['is_determination_event'] = True
        # Earlier data may carry the flag on a different event (e.g. a reasons
        # document that used to be picked); clear it so exactly one event is
        # the determination event for this phase. Another phase's
        # determination keeps its flag: a public benefit determination doesn't
        # stop the Phase 2 determination before it being one.
        for e in events:
            if e is not existing_det_event and e.get('is_determination_event') \
                    and not _is_other_phase_determination(e, phase):
                del e['is_determination_event']
                if e.get('display_title') == determination_title:
                    e['display_title'] = e['title']
        if 'phase' not in existing_det_event:
            existing_det_event['phase'] = merger_status.stage_phase(phase) or (
                phase.split(' - ')[0] if ' - ' in phase else phase
            )
        # Remove any redundant plain-text status row with the same title that
        # the ACCC sometimes publishes alongside the document row.
        merger_data['events'] = [
            e for e in merger_data['events']
            if not (e['title'] == determination_title and not e.get('url'))
        ]
    else:
        if not any(e['title'] == determination_title for e in events):
            events.append({
                'date': det_date,
                'title': determination_title,
                'display_title': determination_title,
                'is_determination_event': True,
            })


def _is_other_phase_determination(event, phase):
    """True when ``event`` is flagged as a different phase's determination.

    Read from the "<stage> determination: <outcome>" display title
    _add_synthetic_events gives a determination event.
    """
    title = event.get('display_title') or ''
    if ' determination: ' not in title:
        return False
    event_phase = merger_status.stage_phase(title.split(' determination: ')[0])
    return bool(event_phase) and event_phase != merger_status.stage_phase(phase)


def parse_merger_file(filepath, existing_merger_data=None, frozen_events_mergers=None, field_overrides=None):
    """
    Parses a single HTML file, extracts structured data for a merger,
    and downloads any new attachments found. This function is designed to be
    run in a separate process.

    Args:
        filepath (str): The path to the HTML file.
        existing_merger_data (dict or None): Existing data for the merger.
        frozen_events_mergers (set or None): Merger IDs whose events should not be updated from scraping.
        field_overrides (dict or None): Mapping of merger IDs to field-value dicts that override scraped data.

    Returns:
        dict or None: A dictionary containing the structured data for the merger,
                      or None if parsing fails.
    """
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            html_content = f.read()

        soup = BeautifulSoup(html_content, 'lxml')

        merger_data = _extract_basic_info(soup)
        merger_id = merger_data['merger_id']

        merger_data.update(_extract_dates_and_status(soup, merger_id, existing_merger_data))
        merger_data.update(_extract_consultation_date(soup, existing_merger_data))
        merger_data.update(_extract_parties(soup))
        merger_data['anzsic_codes'] = _extract_anzsic_codes(soup)

        description = _extract_description(soup)
        if description:
            merger_data['merger_description'] = description

        scraped_events = _scrape_events(soup, merger_id, existing_merger_data)
        merger_data['events'] = _merge_events(
            scraped_events, existing_merger_data, merger_id, frozen_events_mergers
        )

        _infer_determination_date_from_events(merger_data)
        _infer_determination_date_from_unlinked_event(merger_data)
        _calculate_missing_end_of_determination_period(merger_data, merger_id)
        records = stage_determinations.resolve(merger_data, existing_merger_data)
        persisted = stage_determinations.to_persist(merger_data, records)
        if persisted:
            merger_data[stage_determinations.FIELD] = persisted
        _add_synthetic_events(merger_data, records)

        if field_overrides and merger_id in field_overrides:
            merger_data.update(field_overrides[merger_id])

        return merger_data

    except Exception as e:
        print(f"Error processing {filepath}: {e}", file=sys.stderr)
        return None


def get_merger_id_from_file(filepath):
    """Extracts the merger ID from the HTML file using regex, avoiding a full HTML parse."""
    with open(filepath, 'r', encoding='utf-8') as f:
        html_content = f.read()
    match = re.search(
        r'field--name-dynamic-token-fieldnode-acccgov-merger-id[^>]*>.*?'
        r'class="field__item"[^>]*>.*?([A-Z]{2}-\d+)',
        html_content, re.DOTALL
    )
    return match.group(1) if match else None


def _page_stem(filepath):
    """A stored page's filename without its extension."""
    return os.path.splitext(os.path.basename(filepath))[0]


def _merger_id_for_page(filepath):
    """Which matter a stored page is for, whether or not the page still says.

    The scraper names a page ``{matter number}.html``, so one that can't be
    read, or whose markup no longer matches ``get_merger_id_from_file``, is
    still known by its filename. ``None`` for a page the scraper found no
    matter number on, which it names after the page's link instead.
    """
    try:
        merger_id = get_merger_id_from_file(filepath)
    except (OSError, UnicodeDecodeError):
        merger_id = None
    if merger_id:
        return merger_id
    stem = _page_stem(filepath)
    return stem if CASE_NUMBER.match(stem) else None


def _questionnaire_reference_dates(mergers_by_id):
    """``{merger_id: YYYY-MM-DD}`` of each matter's earliest notification date.

    Supplies the year of a questionnaire deadline written without one; the
    original notification is used where the matter has one, being the earlier.
    """
    refs = {}
    for merger_id, merger in mergers_by_id.items():
        when = (merger.get('original_notification_datetime')
                or merger.get('effective_notification_datetime'))
        if when:
            refs[merger_id] = when[:10]
    return refs


def _fill_questionnaire_deadlines_from_register(questionnaire_data, mergers_by_id):
    """Date a questionnaire whose PDF gave no readable deadline from the register.

    Only for a matter with a single questionnaire: the register states one
    consultation deadline, and with several questionnaires there is no telling
    which it belongs to. Such an entry is marked ``deadline_source: "register"``.
    """
    for matter_id, q_data in questionnaire_data.items():
        if (q_data.get('error') or q_data.get('deadline_iso')
                or q_data.get('all_questionnaires')):
            continue
        due = (mergers_by_id.get(matter_id) or {}).get('consultation_response_due_date')
        if due:
            q_data['deadline_iso'] = due[:10]
            q_data['deadline_source'] = 'register'


def enrich_with_questionnaire_data(mergers_data):
    """
    Enrich merger data with consultation deadlines from questionnaire PDFs.
    Only updates consultation_response_due_date if it's missing from the merger data.
    Also writes questionnaire_data.json as a standalone reference file.

    Args:
        mergers_data: List of merger dictionaries

    Returns:
        Updated list of merger dictionaries
    """
    print("Extracting questionnaire data...", file=sys.stderr)

    try:
        # Process all questionnaires in the matters directory.
        # Pre-load positive + negative caches from the last run's JSON so
        # unchanged PDFs are not re-parsed and non-questionnaire PDFs are not
        # re-opened for the content-detection fallback.
        q_cache, q_neg_cache = _build_q_caches(_Q_CACHE_PATH)
        q_dup_shas: dict = {}
        mergers_by_id = {m['merger_id']: m for m in mergers_data if 'merger_id' in m}
        questionnaire_data = process_all_questionnaires(
            MATTERS_DIR, cache=q_cache, neg_cache=q_neg_cache,
            dup_shas=q_dup_shas,
            reference_dates=_questionnaire_reference_dates(mergers_by_id),
        )

        if not questionnaire_data:
            print("No questionnaire data found.", file=sys.stderr)
            return mergers_data

        _fill_questionnaire_deadlines_from_register(questionnaire_data, mergers_by_id)

        print(f"Found {len(questionnaire_data)} questionnaires", file=sys.stderr)

        # Write questionnaire data to JSON file for reference.
        # Parser version, negative cache, and duplicate aliases are serialised
        # alongside under reserved underscore keys. Downstream loaders strip
        # underscore keys before iterating.
        payload = _build_q_cache_payload(
            questionnaire_data,
            neg_cache=q_neg_cache,
            dup_shas=q_dup_shas,
        )
        with open('data/processed/questionnaire_data.json', 'w', encoding='utf-8') as f:
            json.dump(payload, f, indent=2, sort_keys=True)
        print("Wrote data/processed/questionnaire_data.json", file=sys.stderr)

        # Update mergers with questionnaire data where consultation date is missing
        updates_made = 0
        for matter_id, q_data in questionnaire_data.items():
            if matter_id in mergers_by_id:
                merger = mergers_by_id[matter_id]

                # Only update if consultation_response_due_date is missing and we have a deadline
                if (not merger.get('consultation_response_due_date') and
                    q_data.get('deadline_iso')):

                    # Convert ISO date (YYYY-MM-DD) to datetime format with time
                    iso_date = q_data['deadline_iso']
                    consultation_datetime = f"{iso_date}T12:00:00Z"
                    merger['consultation_response_due_date'] = consultation_datetime
                    updates_made += 1

        if updates_made > 0:
            print(f"Updated {updates_made} merger(s) with questionnaire consultation dates",
                  file=sys.stderr)
        else:
            print("No consultation dates needed updating", file=sys.stderr)

    except Exception as e:
        print(f"Error enriching with questionnaire data: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc(file=sys.stderr)

    return mergers_data


MISSING_EVENT_DATES_PATH = 'data/processed/missing_event_dates.json'

# GitHub refuses an issue whose title is longer than this.
GITHUB_TITLE_LIMIT = 256

# Event title keywords that trigger the missing-date catch.
_CATCHABLE_EVENT_KEYWORDS = ('questionnaire', 'remedy')


def _is_catchable_event(title):
    lower = title.lower()
    return any(kw in lower for kw in _CATCHABLE_EVENT_KEYWORDS)


def auto_fix_missing_event_dates(all_mergers_data, frozen_events_mergers):
    """Detect catchable events with empty dates, set a date, and freeze those events.

    Catchable event types: questionnaire, remedy offer (see _CATCHABLE_EVENT_KEYWORDS).

    For each merger that has a catchable event with no date, unless the whole
    merger or that event is already frozen:
      1. Tries to extract the date from the event title; falls back to today at noon UTC.
      2. Adds a selective freeze to frozen_events_mergers.json listing only those
         specific events (``freeze_events: [title, ...]``) so future scrapes preserve
         the auto-set date(s) while every other event still updates from the page.
         An existing entry keeps its field overrides, comment and frozen titles.
      3. Writes issue content to MISSING_EVENT_DATES_PATH for the pipeline to create
         GitHub issues asking the user to confirm the auto-set date is correct.

    Returns a set of newly frozen merger IDs (empty set if nothing was fixed).
    """
    today = datetime.now(timezone.utc)
    today_iso = today.strftime('%Y-%m-%dT12:00:00Z')
    day = str(today.day)
    today_display = f"{day} {today.strftime('%b %Y')}"  # e.g. "6 May 2026"

    newly_frozen = []

    for merger in all_mergers_data:
        merger_id = merger.get('merger_id')
        if not merger_id:
            continue
        spec = _freeze_spec_for(frozen_events_mergers, merger_id)
        if spec is True:
            continue
        already_frozen_titles = spec if isinstance(spec, set) else set()

        fixed_events = []
        for event in merger.get('events', []):
            title = event.get('title', '')
            if (
                event.get('date') not in ('', None)
                or title in already_frozen_titles
                or not _is_catchable_event(title)
            ):
                continue
            extracted_iso = parse_text_to_iso(title, include_time=True)
            if extracted_iso:
                event['date'] = extracted_iso
                dt = datetime.strptime(extracted_iso, '%Y-%m-%dT%H:%M:%SZ')
                date_display = f"{dt.day} {dt.strftime('%b %Y')}"
            else:
                event['date'] = today_iso
                date_display = today_display
            fixed_events.append({
                'event_title': title,
                'date_display': date_display,
                'extracted_from_title': extracted_iso is not None,
            })

        if fixed_events:
            newly_frozen.append({
                'merger_id': merger_id,
                'merger_name': merger.get('merger_name', ''),
                'fixed_events': fixed_events,
                'merger_url': merger.get('url', ''),
            })

    if not newly_frozen:
        if os.path.exists(MISSING_EVENT_DATES_PATH):
            os.remove(MISSING_EVENT_DATES_PATH)
        return set()

    # Update frozen_events_mergers.json
    try:
        with open(FROZEN_EVENTS_MERGERS_PATH, 'r', encoding='utf-8') as f:
            frozen_data = json.load(f)
    except FileNotFoundError:
        frozen_data = {
            "_comment": (
                "Override data for specific mergers. An entry with an empty dict or "
                "'freeze_events: true' preserves the existing events array rather than "
                "overwriting from the scraped page."
            )
        }

    for item in newly_frozen:
        mid = item['merger_id']
        event_summaries = ', '.join(
            f"{fe['event_title']} ({fe['date_display']})"
            for fe in item['fixed_events']
        )
        # Freeze only the specific events whose dates we auto-set, not the whole
        # list, so later events (e.g. a Phase 2 determination) still flow through
        # from the scraped page. Preserve any existing manual field overrides
        # and extend any existing selective freeze_events list.
        existing = frozen_data.get(mid)
        entry = dict(existing) if isinstance(existing, dict) else {}
        prior_titles = entry.get('freeze_events') if isinstance(entry.get('freeze_events'), list) else []
        frozen_titles = list(dict.fromkeys([
            *prior_titles,
            *(fe['event_title'] for fe in item['fixed_events']),
        ]))
        comment = (
            f"Event date(s) missing from ACCC page ({event_summaries}); "
            "freezing these specific events to preserve the automatically set "
            "date(s) while other events still update from the page."
        )
        # Added to any comment already there, which may be the only record of why
        # a field was overridden by hand.
        entry['_comment'] = ' '.join(filter(None, [entry.get('_comment'), comment]))
        entry['freeze_events'] = frozen_titles
        frozen_data[mid] = entry
        item['extends_freeze'] = bool(prior_titles)

    with open(FROZEN_EVENTS_MERGERS_PATH, 'w', encoding='utf-8') as f:
        json.dump(frozen_data, f, indent=2)

    # Build GitHub issue content
    issues = []
    for item in newly_frozen:
        mid = item['merger_id']
        name = item['merger_name']
        url = item['merger_url']
        fixed_events = item['fixed_events']
        fyi_url = mergers_fyi_url(mid)
        frozen_json_url = f"https://github.com/{REPO}/blob/main/data/frozen_events_mergers.json"

        event_rows = ''.join(
            f"| {fe['event_title']} | {fe['date_display']} | "
            f"{'from title' if fe['extracted_from_title'] else 'today (fallback)'} |\n"
            for fe in fixed_events
        )
        body = (
            f"One or more events for **{name}** had no date on the ACCC page.\n\n"
            f"The pipeline automatically set the date(s) and froze "
            f"those specific event(s) to prevent future scrapes from clearing them "
            f"(other events for this merger still update from the ACCC page).\n\n"
            f"### Details\n\n"
            f"| Merger | [{name}]({url}) |\n"
            f"|--------|---------------|\n"
            f"| Merger ID | `{mid}` |\n\n"
            f"### Fixed events\n\n"
            f"| Event | Date set | Source |\n"
            f"|-------|----------|--------|\n"
            f"{event_rows}\n"
            f"### Action required\n\n"
            f"Please verify the date(s) above are correct.\n\n"
            f"- If they are correct, close this issue.\n"
            f"- If any are wrong, update the date in "
            f"[`data/frozen_events_mergers.json`]({frozen_json_url}) and "
            f"`data/processed/mergers.json` with the correct value.\n\n"
            f"[View on mergers.fyi]({fyi_url})"
        )
        # The pipeline skips an issue whose title is already open. A later fix on
        # the same matter names its events, so an unanswered issue about the
        # first one can't hide it.
        title = f"Auto-fix: missing event date(s) for {name} ({mid})"
        if item['extends_freeze']:
            title += ': ' + ', '.join(fe['event_title'] for fe in fixed_events)
        issues.append({
            'merger_id': mid,
            'merger_name': name,
            'title': title[:GITHUB_TITLE_LIMIT].rstrip(),
            'body': body,
        })

    with open(MISSING_EVENT_DATES_PATH, 'w', encoding='utf-8') as f:
        json.dump({'issues': issues}, f, indent=2)

    newly_frozen_ids = {item['merger_id'] for item in newly_frozen}
    print(
        f"Auto-fixed missing event date(s) for: {', '.join(sorted(newly_frozen_ids))}",
        file=sys.stderr,
    )
    return newly_frozen_ids


INFERRED_PHASE_2_PATH = 'data/processed/inferred_phase_2.json'


def detect_inferred_phase_2(all_mergers_data):
    """Detect mergers carrying a Phase 2 notice whose ACCC stage still says Phase 1.

    ``enrich_merger`` treats such mergers as Phase 2 on the site (the register
    sometimes issues a Phase 2 notice before updating the matter's stage). Because
    parties can still drop out before Phase 2 formally begins, we open a GitHub
    issue asking the owner to confirm — and auto-close it once the register's own
    stage catches up.

    Writes ``INFERRED_PHASE_2_PATH`` with two lists for the pipeline to act on:

      - ``open``:      issue content for mergers currently inferred as Phase 2
                       (notice event present, stage not yet Phase 2).
      - ``confirmed``: merger IDs whose ACCC stage now shows Phase 2 — any open
                       tracking issue for them should be closed.

    Removes the file when there is nothing to report.

    Note: this reads the *genuine* ACCC stage. The Phase 2 override lives only in
    ``enrich_merger`` (the static-data output); it is never written back to
    mergers.json, so ``merger['stage']`` here always reflects the register.
    """
    to_open = []
    confirmed = []

    for merger in all_mergers_data:
        merger_id = merger.get('merger_id')
        if not merger_id:
            continue
        if not any(
            is_phase_2_referral_event(event.get('title', ''))
            for event in merger.get('events', [])
        ):
            continue

        stage = merger.get('stage') or ''
        # A matter now in the public benefit phase has been through Phase 2
        # (the application follows a Phase 2 determination), so the register
        # has caught up just as surely as a Phase 2 stage says it has.
        if merger_status.stage_phase(stage) in (merger_status.PHASE_2, merger_status.PUBLIC_BENEFITS):
            # The register has caught up — close any open tracking issue.
            confirmed.append(merger_id)
            continue

        name = merger.get('merger_name', '')
        url = merger.get('url', '')
        fyi_url = mergers_fyi_url(merger_id)
        body = (
            f"**{name}** has a Phase 2 notice on the ACCC register, but the matter's "
            f"stage still shows **Phase 1**.\n\n"
            f"The pipeline now treats this merger as **Phase 2** on mergers.fyi.\n\n"
            f"### Details\n\n"
            f"| Merger | [{name}]({url}) |\n"
            f"|--------|---------------|\n"
            f"| Merger ID | `{merger_id}` |\n"
            f"| ACCC stage | {stage or '—'} |\n\n"
            f"### Why this issue exists\n\n"
            f"Parties can still drop out before Phase 2 formally begins, so this is "
            f"an inference rather than a confirmed Phase 2.\n\n"
            f"- This issue will **close automatically** once the ACCC register updates "
            f"the stage to Phase 2.\n"
            f"- If the parties drop out and the merger never proceeds to Phase 2, close "
            f"this issue manually.\n\n"
            f"[View on mergers.fyi]({fyi_url})"
        )
        to_open.append({
            'merger_id': merger_id,
            'merger_name': name,
            'title': f"Inferred Phase 2: {name} ({merger_id})",
            'body': body,
        })

    if not to_open and not confirmed:
        if os.path.exists(INFERRED_PHASE_2_PATH):
            os.remove(INFERRED_PHASE_2_PATH)
        return

    with open(INFERRED_PHASE_2_PATH, 'w', encoding='utf-8') as f:
        json.dump({'open': to_open, 'confirmed': confirmed}, f, indent=2)

    if to_open:
        print(
            f"Inferred Phase 2 (stage not yet updated): "
            f"{', '.join(sorted(i['merger_id'] for i in to_open))}",
            file=sys.stderr,
        )
    if confirmed:
        # Every merger whose stage has caught up, not only the newly caught-up
        # ones: this list only grows, and almost all of them had their tracking
        # issue closed on an earlier run. The pipeline closes the intersection
        # with the issues actually open, so don't promise a close here.
        print(
            f"ACCC stage confirms Phase 2 (any open tracking issue will close): "
            f"{', '.join(sorted(confirmed))}",
            file=sys.stderr,
        )


def _tracking_issue(merger, heading, kind, summary, rows, explanation, extra='',
                    closes_when=None):
    """Build one tracking-issue entry for a matter missing a document.

    The shape ``.github/actions/tracking-issues`` reads. The title is
    "{heading}: {name} ({merger_id})" — the action matches an issue to its
    matter by that "(merger_id)", so it is built here and nowhere else. The
    body is the details table (``rows`` after the merger link and ID), any
    ``extra`` section, then ``explanation`` and the standard auto-close note,
    which says the issue closes once ``closes_when`` (by default, "``kind``
    appears on the register").
    """
    merger_id = merger['merger_id']
    name = merger.get('merger_name', '')
    table = ''.join(f"| {label} | {value or '—'} |\n" for label, value in rows)
    body = (
        f"**{name}** {summary}\n\n"
        f"### Details\n\n"
        f"| Merger | [{name}]({merger.get('url', '')}) |\n"
        f"|--------|---------------|\n"
        f"| Merger ID | `{merger_id}` |\n"
        f"{table}\n"
        f"{extra}"
        f"### Why this issue exists\n\n"
        f"{explanation}\n\n"
        f"- This issue will **close automatically** once "
        f"{closes_when or f'{kind} appears on the register'}.\n"
        f"- If none is expected, close this issue manually. The pipeline never "
        f"reopens or re-creates a closed issue.\n\n"
        f"[View on mergers.fyi]({mergers_fyi_url(merger_id)})"
    )
    return {
        'merger_id': merger_id,
        'merger_name': name,
        'title': f"{heading}: {name} ({merger_id})",
        'body': body,
    }


def _write_tracking_issues(path, to_open, resolved, report):
    """Write a detector's ``{open, resolved}`` file for the tracking-issues action.

    Removes the file when there is nothing in either list, so a stale one can
    never outlive the matters it described. ``report`` prefixes the stderr
    line naming the matters flagged.
    """
    if not to_open and not resolved:
        if os.path.exists(path):
            os.remove(path)
        return

    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'open': to_open, 'resolved': resolved}, f, indent=2)

    if to_open:
        print(f"{report}: {', '.join(sorted(i['merger_id'] for i in to_open))}",
              file=sys.stderr)


MISSING_QUESTIONNAIRES_PATH = 'data/processed/missing_questionnaires.json'
# Only matters notified this recently are probed for a guessed questionnaire
# URL: the ACCC publishes within days, and a confidential matter that never will
# would otherwise cost a few hundred requests on every run for good.
PROBE_WINDOW_DAYS = 21


def _has_questionnaire_event(merger):
    """True when the matter's timeline carries a questionnaire, in either page format.

    Mirrors the classification in ``outputs/questionnaires.py`` (the structural
    flag set for new-format consultation sections, then the title), and adds the
    attachment's URL as a third signal: MN-60025's title reads "Phase 1
    Quesionnaire" while its file is "... Phase 1 Questionnaire.docx", and a
    typo in the title must not read as a missing document. An event the ACCC has
    since removed from the page still counts — the questionnaire was published,
    which is all this asks.
    """
    return any(
        event.get('is_questionnaire_event')
        or 'questionnaire' in (event.get('title') or '').lower()
        or 'questionnaire' in unquote(event.get('url') or '').lower()
        for event in merger.get('events', [])
    )


def _recently_notified(merger, today=None):
    """True when the matter was notified within PROBE_WINDOW_DAYS (or has no date)."""
    notified = (merger.get('effective_notification_datetime') or '')[:10]
    if not notified:
        return True
    try:
        age = (today or datetime.now(timezone.utc).date()) - datetime.strptime(
            notified, '%Y-%m-%d').date()
    except ValueError:
        return True
    return age.days <= PROBE_WINDOW_DAYS


def detect_missing_questionnaires(all_mergers_data, probe=None):
    """Find notifications on the register that have no questionnaire document.

    The ACCC publishes a questionnaire for a notified acquisition a median of a
    business day after notification. A notification without one is either
    genuinely missing (an upload the ACCC forgot) or was never going to have one
    (an assessment run confidentially). This can't tell the two apart, so it
    reports both and leaves the owner to close the issue for the second kind.
    Waivers are skipped: they carry no questionnaire.

    ``probe``, when given, is called with each recently notified matter that is
    missing one and returns a URL guessed from recent filenames (or None). A hit
    is reported in the issue as ``probed_url`` and never added to the timeline:
    it says the file exists, not that the ACCC means to list it. Left None the
    detector makes no network requests.

    Writes ``MISSING_QUESTIONNAIRES_PATH`` with two lists for the pipeline:

      - ``open``:     issue content for each notification with no questionnaire.
      - ``resolved``: IDs of notifications that do have one — any open tracking
                      issue for them should be closed.

    The pipeline never reopens or re-creates an issue that exists in any state,
    so closing one is the owner's way of saying "this one is expected".

    Removes the file when there are no notifications at all.
    """
    to_open = []
    resolved = []

    for merger in all_mergers_data:
        merger_id = merger.get('merger_id')
        if not merger_id or is_waiver_merger(merger):
            continue
        if _has_questionnaire_event(merger):
            resolved.append(merger_id)
            continue

        notified = (merger.get('effective_notification_datetime') or '')[:10]
        probed_url = probe(merger) if probe and _recently_notified(merger) else None
        probed_note = (
            f"### Found by probing\n\n"
            f"A file that looks like the questionnaire is served at "
            f"<{probed_url}>, but the matter page doesn't list it. The ACCC "
            f"may have forgotten to link it.\n\n"
        ) if probed_url else ''
        issue = _tracking_issue(
            merger,
            heading='Missing questionnaire',
            kind='a questionnaire',
            summary=('is a notified acquisition on the ACCC register with no '
                     'questionnaire document on its page.'),
            rows=[('Notified', notified),
                  ('ACCC stage', merger.get('stage')),
                  ('Status', merger.get('status'))],
            explanation=("Either the ACCC hasn't uploaded the questionnaire yet, "
                         "or this matter was assessed confidentially and never will."),
            extra=probed_note,
        )
        issue['probed_url'] = probed_url
        to_open.append(issue)

    _write_tracking_issues(MISSING_QUESTIONNAIRES_PATH, to_open, resolved,
                           'No questionnaire on the register for')


MISSING_WAIVER_DETERMINATIONS_PATH = 'data/processed/missing_waiver_determinations.json'


def _determination_document_events(merger):
    """The matter's timeline events that link a determination document.

    A determination row with no attachment doesn't count: the ACCC sometimes
    lists "Notification waiver determination published" before the PDF is up
    (WA-35050). The structural flag is checked first so a typo in the title
    ("Notiification waiver determination") can't read as a missing document,
    then the title and the attachment's URL.
    """
    return [
        event for event in merger.get('events', [])
        if event.get('url') and (
            event.get('is_determination_event')
            or 'determination' in (event.get('title') or '').lower()
            or 'determination' in unquote(event.get('url') or '').lower()
        )
    ]


def _is_mirrored(merger_id, event):
    """Whether ``event``'s document was downloaded, so the site can serve it.

    ``url_gh`` is set from the page's link whether or not the download
    succeeded, so a failed one (WA-90039's answered 503) leaves the site
    linking to a file that isn't there and no reasons parsed from it. For a
    DOCX, ``url_gh`` names the converted PDF, which is what gets served.
    """
    url_gh = event.get('url_gh')
    return bool(url_gh) and os.path.exists(
        os.path.join(MATTERS_DIR, merger_id, os.path.basename(url_gh)))


def _detect_missing_determinations(all_mergers_data, *, waivers, path, noun,
                                   explanation, report):
    """Shared body of the two missing-determination checks.

    Checks the decided matters of one kind (``waivers`` or notifications) and
    writes ``path`` for the tracking-issues action. ``noun`` names the matter in
    the issue ("waiver application", "notified acquisition"); ``explanation``
    is the "why" paragraph for a matter with no document at all.
    """
    to_open = []
    resolved = []
    heading_kind = 'Waiver determination' if waivers else 'Determination'

    for merger in all_mergers_data:
        merger_id = merger.get('merger_id')
        if not merger_id or is_waiver_merger(merger) != waivers:
            continue
        if not (merger.get('accc_determination') or merger.get('determination_publication_date')):
            continue
        documents = _determination_document_events(merger)
        if documents and any(_is_mirrored(merger_id, e) for e in documents):
            resolved.append(merger_id)
            continue

        if documents:
            to_open.append(_tracking_issue(
                merger,
                heading=f'{heading_kind} not downloaded',
                kind='the determination document',
                closes_when='the determination has been downloaded',
                summary=(f'is a decided {noun} whose determination '
                         'is linked on the ACCC register but was not downloaded.'),
                rows=[('Determination', merger.get('accc_determination')),
                      ('Published', (merger.get('determination_publication_date') or '')[:10]),
                      ('Document', documents[0]['url'])],
                explanation=("The pipeline mirrors every determination so the site "
                             "can preview it and parse its statement of reasons. "
                             "This one failed to download (the run log names the "
                             "error), so the site links to a file that isn't there. "
                             "A later run retries it while the matter is still being "
                             "scraped; dispatching `pipeline.yml` retries it now."),
            ))
            continue

        to_open.append(_tracking_issue(
            merger,
            heading=f'Missing {heading_kind.lower()}',
            kind='a determination document',
            summary=(f'is a decided {noun} on the ACCC register '
                     'with no determination document on its page.'),
            rows=[('Determination', merger.get('accc_determination')),
                  ('Published', (merger.get('determination_publication_date') or '')[:10]),
                  ('ACCC stage', merger.get('stage'))],
            explanation=explanation,
        ))

    _write_tracking_issues(path, to_open, resolved, report)


def detect_missing_waiver_determinations(all_mergers_data):
    """Find decided waivers on the register that have no determination document.

    A waiver only reaches the register once decided, and the ACCC publishes the
    determination instrument alongside the decision. One without it is either
    an upload lag (the row is listed, the PDF isn't attached yet) or a document
    the ACCC forgot. The matter's own outcome comes from the page's
    determination field, so the site still shows it; what's lost is the
    mirrored PDF and the reasons parsed from it.

    Only decided waivers are checked (a determination outcome or publication
    date on the page). Waiver-ness is read from the ID/stage rather than the
    ``is_waiver`` flag, which ``main`` sets only after this pass.

    Writes ``MISSING_WAIVER_DETERMINATIONS_PATH`` with two lists for the
    pipeline, mirroring :func:`detect_missing_questionnaires`:

      - ``open``:     issue content for each waiver with no determination
                      document, or whose linked one was never downloaded.
      - ``resolved``: IDs of decided waivers whose determination is linked and
                      mirrored — any open tracking issue for them should be
                      closed.

    The pipeline never reopens or re-creates an issue that exists in any state,
    so closing one is the owner's way of saying "this one is expected".

    Removes the file when there are no decided waivers at all.
    """
    _detect_missing_determinations(
        all_mergers_data,
        waivers=True,
        path=MISSING_WAIVER_DETERMINATIONS_PATH,
        noun='waiver application',
        explanation=("The ACCC publishes a determination with every waiver "
                     "decision. Either it hasn't been uploaded yet, or the page "
                     "links to the wrong thing. Waivers stop being scraped three "
                     "weeks after the decision, so a document uploaded later than "
                     "that won't be picked up on its own."),
        report='No mirrored determination document for waivers',
    )


MISSING_DETERMINATIONS_PATH = 'data/processed/missing_determinations.json'


def detect_missing_determinations(all_mergers_data):
    """Find decided notifications on the register that have no determination document.

    The notification twin of :func:`detect_missing_waiver_determinations`, with
    its own file and issue label. MN-30033 is the case it was written for: the
    page lists "... - Phase 1 determination" the day the decision is published,
    with no PDF attached yet. As for a waiver, the outcome still shows (it
    comes from the page's determination field); the mirrored PDF and the
    reasons parsed from it are what's missing.

    Any linked, mirrored determination document resolves the matter, whichever
    phase it belongs to — the same test the waiver check applies.

    Writes ``MISSING_DETERMINATIONS_PATH`` in the same ``{open, resolved}``
    shape, and removes it when there are no decided notifications at all.
    """
    _detect_missing_determinations(
        all_mergers_data,
        waivers=False,
        path=MISSING_DETERMINATIONS_PATH,
        noun='notified acquisition',
        explanation=("The ACCC publishes a determination with every decision on "
                     "a notification. Either it hasn't been uploaded yet, or the "
                     "page links to the wrong thing. An approved notification "
                     "stops being scraped three weeks after the decision (five "
                     "if cleared on conditions), so a document uploaded later "
                     "than that won't be picked up on its own."),
        report='No mirrored determination document for notifications',
    )


def extract_nocc_data():
    """Parse all NOCC summary PDFs and write the standalone JSON manifest.

    Returns the parsed dict, or an empty dict on failure / when no NOCCs are
    present.
    """
    print("Extracting NOCC summary data...", file=sys.stderr)

    try:
        # Pre-load the positive cache from the last run so unchanged NOCC
        # PDFs (typically expensive — ~2s each — and rarely re-issued)
        # don't have to be re-parsed.
        nocc_cache, _ = _build_nocc_caches(_NOCC_CACHE_PATH)
        nocc_data = process_all_noccs(MATTERS_DIR, cache=nocc_cache)
    except Exception as e:
        print(f"Error extracting NOCC data: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc(file=sys.stderr)
        return {}

    if not nocc_data:
        print("No NOCC summaries found.", file=sys.stderr)
        return {}

    print(f"Found {len(nocc_data)} NOCC summary/summaries", file=sys.stderr)

    try:
        with open('data/processed/nocc_data.json', 'w', encoding='utf-8') as f:
            json.dump(nocc_data, f, indent=2, sort_keys=True)
        print("Wrote data/processed/nocc_data.json", file=sys.stderr)
    except IOError as e:
        print(f"Error writing nocc_data.json: {e}", file=sys.stderr)

    return nocc_data


def find_pending_phase2_notice_events(all_mergers_data):
    """Return ``(merger_id, event, local_path)`` for each Phase 2 Notice event
    that hasn't been parsed yet and whose PDF has already been downloaded.

    An event counts as already parsed once it carries
    ``phase2_notice_matters_to_investigate`` (written even as an empty list
    on a successful-but-empty parse), so a matter like Ampol-EG Australia
    is never re-parsed once it has a result.

    One exception: the decision-attribution sentence was added after the first
    notices were parsed, and the cache then backfilled it as ``None`` rather
    than leaving it absent. An event with no attribution and no
    ``phase2_notice_division_checked`` marker is therefore re-parsed once; the
    marker (set on every parse) stops a notice that genuinely has no
    attribution sentence from being re-read, and re-OCR'd, on every run.
    """
    pending = []
    for merger in all_mergers_data:
        merger_id = merger.get('merger_id')
        for event in merger.get('events', []):
            if 'phase2_notice_matters_to_investigate' in event and (
                event.get('phase2_notice_commission_division') is not None
                or event.get('phase2_notice_division_checked')
            ):
                continue
            if not is_phase_2_referral_event(event.get('title', '')):
                continue
            url_gh = event.get('url_gh')
            if not url_gh or not url_gh.lower().endswith('.pdf'):
                continue
            local_path = os.path.join(MATTERS_DIR, merger_id, os.path.basename(url_gh))
            if os.path.exists(local_path):
                pending.append((merger_id, event, local_path))
    return pending


def extract_phase2_notice_data(all_mergers_data):
    """Parse pending Phase 2 Notice PDFs and attach their "matters the ACCC
    intends to investigate" boxes, and their decision-attribution sentence,
    to the corresponding event in place.

    The decision-attribution sentence is stored as
    ``phase2_notice_commission_division`` — deliberately not
    ``determination_commission_division`` — since a matter that reaches a
    final determination gets its *own* (possibly different) attribution
    from that later determination PDF, which should take precedence; this
    field only matters as a fallback for matters whose assessment is ceased
    (or otherwise never reaches a determination) after being referred to
    Phase 2.

    Run in the enrich phase (after DOCX conversion) rather than inline
    during download: some notices redact individual paragraphs by
    flattening the whole page to a picture, which needs the Tesseract OCR
    fallback in parse_phase2_notice.py, and we don't want that as a hard
    dependency of the always-runs HTML-parse/download phase.

    Returns the number of events parsed.
    """
    pending = find_pending_phase2_notice_events(all_mergers_data)
    if not pending:
        return 0

    print(f"Parsing {len(pending)} pending Phase 2 Notice PDF(s)...", file=sys.stderr)

    parsed_count = 0
    for merger_id, event, local_path in pending:
        try:
            data = parse_phase2_notice_pdf(local_path)
            event['phase2_notice_matters_to_investigate'] = data.get('matters_to_investigate', [])
            event['phase2_notice_commission_division'] = data.get('commission_division')
            event['phase2_notice_division_checked'] = True
            parsed_count += 1
        except Exception as e:
            print(f"Error parsing Phase 2 Notice PDF for {merger_id}: {e}", file=sys.stderr)

    return parsed_count


def run_parse_merger_file(task):
    """Helper function to unpack arguments for parse_merger_file."""
    return parse_merger_file(*task)


def _collect_parsed(tasks, results):
    """The parsed record for each task, or the stored one where parsing failed.

    ``parse_merger_file`` returns ``None`` on any exception, and a record with
    no ``merger_id`` for a page whose markup it doesn't recognise. Dropping the
    matter then would take it out of ``mergers.json``, and so off the site,
    until someone noticed; keeping what the last run stored only leaves it out
    of date. Either way the page needs looking at, hence the annotation.

    Returns ``(records, parsed_ids, unparsed)``, the last two being what
    :func:`report_unparsed_pages` takes.
    """
    collected = []
    parsed_ids = set()
    unparsed = []
    for (filepath, stored, *_), parsed in zip(tasks, results):
        if parsed and parsed.get('merger_id'):
            collected.append(parsed)
            # Both, as a page stored under its link's name is reported by that
            # name until it gives its matter ID.
            parsed_ids.update((parsed['merger_id'], _page_stem(filepath)))
            continue
        unparsed.append((filepath, stored))
        if stored is not None:
            collected.append(stored)
            print(f"::warning::{filepath} could not be parsed; kept the stored record for "
                  f"{stored['merger_id']}")
        else:
            print(f"::warning::{filepath} could not be parsed, and there is no stored "
                  "record to fall back on; the matter is missing")
    return collected, parsed_ids, unparsed


UNPARSED_PAGES_PATH = 'data/processed/unparsed_pages.json'
# Past this many at once the ACCC has probably changed its pages, which is one
# problem to fix, not one per matter.
MAX_UNPARSED_PAGE_ISSUES = 5
# Stands in for the matter ID in the title of the one issue opened for them all.
MULTIPLE_PAGES_ID = 'multiple-pages'
# How many pages that issue lists: --all covers every matter on the register,
# and GitHub refuses a body over 65,536 characters.
MAX_LISTED_PAGES = 50


def _unparsed_page_issue(issue_id, name, summary, details):
    """One tracking-issue entry for a page, or pages, that can't be parsed.

    Not :func:`_tracking_issue`, whose text is about a missing document, and
    promises that a closed issue stays closed. These reopen (see
    ``reopen-comment`` in ``.github/actions/tracking-issues``).
    """
    return {
        'merger_id': issue_id,
        'merger_name': name,
        'title': f"Page can't be parsed: {name} ({issue_id})",
        'body': (
            f"{summary}\n\n"
            f"### Details\n\n{details}\n\n"
            f"### What to do\n\n"
            f"The error is in the log of the pipeline run that opened this issue, under "
            f"**Run extraction (download phase)**. Usually the ACCC has changed the page, and "
            f"[`extract_mergers.py`](https://github.com/{REPO}/blob/main/scripts/extract_mergers.py) "
            f"needs to be taught the new form.\n\n"
            f"- This issue will **close automatically** once this is fixed, and reopen if it "
            f"happens again.\n"
            f"- To stop hearing about it, close this issue **as not planned**. Closed as "
            f"completed, it reopens on the next run that still can't parse it."
        ),
    }


def report_unparsed_pages(parsed_ids, unparsed):
    """Write tracking-issue content for the stored pages that couldn't be parsed.

    The matter stays on the site as last stored, so nothing else shows that it
    has stopped updating. ``unparsed`` is a list of ``(filepath, stored
    record or None)``. One issue each, or a single one for the lot past
    ``MAX_UNPARSED_PAGE_ISSUES``; issues already open for one of the lot are
    left open until its page parses. ``parsed_ids`` are the matters whose issue,
    if any, can close: a page skipped by the cutoff is in neither, as nothing
    was learned about it.
    """
    pages = {}
    for filepath, stored in unparsed:
        page_id = _merger_id_for_page(filepath) or _page_stem(filepath)
        pages[page_id] = (filepath, stored)

    resolved = sorted(set(parsed_ids) - set(pages))
    to_open = []
    if len(pages) > MAX_UNPARSED_PAGE_ISSUES:
        lines = [
            f"- `{page_id}` {(stored or {}).get('merger_name', '')}".rstrip()
            for page_id, (_, stored) in sorted(pages.items())
        ]
        if len(lines) > MAX_LISTED_PAGES:
            lines[MAX_LISTED_PAGES:] = [
                f"- and {len(lines) - MAX_LISTED_PAGES} more, each a warning on the run"]
        to_open.append(_unparsed_page_issue(
            MULTIPLE_PAGES_ID, 'several matters at once',
            f"{len(pages)} matter pages couldn't be parsed in one run. The ACCC may have "
            f"redesigned them. Until this is fixed these matters stay on the site as last "
            f"stored, going out of date, and any never stored are missing.",
            '\n'.join(lines),
        ))
    else:
        resolved.append(MULTIPLE_PAGES_ID)
        for page_id, (filepath, stored) in sorted(pages.items()):
            details = f"- Stored page: `{os.path.relpath(filepath)}`"
            if stored:
                name = stored.get('merger_name') or page_id
                summary = (f"The ACCC's page for **{name}** can't be parsed. The site still shows "
                           f"the matter as last stored, so it is going out of date.")
                details += (f"\n- [ACCC register]({stored.get('url', '')})"
                            f"\n- [View on mergers.fyi]({mergers_fyi_url(page_id)})")
            elif CASE_NUMBER.match(page_id):
                name = 'new matter'
                summary = (f"The ACCC's page for `{page_id}` can't be parsed. Nothing was stored "
                           f"for it before, so the matter is **missing from the site**.")
            else:
                name = 'page with no matter ID'
                summary = ("This page has no matter ID on it, and is stored under its link's name, "
                           "so it was skipped. Its matter may be **missing from the site**.")
                details += ("\n- If the matter has since been stored under its own ID, delete this "
                            "file and close the issue.")
            to_open.append(_unparsed_page_issue(page_id, name, summary, details))

    _write_tracking_issues(UNPARSED_PAGES_PATH, to_open, resolved, 'Could not parse')


def run_pdf_enrichment(all_mergers_data, frozen_events_mergers):
    """Run the PDF-parsing enrichment pass over ``all_mergers_data`` in place.

    The expensive HTML parse / attachment download phase and this cheap
    PDF-parse phase are separable, so the pipeline runs
    ``extract_mergers.py --skip-pdf-enrich``, converts any new DOCX files to
    PDF in between, then runs ``enrich_pdfs.py`` — which calls straight into
    here. Both entry points therefore need the identical sequence, and it is
    defined once so the standalone pass can never fall out of step with the
    in-process one.

    The steps, in order:

    1. Questionnaire PDFs → consultation deadlines.
    2. NOCC summary PDFs → the standalone manifest. NOCCs do not feed back into
       per-merger fields (their date is already on the event), but downstream
       pipelines load the manifest separately.
    3. Pending Phase 2 Notice PDFs → their events.
    4. Auto-fix catchable events (questionnaire, remedy offer) whose date is
       missing on the ACCC page: tries the event title, falls back to today,
       freezes the merger and writes issue content for GitHub issue creation.
    5. Detect mergers carrying a Phase 2 notice whose ACCC stage still shows
       Phase 1 (the site treats these as Phase 2), writing tracking-issue
       content for the pipeline.
    6. Detect notifications with no questionnaire document, writing
       tracking-issue content for the pipeline.
    7. Detect decided waivers with no determination document, likewise.

    Returns the merger list. Step 1 may return a new list, so callers must use
    the return value rather than relying on in-place mutation alone.
    """
    all_mergers_data = enrich_with_questionnaire_data(all_mergers_data)
    extract_nocc_data()
    extract_phase2_notice_data(all_mergers_data)
    auto_fix_missing_event_dates(all_mergers_data, frozen_events_mergers)
    detect_inferred_phase_2(all_mergers_data)
    detect_missing_questionnaires(all_mergers_data, probe=probe_questionnaire)
    detect_missing_waiver_determinations(all_mergers_data)
    detect_missing_determinations(all_mergers_data)
    return all_mergers_data

def main():
    """
    Main function to find all merger HTML files, parse them in parallel,
    and print the consolidated data as JSON to stdout.
    """
    # Parse command-line arguments
    parser = argparse.ArgumentParser(
        description='Extract merger data from scraped HTML files.'
    )
    parser.add_argument(
        '--all',
        action='store_true',
        help='Process all mergers, ignoring cutoff dates (by default, mergers are skipped '
             '3 weeks after an approved notification or waiver decision)'
    )
    # The pipeline splits the run in two so DOCX→PDF conversion can happen
    # between download and PDF-parse. Phase 1 sets --skip-pdf-enrich to
    # download attachments without parsing PDFs; phase 2 runs
    # scripts/enrich_pdfs.py to do the PDF parsing once DOCX files are
    # converted. Running this script without the flag keeps the original
    # end-to-end behaviour (useful for local one-shot runs).
    parser.add_argument(
        '--skip-pdf-enrich',
        action='store_true',
        help='Skip questionnaire/NOCC parsing and auto-fix; only do HTML parsing '
             'and attachment download. Used by the pipeline ahead of DOCX→PDF '
             'conversion; pair with scripts/enrich_pdfs.py for the second phase.'
    )
    # An ACCC register email names the matters it says have changed. Cutoff
    # assumes a decided matter has gone quiet; the email is direct evidence
    # that this one hasn't, so it is re-extracted even past cutoff (the
    # scraper fetched it on the same grounds; see scrape_targets.py).
    parser.add_argument(
        '--include-ids',
        default='',
        help='Merger IDs (comma/space separated) to process even if past '
             'cutoff, e.g. the matters named in an ACCC register email'
    )
    args = parser.parse_args()

    if not os.path.isdir(MATTERS_DIR):
        print(f"Error: Directory '{MATTERS_DIR}' not found.", file=sys.stderr)
        sys.exit(1)

    # 1. Load existing data if mergers.json exists. A malformed file stops the
    # run (load_mergers has already printed where), rather than starting fresh
    # and overwriting every stored record.
    mergers_json_path = 'data/processed/mergers.json'
    try:
        existing_list = load_mergers(mergers_json_path, missing_ok=True)
    except json.JSONDecodeError:
        sys.exit(1)
    existing_mergers = {
        merger['merger_id']: merger
        for merger in existing_list
        if 'merger_id' in merger
    }

    # 2. Determine which mergers to skip based on cutoff (unless --all is passed)
    skipped_merger_ids = set()
    if not args.all:
        skipped_merger_ids = cutoff_skipped_merger_ids(existing_list)
        included = sorted(skipped_merger_ids & set(parse_matter_ids(args.include_ids)))
        if included:
            skipped_merger_ids -= set(included)
            print(f"Processing {len(included)} emailed merger(s) despite cutoff: "
                  f"{', '.join(included)}", file=sys.stderr)
        if skipped_merger_ids:
            print(f"Skipping {len(skipped_merger_ids)} merger(s) past cutoff date "
                  "(use --all to process all mergers)", file=sys.stderr)

    # 3. Load the frozen events merger list and any manual field overrides
    frozen_events_mergers, field_overrides = _load_frozen_events_mergers()
    if frozen_events_mergers:
        print(f"Frozen events for {len(frozen_events_mergers)} merger(s): {', '.join(sorted(frozen_events_mergers))}",
              file=sys.stderr)
    if field_overrides:
        print(f"Field overrides for {len(field_overrides)} merger(s): {', '.join(sorted(field_overrides))}",
              file=sys.stderr)

    # 4. Get a list of all HTML file paths to process
    filepaths = [
        os.path.join(MATTERS_DIR, filename)
        for filename in os.listdir(MATTERS_DIR)
        if filename.endswith(".html")
    ]

    # 5. Use a ProcessPoolExecutor to run parsing in parallel
    with ProcessPoolExecutor() as executor:
        # Create a list of arguments for parse_merger_file
        tasks = []
        unidentified = []
        for fp in filepaths:
            merger_id = _merger_id_for_page(fp)
            if merger_id:
                # Skip mergers past cutoff unless --all is specified
                if merger_id in skipped_merger_ids:
                    continue
                tasks.append((fp, existing_mergers.get(merger_id), frozen_events_mergers, field_overrides))
            else:
                print(f"::warning::{fp} has no matter ID, on the page or in its name; skipped")
                unidentified.append((fp, None))

        # Most tasks are now fast (cached determination data, no PDF re-parse),
        # so per-task IPC dominates with the default chunksize=1. Send tasks
        # in small batches to amortise IPC across each worker.
        worker_count = executor._max_workers or 1
        chunksize = max(1, len(tasks) // (worker_count * 4))
        results = executor.map(run_parse_merger_file, tasks, chunksize=chunksize)

        # 6. Collect the results, falling back to the stored record where a
        #    page failed to parse
        all_mergers_data, parsed_ids, unparsed = _collect_parsed(tasks, results)
    report_unparsed_pages(parsed_ids, unparsed + unidentified)

    # 7. Preserve skipped mergers from existing data (they remain in output unchanged)
    for merger_id in skipped_merger_ids:
        if merger_id in existing_mergers:
            all_mergers_data.append(existing_mergers[merger_id])

    # 7b. Delete re-uploaded documents that are byte-identical to the copy
    #     their event now points at (see scripts/document_versions.py), before
    #     enrichment scans the folders, so a retired copy is never parsed.
    retired = document_versions.prune_all(all_mergers_data, MATTERS_DIR)
    if retired:
        print(f"Retired {len(retired)} byte-identical re-uploaded document file(s):",
              file=sys.stderr)
        for name in retired:
            print(f"  {name}", file=sys.stderr)

    # 8. PDF-parsing enrichment. Skipped when the pipeline is going to run it
    #    separately via enrich_pdfs.py (after its DOCX→PDF conversion step).
    if not args.skip_pdf_enrich:
        all_mergers_data = run_pdf_enrichment(all_mergers_data, frozen_events_mergers)

    # 9. Add is_waiver field to each merger
    for merger in all_mergers_data:
        merger['is_waiver'] = is_waiver_merger(merger)

    # 10. Sort the data by merger_id to ensure a consistent output
    all_mergers_data.sort(key=lambda x: x.get('merger_id', ''))

    # 11. Write the final JSON output to mergers.json, through the canonical
    #     writer every tool that touches this file shares.
    save_mergers(all_mergers_data)

if __name__ == "__main__":
    main()
