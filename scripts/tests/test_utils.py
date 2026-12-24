"""Tests for utility functions: date parsing, filename sanitization, normalization."""

import sys
import unittest.mock

import pytest

from scripts.date_utils import parse_iso_datetime, parse_text_to_iso
from scripts.normalization import normalize_determination

# extract_mergers has heavy transitive imports (pdfplumber, etc.)
# Mock them so we can import just the filename functions
sys.modules['scripts.parse.parse_determination'] = unittest.mock.MagicMock()
sys.modules['scripts.parse.parse_nocc'] = unittest.mock.MagicMock()
sys.modules['scripts.parse.parse_questionnaire'] = unittest.mock.MagicMock()
sys.modules['pdfplumber'] = unittest.mock.MagicMock()

from scripts.extract_mergers import is_safe_filename, sanitize_filename


# ---------------------------------------------------------------------------
# date_utils: parse_iso_datetime
# ---------------------------------------------------------------------------

class TestParseIsoDatetime:
    def test_iso_with_z_suffix(self):
        result = parse_iso_datetime("2025-11-21T12:00:00Z")
        assert result is not None
        assert result.year == 2025
        assert result.month == 11
        assert result.day == 21
        assert result.hour == 12

    def test_iso_with_offset(self):
        result = parse_iso_datetime("2025-11-21T12:00:00+00:00")
        assert result is not None
        assert result.year == 2025

    def test_simple_date(self):
        result = parse_iso_datetime("2025-11-21")
        assert result is not None
        assert result.year == 2025
        assert result.month == 11
        assert result.day == 21

    def test_none_input(self):
        assert parse_iso_datetime(None) is None

    def test_empty_string(self):
        assert parse_iso_datetime("") is None

    def test_invalid_string(self):
        assert parse_iso_datetime("not a date") is None

    def test_iso_without_timezone(self):
        result = parse_iso_datetime("2025-11-21T14:30:00")
        assert result is not None
        assert result.hour == 14
        assert result.minute == 30

    def test_z_suffix_produces_utc_tzinfo(self):
        result = parse_iso_datetime("2025-11-21T12:00:00Z")
        assert result is not None
        assert result.tzinfo is not None
        # UTC offset should be zero
        assert result.utcoffset().total_seconds() == 0

    def test_simple_date_has_midnight(self):
        result = parse_iso_datetime("2025-11-21")
        assert result is not None
        assert result.hour == 0
        assert result.minute == 0
        assert result.second == 0

    def test_malformed_iso_string_returns_none(self):
        # Has a 'T' but the rest is not a valid ISO body.
        assert parse_iso_datetime("2025-11-21Tnonsense") is None

    def test_non_string_input_returns_none(self):
        # AttributeError / TypeError paths
        assert parse_iso_datetime(12345) is None


# ---------------------------------------------------------------------------
# date_utils: parse_text_to_iso
# ---------------------------------------------------------------------------

class TestParseTextToIso:
    def test_full_month_name(self):
        assert parse_text_to_iso("Deadline: 25 August 2025") == "2025-08-25"

    def test_abbreviated_month(self):
        assert parse_text_to_iso("Due by 3 Nov 2025") == "2025-11-03"

    def test_with_time(self):
        result = parse_text_to_iso("Due on 21 November 2025", include_time=True)
        assert result == "2025-11-21T12:00:00Z"

    def test_no_date_in_text(self):
        assert parse_text_to_iso("No date here") is None

    def test_none_input(self):
        assert parse_text_to_iso(None) is None

    def test_empty_string(self):
        assert parse_text_to_iso("") is None

    def test_embedded_in_sentence(self):
        result = parse_text_to_iso("Responses should be provided by 21 November 2025 to the ACCC")
        assert result == "2025-11-21"

    def test_single_digit_day(self):
        assert parse_text_to_iso("Due 5 January 2026") == "2026-01-05"

    def test_two_digit_day(self):
        assert parse_text_to_iso("Due 25 January 2026") == "2026-01-25"

    def test_case_insensitive_month_name(self):
        # The regex uses re.IGNORECASE.
        assert parse_text_to_iso("Due 5 january 2026") == "2026-01-05"
        assert parse_text_to_iso("Due 5 JANUARY 2026") == "2026-01-05"

    def test_returns_first_date_when_multiple_present(self):
        # The regex matches the first occurrence.
        assert parse_text_to_iso("From 1 March 2025 to 30 April 2025") == "2025-03-01"

    def test_each_full_month_name(self):
        months = [
            ("January", "01"), ("February", "02"), ("March", "03"),
            ("April", "04"), ("May", "05"), ("June", "06"),
            ("July", "07"), ("August", "08"), ("September", "09"),
            ("October", "10"), ("November", "11"), ("December", "12"),
        ]
        for name, num in months:
            assert parse_text_to_iso(f"Due 15 {name} 2026") == f"2026-{num}-15"

    def test_each_abbreviated_month(self):
        abbr = [
            ("Jan", "01"), ("Feb", "02"), ("Mar", "03"), ("Apr", "04"),
            ("Jun", "06"), ("Jul", "07"), ("Aug", "08"), ("Sep", "09"),
            ("Oct", "10"), ("Nov", "11"), ("Dec", "12"),
        ]
        for name, num in abbr:
            assert parse_text_to_iso(f"Due 15 {name} 2026") == f"2026-{num}-15"


# ---------------------------------------------------------------------------
# extract_mergers: is_safe_filename
# ---------------------------------------------------------------------------

class TestIsSafeFilename:
    def test_simple_filename(self):
        assert is_safe_filename("document.pdf") is True

    def test_filename_with_spaces(self):
        assert is_safe_filename("my document.pdf") is True

    def test_path_traversal_dotdot(self):
        assert is_safe_filename("../etc/passwd") is False

    def test_path_traversal_slash(self):
        assert is_safe_filename("path/to/file.pdf") is False

    def test_backslash(self):
        assert is_safe_filename("path\\to\\file.pdf") is False

    def test_none_input(self):
        assert is_safe_filename(None) is False

    def test_empty_string(self):
        assert is_safe_filename("") is False

    def test_whitespace_only(self):
        assert is_safe_filename("   ") is False

    def test_consecutive_spaces(self):
        assert is_safe_filename("file  name.pdf") is False

    def test_too_long(self):
        assert is_safe_filename("a" * 252 + ".pdf") is False  # 256 chars total, exceeds 255 limit

    def test_filename_with_hyphen(self):
        assert is_safe_filename("my-document.pdf") is True

    def test_filename_with_parentheses(self):
        assert is_safe_filename("document (1).pdf") is True


# ---------------------------------------------------------------------------
# extract_mergers: sanitize_filename
# ---------------------------------------------------------------------------

class TestSanitizeFilename:
    def test_colon_replacement(self):
        result = sanitize_filename("Company: Document.pdf")
        assert result is not None
        assert ":" not in result
        assert result.endswith(".pdf")

    def test_ampersand_replacement(self):
        result = sanitize_filename("Toyota & Ford.pdf")
        assert result is not None
        assert "&" not in result
        assert "and" in result

    def test_percent_replacement(self):
        result = sanitize_filename("50% acquisition.pdf")
        assert result is not None
        assert "%" not in result
        assert "pct" in result

    def test_already_safe(self):
        assert sanitize_filename("safe-file.pdf") == "safe-file.pdf"

    def test_none_input(self):
        assert sanitize_filename(None) is None

    def test_empty_string(self):
        assert sanitize_filename("") is None

    def test_path_traversal_rejected(self):
        assert sanitize_filename("../etc/passwd") is None

    def test_dots_before_the_extension_collapsed(self):
        """MN-30030's questionnaire was skipped entirely over one full stop.

        The ACCC named it after the target, "AtaiBeckley Inc.", so the
        abbreviation's full stop landed directly against the extension's dot.
        The ".." path-traversal guard read that as an attack and refused the
        name, so download_attachment() bailed and the consultation event was
        published with no PDF behind it.
        """
        result = sanitize_filename(
            "Questionnaire - Eli Lilly and Company - AtaiBeckley Inc..docx"
        )
        assert result == (
            "Questionnaire - Eli Lilly and Company - AtaiBeckley Inc.docx"
        )
        assert is_safe_filename(result)

    def test_dots_pushed_together_by_a_dropped_character_collapsed(self):
        # The disallowed-character strip runs first and can create the "..".
        result = sanitize_filename("AtaiBeckley Inc.!.docx")
        assert result == "AtaiBeckley Inc.docx"
        assert is_safe_filename(result)

    @pytest.mark.parametrize(
        "name",
        ["..", "...pdf", "../etc/passwd", "..\\windows\\system32", "a/../b.pdf"],
    )
    def test_traversal_still_rejected(self, name):
        """Collapsing dots must not open a path-traversal hole."""
        assert sanitize_filename(name) is None

    def test_leading_dots_trimmed(self):
        result = sanitize_filename("..hidden.pdf")
        assert result == "hidden.pdf"
        assert is_safe_filename(result)

    def test_double_spaces_cleaned(self):
        result = sanitize_filename("Company:  Document.pdf")
        assert result is not None
        assert "  " not in result

    def test_long_filename_truncated(self):
        long_name = "a" * 260 + ".pdf"
        result = sanitize_filename(long_name)
        if result:
            assert len(result) <= 255

    def test_exclamation_mark_dropped(self):
        """MN-75054's questionnaire was skipped entirely over one "!".

        The ACCC names attachments after the parties, and "oOh!media" carries a
        character the allow-list doesn't cover. Sanitising used to fail on it,
        so download_attachment() bailed and the consultation event was published
        with no PDF behind it.
        """
        result = sanitize_filename(
            "I Squared Capital - oOh!media - third-party questionnaire.pdf"
        )
        assert result == (
            "I Squared Capital - oOhmedia - third-party questionnaire.pdf"
        )
        assert is_safe_filename(result)

    @pytest.mark.parametrize("char", ["!", "?", "#", "@", "*", "+", "=", ";", "~"])
    def test_other_disallowed_characters_dropped(self, char):
        result = sanitize_filename(f"Acme{char}Corp - Questionnaire.pdf")
        assert result == "AcmeCorp - Questionnaire.pdf"
        assert is_safe_filename(result)

    def test_leading_disallowed_characters_trimmed(self):
        """The first character has its own, narrower allow-list."""
        result = sanitize_filename("!- Questionnaire.pdf")
        assert result == "Questionnaire.pdf"
        assert is_safe_filename(result)

    def test_unsanitizable_still_returns_none(self):
        # Nothing left but the extension: no name to serve it under.
        assert sanitize_filename("!!!.pdf") is None


# ---------------------------------------------------------------------------
# normalization: normalize_determination
# ---------------------------------------------------------------------------

class TestNormalizeDetermination:
    def test_approved(self):
        assert normalize_determination("ACCC Determination Approved") == "Approved"

    def test_not_approved_before_approved(self):
        assert normalize_determination("Not approved") == "Not approved"

    def test_not_opposed(self):
        assert normalize_determination("not opposed") == "Not opposed"

    def test_declined(self):
        assert normalize_determination("Declined") == "Declined"

    def test_none_input(self):
        assert normalize_determination(None) is None

    def test_empty_string(self):
        assert normalize_determination("") is None

    def test_prefix_removal(self):
        assert normalize_determination("ACCC Determination Declined") == "Declined"

    def test_unknown_determination_passthrough(self):
        assert normalize_determination("Some other value") == "Some other value"

    def test_case_sensitivity(self):
        assert normalize_determination("approved") == "Approved"
        assert normalize_determination("not approved") == "Not approved"

    def test_accc_determination_not_approved(self):
        # Regression guard: the "Not approved" branch must fire BEFORE the
        # "Approved" branch to avoid a substring false-positive.
        assert normalize_determination("ACCC Determination Not approved") == "Not approved"

    def test_accc_determination_not_opposed(self):
        assert normalize_determination("ACCC Determination Not opposed") == "Not opposed"

    def test_prefix_without_trailing_space(self):
        # strip() should handle a prefix with no trailing whitespace.
        assert normalize_determination("ACCC DeterminationApproved") == "Approved"

    def test_whitespace_only_string_passes_through(self):
        # Whitespace is truthy, so it falls through the "if not" check, and
        # strip() returns "" which matches none of the branches.
        assert normalize_determination("   ") == ""

    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("Not Approved", "Not approved"),
            ("NOT APPROVED", "Not approved"),
            ("ACCC Determination Not Approved", "Not approved"),
            ("APPROVED", "Approved"),
            ("DECLINED", "Declined"),
            ("Not Opposed", "Not opposed"),
            ("Not\xa0approved", "Not approved"),
            ("Not  approved", "Not approved"),
            ("Not\napproved", "Not approved"),
            ("Not-approved", "Not approved"),
            ("ACCC DeterminationNot approved", "Not approved"),
            ("Unapproved", "Not approved"),
            ("Disapproved", "Not approved"),
        ],
    )
    def test_mixed_and_upper_case_determinations(self, raw, expected):
        assert normalize_determination(raw) == expected


class TestExtractionEdgeCases:
    def test_is_waiver_merger_handles_explicit_none_stage(self):
        from scripts.cutoff import is_waiver_merger

        assert is_waiver_merger({"merger_id": "MN-12345", "stage": None}) is False
        assert is_waiver_merger({"merger_id": "WA-12345", "stage": None}) is True
        assert is_waiver_merger({"merger_id": None, "stage": None}) is False

    def test_add_synthetic_events_handles_explicit_none_stage(self):
        from scripts.extract_mergers import _add_synthetic_events

        merger = {
            "merger_id": "MN-12345",
            "stage": None,
            "accc_determination": None,
            "determination_publication_date": "2026-07-01T12:00:00Z",
            "events": [
                {
                    "title": "Phase 1 determination",
                    "date": "2026-07-01T12:00:00Z",
                    "url": "https://www.accc.gov.au/det.pdf",
                }
            ],
        }
        _add_synthetic_events(merger)
        assert merger["events"][0]["is_determination_event"] is True
        assert merger["events"][0]["display_title"] == "Phase 1 determination: Decision made"

    @pytest.mark.parametrize("stage_html", ["", '<div class="field--name-field-acquisition-stage"></div>'])
    def test_stage_is_kept_when_the_page_loses_it(self, stage_html):
        from bs4 import BeautifulSoup
        from scripts.extract_mergers import _extract_dates_and_status

        soup = BeautifulSoup(f"<html><body>{stage_html}</body></html>", "lxml")
        stored = {"merger_id": "MN-12345", "stage": "Phase 2 - detailed assessment"}
        assert _extract_dates_and_status(soup, "MN-12345", stored)["stage"] == stored["stage"]
        assert not _extract_dates_and_status(soup, "MN-12345", None)["stage"]

    def test_stageless_waiver_determination_is_not_titled_phase_1(self):
        from scripts.extract_mergers import _add_synthetic_events
        from scripts.generate.static_data.enrichment import enrich_merger

        merger = {
            "merger_id": "WA-12345",
            "stage": None,
            "accc_determination": "Approved",
            "determination_publication_date": "2026-07-01T12:00:00Z",
            "events": [{
                "title": "Notification waiver determination",
                "date": "2026-07-01T12:00:00Z",
                "url": "https://www.accc.gov.au/det.pdf",
            }],
        }
        _add_synthetic_events(merger)
        event = merger["events"][0]
        assert event["display_title"] == "Waiver application determination: Approved"
        assert event["phase"] == "Waiver"
        assert enrich_merger(merger)["phase_1_determination"] is None

    def test_stageless_notification_keeps_its_phase_1_determination(self):
        from scripts.generate.static_data.enrichment import enrich_merger

        merger = {
            "merger_id": "MN-12345",
            "stage": None,
            "accc_determination": "Approved",
            "determination_publication_date": "2026-07-01T12:00:00Z",
            "events": [],
        }
        assert enrich_merger(merger)["phase_1_determination"] == "Approved"

    def test_fully_frozen_merger_is_left_alone(self, tmp_path, monkeypatch):
        import json
        from scripts import extract_mergers as em

        frozen_path = tmp_path / "frozen_events_mergers.json"
        frozen_path.write_text(json.dumps({"MN-1": {}, "MN-2": {"freeze_events": True}}))
        before = frozen_path.read_text()
        monkeypatch.setattr(em, "FROZEN_EVENTS_MERGERS_PATH", str(frozen_path))
        monkeypatch.setattr(em, "MISSING_EVENT_DATES_PATH", str(tmp_path / "missing.json"))
        specs, _ = em._load_frozen_events_mergers()
        mergers = [{"merger_id": mid, "events": [{"title": "Questionnaire", "date": ""}]}
                   for mid in ("MN-1", "MN-2")]
        assert em.auto_fix_missing_event_dates(mergers, specs) == set()
        assert frozen_path.read_text() == before
        assert all(m["events"][0]["date"] == "" for m in mergers)

    def test_detect_missing_questionnaires_ignores_waiver_without_is_waiver_flag(self, tmp_path, monkeypatch):
        from scripts import extract_mergers as em

        out = tmp_path / "missing_questionnaires.json"
        monkeypatch.setattr(em, "MISSING_QUESTIONNAIRES_PATH", str(out))
        probed = []
        waiver = {
            "merger_id": "WA-99999",
            "merger_name": "Acme / Target",
            "stage": "Waiver",
            "status": "Under assessment",
            "effective_notification_datetime": "2026-12-20T12:00:00Z",
            "events": [],
        }
        em.detect_missing_questionnaires([waiver], probe=lambda m: probed.append(m["merger_id"]))
        assert probed == []
        assert not out.exists()

    def test_auto_fix_preserves_field_overrides_and_extends_selective_freeze(self, tmp_path, monkeypatch):
        import json
        from scripts import extract_mergers as em

        frozen_path = tmp_path / "frozen_events_mergers.json"
        missing_path = tmp_path / "missing_event_dates.json"
        frozen_path.write_text(
            json.dumps({
                "MN-10001": {"merger_name": "Manual Override Name"},
                "MN-10002": {
                    "_comment": "Prior freeze",
                    "freeze_events": ["Questionnaire - 1 Jan 2026"],
                    "status": "Under assessment",
                },
            }),
            encoding="utf-8",
        )
        monkeypatch.setattr(em, "FROZEN_EVENTS_MERGERS_PATH", str(frozen_path))
        monkeypatch.setattr(em, "MISSING_EVENT_DATES_PATH", str(missing_path))

        mergers = [
            {
                "merger_id": "MN-10001",
                "merger_name": "Manual Override Name",
                "events": [{"title": "Questionnaire - 5 May 2026", "date": ""}],
            },
            {
                "merger_id": "MN-10002",
                "merger_name": "Second",
                "events": [
                    {"title": "Questionnaire - 1 Jan 2026", "date": ""},
                    {"title": "Remedy offer - 10 May 2026", "date": ""},
                ],
            },
        ]
        frozen_specs = {"MN-10002": {"Questionnaire - 1 Jan 2026"}}
        newly = em.auto_fix_missing_event_dates(mergers, frozen_specs)
        assert newly == {"MN-10001", "MN-10002"}

        saved = json.loads(frozen_path.read_text(encoding="utf-8"))
        # The earlier comment is kept, and the new one added to it
        assert saved["MN-10002"]["_comment"].startswith("Prior freeze Event date(s) missing")
        # A first fix has the plain title; a later one names its events, so the
        # pipeline's open-title guard doesn't take it for the first
        titles = {i["merger_id"]: i["title"]
                  for i in json.loads(missing_path.read_text(encoding="utf-8"))["issues"]}
        assert titles["MN-10001"].endswith("(MN-10001)")
        assert titles["MN-10002"].endswith("(MN-10002): Remedy offer - 10 May 2026")
        # Manual field overrides preserved on both matters
        assert saved["MN-10001"]["merger_name"] == "Manual Override Name"
        assert saved["MN-10001"]["freeze_events"] == ["Questionnaire - 5 May 2026"]
        assert saved["MN-10002"]["status"] == "Under assessment"
        assert saved["MN-10002"]["freeze_events"] == [
            "Questionnaire - 1 Jan 2026",
            "Remedy offer - 10 May 2026",
        ]
