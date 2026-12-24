"""The key-gated API's merger list (scripts/generate/static_data/outputs/api.py).

The API publishes each merger's ``pre_notification_summary`` as its
``pre_notification``; the rule that writes it lives in
static_data/prenotification.py and is tested in test_prenotification.py.
"""

import json

from scripts.generate.static_data.outputs import api, list as list_out


def _merger(**extra):
    return {
        "merger_id": "MN-1",
        "merger_name": "A / B",
        "effective_notification_datetime": "2026-10-01T12:00:00Z",
        "pre_notification": {
            "estimated_days": 17, "min_days": 10, "max_days": 20,
            "id_issued_estimated": "2026-09-14", "basis": "bracketed",
            "min_days_witness": "WA-1", "max_days_witness": "WA-2", "method_version": 1,
        },
        "pre_notification_summary": {"kind": "around", "start_date": "2026-09-14", "confidence": "high"},
        "phase_1_estimate": {"expected_business_days": 17},
        "events": [{"date": "2026-10-01T12:00:00Z", "title": "Notified"}],
        **extra,
    }


def test_entry_is_the_list_entry_plus_the_summary():
    m = _merger()
    entry = api._entry(m)
    expected = list_out._lightweight(m)
    expected["pre_notification"] = {"kind": "around", "start_date": "2026-09-14", "confidence": "high"}
    assert entry == expected


def test_entry_publishes_null_without_a_summary():
    m = _merger()
    del m["pre_notification_summary"]
    assert api._entry(m)["pre_notification"] is None


def test_entry_never_carries_the_raw_workings():
    text = json.dumps(api._entry(_merger()))
    for leaked in ("witness", "min_days", "max_days", "method_version", "phase_1_estimate", "events"):
        assert leaked not in text


def test_entry_keys_are_pinned():
    """The list entry can't grow or shrink the v1 API without this set changing too."""
    m = _merger(
        appeal={"status": "current"},
        under_judicial_review=True,
        materially_incomplete=True,
    )
    keys = set(api._entry(m))
    assert keys <= api.API_ENTRY_KEYS, f"new list field(s) would reach the API: {keys - api.API_ENTRY_KEYS}"
    always = api.API_ENTRY_KEYS - {"appeal", "under_judicial_review", "materially_incomplete", "reached_phase_2", "is_refiling"}
    assert always <= set(api._entry(_merger())), "a v1 field has disappeared from the list entry"


def test_generate_writes_one_merger_per_line(tmp_path):
    mergers = [
        _merger(merger_id="MN-1"),
        _merger(merger_id="MN-2", events=[{"date": "2026-10-02T12:00:00Z"}]),
    ]
    assert api.generate(mergers, tmp_path, now="2026-11-19T01:00:00Z") == 2
    path = tmp_path / "api" / "v1" / "mergers.json"
    text = path.read_text(encoding="utf-8")
    payload = json.loads(text)
    assert payload["version"] == "v1"
    assert payload["updated_at"] == "2026-11-19T01:00:00Z"
    assert payload["licence"].startswith("CC BY 4.0")
    assert [m["merger_id"] for m in payload["mergers"]] == ["MN-2", "MN-1"]
    assert len(text.splitlines()) == 4  # header line, two mergers, closing line


def _ordered(*entries):
    return [e["merger_id"] for e in sorted(entries, key=api.recency_key, reverse=True)]


def test_most_recent_event_first():
    assert _ordered(
        {"merger_id": "MN-OLD", "latest_event_date": "2026-09-01T12:00:00Z"},
        {"merger_id": "MN-NEW", "latest_event_date": "2026-11-01T12:00:00Z"},
    ) == ["MN-NEW", "MN-OLD"]


def test_page_modified_time_breaks_same_day_ties_across_offsets():
    # 09:00+11:00 is 22:00 UTC the day before, so it is *earlier* than
    # 08:30+10:00 even though it reads as later as a string.
    assert _ordered(
        {"merger_id": "MN-A", "latest_event_date": "2026-11-01T12:00:00Z",
         "page_modified_datetime": "2026-11-02T09:00:00+11:00"},
        {"merger_id": "MN-B", "latest_event_date": "2026-11-01T12:00:00Z",
         "page_modified_datetime": "2026-11-02T08:30:00+10:00"},
    ) == ["MN-B", "MN-A"]


def test_page_modified_time_never_outranks_a_newer_event():
    assert _ordered(
        {"merger_id": "MN-REWRITTEN", "latest_event_date": "2026-01-01T12:00:00Z",
         "page_modified_datetime": "2026-11-18T09:00:00+11:00"},
        {"merger_id": "MN-ACTIVE", "latest_event_date": "2026-11-10T12:00:00Z",
         "page_modified_datetime": "2026-11-10T09:00:00+11:00"},
    ) == ["MN-ACTIVE", "MN-REWRITTEN"]


def test_event_from_off_the_register_leads_its_day():
    # A Tribunal decision leaves the ACCC's page untouched for months; a page
    # published the evening before its event's date is an ordinary one.
    day = "2026-12-22T12:00:00Z"
    assert _ordered(
        {"merger_id": "MN-EVE", "latest_event_date": day,
         "page_modified_datetime": "2026-12-21T22:17:20+11:00"},
        {"merger_id": "MN-REGISTER", "latest_event_date": day,
         "page_modified_datetime": "2026-12-23T08:46:22+11:00"},
        {"merger_id": "MN-TRIBUNAL", "latest_event_date": day,
         "page_modified_datetime": "2026-09-03T16:56:44+10:00"},
    ) == ["MN-TRIBUNAL", "MN-REGISTER", "MN-EVE"]


def test_matters_without_events_or_modified_times_sort_last():
    assert _ordered(
        {"merger_id": "MN-NONE"},
        {"merger_id": "MN-NOMOD", "latest_event_date": "2026-11-01T12:00:00Z"},
        {"merger_id": "MN-BOTH", "latest_event_date": "2026-11-01T12:00:00Z",
         "page_modified_datetime": "2026-11-01T10:00:00+11:00"},
    ) == ["MN-BOTH", "MN-NOMOD", "MN-NONE"]


def _payload(tmp_path):
    return json.loads((tmp_path / "api" / "v1" / "mergers.json").read_text(encoding="utf-8"))


def test_updated_at_holds_while_the_content_is_unchanged(tmp_path):
    store = tmp_path / "api_updated.json"
    mergers = [_merger(merger_id="MN-1")]
    api.generate(mergers, tmp_path, store_path=store, now="2026-11-19T01:00:00Z")
    first = (tmp_path / "api" / "v1" / "mergers.json").read_bytes()
    stored = store.read_text(encoding="utf-8")

    api.generate(mergers, tmp_path, store_path=store, now="2026-11-20T05:00:00Z")
    assert (tmp_path / "api" / "v1" / "mergers.json").read_bytes() == first
    assert store.read_text(encoding="utf-8") == stored
    assert _payload(tmp_path)["updated_at"] == "2026-11-19T01:00:00Z"


def test_updated_at_moves_when_any_content_changes(tmp_path):
    store = tmp_path / "api_updated.json"
    api.generate([_merger()], tmp_path, store_path=store, now="2026-11-19T01:00:00Z")
    # A derived field only (no ACCC date moves): still a change.
    refined = _merger(pre_notification_summary={
        "kind": "around", "start_date": "2026-09-14", "confidence": "medium",
    })
    api.generate([refined], tmp_path, store_path=store, now="2026-11-20T05:00:00Z")
    assert _payload(tmp_path)["updated_at"] == "2026-11-20T05:00:00Z"
    assert json.loads(store.read_text(encoding="utf-8"))["updated_at"] == "2026-11-20T05:00:00Z"


def test_unreadable_store_restamps(tmp_path):
    store = tmp_path / "api_updated.json"
    store.write_text("not json", encoding="utf-8")
    api.generate([_merger()], tmp_path, store_path=store, now="2026-11-19T01:00:00Z")
    assert _payload(tmp_path)["updated_at"] == "2026-11-19T01:00:00Z"


def test_stamp_updated_is_pure():
    store = {"digest": "abc", "updated_at": "2026-01-01T00:00:00Z"}
    assert api.stamp_updated("abc", store, "2026-02-02T00:00:00Z")["updated_at"] == "2026-01-01T00:00:00Z"
    assert api.stamp_updated("def", store, "2026-02-02T00:00:00Z") == {
        "digest": "def", "updated_at": "2026-02-02T00:00:00Z"}
    assert store == {"digest": "abc", "updated_at": "2026-01-01T00:00:00Z"}
