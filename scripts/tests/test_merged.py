"""Australia Merged (``merged.json``) — the year-in-review generator.

Two properties matter more than any individual figure here.

**No number is typed by hand.** Every card's wording is built from the `facts`
dict, so a sentence can never contradict the data behind it. The tests below
change the input and assert the copy moved with it.

**The quiz is winnable and honest.** Its answer has to be among its options,
its decoys have to be real matters with the outcome the question implies, and
the reveal has to name the right matter. A quiz that silently went wrong would
look fine on the page, which is exactly why it is pinned here.
"""

import datetime as dt
import json
import re

import pytest

from scripts.constants import merger_status
from scripts.generate.static_data.outputs import merged


AS_AT = dt.date(2026, 11, 27)
YEAR = 2026


def _matter(merger_id, name, *, filed, decided=None, determination=None,
            waiver=False, stage="Phase 1 - initial assessment", events=None,
            status=merger_status.ASSESSMENT_COMPLETED, **extra):
    return {
        "merger_id": merger_id,
        "merger_name": name,
        "is_waiver": waiver,
        "status": status,
        "stage": stage,
        "effective_notification_datetime": f"{filed}T12:00:00Z",
        "determination_publication_date": f"{decided}T12:00:00Z" if decided else None,
        "accc_determination": determination,
        "events": events or [],
        "acquirers": [],
        "targets": [],
        "other_parties": [],
        "anzsic_codes": [],
        **extra,
    }


@pytest.fixture
def register():
    """A small register with one of everything the deck talks about."""
    return [
        # Three cleared notifications, one of them the year's longest review.
        _matter("MN-00001", "Alpha – Beta", filed="2026-01-05", decided="2026-02-02",
                determination=merger_status.APPROVED),
        _matter("MN-00002", "Gamma – Delta", filed="2026-03-10", decided="2026-04-10",
                determination=merger_status.APPROVED),
        _matter("MN-00003", "Epsilon – Zeta", filed="2026-05-04", decided="2026-06-01",
                determination=merger_status.APPROVED),
        # A refusal, after phase 2 and after an extension.
        _matter(
            "MN-00004", "Eta – Theta", filed="2026-02-02", decided="2026-08-07",
            determination=merger_status.NOT_APPROVED,
            stage=merger_status.PHASE_2_STAGE,
            phase_1_determination=merger_status.REFERRED_TO_PHASE_2,
            phase_1_determination_date="2026-04-01T12:00:00Z",
            phase_2_determination=merger_status.NOT_APPROVED,
            events=[{
                "date": "2026-03-02T12:00:00Z",
                "title": "Timeline extended by 20 business days – following request by parties",
            }],
        ),
        # Two waivers, one of them decided the day after it was filed.
        _matter("WA-00005", "Iota – Kappa", filed="2026-04-06", decided="2026-04-07",
                determination=merger_status.APPROVED, waiver=True,
                stage="Waiver application"),
        _matter("WA-00006", "Lambda – Mu", filed="2026-06-01", decided="2026-06-22",
                determination=merger_status.NOT_APPROVED, waiver=True,
                stage="Waiver application"),
    ]


@pytest.fixture
def questionnaires():
    return {
        "MN-00001": {"questions_count": 3},
        "MN-00002": {"questions_count": 3},
        "MN-00003": {"questions_count": 3},
        "MN-00004": {"questions_count": 11},
    }


@pytest.fixture(autouse=True)
def _no_short_names(monkeypatch):
    """The short-name table names real matters, which this register isn't."""
    monkeypatch.setattr(merged, "SHORT_NAMES", {})


@pytest.fixture
def payload(register, questionnaires):
    return merged.generate(register, questionnaires, year=YEAR, today=AS_AT, live=True)


def card(payload, card_id):
    return next(c for c in payload["cards"] if c["id"] == card_id)


# --------------------------------------------------------------------------
# the file itself
# --------------------------------------------------------------------------

def test_says_what_it_covers_and_that_the_year_is_not_over(payload):
    assert payload["year"] == YEAR
    assert payload["as_at"] == AS_AT.isoformat()
    assert payload["complete"] is False
    assert "27 November 2026" in payload["coverage"]
    assert "not over" in payload["coverage"]


def test_a_finished_year_says_so(register, questionnaires):
    done = merged.generate(register, questionnaires, year=YEAR, today=dt.date(2026, 12, 31), live=True,
                           freeze_after=None)
    assert done["complete"] is True
    assert "not over" not in done["coverage"]


def test_every_card_is_numbered_in_order(payload):
    assert [c["index"] for c in payload["cards"]] == list(range(1, len(payload["cards"]) + 1))


def test_card_ids_are_unique(payload):
    ids = [c["id"] for c in payload["cards"]]
    assert len(ids) == len(set(ids))


# --------------------------------------------------------------------------
# scope
# --------------------------------------------------------------------------

def test_counting_cards_use_the_years_intake(payload):
    """896-style figures count what was *filed* in the year."""
    volume = payload["facts"]["volume"]
    assert volume["matters"] == 6
    assert volume["notifications"] == 4
    assert volume["waivers"] == 2
    assert card(payload, "scale")["stat"] == 6


def test_narrative_cards_reach_back_to_earlier_filings(register, questionnaires, monkeypatch):
    """A 2025 filing refused in 2026 is part of 2026's story, not 2025's.

    This is the Coles – Kalgoorlie case: notified in the voluntary window, and
    then the most consequential matter of the regime's first year.
    """
    register.append(_matter(
        "MN-09999", "Carryover – Matter", filed="2025-11-27", decided="2026-07-01",
        determination=merger_status.NOT_APPROVED, stage=merger_status.PHASE_2_STAGE,
        phase_2_determination=merger_status.NOT_APPROVED,
    ))
    payload = merged.generate(register, questionnaires, year=YEAR, today=AS_AT, live=True)

    # Not in the intake...
    assert payload["facts"]["volume"]["matters"] == 6
    # ...but in the refusals, and first, because it was decided first.
    refused = payload["facts"]["outcomes"]["refused"]
    assert [r["merger_id"] for r in refused] == ["MN-09999", "MN-00004"]


def test_a_refusal_hidden_by_a_public_benefit_application_still_counts():
    """A matter that applies for a public benefit determination reads as live
    again, so its refusal has no headline date. It is still a refusal."""
    register = [_matter(
        "MN-00010", "Nu – Xi", filed="2026-03-03", decided=None,
        determination=None, status=merger_status.UNDER_ASSESSMENT,
        stage=merger_status.PUBLIC_BENEFIT_STAGE,
        phase_2_determination=merger_status.NOT_APPROVED,
        phase_2_determination_date="2026-09-23T12:00:00Z",
    )]
    facts = merged.build_facts(register, {}, YEAR, AS_AT)
    assert [r["date"] for r in facts["outcomes"]["refused"]] == ["2026-09-23"]


# --------------------------------------------------------------------------
# the copy follows the data
# --------------------------------------------------------------------------

def test_headline_copy_quotes_the_computed_total(payload):
    assert "6 deals" in card(payload, "opening")["lede"]
    assert card(payload, "closing")["heading"] == "6 matters"


def test_changing_the_data_changes_the_sentence(register, questionnaires):
    before = merged.generate(register, questionnaires, year=YEAR, today=AS_AT, live=True)
    register.append(_matter("MN-00007", "Omicron – Pi", filed="2026-09-09",
                            decided="2026-10-09", determination=merger_status.APPROVED))
    after = merged.generate(register, questionnaires, year=YEAR, today=AS_AT, live=True)
    assert "6 deals" in card(before, "opening")["lede"]
    assert "7 deals" in card(after, "opening")["lede"]


def test_the_months_chart_marks_the_month_still_running(payload):
    months = card(payload, "months")["months"]
    assert [m["partial"] for m in months] == [False] * 10 + [True]
    assert months[-1]["month"] == AS_AT.month
    # Abbreviations label the axis; prose uses the full name.
    assert months[0]["label"] == "Jan"
    assert months[0]["name"] == "January"


def test_months_stop_at_the_cut_off(payload):
    assert max(m["month"] for m in card(payload, "months")["months"]) == AS_AT.month


def test_the_refusals_card_does_not_claim_phase_2_without_checking(register,
                                                                   questionnaires):
    register.append(_matter("MN-00008", "Rho – Sigma", filed="2026-05-05",
                            decided="2026-06-05", determination=merger_status.NOT_APPROVED))
    heading = card(merged.generate(register, questionnaires, year=YEAR, today=AS_AT, live=True),
                   "refusals")["heading"]
    assert "declined at phase 2." not in heading
    assert "1 of them at phase 2" in heading


def test_lists_read_as_sentences():
    assert merged._join([]) == ""
    assert merged._join(["a"]) == "a"
    assert merged._join(["a", "b"]) == "a and b"
    assert merged._join(["a", "b", "c"]) == "a, b and c"


def test_a_whole_median_is_not_written_as_a_decimal():
    assert merged._median([3, 3, 3, 3]) == 3
    assert isinstance(merged._median([3, 3, 3, 3]), int)
    assert merged._median([3, 4]) == 3.5


# --------------------------------------------------------------------------
# the quiz
# --------------------------------------------------------------------------

def test_every_quiz_answer_is_one_of_its_options(payload):
    quizzes = [c for c in payload["cards"] if c["kind"] == "quiz"]
    assert quizzes
    for quiz in quizzes:
        keys = [o["key"] for o in quiz["options"]]
        assert quiz["answer"] in keys, f"{quiz['id']} has no winning option"
        assert len(keys) == len(set(keys)), f"{quiz['id']} repeats an option"
        assert len(keys) >= 3, f"{quiz['id']} is a coin flip"


def test_quiz_cards_are_numbered_against_the_total(payload):
    quizzes = [c for c in payload["cards"] if c["kind"] == "quiz"]
    assert payload["quiz_total"] == len(quizzes)
    for position, quiz in enumerate(quizzes, start=1):
        assert quiz["eyebrow"].endswith(f"{position} of {payload['quiz_total']}")


def test_the_longest_review_quiz_answers_with_the_longest_review(payload):
    quiz = card(payload, "quiz-longest")
    longest = payload["facts"]["durations"]["longest_concluded"]
    assert quiz["answer"] == longest[0]["merger_id"]
    assert str(longest[0]["business_days"]) in quiz["body"][0]
    # The decoys are the real runners-up, so elimination doesn't work.
    assert sorted(o["key"] for o in quiz["options"]) == sorted(r["merger_id"] for r in longest)
    # ...but they arrive ranked, so the order is scrambled before it is shown.
    assert [o["key"] for o in quiz["options"]] != [r["merger_id"] for r in longest]
    assert quiz["options"][0]["key"] != quiz["answer"]





def test_the_questionnaire_options_bracket_the_real_answer():
    options = [int(o["key"]) for o in merged._question_options(16)]
    assert 16 in options
    assert len(options) == len(set(options))
    assert min(options) < 16 < max(options)


# --------------------------------------------------------------------------
# facts worth pinning
# --------------------------------------------------------------------------

def test_business_day_figures_use_the_accc_calendar(payload):
    """Not a plain weekday count: the statutory clock skips ACT public
    holidays and the 23 December – 10 January shutdown."""
    volume = payload["facts"]["volume"]
    # 2026 to 27 November has 240 weekdays; the ACCC calendar has fewer.
    assert volume["business_days"] < 240
    assert volume["per_business_day"] == round(6 / volume["business_days"], 1)


def test_the_fastest_waiver_is_reported_with_both_its_dates(payload):
    durations = payload["facts"]["durations"]
    assert durations["fastest_waiver"]["merger_id"] == "WA-00005"
    assert durations["fastest_waiver"]["business_days"] == 1
    assert durations["fastest_waiver_filed"] == "2026-04-06"
    assert durations["fastest_waiver_decided"] == "2026-04-07"


def test_waivers_and_notifications_are_counted_apart(payload):
    outcomes = payload["facts"]["outcomes"]
    assert outcomes["waivers_decided"] == 2
    assert outcomes["waivers_declined"] == 1
    assert outcomes["waiver_grant_rate_pct"] == 50.0
    # The one refused notification is not in the waiver figures.
    assert outcomes["notifications_completed"] == 4


def test_an_extension_is_attributed_to_whoever_asked_for_it(payload):
    extensions = payload["facts"]["extensions"]
    assert extensions["events"] == 1
    assert extensions["total_bd"] == 20
    assert extensions["by_parties"] == 1
    assert extensions["by_accc"] == 0


def test_the_busiest_day_is_asked_rather_than_told(payload):
    """It is a guess, and the days of the week are its options."""
    weekday = card(payload, "quiz-weekday")
    assert weekday["kind"] == "quiz"
    assert [option["label"] for option in weekday["options"]] == [
        "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
    ]
    # Whatever the data says the busiest weekday was, that is the answer.
    assert weekday["answer"] == payload["facts"]["volume"]["busiest_weekday"]


def test_the_busiest_day_card_carries_the_week_around_it(payload):
    """A record day means nothing without an ordinary one beside it."""
    weekdays = card(payload, "quiz-weekday")["weekdays"]
    assert [day["short"] for day in weekdays] == [
        "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun",
    ]
    assert [day["weekend"] for day in weekdays] == [False] * 5 + [True] * 2
    # Every filing is in exactly one weekday bucket.
    assert sum(day["count"] for day in weekdays) == payload["facts"]["volume"]["matters"]


def test_a_closing_line_is_a_coda_not_a_lede(payload):
    """`lede` renders before the body and `coda` after it, so a punchline has
    to be a coda or it lands before the thing it is punching."""
    verdict = card(payload, "verdict")
    assert verdict["coda"] == "Almost."
    assert "lede" not in verdict

    extensions = card(payload, "extensions")
    assert "extended in phase 1" in extensions["coda"]
    assert "lede" not in extensions


def test_a_lede_still_opens_the_cards_that_use_one(payload):
    """The field is still doing its original job elsewhere."""
    assert card(payload, "opening")["lede"].startswith("Year one")


def test_a_matter_named_in_prose_links_to_its_page(payload):
    """Every mention is a way in, except a quiz option, where a link would
    both give the game away and be the wrong thing to tap."""
    links = re.compile(r"\]\(/mergers/(MN|WA)-")
    prose = [
        text
        for c in payload["cards"]
        for text in (c.get("body") or []) + [r["text"] for r in c.get("rows") or []]
    ]
    assert any(links.search(text) for text in prose), "no matter is linked anywhere"

    for quiz in (c for c in payload["cards"] if c["kind"] == "quiz"):
        for option in quiz["options"]:
            assert "](" not in option["label"], f"{quiz['id']} links an option"


def test_an_extension_is_attributed_without_losing_any(payload):
    """The three reasons have to account for every extension, or the card is
    quietly telling the reader that 32 and 3 make 42."""
    ext = payload["facts"]["extensions"]
    assert ext["by_parties"] + ext["by_accc"] + ext["for_remedy"] == ext["events"]


def test_a_ceased_outcome_is_pluralised(payload):
    assert merged._outcome_plural("Assessment ceased", 1) == "assessment ceased"
    assert merged._outcome_plural("Assessment ceased", 3) == "assessments ceased"
    assert merged._outcome_plural("Not approved", 2) == "not approved"


def test_the_personal_card_carries_both_states(payload):
    """The page fills the counts in; the generator supplies both wordings."""
    personal = card(payload, "your-year")
    assert personal["kind"] == "personal"
    assert "{followed}" in personal["heading"]
    assert personal["empty_heading"]
    assert personal["empty_body"]


def test_a_short_name_must_name_a_matter_on_the_register(register, monkeypatch):
    monkeypatch.setattr(merged, "SHORT_NAMES", {"MN-GONE": "Something"})
    with pytest.raises(ValueError, match="MN-GONE"):
        merged.generate(register, {}, year=YEAR, today=AS_AT, live=True)


def test_the_share_text_is_three_lines_ending_in_the_url():
    lines = merged.SHARE_TEXT.split("\n")
    assert len(lines) == 3
    assert lines[-1].endswith("/merged")


def test_every_possible_score_has_a_line(payload):
    lines = payload["score_lines"]
    total = payload["quiz_total"]
    assert sorted(lines, key=int) == [str(n) for n in range(total + 1)]
    assert str(total) in lines[str(total)]
    # No template braces survive into the rendered line.
    assert not any("{" in line for line in lines.values())


def test_no_card_is_left_without_something_to_show(payload):
    for c in payload["cards"]:
        has_content = any(
            c.get(field) for field in
            ("heading", "lede", "coda", "body", "rows", "timeline", "months",
             "weekdays", "ranking", "question", "figures")
        )
        assert has_content, f"card {c['id']} would render empty"


# --------------------------------------------------------------------------
# what the deck says about itself, and what it refuses to say twice
# --------------------------------------------------------------------------

def test_phase_2_counts_what_reached_it_not_what_was_filed(register, questionnaires):
    """A matter referred in the year belongs to the year, whenever it was filed.

    Scoping the card to the year's own filings dropped the two matters the
    rest of the deck talks about most, so the phase 2 card counted fewer
    refusals than the refusals card three cards earlier.
    """
    register.append(_matter(
        "MN-00009", "Nu – Xi", filed="2025-11-03", decided="2026-05-05",
        determination=merger_status.NOT_APPROVED,
        stage=merger_status.PHASE_2_STAGE,
        phase_1_determination=merger_status.REFERRED_TO_PHASE_2,
        phase_1_determination_date="2026-01-20T12:00:00Z",
        phase_2_determination=merger_status.NOT_APPROVED,
    ))
    payload = merged.generate(register, questionnaires, year=YEAR, today=AS_AT, live=True)
    phase_2 = payload["facts"]["phase_2"]
    assert phase_2["referred"] == 2
    assert phase_2["refused"] == 2
    # And the two cards now agree about how many deals were turned down.
    assert len(payload["facts"]["outcomes"]["refused"]) == phase_2["refused"]
    # No denominator on the heading: the matters are not all from the intake.
    assert "out of" not in card(payload, "phase-2")["heading"]


def test_a_refusal_still_being_argued_says_so(register, questionnaires):
    """The public benefit phase can clear a matter already refused."""
    before = card(merged.generate(register, questionnaires, year=YEAR, today=AS_AT, live=True),
                  "refusals")
    assert "(but not over)" not in before["rows"][0]["text"]

    for m in register:
        if m["merger_id"] == "MN-00004":
            m["public_benefit_in_progress"] = True
    after = card(merged.generate(register, questionnaires, year=YEAR, today=AS_AT, live=True),
                 "refusals")
    assert "(but not over)" in after["rows"][0]["text"]


def test_the_quiz_does_not_lead_with_its_own_answer(register, questionnaires):
    """Options arrive ranked, and a ranked list gives the answer away.

    Only the two whose options are a ranking: a day of the week and a bracket
    of question counts both have an order a reader expects, and scrambling
    those would read as a mistake rather than as a shuffle.
    """
    payload = merged.generate(register, questionnaires, year=YEAR, today=AS_AT, live=True)
    ranked = [c for c in payload["cards"] if c["id"] in ("quiz-longest", "quiz-parties")]
    assert ranked
    for quiz in ranked:
        assert quiz["options"][0]["key"] != quiz["answer"], quiz["id"]


def test_the_scramble_is_the_same_on_every_run(register, questionnaires):
    """Or the pipeline commits a reordered file for no new data."""
    runs = [
        [o["key"] for o in card(
            merged.generate(register, questionnaires, year=YEAR, today=AS_AT, live=True),
            "quiz-longest")["options"]]
        for _ in range(3)
    ]
    assert runs[0] == runs[1] == runs[2]


@pytest.mark.parametrize("waiver_median, reads", [
    (15, "a little shorter"),
    (8, "much shorter"),
    (18, "about the same length"),
    (25, "much longer"),
])
def test_the_waiver_comparison_follows_the_data(waiver_median, reads):
    assert merged._length_against(waiver_median, 18) == reads


@pytest.mark.parametrize("days, baseline, reads", [
    (147, 18, "more than 8 times"),
    (147, 30, "nearly 5 times"),
    (90, 30, "about 3 times"),
])
def test_a_multiple_is_qualified_rather_than_rounded(days, baseline, reads):
    assert merged._times(days, baseline) == reads


def test_a_wait_reads_as_a_wait(register, questionnaires):
    assert merged._gap_phrase(3) == "3 business days later"
    assert merged._gap_phrase(20) == "a few weeks later"
    assert merged._gap_phrase(40) == "a few months later"
    assert merged._gap_phrase(200) == "months later"


def test_two_reviews_of_one_decision_read_as_one_run_of_numbers():
    assert merged._join_case_numbers(["ACT 3 of 2026", "ACT 4 of 2026"]) == "ACT 3 and 4 of 2026"
    assert merged._join_case_numbers(["ACT 1 of 2026"]) == "ACT 1 of 2026"
    # Nothing shared to compress: left as a plain list.
    assert merged._join_case_numbers(["ACT 1 of 2026", "NSD 9 of 2027"]) == (
        "ACT 1 of 2026 and NSD 9 of 2027"
    )


def test_a_score_line_exists_for_every_score_and_links_somewhere(payload):
    total = payload["quiz_total"]
    lines = payload["score_lines"]
    assert sorted(lines, key=int) == [str(n) for n in range(total + 1)]
    assert all("of 6" not in line for line in lines.values())
    assert f"all {total} questions" in lines[str(total)]
    # Each line points the reader at somewhere to go next.
    assert all("](/" in line for line in lines.values())


def test_a_withdrawn_review_counts_as_one_that_ended(register, questionnaires):
    """It is not a clearance, and it is not still running.

    Leaving a ceased matter out of both halves reads the clearance rate over
    the matters that reached an answer rather than over the matters that
    finished, which is the more flattering of the two.
    """
    before = merged.generate(register, questionnaires, year=YEAR, today=AS_AT, live=True)
    assert before["facts"]["outcomes"]["clearance_rate_pct"] == 75.0  # 3 of 4

    register.append(_matter(
        "MN-00010", "Omega – Psi", filed="2026-03-03",
        status=merger_status.ASSESSMENT_CEASED, ceased_date="2026-05-05T12:00:00Z",
    ))
    after = merged.generate(register, questionnaires, year=YEAR, today=AS_AT, live=True)
    outcomes = after["facts"]["outcomes"]
    assert outcomes["notifications_completed"] == 5
    assert outcomes["notifications_ceased"] == 1
    assert outcomes["clearance_rate_pct"] == 60.0  # 3 of 5, not 3 of 4


def test_a_matter_still_running_is_in_neither_half(register, questionnaires):
    """Including a live matter would read as a refusal it has not had."""
    register.append(_matter(
        "MN-00011", "Chi – Phi", filed="2026-04-04",
        status=merger_status.UNDER_ASSESSMENT,
    ))
    outcomes = merged.generate(
        register, questionnaires, year=YEAR, today=AS_AT, live=True)["facts"]["outcomes"]
    assert outcomes["notifications_completed"] == 4


def test_the_rate_counts_the_year_decided_not_the_year_filed(register, questionnaires):
    """A matter filed in the voluntary window and decided in the year counts."""
    register.append(_matter(
        "MN-00012", "Tau – Upsilon", filed="2025-10-01", decided="2026-02-02",
        determination=merger_status.APPROVED,
    ))
    outcomes = merged.generate(
        register, questionnaires, year=YEAR, today=AS_AT, live=True)["facts"]["outcomes"]
    assert outcomes["notifications_completed"] == 5


def test_a_withdrawn_review_can_be_the_longest_of_the_year(register, questionnaires):
    """"Concluded" means it ended, so a long matter that stopped belongs."""
    register.append(_matter(
        "MN-00013", "Omega – Psi", filed="2026-01-02",
        status=merger_status.ASSESSMENT_CEASED, ceased_date="2026-11-02T12:00:00Z",
    ))
    longest = merged.generate(
        register, questionnaires, year=YEAR, today=AS_AT
    , live=True)["facts"]["durations"]["longest_concluded"]
    assert longest[0]["merger_id"] == "MN-00013"
    assert longest[0]["determination"] is None


def test_a_withdrawn_runner_up_says_so_and_links_its_second_go(register, questionnaires):
    """It is in the list because it ran that long, not because it was decided."""
    register.append(_matter(
        "MN-00014", "Omega – Psi", filed="2026-01-02",
        status=merger_status.ASSESSMENT_CEASED, ceased_date="2026-06-02T12:00:00Z",
        related_merger={"merger_id": "MN-00015", "merger_name": "Omega – Psi",
                        "relationship": "suspended_refiled_as"},
    ))
    body = card(merged.generate(register, questionnaires, year=YEAR, today=AS_AT, live=True),
                "quiz-longest")["body"][1]
    assert "before the parties withdrew and [refiled](/mergers/MN-00015)" in body


def test_a_withdrawal_with_no_second_go_stops_at_the_withdrawal(register, questionnaires):
    register.append(_matter(
        "MN-00016", "Omega – Psi", filed="2026-01-02",
        status=merger_status.ASSESSMENT_CEASED, ceased_date="2026-06-02T12:00:00Z",
    ))
    body = card(merged.generate(register, questionnaires, year=YEAR, today=AS_AT, live=True),
                "quiz-longest")["body"][1]
    assert "before the parties withdrew;" in body
    assert "refiled" not in body


def test_a_determined_runner_up_carries_no_clause(payload):
    body = card(payload, "quiz-longest")["body"][1]
    assert "withdrew" not in body


def test_a_list_whose_item_carries_a_clause_stays_readable():
    """A trailing clause is fine after the final "and"; mid-list it is not."""
    assert merged._join(["a at 1", "b at 2", "c at 3, before it stopped"]) == (
        "a at 1, b at 2 and c at 3, before it stopped"
    )
    assert merged._join(["a at 1, before it stopped", "b at 2", "c at 3"]) == (
        "a at 1, before it stopped; b at 2; and c at 3"
    )


# --------------------------------------------------------------------------
# the switch between the teaser and the deck
# --------------------------------------------------------------------------

def test_an_unpublished_deck_publishes_nothing_to_publish(register, questionnaires):
    """merged.json is a public file, so "not shown" has to mean "not written".

    A deck hidden behind a branch in the page still ships every quiz answer to
    anyone who opens /data/merged.json.
    """
    payload = merged.generate(register, questionnaires, year=YEAR, today=AS_AT, live=False)
    assert set(payload) == {"live", "year", "as_at", "coming_soon", "cards"}
    assert payload["live"] is False
    assert payload["cards"] == []

    answers = {
        card["answer"]
        for card in merged.generate(
            register, questionnaires, year=YEAR, today=AS_AT, live=True
        )["cards"]
        if card["kind"] == "quiz"
    }
    assert answers, "the deck has answers to give away"
    blob = json.dumps(payload)
    # Only the answers long enough for a substring check to mean anything: a
    # two-digit one matches the date in any payload and would fail here
    # whatever the file held.
    for answer in (a for a in answers if len(a) > 3):
        assert answer not in blob


def test_the_teaser_is_a_card_the_deck_could_draw(register, questionnaires):
    """It goes through the same component, so it cannot drift from the deck."""
    teaser = merged.generate(
        register, questionnaires, year=YEAR, today=AS_AT, live=False
    )["coming_soon"]
    opening = card(
        merged.generate(register, questionnaires, year=YEAR, today=AS_AT, live=True),
        "opening",
    )
    assert teaser["kind"] == opening["kind"]
    assert teaser["tone"] == opening["tone"]
    assert set(teaser) <= set(opening), "the teaser carries a field no card has"


def test_the_switch_is_what_decides(register, questionnaires, monkeypatch):
    """With no argument the module constant is the only thing that says."""
    monkeypatch.setattr(merged, "LIVE", False)
    assert merged.generate(register, questionnaires, year=YEAR, today=AS_AT)["live"] is False
    monkeypatch.setattr(merged, "LIVE", True)
    assert merged.generate(register, questionnaires, year=YEAR, today=AS_AT)["live"] is True


def test_the_deck_is_published():
    """The deck went live by a deliberate edit; withdrawing it is another.

    Setting LIVE back to False means restoring "Coming soon." to
    STATIC_PAGE_META['/merged'] and dropping AUSTRALIA_MERGED_PROMO too.
    """
    assert merged.LIVE is True


# --------------------------------------------------------------------------
# dead heats and the waiver nowcast
# --------------------------------------------------------------------------

def _party(party_id, name):
    return {"name": name, "party_page": {"id": party_id, "name": name}}


def _with_parties(register, tallies):
    """``register`` plus matters filed by each party, ``{(id, name): count}``."""
    extra = []
    n = 100
    for (party_id, name), count in tallies.items():
        for _ in range(count):
            n += 1
            extra.append(_matter(
                f"MN-{n:05d}", f"{name} – Target {n}", filed="2026-07-06",
                decided="2026-08-03", determination=merger_status.APPROVED,
                acquirers=[_party(party_id, name)],
            ))
    return register + extra


def test_a_dead_heat_for_busiest_party_accepts_every_leader(register, questionnaires):
    tallies = {
        ("coles", "Coles Group"): 3,
        ("avc", "Australian Venue Co"): 3,
        ("eqt", "EQT"): 2,
        ("genesis", "Genesis Capital"): 1,
        ("vets", "Vets Central"): 1,
    }
    payload = merged.generate(_with_parties(register, tallies), questionnaires,
                              year=YEAR, today=AS_AT, live=True)
    quiz = card(payload, "quiz-parties")

    assert sorted(quiz["answers"]) == ["avc", "coles"]
    assert quiz["answer"] in quiz["answers"]
    # Both leaders offered, with two wrong answers beside them.
    keys = [o["key"] for o in quiz["options"]]
    assert {"coles", "avc"} <= set(keys) and len(keys) == 4
    # The reveal says it was a tie, and never calls a leader "second".
    body = quiz["body"][0]
    assert "dead heat" in body and "3 matters each" in body
    assert "second" not in body
    assert "Next was EQT, with 2." in body
    # Neither right answer is the free first option.
    assert keys[0] not in quiz["answers"]


def test_an_outright_winner_keeps_the_old_reveal(register, questionnaires):
    tallies = {
        ("coles", "Coles Group"): 4,
        ("avc", "Australian Venue Co"): 3,
        ("eqt", "EQT"): 2,
        ("genesis", "Genesis Capital"): 1,
    }
    payload = merged.generate(_with_parties(register, tallies), questionnaires,
                              year=YEAR, today=AS_AT, live=True)
    quiz = card(payload, "quiz-parties")
    assert quiz["answers"] == ["coles"]
    assert quiz["body"] == ["**Coles Group: 4 matters.** Australian Venue Co was second with 3."]


def test_every_quiz_names_its_right_answers(payload):
    for quiz in (c for c in payload["cards"] if c["kind"] == "quiz"):
        keys = {o["key"] for o in quiz["options"]}
        assert quiz["answers"] and set(quiz["answers"]) <= keys, quiz["id"]
        assert quiz["answer"] == quiz["answers"][0], quiz["id"]


def test_each_month_carries_the_undecided_waiver_estimate(register, questionnaires, monkeypatch):
    monkeypatch.setattr(merged, "pending_waivers_estimate",
                        lambda mergers, as_at: {"2026-11": 12, "2026-10": 2, "2025-11": 99})
    payload = merged.generate(register, questionnaires, year=YEAR, today=AS_AT, live=True)
    months = {m["label"]: m for m in payload["facts"]["volume"]["months"]}
    assert months["Nov"]["estimated"] == 12
    assert months["Oct"]["estimated"] == 2
    assert months["Jan"]["estimated"] == 0
    # Shaded on the chart, never added into a count the copy quotes.
    assert months["Nov"]["count"] == 0
    assert card(payload, "months")["months"] == payload["facts"]["volume"]["months"]


# --------------------------------------------------------------------------
# the freeze
# --------------------------------------------------------------------------

FREEZE = dt.date(2026, 12, 4)


def test_before_the_freeze_the_deck_keeps_rolling(register, questionnaires):
    payload = merged.generate(register, questionnaires, year=YEAR, today=dt.date(2026, 12, 4),
                              live=True, freeze_after=FREEZE)
    assert payload["as_at"] == "2026-12-04"
    assert payload["frozen"] is False


def test_the_first_run_after_the_freeze_stops_the_figures_at_it(register, questionnaires):
    payload = merged.generate(register, questionnaires, year=YEAR, today=dt.date(2026, 12, 7),
                              live=True, freeze_after=FREEZE, previous=None)
    assert payload["as_at"] == "2026-12-04"
    assert payload["frozen"] is True
    assert "4 December 2026" in payload["coverage"]


def test_a_frozen_deck_is_handed_back_as_it_stands(register, questionnaires):
    frozen = merged.generate(register, questionnaires, year=YEAR, today=dt.date(2026, 12, 5),
                             live=True, freeze_after=FREEZE)
    # The register moves on; the deck must not.
    later = register + [_matter("MN-09999", "Late – Arrival", filed="2026-12-07")]
    again = merged.generate(later, questionnaires, year=YEAR, today=dt.date(2026, 12, 8),
                            live=True, freeze_after=FREEZE, previous=frozen)
    assert again is frozen


def test_an_edition_from_before_the_freeze_is_not_mistaken_for_the_frozen_one(register, questionnaires):
    rolling = merged.generate(register, questionnaires, year=YEAR, today=dt.date(2026, 12, 3),
                              live=True, freeze_after=FREEZE)
    payload = merged.generate(register, questionnaires, year=YEAR, today=dt.date(2026, 12, 6),
                              live=True, freeze_after=FREEZE, previous=rolling)
    assert payload is not rolling
    assert payload["frozen"] is True and payload["as_at"] == "2026-12-04"


def test_the_teaser_is_never_frozen(register, questionnaires):
    payload = merged.generate(register, questionnaires, year=YEAR, today=dt.date(2026, 12, 8),
                              live=False, freeze_after=FREEZE)
    assert payload["live"] is False and "frozen" not in payload


def test_no_freeze_date_keeps_it_rolling_for_good(register, questionnaires):
    payload = merged.generate(register, questionnaires, year=YEAR, today=dt.date(2026, 12, 20),
                              live=True, freeze_after=None)
    assert payload["as_at"] == "2026-12-20" and payload["frozen"] is False


def test_cards_run_in_card_order(payload):
    ids = [c["id"] for c in payload["cards"]]
    assert ids == [i for i in merged.CARD_ORDER if i in ids]
    assert len(set(merged.CARD_ORDER)) == len(merged.CARD_ORDER)


def test_the_extensions_card_counts_the_phase_2_card_s_referrals(payload):
    """Two cards apart, "11 matters reached phase 2" and "8 of the 9 phase 2
    referrals" read as one of them being wrong: both count the year's
    referrals, a matter filed in 2025 and referred in 2026 included."""
    facts = payload["facts"]
    assert facts["extensions"]["phase_2_total"] == facts["phase_2"]["referred"]


# --------------------------------------------------------------------------
# the long war, once the Tribunal has decided
# --------------------------------------------------------------------------

def _contest(register, **appeal):
    """Take MN-00004's refusal to the Tribunal and the Federal Court."""
    record = {"tribunal_number": "ACT 1 of 2026", "appellant": "Eta",
              "filed_date": "2026-08-14", "hearing_date": "2026-10-05", **appeal}
    for m in register:
        if m["merger_id"] == "MN-00004":
            m["appeals"] = [record]
            m["appeal"] = record
            m["judicial_reviews"] = [{"case_number": "NSD1/2026", "filed_date": "2026-08-15"}]
    return register


def test_the_long_war_continues_until_the_tribunal_decides(register, questionnaires):
    war = card(merged.generate(_contest(register, status="current"), questionnaires,
                               year=YEAR, today=AS_AT, live=True), "long-war")
    assert war["heading"].endswith("continues.")
    assert war["body"] == ["Tribunal decision forthcoming."]
    assert war["coda"] is None


@pytest.mark.parametrize("outcome, stands, label, body, coda, glyph", [
    ("affirmed", merger_status.NOT_APPROVED, "**Tribunal affirmed** the refusal",
     "The Competition Tribunal affirmed the ACCC's decision not to clear it.",
     "The refusal stands.", merger_status.NOT_APPROVED),
    ("set_aside", merger_status.APPROVED, "**Tribunal set aside** the refusal and cleared it",
     "The Competition Tribunal set aside the ACCC's decision and cleared it.",
     "Cleared, in the end.", merger_status.APPROVED),
    ("varied", merger_status.APPROVED, "**Tribunal varied** the determination",
     "The Competition Tribunal varied the ACCC's determination.",
     None, merger_status.APPROVED),
])
def test_the_long_war_ends_with_the_tribunals_decision(register, questionnaires, outcome,
                                                      stands, label, body, coda, glyph):
    contested = _contest(register, status="concluded", outcome=outcome,
                         effective_determination=stands, concluded_date="2026-11-20")
    payload = merged.generate(contested, questionnaires, year=YEAR, today=AS_AT, live=True)
    war = card(payload, "long-war")
    assert war["heading"].endswith("went all the way to the Tribunal.")
    assert war["timeline"][-1] == {"date": "2026-11-20", "label": label}
    assert war["body"] == [body]
    assert war["coda"] == coda
    assert war["glyph"] == glyph
    assert card(payload, "appeals")["heading"].endswith("All have been decided.")


def test_a_frozen_deck_does_not_learn_of_a_later_decision(register, questionnaires):
    contested = _contest(register, status="concluded", outcome="affirmed",
                         effective_determination=merger_status.NOT_APPROVED,
                         concluded_date="2026-12-22")
    payload = merged.generate(contested, questionnaires, year=YEAR, today=dt.date(2026, 12, 23),
                              live=True, freeze_after=FREEZE, previous=None)
    war = card(payload, "long-war")
    assert war["body"] == ["Tribunal decision forthcoming."]
    assert card(payload, "appeals")["heading"].endswith("None has been decided.")


def test_public_benefit_applications_are_scoped_to_the_year():
    register = [
        {"merger_id": f"MN-{year}", "merger_name": f"{year} Deal",
         "public_benefit_application_date": f"{year}-10-12T12:00:00Z"}
        for year in (2026, 2027)
    ]
    for year in (2026, 2027):
        pb = merged._public_benefit(register, year)
        assert pb["applications"] == 1
        assert [e["merger_id"] for e in pb["live"]] == [f"MN-{year}"]


def _refile(number, *, declined, refiled, decided, **notification):
    """A declined waiver and the notification it came back as, linked."""
    waiver = _matter(f"WA-{number}", f"Refile {number}", filed="2026-01-05", decided=declined,
                     determination=merger_status.NOT_APPROVED, waiver=True,
                     related_merger={"merger_id": f"MN-{number}", "relationship": "refiled_as"})
    return [waiver, _matter(f"MN-{number}", f"Refile {number}", filed=refiled, decided=decided,
                            determination=merger_status.APPROVED,
                            **{"phase_1_determination": merger_status.APPROVED, **notification})]


def test_a_refile_counts_once_in_the_year_it_came_back():
    register = [
        *_refile("10001", declined="2026-03-02", refiled="2026-04-01", decided="2026-05-01"),
        # Refused in one year, back in the next.
        *_refile("10002", declined="2026-12-18", refiled="2027-01-20", decided="2027-02-20"),
        *_refile("10003", declined="2027-02-01", refiled="2027-03-01", decided="2027-04-01"),
    ]
    this_year, next_year = (merged._refiles(register, year) for year in (2026, 2027))
    assert (this_year["refiled"], next_year["refiled"]) == (1, 2)
    assert this_year["first"]["notification_id"] == "MN-10001"
    assert next_year["first"]["notification_id"] == "MN-10002"
    assert merged._refiles(register, 2028)["first"] is None


@pytest.mark.parametrize("phase_1, reads", [
    (merger_status.APPROVED, "**2 were cleared at phase 1.**"),
    (merger_status.REFERRED_TO_PHASE_2, "**2 were cleared**, 1 of them at phase 1."),
])
def test_the_comeback_card_says_which_phase_cleared_them(register, questionnaires, phase_1, reads):
    register += _refile("10001", declined="2026-01-20", refiled="2026-02-02", decided="2026-03-02")
    register += _refile("10002", declined="2026-01-21", refiled="2026-02-03", decided="2026-08-03",
                        phase_1_determination=phase_1,
                        phase_1_determination_date="2026-03-20T12:00:00Z")
    payload = merged.generate(register, questionnaires, year=YEAR, today=AS_AT, live=True)
    assert card(payload, "comeback")["body"][0] == f"Of the 2 that have finished, {reads}"


def test_the_comeback_card_before_any_of_them_is_decided(register, questionnaires):
    # The register gave no date for one refusal, so it can't be called the first.
    register += _refile("10001", declined=None, refiled="2026-02-02", decided=None)
    register += _refile("10002", declined="2026-01-21", refiled="2026-02-03", decided=None)
    for m in register[-4:]:
        if m["merger_id"].startswith("MN-"):
            m.update(status="Under assessment", accc_determination=None, phase_1_determination=None)
    payload = merged.generate(register, questionnaires, year=YEAR, today=AS_AT, live=True)
    comeback = card(payload, "comeback")
    assert comeback["stat"] == 2
    assert comeback["body"][0] == "None of them has been decided yet."
    assert "Refile 10002" in comeback["body"][1]
