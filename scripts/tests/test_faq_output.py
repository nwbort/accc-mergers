"""The site questions at /faq are hand-written, so the build checks them.

The page is a real route in the sitemap and the Australia Merged deck links
into one of its anchors, so a typo here should stop the build rather than
ship a page with a heading and nothing under it.
"""

import json

import pytest

from scripts.generate.static_data import loaders
from scripts.generate.static_data.outputs import faq as faq_out


def _faq(*questions):
    return {"questions": list(questions)}


def _q(question_id="follow-a-merger", question="How?", answer=("Like this.",)):
    return {"id": question_id, "question": question, "answer": list(answer)}


def test_it_passes_the_questions_through_in_order():
    payload = faq_out.generate(_faq(_q("second", "B"), _q("first", "A")))
    assert payload["count"] == 2
    assert [item["id"] for item in payload["items"]] == ["second", "first"]
    assert payload["items"][0]["question"] == "B"


def test_blank_paragraphs_are_dropped_rather_than_rendered():
    payload = faq_out.generate(_faq(_q(answer=("One.", "   ", "", "Two."))))
    assert payload["items"][0]["answer"] == ["One.", "Two."]


@pytest.mark.parametrize("bad_id", ["Follow A Merger", "follow_a_merger", "", "follow--a", "-follow"])
def test_an_id_that_cannot_be_an_anchor_fails_the_build(bad_id):
    with pytest.raises(ValueError, match="anchor"):
        faq_out.generate(_faq(_q(bad_id)))


def test_two_questions_cannot_share_an_anchor():
    with pytest.raises(ValueError, match="already used"):
        faq_out.generate(_faq(_q("same"), _q("same", "Another?")))


def test_a_question_with_no_answer_fails_the_build():
    with pytest.raises(ValueError, match="no answer"):
        faq_out.generate(_faq(_q(answer=())))
    with pytest.raises(ValueError, match="no question"):
        faq_out.generate(_faq(_q(question="  ")))


def test_an_empty_page_fails_rather_than_ships():
    with pytest.raises(ValueError, match="no questions"):
        faq_out.generate(_faq())


def test_the_real_file_is_valid_and_answers_the_question_the_deck_asks():
    """/merged's "learn how here" points at #follow-a-merger."""
    payload = faq_out.generate(loaders.load_faq())
    assert payload["count"] >= 1
    assert "follow-a-merger" in {item["id"] for item in payload["items"]}


def test_the_readme_and_example_keys_are_not_published():
    raw = json.loads(loaders.FAQ_JSON.read_text(encoding="utf-8"))
    assert any(key.startswith("_") for key in raw), "the source should explain itself"
    assert not any(key.startswith("_") for key in loaders.load_faq())
