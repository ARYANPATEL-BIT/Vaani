"""Scoring and the report (vaani/interviews/scoring.py, report.py): the
quote check, every correction reason, the score math (hint cap, follow-up
scored together, skips) and the totals. Answers are inserted rows and the
model is scripted: no real request."""

import asyncio
import json
from collections import Counter

import pytest

from tests.interview_fakes import caller, interview_settings
from vaani.interviews import report, scoring
from vaani.interviews.scoring import (
    BAD_RESULT,
    NO_RESULT,
    QUOTE_NOT_FOUND,
    UNSCORED,
    question_score,
)

CFG = interview_settings()


def question(index: int, points: int = 2, lectures=("lecA",), concept="Inertia"):
    return {
        "index": index,
        "text": f"Question {index}?",
        "type": "conceptual",
        "difficulty": "easy",
        "hint": "a hint",
        "sources": [
            {
                "lecture_id": lec,
                "topic_idx": 0,
                "topic": "First law",
                "concept_idx": n,
                "concept": f"{concept} {n}" if len(lectures) > 1 else concept,
            }
            for n, lec in enumerate(lectures)
        ],
        "key_points": [
            {
                "text": f"point {i}",
                "cites": [
                    {"lecture_id": lectures[i % len(lectures)], "segment_ids": [i]}
                ],
            }
            for i in range(points)
        ],
    }


def answer(status="answered", text="", follow_q=None, follow_a=None, hint=0):
    return {
        "status": status,
        "answer_text": text,
        "follow_up_text": follow_q,
        "follow_up_answer": follow_a,
        "hint_used": hint,
        "repeats": 0,
    }


def reply(*entries) -> str:
    """entries: (question index, [(point, result, [quotes])])."""
    return json.dumps(
        {
            "answers": [
                {
                    "question": q,
                    "points": [
                        {"point": p, "result": r, "quotes": list(quotes)}
                        for p, r, quotes in points
                    ],
                }
                for q, points in entries
            ]
        }
    )


# --- the numbers --------------------------------------------------------------


def marks(*results):
    return [{"result": r, "quotes": []} for r in results]


def test_covered_partly_missed_over_the_key_points() -> None:
    assert (
        question_score(marks("covered", "partly", "missed", "covered"), False, 0.5)
        == 0.625
    )


def test_a_hint_caps_the_question_but_never_raises_it() -> None:
    assert question_score(marks("covered", "covered"), True, 0.5) == 0.5
    assert question_score(marks("partly", "missed"), True, 0.5) == 0.25


# --- the quote check ------------------------------------------------------------


def check(raw: str, questions, answers):
    return scoring.check(json.loads(raw)["answers"], questions, answers)


def test_a_quote_the_student_did_not_say_turns_the_point_to_missed() -> None:
    qs = [question(0)]
    rows = {0: answer(text="Inertia means a body resists change.")}
    raw = reply(
        (0, [(0, "covered", ["resists change"]), (1, "covered", ["never said"])])
    )
    results, why = check(raw, qs, rows)
    assert results[0] == [
        {"result": "covered", "quotes": ["resists change"]},
        {"result": "missed", "quotes": []},
    ]
    assert why == {QUOTE_NOT_FOUND: 1}


def test_quotes_in_devanagari_and_roman_hinglish_are_found_as_written() -> None:
    qs = [question(0)]
    text = "Inertia matlab body apni state nahi badalti, जब तक बल न लगे"
    rows = {0: answer(text=text)}
    raw = reply(
        (
            0,
            [
                (0, "covered", ["apni state  nahi badalti."]),
                (1, "partly", ["जब तक बल न लगे"]),
            ],
        )
    )
    results, why = check(raw, qs, rows)
    assert [r["result"] for r in results[0]] == ["covered", "partly"] and not why


def test_a_fixed_spelling_is_not_what_the_student_said() -> None:
    qs = [question(0, points=2)]
    rows = {0: answer(text="it has inershia")}
    raw = reply((0, [(0, "covered", ["it has inertia"]), (1, "missed", ["x"])]))
    results, why = check(raw, qs, rows)
    assert [r["result"] for r in results[0]] == ["missed", "missed"]
    assert results[0][1]["quotes"] == []  # a missed point keeps no quote
    assert why == {QUOTE_NOT_FOUND: 1}


def test_the_follow_up_answer_is_scored_with_the_answer() -> None:
    qs = [question(0)]
    rows = {0: answer(text="first part", follow_q="And then?", follow_a="second part")}
    raw = reply((0, [(0, "covered", ["first part"]), (1, "covered", ["second part"])]))
    results, _ = check(raw, qs, rows)
    assert [r["result"] for r in results[0]] == ["covered", "covered"]


def test_missing_and_malformed_results_are_corrected_and_counted() -> None:
    qs = [question(0, points=3), question(1)]
    rows = {0: answer(text="words"), 1: answer(text="more words")}
    raw = reply((0, [(0, "brilliant", ["words"]), (1, "covered", ["words"])]))
    results, why = check(raw, qs, rows)
    assert [r["result"] for r in results[0]] == ["missed", "covered", "missed"]
    assert 1 not in results  # nothing usable about question 1
    assert why == {BAD_RESULT: 1, NO_RESULT: 1, UNSCORED: 1}


def test_no_answered_question_means_no_request() -> None:
    model, llm = caller(["never sent"])
    rows = {0: answer("skipped"), 1: answer("asked")}
    results, why = asyncio.run(
        scoring.score(model, [question(0), question(1)], rows, "en", asyncio.Event())
    )
    assert (results, why, model.calls, llm.calls) == ({}, Counter(), 0, [])


def test_the_prompt_asks_for_exact_quotes_and_never_a_number() -> None:
    qs = [question(0)]
    system = scoring.messages(qs, {0: answer(text="x")}, "hinglish")[0].content
    assert "EXACTLY as they appear in the answer" in system
    assert "Devanagari or Roman" in system and "without fixing spelling" in system
    assert "Never give a score or a number" in system
    assert "Language, grammar and accent are never penalised" in system


# --- the report -------------------------------------------------------------------


def build(questions, answers, results, lectures=None, end_reason="student_ended"):
    interview = {
        "id": "abcdef1234",
        "mode": "multi",
        "input": "text",
        "settings_json": json.dumps({"question_count": 5, "answer_language": "en"}),
        "end_reason": end_reason,
        "plan_json": json.dumps({"dropped": {"key point count": 1}}),
        "created_at": "2026-12-08T10:00:00+00:00",
    }
    lectures = lectures or [
        {"lecture_id": "lecA", "title": "Newton"},
        {"lecture_id": "lecB", "title": "Friction"},
    ]
    return report.build(
        interview,
        lectures,
        questions,
        answers,
        results,
        Counter({QUOTE_NOT_FOUND: 1}),
        1,
        CFG,
    )


@pytest.mark.parametrize(
    "end_reason, overall, counted, lec_a, lec_a_n",
    [
        # Not the student's choice: the question in flight is not counted.
        ("disconnect", 25.0, 4, 25.0, 4),
        ("server_restart", 25.0, 4, 25.0, 4),
        ("asr_cap", 25.0, 4, 25.0, 4),
        # The student ended it: the asked, unanswered question scores 0.
        ("student_ended", 20.0, 5, 20.0, 5),
    ],
)
def test_the_report_counts_answers_skips_and_excludes_what_was_not_asked(
    end_reason, overall, counted, lec_a, lec_a_n
) -> None:
    qs = [
        question(0),  # answered, all covered, hint used: capped
        question(1, lectures=("lecA", "lecB"), concept="Mix"),  # cross: half
        question(2),  # skipped
        question(3),  # said "I don't know"
        question(4),  # asked, interview ended before an answer
        question(5),  # never asked
    ]
    rows = {
        0: answer(text="a", hint=1),
        1: answer(text="b"),
        2: answer("skipped"),
        3: answer("dont_know"),
        4: answer("asked"),
    }
    results = {0: marks("covered", "covered"), 1: marks("covered", "missed")}
    built, scores = build(qs, rows, results, end_reason=end_reason)
    s = built["summary"]
    # (0.5 + 0.5 + 0 + 0) / 4, plus the unanswered 0 when the student ended it
    assert (s["overall_pct"], s["counted"], s["total"]) == (overall, counted, 6)
    assert (s["answered"], s["skipped"], s["dont_know"]) == (2, 1, 1)
    assert (s["not_answered"], s["not_asked"], s["hints_used"]) == (1, 1, 1)
    per = {x["lecture_id"]: x for x in s["per_lecture"]}
    assert (per["lecA"]["score_pct"], per["lecA"]["questions"]) == (lec_a, lec_a_n)
    assert per["lecB"]["score_pct"] == 50.0 and per["lecB"]["questions"] == 1
    entries = built["questions"]
    assert entries[0]["capped_by_hint"] and entries[0]["score_pct"] == 50.0
    assert [e["status"] for e in entries[4:]] == ["not_answered", "not_asked"]
    assert entries[4]["counted"] == (end_reason == "student_ended")
    assert set(scores) == ({0, 1, 2, 3, 4} if counted == 5 else {0, 1, 2, 3})
    assert built["scoring"]["corrections"] == {QUOTE_NOT_FOUND: 1}
    assert built["plan"]["dropped"] == {"key point count": 1}


def test_strongest_weakest_and_revise_with_where_it_was_taught() -> None:
    qs = [question(0, concept="Inertia"), question(1, concept="Friction")]
    rows = {0: answer(text="a"), 1: answer("skipped")}
    built, _ = build(qs, rows, {0: marks("covered", "covered")})
    s = built["summary"]
    assert [c["concept"] for c in s["strongest"]] == ["Inertia"]
    assert [c["concept"] for c in s["weakest"]] == ["Friction"]
    assert s["revise_next"][0]["segment_ids"] == [0, 1]
    assert s["revise_next"][0]["title"] == "Newton"


def test_an_unscored_answer_is_shown_but_not_counted() -> None:
    built, scores = build([question(0)], {0: answer(text="a")}, {})
    assert built["summary"]["overall_pct"] is None and built["summary"]["unscored"] == 1
    assert scores == {}


@pytest.mark.parametrize("status", ["answered", "skipped"])
def test_markdown_has_every_part_and_an_ascii_filename(status) -> None:
    qs = [question(0)]
    rows = {
        0: answer(status, text="it resists change", follow_q="Why?", follow_a="mass")
    }
    built, _ = build(
        qs, rows, {0: marks("covered", "partly")} if status == "answered" else {}
    )
    text = report.markdown(built, "2026-12-08T10:00:00+00:00")
    assert "# Mock interview" in text and "## Questions" in text
    assert "Model answer outline (as taught):" in text
    assert "taught in: Newton lines [0]" in text
    assert "Follow-up: Why?" in text
    name = report.filename(
        {"id": "abcdef1234", "created_at": "2026-12-08T10:00:00+00:00"}
    )
    assert name == "interview-2026-12-08-abcdef12.md" and name.isascii()
