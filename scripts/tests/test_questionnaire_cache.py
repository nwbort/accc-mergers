"""The questionnaire parse cache, and the re-downloads the dedup step drops."""

import json

from scripts.parse import parse_questionnaire as pq


def _matter(tmp_path, files):
    """A matters dir holding MN-1 with ``{filename: bytes}``."""
    matter = tmp_path / "matters" / "MN-1"
    matter.mkdir(parents=True)
    for name, content in files.items():
        (matter / name).write_bytes(content)
    return tmp_path / "matters"


def _fake_parse(monkeypatch):
    """Stub the PDF parse with one fixed deadline; return the list of paths parsed."""
    parsed = []

    def fake(path):
        parsed.append(path)
        return {"deadline": "1 May 2026", "deadline_iso": "2026-05-01", "questions": []}

    monkeypatch.setattr(pq, "parse_questionnaire_pdf", fake)
    return parsed


def _persist(tmp_path, results, dup_shas):
    """Write results as extract_mergers does, and read the caches back."""
    path = tmp_path / "questionnaire_data.json"
    payload = dict(results)
    if dup_shas:
        payload[pq._DUP_CACHE_KEY] = dup_shas
    path.write_text(json.dumps(payload))
    return pq._build_caches_from_existing(path)


def test_dropped_redownload_is_not_reparsed_next_run(tmp_path, monkeypatch):
    matters = _matter(tmp_path, {
        "Foo - Questionnaire.pdf": b"first upload",
        "Foo - Questionnaire_0.pdf": b"re-upload, same deadline",
    })
    parsed = _fake_parse(monkeypatch)

    dup_shas = {}
    first = pq.process_all_questionnaires(str(matters), cache={}, neg_cache=set(),
                                          dup_shas=dup_shas)
    assert len(parsed) == 2
    assert "all_questionnaires" not in first["MN-1"]
    assert len(dup_shas) == 1

    cache, neg = _persist(tmp_path, first, dup_shas)
    parsed.clear()
    dup_again = {}
    second = pq.process_all_questionnaires(str(matters), cache=cache, neg_cache=neg,
                                           dup_shas=dup_again)

    assert parsed == []
    assert second == first
    assert dup_again == dup_shas


def test_without_alias_map_the_dropped_copy_is_reparsed(tmp_path, monkeypatch):
    """The behaviour the alias map exists to fix."""
    matters = _matter(tmp_path, {
        "Foo - Questionnaire.pdf": b"first upload",
        "Foo - Questionnaire_0.pdf": b"re-upload, same deadline",
    })
    parsed = _fake_parse(monkeypatch)
    first = pq.process_all_questionnaires(str(matters), cache={}, neg_cache=set())

    cache, neg = _persist(tmp_path, first, {})
    parsed.clear()
    pq.process_all_questionnaires(str(matters), cache=cache, neg_cache=neg)

    assert [p.rsplit("/", 1)[1] for p in parsed] == ["Foo - Questionnaire_0.pdf"]


def test_alias_to_a_sha_no_longer_cached_is_ignored(tmp_path):
    path = tmp_path / "questionnaire_data.json"
    path.write_text(json.dumps({pq._DUP_CACHE_KEY: {"dropped": "gone"}}))

    cache, neg = pq._build_caches_from_existing(path)

    assert cache == {}
    assert neg == set()


def test_yearless_deadline_is_dated_from_the_reference(tmp_path, monkeypatch):
    matters = _matter(tmp_path, {"Q - questionnaire.pdf": b"q"})
    monkeypatch.setattr(pq, "parse_questionnaire_pdf",
                        lambda path: {"deadline": "4 December", "deadline_iso": None,
                                      "questions": []})
    results = pq.process_all_questionnaires(
        str(matters), cache={}, neg_cache=set(),
        reference_dates={"MN-1": "2026-11-26"},
    )
    assert results["MN-1"]["deadline_iso"] == "2026-12-04"


def test_cached_parse_without_a_deadline_is_redone(tmp_path, monkeypatch):
    matters = _matter(tmp_path, {"Q - questionnaire.pdf": b"q"})
    sha = pq._file_sha256(matters / "MN-1" / "Q - questionnaire.pdf")
    stale = {"deadline": None, "deadline_iso": None, "questions": [], "_sha256": sha}
    parsed = _fake_parse(monkeypatch)
    results = pq.process_all_questionnaires(
        str(matters), cache={sha: stale}, neg_cache=set(),
    )
    assert len(parsed) == 1
    assert results["MN-1"]["deadline_iso"] == "2026-05-01"


def test_register_deadline_fills_a_lone_questionnaire_only():
    from scripts.extract_mergers import _fill_questionnaire_deadlines_from_register
    q = {
        "MN-1": {"deadline": None, "deadline_iso": None},
        "MN-2": {"deadline": None, "deadline_iso": None,
                 "all_questionnaires": [{}, {}]},
        "MN-3": {"deadline": "1 May 2026", "deadline_iso": "2026-05-01"},
    }
    due = {"consultation_response_due_date": "2026-12-04T12:00:00Z"}
    _fill_questionnaire_deadlines_from_register(
        q, {"MN-1": due, "MN-2": due, "MN-3": due})
    assert q["MN-1"]["deadline_iso"] == "2026-12-04"
    assert q["MN-1"]["deadline_source"] == "register"
    assert q["MN-2"]["deadline_iso"] is None
    assert q["MN-3"]["deadline_iso"] == "2026-05-01"
    assert "deadline_source" not in q["MN-3"]


def test_content_fallback_checks_all_pdfs_in_matter_dir(tmp_path, monkeypatch):
    matters = _matter(tmp_path, {
        "Apollo - Phase 1 consultation.pdf": b"phase 1",
        "Apollo - Phase 2 consultation.pdf": b"phase 2",
    })
    monkeypatch.setattr(pq, "_has_questionnaire_header", lambda p: True)
    seen = []

    def fake_parse(path):
        seen.append(path.rsplit("/", 1)[1])
        iso = "2026-05-01" if "Phase 1" in path else "2026-07-01"
        return {"deadline": iso, "deadline_iso": iso, "questions": []}

    monkeypatch.setattr(pq, "parse_questionnaire_pdf", fake_parse)
    results = pq.process_all_questionnaires(str(matters), cache={}, neg_cache=set())
    assert sorted(seen) == ["Apollo - Phase 1 consultation.pdf", "Apollo - Phase 2 consultation.pdf"]
    assert results["MN-1"]["deadline_iso"] == "2026-07-01"


def test_inline_question_preserves_wrapped_continuation_lines():
    lines = [
        {"text": "Questions", "is_bold": True},
        {"text": "1. First question? 2. Second question starts here", "is_bold": False},
        {"text": "and finishes on the next line.", "is_bold": False},
    ]
    questions = pq.extract_questions(lines)
    assert len(questions) == 2
    assert questions[0]["text"] == "First question?"
    assert questions[1]["text"] == "Second question starts here and finishes on the next line."


def test_reference_to_an_earlier_question_does_not_start_one():
    # MN-10040 and MN-25058: "question 1. Please" is a cross-reference.
    lines = [{"text": t, "is_bold": False} for t in (
        "Questions",
        "1. First question.",
        "2. List any other hospitals in the regions",
        "identified in response to question 1. Please explain your",
        "response.",
        "3. Third question.",
    )]
    assert [(q["number"], q["text"]) for q in pq.extract_questions(lines)] == [
        (1, "First question."),
        (2, "List any other hospitals in the regions identified in response "
            "to question 1. Please explain your response."),
        (3, "Third question."),
    ]
