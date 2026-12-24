"""The questionnaire parse cache, and the re-downloads the dedup step drops."""

import json
import subprocess
import sys

from scripts.parse import parse_questionnaire as pq
from scripts.paths import REPO_ROOT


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


def _persist(tmp_path, results, dup_shas, neg_cache=None):
    """Write results as extract_mergers does, and read the caches back."""
    path = tmp_path / "questionnaire_data.json"
    payload = pq.build_cache_payload(results, neg_cache=neg_cache, dup_shas=dup_shas)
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
    path.write_text(json.dumps({
        pq._PARSER_VERSION_KEY: pq._PARSER_VERSION,
        pq._DUP_CACHE_KEY: {"dropped": "gone"},
    }))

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


def test_unchanged_parser_version_reuses_cache(tmp_path, monkeypatch):
    matters = _matter(tmp_path, {"Q - questionnaire.pdf": b"q1"})
    other = matters / "MN-2"
    other.mkdir()
    (other / "determination.pdf").write_bytes(b"not a questionnaire")

    parsed = _fake_parse(monkeypatch)
    header_checks = []
    monkeypatch.setattr(
        pq, "_has_questionnaire_header",
        lambda p: (header_checks.append(p.name), False)[1],
    )

    neg_cache = set()
    first = pq.process_all_questionnaires(str(matters), cache={}, neg_cache=neg_cache)
    assert len(parsed) == 1
    assert header_checks == ["determination.pdf"]

    cache, neg = _persist(tmp_path, first, {}, neg_cache=neg_cache)
    parsed.clear()
    header_checks.clear()

    second = pq.process_all_questionnaires(str(matters), cache=cache, neg_cache=neg)
    assert parsed == []
    assert header_checks == []
    assert second == first


def test_parser_version_mismatch_reparses_once_then_caches_again(tmp_path, monkeypatch):
    matters = _matter(tmp_path, {"Q - questionnaire.pdf": b"q1"})
    other = matters / "MN-2"
    other.mkdir()
    non_q = other / "determination.pdf"
    non_q.write_bytes(b"not a questionnaire")
    non_q_sha = pq._file_sha256(non_q)

    parsed = []
    version_tag = ["v1"]

    def fake_parse(path):
        parsed.append(path)
        return {
            "deadline": "1 May 2026",
            "deadline_iso": "2026-05-01",
            "questions": [{"number": 1, "text": f"parsed under {version_tag[0]}"}],
        }

    header_checks = []
    monkeypatch.setattr(pq, "parse_questionnaire_pdf", fake_parse)
    monkeypatch.setattr(
        pq, "_has_questionnaire_header",
        lambda p: (header_checks.append(p.name), False)[1],
    )

    # Initial run at current version.
    neg_cache = set()
    first = pq.process_all_questionnaires(str(matters), cache={}, neg_cache=neg_cache)
    assert len(parsed) == 1
    assert header_checks == ["determination.pdf"]
    cache_path = tmp_path / "questionnaire_data.json"
    cache_path.write_text(json.dumps(pq.build_cache_payload(first, neg_cache=neg_cache)))

    # Bump parser version: positive cache is discarded, negative cache is kept.
    monkeypatch.setattr(pq, "_PARSER_VERSION", pq._PARSER_VERSION + 1)
    version_tag[0] = "v2"
    parsed.clear()
    header_checks.clear()

    cache, neg = pq._build_caches_from_existing(cache_path)
    assert cache == {}
    assert neg == {non_q_sha}

    second = pq.process_all_questionnaires(str(matters), cache=cache, neg_cache=neg)
    assert len(parsed) == 1
    assert header_checks == []
    assert second["MN-1"]["questions"][0]["text"] == "parsed under v2"

    # Persist with the new version: next run uses the cache again.
    cache_path.write_text(json.dumps(pq.build_cache_payload(second, neg_cache=neg)))
    parsed.clear()
    header_checks.clear()

    cache_v2, neg_v2 = pq._build_caches_from_existing(cache_path)
    third = pq.process_all_questionnaires(str(matters), cache=cache_v2, neg_cache=neg_v2)
    assert parsed == []
    assert header_checks == []
    assert third == second


def test_missing_or_invalid_parser_version_discards_positive_cache_only(tmp_path):
    path = tmp_path / "questionnaire_data.json"
    base_payload = {
        "MN-1": {
            "_sha256": "abc",
            "deadline": "1 May 2026",
            "deadline_iso": "2026-05-01",
            "questions": [],
        },
        pq._NEG_CACHE_KEY: ["non-q-sha"],
        pq._DUP_CACHE_KEY: {"dup-sha": "abc"},
    }

    # Missing _parser_version (legacy questionnaire_data.json on disk).
    path.write_text(json.dumps(base_payload))
    cache, neg = pq._build_caches_from_existing(path)
    assert cache == {}
    assert neg == {"non-q-sha"}

    # Boolean True must not match integer 1.
    for bad_version in (True, "1", None, 0):
        path.write_text(json.dumps({**base_payload, pq._PARSER_VERSION_KEY: bad_version}))
        cache, neg = pq._build_caches_from_existing(path)
        assert cache == {}
        assert neg == {"non-q-sha"}


def test_static_data_loader_strips_parser_version(tmp_path, monkeypatch):
    from scripts.generate.static_data import loaders

    path = tmp_path / "questionnaire_data.json"
    payload = pq.build_cache_payload(
        {"MN-1": {"deadline": "1 May 2026", "questions": []}},
        neg_cache={"non-q-sha"},
        dup_shas={"dup": "kept"},
    )
    assert payload[pq._PARSER_VERSION_KEY] == pq._PARSER_VERSION
    path.write_text(json.dumps(payload))

    monkeypatch.setattr(loaders, "QUESTIONNAIRE_JSON", path)
    loaded = loaders.load_questionnaire_data()
    assert list(loaded.keys()) == ["MN-1"]


def test_extract_mergers_reparses_an_unversioned_file_once(tmp_path, monkeypatch):
    """The pipeline's own write path stores the version its next run reads."""
    from scripts import extract_mergers as em

    # Another test module may have imported extract_mergers against a mocked
    # parse_questionnaire, so bind the real functions.
    monkeypatch.setattr(em, "process_all_questionnaires", pq.process_all_questionnaires)
    monkeypatch.setattr(em, "_build_q_caches", pq._build_caches_from_existing)
    monkeypatch.setattr(em, "_build_q_cache_payload", pq.build_cache_payload)

    matters = _matter(tmp_path, {"Q - questionnaire.pdf": b"q1"})
    sha = pq._file_sha256(matters / "MN-1" / "Q - questionnaire.pdf")
    path = tmp_path / "data" / "processed" / "questionnaire_data.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({
        "MN-1": {"_sha256": sha, "deadline": "1 May 2026",
                 "deadline_iso": "2026-05-01", "questions": ["stale"]},
        pq._NEG_CACHE_KEY: ["non-q-sha"],
    }))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(em, "MATTERS_DIR", str(matters))
    monkeypatch.setattr(em, "_Q_CACHE_PATH", path)
    parsed = _fake_parse(monkeypatch)

    em.enrich_with_questionnaire_data([{"merger_id": "MN-1"}])
    written = json.loads(path.read_text())
    assert len(parsed) == 1
    assert written["MN-1"]["questions"] != ["stale"]
    assert written[pq._PARSER_VERSION_KEY] == pq._PARSER_VERSION
    assert written[pq._NEG_CACHE_KEY] == ["non-q-sha"]

    em.enrich_with_questionnaire_data([{"merger_id": "MN-1"}])
    assert len(parsed) == 1
    assert json.loads(path.read_text()) == written


def test_parser_still_produces_every_stored_parse():
    """Fails when a parser change alters a stored parse without a version bump.

    Every stored PDF rather than a sample, since a fix usually changes only the
    one or two it was written for. In a process of its own because other test
    modules replace pdfplumber with a mock.
    """
    run = subprocess.run(
        [sys.executable, "-m", "scripts.parse.parse_questionnaire", "--check-stored"],
        cwd=REPO_ROOT, capture_output=True, text=True,
    )
    assert run.returncode == 0, run.stdout + run.stderr


def test_check_stored_parses_reports_what_changed(tmp_path, monkeypatch):
    matters = _matter(tmp_path, {"Q - questionnaire.pdf": b"q", "Q2 - questionnaire.pdf": b"q2"})
    parses = {
        "Q - questionnaire.pdf": {"deadline": "4 December", "deadline_iso": None, "questions": [1]},
        "Q2 - questionnaire.pdf": {"deadline": "1 May 2026", "deadline_iso": "2026-05-01",
                                   "questions": [1]},
    }
    monkeypatch.setattr(pq, "parse_questionnaire_pdf",
                        lambda path: dict(parses[path.rsplit("/", 1)[1]]))
    stored = pq.build_cache_payload(pq.process_all_questionnaires(
        str(matters), cache={}, neg_cache=set(), reference_dates={"MN-1": "2026-11-26"}))
    first, second = (f"matters/MN-1/{name}" for name in parses)

    # A date supplied from the matter is not a difference.
    assert pq.check_stored_parses(stored, str(tmp_path)) == {first: [], second: []}

    parses["Q2 - questionnaire.pdf"]["questions"] = [1, 2]
    assert pq.check_stored_parses(stored, str(tmp_path)) == {first: [], second: ["questions"]}

    # A replaced PDF has nothing to compare, nor has anything after a bump.
    (matters / "MN-1" / "Q2 - questionnaire.pdf").write_bytes(b"replaced")
    assert pq.check_stored_parses(stored, str(tmp_path)) == {first: []}
    monkeypatch.setattr(pq, "_PARSER_VERSION", pq._PARSER_VERSION + 1)
    assert pq.check_stored_parses(stored, str(tmp_path)) == {}
