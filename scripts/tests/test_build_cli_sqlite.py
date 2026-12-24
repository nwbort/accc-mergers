"""Covers the CLI SQLite build's derived columns.

``build_database`` writes ``under_appeal``, ``has_judicial_review``,
``under_judicial_review``, ``has_conditions``, ``phase_1_estimate_days`` and the
site's reading of the outcome (``determination``) as real columns (rather than leaving them buried in
``raw_json``) so accc-mergers-cli can filter and sort on them. These tests pin
that derivation, because getting it wrong is silent — the database still
builds, it just serves the wrong filter results.
"""

import json
import sqlite3

import pytest

from scripts.generate.build_cli_sqlite import SCHEMA_VERSION, build_database


def _merger(merger_id, **overrides):
    base = {
        "merger_id": merger_id,
        "merger_name": f"Merger {merger_id}",
        "status": "Determined",
        "stage": "Phase 1",
        "is_waiver": False,
        "acquirers": [],
        "targets": [],
        "anzsic_codes": [],
        "events": [],
    }
    base.update(overrides)
    return base


class TestDerivedColumns:
    def test_under_appeal_and_judicial_review_flags(self, tmp_path):
        bundle = {
            "mergers": [
                _merger(
                    "MN-1",
                    under_appeal=True,
                    appeal={"tribunal_number": "ACT 1 of 2026"},
                ),
                _merger("MN-2", judicial_review={"applicant": "Someone"}),
                _merger("MN-3"),
            ]
        }
        db_path = tmp_path / "cli.sqlite"
        build_database(db_path, bundle)

        conn = sqlite3.connect(db_path)
        try:
            rows = {
                r[0]: r[1:]
                for r in conn.execute(
                    "SELECT merger_id, under_appeal, has_judicial_review "
                    "FROM mergers ORDER BY merger_id"
                )
            }
        finally:
            conn.close()

        assert rows["MN-1"] == (1, 0)
        assert rows["MN-2"] == (0, 1)
        assert rows["MN-3"] == (0, 0)

    def test_under_appeal_false_keeps_appeal_record(self, tmp_path):
        # A concluded/withdrawn appeal leaves the `appeal` record in place but
        # is no longer "current" -- under_appeal should track that, not just
        # whether an appeal record exists at all.
        bundle = {
            "mergers": [
                _merger(
                    "MN-1",
                    under_appeal=False,
                    appeal={"tribunal_number": "ACT 1 of 2025", "status": "concluded"},
                ),
            ]
        }
        db_path = tmp_path / "cli.sqlite"
        build_database(db_path, bundle)

        conn = sqlite3.connect(db_path)
        try:
            row = conn.execute(
                "SELECT under_appeal, raw_json FROM mergers WHERE merger_id = 'MN-1'"
            ).fetchone()
        finally:
            conn.close()

        assert row[0] == 0
        assert "ACT 1 of 2025" in row[1]

    def test_phase_1_estimate_days_extracted_and_absent_is_null(self, tmp_path):
        bundle = {
            "mergers": [
                _merger(
                    "MN-1",
                    phase_1_estimate={
                        "expected_business_days": 18,
                        "range_business_days": [15, 22],
                        "basis": "industry",
                    },
                ),
                _merger("WA-1", is_waiver=True),
            ]
        }
        db_path = tmp_path / "cli.sqlite"
        build_database(db_path, bundle)

        conn = sqlite3.connect(db_path)
        try:
            rows = dict(
                conn.execute(
                    "SELECT merger_id, phase_1_estimate_days FROM mergers"
                )
            )
        finally:
            conn.close()

        assert rows["MN-1"] == 18
        assert rows["WA-1"] is None

    def test_judicial_reviews_list_and_live_flag(self, tmp_path):
        # A record carrying only the newer per-file list still counts as
        # having a review; under_judicial_review tracks the live flag alone.
        bundle = {
            "mergers": [
                _merger(
                    "MN-1",
                    judicial_reviews=[{"case_number": "NSD1/2026", "status": "current"}],
                    under_judicial_review=True,
                ),
                _merger(
                    "MN-2",
                    judicial_reviews=[{"case_number": "NSD2/2026", "status": "concluded"}],
                ),
            ]
        }
        rows = _rows(tmp_path, bundle, "has_judicial_review, under_judicial_review")
        assert rows["MN-1"] == (1, 1)
        assert rows["MN-2"] == (1, 0)

    def test_schema_version_bumped_for_new_columns(self):
        assert SCHEMA_VERSION == 3


def _rows(tmp_path, bundle, columns):
    db_path = tmp_path / "cli.sqlite"
    build_database(db_path, bundle)
    conn = sqlite3.connect(db_path)
    try:
        return {
            r[0]: r[1:]
            for r in conn.execute(f"SELECT merger_id, {columns} FROM mergers")
        }
    finally:
        conn.close()


class TestDetermination:
    """``determination`` matches the outcome the site's header states."""

    @pytest.mark.parametrize(
        "overrides, expected",
        [
            (
                {"status": "Assessment completed", "accc_determination": "Approved"},
                "Approved",
            ),
            (
                {
                    "status": "Assessment completed",
                    "accc_determination": "Approved",
                    "has_conditions": True,
                },
                "Approved with conditions",
            ),
            # A stale conditions flag on another outcome stays hidden.
            (
                {
                    "status": "Assessment completed",
                    "accc_determination": "Not approved",
                    "has_conditions": True,
                },
                "Not approved",
            ),
            # Ceased in phase 2 after a referral: ceased, not "pending".
            (
                {
                    "status": "Assessment ceased",
                    "stage": "Phase 2 - detailed assessment",
                    "phase_1_determination": "Referred to phase 2",
                },
                "Assessment ceased",
            ),
            (
                {"status": "Assessment ceased", "stage": "Phase 1 - initial assessment"},
                "Assessment ceased",
            ),
            # The public benefit phase makes the matter live again.
            (
                {
                    "status": "Under assessment",
                    "stage": "Public benefit phase",
                    "public_benefit_in_progress": True,
                    "phase_2_determination": "Not approved",
                },
                None,
            ),
            # A concluded appeal's effective determination stands.
            (
                {
                    "status": "Assessment completed",
                    "accc_determination": "Not approved",
                    "appeal": {
                        "status": "concluded",
                        "outcome": "set_aside",
                        "effective_determination": "Approved",
                    },
                },
                "Approved",
            ),
            # A current one leaves the ACCC's determination alone.
            (
                {
                    "status": "Assessment completed",
                    "accc_determination": "Not approved",
                    "under_appeal": True,
                    "appeal": {"status": "current", "effective_determination": None},
                },
                "Not approved",
            ),
            (
                {
                    "status": "Under assessment",
                    "stage": "Phase 2 - detailed assessment",
                    "phase_1_determination": "Referred to phase 2",
                },
                None,
            ),
        ],
    )
    def test_outcome(self, tmp_path, overrides, expected):
        rows = _rows(tmp_path, {"mergers": [_merger("MN-1", **overrides)]}, "determination")
        assert rows["MN-1"] == (expected,)

    def test_has_conditions_column(self, tmp_path):
        bundle = {"mergers": [
            _merger("MN-1", has_conditions=True, accc_determination="Approved"),
            _merger("MN-2", accc_determination="Approved"),
            # A stale flag, which the site doesn't show either.
            _merger("MN-3", has_conditions=True, accc_determination="Not approved"),
            _merger("MN-4", has_conditions=True),
        ]}
        rows = _rows(tmp_path, bundle, "has_conditions")
        assert rows == {"MN-1": (1,), "MN-2": (0,), "MN-3": (0,), "MN-4": (0,)}


class TestPreNotificationSummary:
    def test_summary_carried_in_raw_json(self, tmp_path):
        # Attached during generation (static_data/prenotification.py); the CLI
        # carries it through rather than re-deriving it.
        estimate = {
            "estimated_days": 23,
            "min_days": 8,
            "max_days": 20,
            "id_issued_estimated": "2026-02-08",
            "basis": "bracketed",
        }
        summary = {"kind": "around", "start_date": "2026-02-08", "confidence": "high"}
        bundle = {
            "mergers": [
                _merger(
                    "MN-1",
                    effective_notification_datetime="2026-03-03T12:00:00Z",
                    pre_notification=estimate,
                    pre_notification_summary=summary,
                ),
                _merger("MN-2"),
            ]
        }
        rows = _rows(tmp_path, bundle, "raw_json")
        raw = json.loads(rows["MN-1"][0])
        assert raw["pre_notification_summary"] == summary
        # The raw estimate is kept alongside it.
        assert raw["pre_notification"] == estimate
        assert "pre_notification_summary" not in json.loads(rows["MN-2"][0])


class TestNoccBulletListsAndAppealConditions:
    def test_bullet_list_items_preserved_and_indexed_in_fts(self, tmp_path):
        bundle = {
            "mergers": [_merger("MN-01019")],
            "noccs": {
                "MN-01019": {
                    "matter_id": "MN-01019",
                    "sections": [
                        {
                            "number": "1",
                            "title": "Background",
                            "blocks": [
                                {
                                    "type": "bullet_list",
                                    "items": [
                                        "Bonney Energy operates 45 retail fuel sites.",
                                        "Refuel Australia operates in Western Australia.",
                                    ],
                                }
                            ],
                        }
                    ],
                }
            },
        }
        db_path = tmp_path / "cli.sqlite"
        build_database(db_path, bundle)
        conn = sqlite3.connect(db_path)
        try:
            raw_json = conn.execute(
                "SELECT raw_json FROM noccs WHERE merger_id = 'MN-01019'"
            ).fetchone()[0]
            block = json.loads(raw_json)["sections"][0]["blocks"][0]
            assert block["items"] == [
                "Bonney Energy operates 45 retail fuel sites.",
                "Refuel Australia operates in Western Australia.",
            ]
            # accc-mergers-cli renders only `text`, so the bullets are there too.
            assert block["text"] == (
                "• Bonney Energy operates 45 retail fuel sites.\n"
                "• Refuel Australia operates in Western Australia."
            )
            hits = conn.execute(
                "SELECT merger_id FROM nocc_content WHERE nocc_content MATCH 'Bonney'"
            ).fetchall()
            assert hits == [("MN-01019",)]
        finally:
            conn.close()

    def test_concluded_appeal_effective_has_conditions_overrides_accc_flag(self, tmp_path):
        bundle = {
            "mergers": [
                _merger(
                    "MN-1",
                    accc_determination="Not approved",
                    has_conditions=False,
                    appeal={
                        "status": "concluded",
                        "outcome": "set_aside",
                        "effective_determination": "Approved",
                        "effective_has_conditions": True,
                    },
                ),
                _merger(
                    "MN-2",
                    accc_determination="Approved",
                    has_conditions=True,
                    appeal={
                        "status": "concluded",
                        "outcome": "varied",
                        "effective_determination": "Approved",
                        "effective_has_conditions": False,
                    },
                ),
            ]
        }
        rows = _rows(tmp_path, bundle, "determination, has_conditions")
        assert rows["MN-1"] == ("Approved with conditions", 1)
        assert rows["MN-2"] == ("Approved", 0)

    def test_lettered_list_items_written_out(self, tmp_path):
        items = [
            {"letter": "a", "text": "wholesale supply"},
            {"letter": "b", "text": "retail supply"},
        ]
        section = {"number": "2", "blocks": [{"type": "lettered_list", "items": items}]}
        db_path = tmp_path / "cli.sqlite"
        build_database(db_path, {"noccs": {"MN-1": {"sections": [section]}}})
        conn = sqlite3.connect(db_path)
        try:
            raw = json.loads(conn.execute("SELECT raw_json FROM noccs").fetchone()[0])
            indexed = conn.execute("SELECT block_text FROM nocc_content").fetchall()
        finally:
            conn.close()
        block = raw["sections"][0]["blocks"][0]
        assert block["items"] == items
        assert block["text"] == "(a) wholesale supply\n(b) retail supply"
        assert indexed == [(block["text"],)]

    @pytest.mark.parametrize(
        "accc, accc_conditions, appeal, expected",
        [
            # A conditional clearance overturned: its conditions go with it.
            (
                "Approved", True,
                {"outcome": "set_aside", "effective_determination": "Not approved"},
                ("Not approved", 0),
            ),
            # Affirmed without a word on conditions: the ACCC's stand.
            (
                "Approved", True,
                {
                    "outcome": "affirmed",
                    "effective_determination": "Approved",
                    "effective_has_conditions": None,
                },
                ("Approved with conditions", 1),
            ),
            # Withdrawn, with nothing recorded as standing: likewise.
            ("Approved", True, {"outcome": "withdrawn"}, ("Approved with conditions", 1)),
            # A stale flag on a refusal doesn't carry over to the clearance.
            (
                "Not approved", True,
                {"outcome": "set_aside", "effective_determination": "Approved"},
                ("Approved", 0),
            ),
        ],
    )
    def test_conditions_after_concluded_appeal(
        self, tmp_path, accc, accc_conditions, appeal, expected
    ):
        merger = _merger(
            "MN-1",
            accc_determination=accc,
            has_conditions=accc_conditions,
            appeal={"status": "concluded", **appeal},
        )
        rows = _rows(tmp_path, {"mergers": [merger]}, "determination, has_conditions")
        assert rows["MN-1"] == expected
