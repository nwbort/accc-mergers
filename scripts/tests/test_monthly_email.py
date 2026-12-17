"""Tests for the monthly email: the issue generator and its renderer.

The generator reads the committed generated JSON, so the smoke tests run it
against the real data and check the shape of what comes out, not the figures,
which move with every pipeline run.
"""

import json
import sys
import unittest.mock
from datetime import date

import pytest

# Mock heavy transitive imports before importing modules that need them
sys.modules.setdefault('pdfplumber', unittest.mock.MagicMock())
sys.modules.setdefault('markdownify', unittest.mock.MagicMock())
sys.modules.setdefault('requests', unittest.mock.MagicMock())

from scripts.generate import generate_monthly_email as gen  # noqa: E402
from scripts import send_monthly_email as sme  # noqa: E402
from scripts import send_weekly_email as swe  # noqa: E402


# ---------------------------------------------------------------------------
# Generator helpers
# ---------------------------------------------------------------------------

def test_previous_month_crosses_the_year():
    assert gen.previous_month(date(2027, 1, 3)) == "2026-12"
    assert gen.previous_month(date(2026, 12, 11)) == "2026-11"


def test_shift_month():
    assert gen.shift_month("2026-01", -1) == "2025-12"
    assert gen.shift_month("2026-11", 2) == "2027-01"


def test_leading_months_without_figures_are_dropped():
    months, values = gen._trim_leading_gaps(["a", "b", "c", "d"], [None, None, 3, None])
    assert months == ["c", "d"]
    assert values == [3, None]


def test_unknown_chart_is_an_error():
    with pytest.raises(ValueError):
        gen.chart_series({"current_status": {"all_time": {}}}, "pie", "2026-11")


def _features():
    return {
        "features": {"a": {"id": "a", "title": "A", "path": "/a", "_note": "x"}, "b": {"id": "b", "title": "B"}},
        "rotation": {"11": "b"},
    }


def test_feature_named_by_the_issue_wins_over_the_rotation():
    assert gen.choose_feature(_features(), {"feature": "a"}, "2026-11")["id"] == "a"


def test_feature_falls_back_to_the_rotation():
    assert gen.choose_feature(_features(), {}, "2026-11")["id"] == "b"
    assert gen.choose_feature(_features(), {}, "2026-10") == {}


def test_feature_drops_underscore_keys():
    assert "_note" not in gen.choose_feature(_features(), {"feature": "a"}, "2026-11")


def test_unknown_feature_fails_rather_than_sending_without_one():
    with pytest.raises(ValueError):
        gen.choose_feature(_features(), {"feature": "typo"}, "2026-11")


def test_content_ignores_underscore_keys(tmp_path):
    path = tmp_path / "content.json"
    path.write_text(json.dumps({"issues": {"_example": {}, "2026-11": {"chart": "filings"}}}))
    assert gen.load_content(path) == {"2026-11": {"chart": "filings"}}


# ---------------------------------------------------------------------------
# The committed content and features files
# ---------------------------------------------------------------------------

def test_every_rotation_month_names_a_real_feature():
    features = gen.load_features()
    assert sorted(features["rotation"]) == [f"{m:02d}" for m in range(1, 13)]
    for month, feature_id in features["rotation"].items():
        assert feature_id in features["features"], month


def test_every_feature_links_somewhere():
    for feature in gen.load_features()["features"].values():
        assert feature.get("title"), feature["id"]
        assert feature.get("path") or feature.get("href"), feature["id"]


def test_every_issue_names_a_known_chart_and_feature():
    features = gen.load_features()
    for month, issue in gen.load_content().items():
        assert issue.get("chart", gen.DEFAULT_CHART) in gen.CHARTS, month
        if issue.get("feature"):
            assert issue["feature"] in features["features"], month


# ---------------------------------------------------------------------------
# Generator against the real data
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def issue():
    return gen.build_issue(
        gen.load_inputs(), gen.load_content(), gen.load_features(), "2026-11", date(2026, 12, 11),
    )


def test_issue_has_every_part(issue):
    for key in ("glance", "year_to_date", "chart", "coming_up", "feature", "findings"):
        assert key in issue
    assert issue["label"] == "November 2026"
    assert issue["previous_month_name"] == "October"


def test_findings_are_written_even_without_takeaways(issue):
    assert issue["findings"]
    assert all(isinstance(f, str) and f for f in issue["findings"])


def test_chart_starts_on_a_month_with_a_figure(issue):
    chart = issue["chart"]
    assert len(chart["months"]) == len(chart["values"]) <= gen.CHART_MONTHS
    assert chart["months"][-1] == "2026-11"
    assert chart["values"][0]


def test_coming_up_is_dated_and_in_order(issue):
    events = issue["coming_up"]["events"]
    dates = [e["date"] for e in events]
    assert dates == sorted(dates)
    assert all(d >= issue["coming_up"]["as_at"] for d in dates)
    assert all(e["label"] and e["merger_id"] for e in events)


# ---------------------------------------------------------------------------
# Renderer
# ---------------------------------------------------------------------------

def test_markdown_links_to_the_site_and_escapes_the_rest():
    html = sme.inline_markdown("**Big** <b>news</b>: see [MN-1](/mergers/MN-1) or [x](https://example.com)")
    assert "<strong" in html and ">Big</strong>" in html
    assert "&lt;b&gt;news&lt;/b&gt;" in html
    assert 'href="https://mergers.fyi/mergers/MN-1"' in html
    assert 'href="https://example.com"' in html


def test_plain_keeps_the_link_target():
    assert sme.plain("See [MN-1](/mergers/MN-1).") == "See MN-1 (https://mergers.fyi/mergers/MN-1)."


def test_number_drops_a_trailing_zero():
    assert sme.number(19.0) == "19"
    assert sme.number(17.5) == "17.5"
    assert sme.number(None) == "–"


def test_hand_written_takeaways_lead_over_the_findings():
    assert sme.takeaways({"takeaways": ["mine"], "findings": ["generated"]}) == ["mine"]
    assert sme.takeaways({"takeaways": [], "findings": ["generated"]}) == ["generated"]


def test_subject_can_be_set_by_hand(issue):
    assert sme.build_subject({**issue, "subject": "Hand-written"}) == "Hand-written"
    assert sme.build_subject({**issue, "subject": None}).startswith("Australian mergers in November 2026:")


def test_email_renders_every_section(issue):
    html = sme.build_html_email(issue)
    text = sme.build_text_email(issue)
    assert "None" not in text
    assert ">None<" not in html
    assert "{{{RESEND_UNSUBSCRIBE_URL}}}" in html
    for point in sme.takeaways(issue):
        assert sme.plain(point) in text
    assert issue["chart"]["title"] in html
    assert "Coming up" in html
    if issue["feature"]:
        assert issue["feature"]["title"] in html


def test_email_renders_without_any_hand_written_parts(issue):
    bare = {**issue, "takeaways": [], "story": None, "feature": {}, "did_you_know": None}
    html = sme.build_html_email(bare)
    assert "The month in brief".upper() in html  # the findings stand in
    assert "In focus" not in html


# ---------------------------------------------------------------------------
# Sending: never by accident
# ---------------------------------------------------------------------------

def _run_main(monkeypatch, env, issue):
    for var in ("DRY_RUN", "AUDIENCE", "RESEND_API_KEY", "RESEND_MONTHLY_AUDIENCE_ID",
                "RESEND_TEST_AUDIENCE_ID", "RESEND_AUDIENCE_ID", "RESEND_MONTHLY_TOPIC_ID", "OUTPUT"):
        monkeypatch.delenv(var, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(sme, "load_issue", lambda month: issue)
    created = unittest.mock.MagicMock(return_value="b_1")
    sent = unittest.mock.MagicMock()
    monkeypatch.setattr(sme, "create_broadcast", created)
    monkeypatch.setattr(sme, "send_broadcast", sent)
    monkeypatch.setattr(sme, "require_topic", unittest.mock.MagicMock())
    monkeypatch.setattr(sme, "require_broadcast_topic", unittest.mock.MagicMock())
    return created, sent


def test_dry_run_sends_nothing(monkeypatch, tmp_path, issue):
    created, sent = _run_main(monkeypatch, {"DRY_RUN": "true", "OUTPUT": str(tmp_path / "x.html")}, issue)
    sme.main(["--month", "2026-11"])
    assert (tmp_path / "x.html").exists()
    created.assert_not_called()
    sent.assert_not_called()


def test_test_send_never_falls_back_to_production(monkeypatch, issue):
    created, sent = _run_main(monkeypatch, {
        "AUDIENCE": "test", "RESEND_API_KEY": "k", "RESEND_AUDIENCE_ID": "prod",
    }, issue)
    with pytest.raises(SystemExit):
        sme.main(["--month", "2026-11"])
    created.assert_not_called()


def test_production_send_needs_the_weekly_segment(monkeypatch, issue):
    created, sent = _run_main(monkeypatch, {"RESEND_API_KEY": "k"}, issue)
    with pytest.raises(SystemExit):
        sme.main(["--month", "2026-11"])
    created.assert_not_called()


def test_send_never_goes_out_without_the_topic(monkeypatch, issue):
    created, sent = _run_main(monkeypatch, {"RESEND_API_KEY": "k", "RESEND_AUDIENCE_ID": "weekly"}, issue)
    with pytest.raises(SystemExit):
        sme.main(["--month", "2026-11"])
    created.assert_not_called()


def test_production_send_is_scoped_to_the_monthly_topic(monkeypatch, issue):
    # The weekly's segment, but only its readers subscribed to "Monthly insights".
    created, sent = _run_main(monkeypatch, {
        "RESEND_API_KEY": "k", "RESEND_AUDIENCE_ID": "weekly", "RESEND_MONTHLY_TOPIC_ID": "topic",
    }, issue)
    sme.main(["--month", "2026-11"])
    assert created.call_args.args[1] == "weekly"
    assert created.call_args.kwargs["topic_id"] == "topic"
    assert not created.call_args.args[2].startswith("[TEST]")
    sent.assert_called_once_with("k", "b_1")


def test_test_send_is_marked(monkeypatch, issue):
    created, sent = _run_main(monkeypatch, {
        "AUDIENCE": "test", "RESEND_API_KEY": "k", "RESEND_TEST_AUDIENCE_ID": "t",
        "RESEND_MONTHLY_TOPIC_ID": "topic",
    }, issue)
    sme.main(["--month", "2026-11"])
    assert created.call_args.args[1] == "t"
    assert created.call_args.args[2].startswith("[TEST] ")
    assert created.call_args.kwargs["topic_id"] == "topic"
    sent.assert_called_once_with("k", "b_1")


def test_send_stops_when_the_topic_is_not_available(monkeypatch, issue):
    # The real check, against a Resend that no longer has the topic.
    created, sent = _run_main(monkeypatch, {
        "RESEND_API_KEY": "k", "RESEND_AUDIENCE_ID": "weekly", "RESEND_MONTHLY_TOPIC_ID": "topic",
    }, issue)
    monkeypatch.setattr(sme, "require_topic", swe.require_topic)
    missing = unittest.mock.MagicMock(ok=False, status_code=404)
    missing.json.return_value = {"name": "not_found"}
    monkeypatch.setattr(swe.requests, "get", unittest.mock.MagicMock(return_value=missing))
    with pytest.raises(SystemExit):
        sme.main(["--month", "2026-11"])
    created.assert_not_called()
    sent.assert_not_called()


def test_send_stops_when_the_draft_lost_its_topic(monkeypatch, issue):
    created, sent = _run_main(monkeypatch, {
        "RESEND_API_KEY": "k", "RESEND_AUDIENCE_ID": "weekly", "RESEND_MONTHLY_TOPIC_ID": "topic",
    }, issue)
    monkeypatch.setattr(sme, "require_broadcast_topic", swe.require_broadcast_topic)
    draft = unittest.mock.MagicMock(ok=True, status_code=200)
    draft.json.return_value = {"id": "b_1", "topic_id": None}
    monkeypatch.setattr(swe.requests, "get", unittest.mock.MagicMock(return_value=draft))
    with pytest.raises(SystemExit):
        sme.main(["--month", "2026-11"])
    created.assert_called_once()
    sent.assert_not_called()
