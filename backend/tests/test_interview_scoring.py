"""Scoring and the report (vaani/interviews/scoring.py, report.py,
report_md.py): the quote check for key points AND wrong statements, the
citation check, every correction reason, the score math (hint cap, skips),
verdicts, strong / weak / missing / focus next, and the Markdown. Answers
are plain rows and the model is scripted: no real request."""

import asyncio
import json
from collections import Counter

import pytest

from tests.interview_fakes import caller, interview_settings
from vaani.interviews import report, report_md, scoring
from vaani.interviews.scoring import (
    BAD_CITE,
    BAD_RESULT,
    BAD_WRONG,
    NO_RESULT,
    QUOTE_NOT_FOUND,
    UNSCORED,
    WRONG_QUOTE,
    question_score,
)

CFG = interview_settings()
# Each lecture's lines, as InterviewStore.lecture_lines gives them, in the
# interview's lecture order: lecA is L1, lecB is L2.
LINES = {
    "lecA": {
        0: {"text": "A body keeps moving unless a force acts.", "start_ms": 65_000},
        1: {"text": "Inertia resists every change of motion.", "start_ms": 5_000},
        9: {"text": "Unrelated: today's homework.", "start_ms": 900_000},
    },
    "lecB": {
        0: {"text": "Friction opposes sliding.", "start_ms": 3_723_000},
        1: {"text": "Rough surfaces give more friction.", "start_ms": 30_000},
    },
}


def question(index: int, points: int = 2, lectures=("lecA",), concept="Inertia"):
    """Key point i cites line i of lecture i % len(lectures)."""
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
                "concept_idx": 10 * index + n,  # one concept per question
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


def answer(status="answered", text="", hint=0, follow_up=None, follow_up_answer=None):
    return {
        "status": status,
        "answer_text": text,
        "follow_up_text": follow_up,
        "follow_up_answer": follow_up_answer,
        "hint_used": hint,
        "repeats": 0,
    }


def entry(q, points, wrong=(), improve=("Name the law.",)) -> dict:
    """One question's reply: points as (point, result, [quotes])."""
    return {
        "question": q,
        "points": [
            {"point": p, "result": r, "quotes": list(qs)} for p, r, qs in points
        ],
        "wrong": list(wrong),
        "improve": list(improve),
    }


def wrong(quote, cites=("L1:0",), why="Not so.", correct="As taught.") -> dict:
    return {"quote": quote, "why": why, "correct": correct, "cites": list(cites)}


def check(entries, questions, answers):
    shown = {q["index"]: scoring.lines_for(q, LINES) for q in questions}
    return scoring.check(entries, questions, answers, shown, CFG.improve_max_lines)


# --- the numbers --------------------------------------------------------------


def marks(*results, wrong=(), improve=()):
    return {
        "points": [{"result": r, "quotes": []} for r in results],
        "wrong": list(wrong),
        "improve": list(improve),
    }


def test_covered_partly_missed_over_the_key_points() -> None:
    points = marks("covered", "partly", "missed", "covered")["points"]
    assert question_score(points, False, 0.5) == 0.625


def test_a_hint_caps_the_question_but_never_raises_it() -> None:
    assert question_score(marks("covered", "covered")["points"], True, 0.5) == 0.5
    assert question_score(marks("partly", "missed")["points"], True, 0.5) == 0.25


# --- the key point quote check -------------------------------------------------


def test_a_quote_the_student_did_not_say_turns_the_point_to_missed() -> None:
    rows = {0: answer(text="Inertia means a body resists change.")}
    raw = [entry(0, [(0, "covered", ["resists change"]), (1, "covered", ["never"])])]
    results, why = check(raw, [question(0)], rows)
    assert results[0]["points"] == [
        {"result": "covered", "quotes": ["resists change"]},
        {"result": "missed", "quotes": []},
    ]
    assert why == {QUOTE_NOT_FOUND: 1}


def test_quotes_in_devanagari_and_roman_hinglish_are_found_as_written() -> None:
    text = "Inertia matlab body apni state nahi badalti, जब तक बल न लगे"
    raw = [
        entry(0, [(0, "covered", ["apni state  nahi badalti."]),
                  (1, "partly", ["जब तक बल न लगे"])])
    ]  # fmt: skip
    results, why = check(raw, [question(0)], {0: answer(text=text)})
    assert [p["result"] for p in results[0]["points"]] == ["covered", "partly"]
    assert not why


def test_a_fixed_spelling_is_not_what_the_student_said() -> None:
    raw = [entry(0, [(0, "covered", ["it has inertia"]), (1, "missed", ["x"])])]
    results, why = check(raw, [question(0)], {0: answer(text="it has inershia")})
    assert [p["result"] for p in results[0]["points"]] == ["missed", "missed"]
    assert results[0]["points"][1]["quotes"] == []  # a missed point keeps no quote
    assert why == {QUOTE_NOT_FOUND: 1}


def test_missing_and_malformed_results_are_corrected_and_counted() -> None:
    qs = [question(0, points=3), question(1)]
    rows = {0: answer(text="words"), 1: answer(text="more words")}
    raw = [entry(0, [(0, "brilliant", ["words"]), (1, "covered", ["words"])])]
    results, why = check(raw, qs, rows)
    assert [p["result"] for p in results[0]["points"]] == [
        "missed",
        "covered",
        "missed",
    ]
    assert 1 not in results  # nothing usable about question 1
    assert why == {BAD_RESULT: 1, NO_RESULT: 1, UNSCORED: 1}


# --- wrong statements and their citations ------------------------------------------


def test_a_wrong_statement_is_kept_only_with_the_students_own_words() -> None:
    rows = {0: answer(text="Inertia is a force that pushes you forward.")}
    raw = [
        entry(0, [(0, "missed", []), (1, "missed", [])], wrong=[
            wrong("inertia is a force"),  # said (case and edges ignored)
            wrong("inertia is energy"),  # never said: dropped
            {"quote": "no why or correct"},  # malformed: dropped
        ])
    ]  # fmt: skip
    results, why = check(raw, [question(0)], rows)
    kept = results[0]["wrong"]
    assert [w["quote"] for w in kept] == ["inertia is a force"]
    assert kept[0]["cites"] == [{"lecture_id": "lecA", "segment_id": 0}]
    assert why == {WRONG_QUOTE: 1, BAD_WRONG: 1}


def test_a_citation_outside_the_questions_own_lines_is_dropped() -> None:
    q = question(0, points=1)  # its only key point cites L1:0
    rows = {0: answer(text="friction speeds things up")}
    cites = ["L1:0", "L1:9", "L2:0", "L7:0", "L1:0"]  # same lecture other line,
    raw = [entry(0, [(0, "missed", [])],  # another lecture, unknown, repeated
                 wrong=[wrong("friction speeds things up", cites)])]  # fmt: skip
    results, why = check(raw, [q], rows)
    assert results[0]["wrong"][0]["cites"] == [{"lecture_id": "lecA", "segment_id": 0}]
    assert why == {BAD_CITE: 3}  # the statement itself stays


def test_only_the_cited_lines_are_shown_to_the_model() -> None:
    q = question(0, lectures=("lecA", "lecB"))  # point 0: lecA line 0; 1: lecB 1
    shown = scoring.lines_for(q, LINES)
    assert list(shown) == ["L2:1", "L1:0"]  # by time, not by id
    assert scoring.lines_for(q, {"lecA": {}, "lecB": {}}) == {}  # lecture deleted
    user = scoring.messages([q], {0: answer(text="x")}, "en", {0: shown})[1].content
    assert "L1:0: A body keeps moving" in user and "homework" not in user


def test_improve_is_cut_to_the_configured_lines() -> None:
    raw = [entry(0, [(0, "missed", []), (1, "missed", [])],
                 improve=["one", " ", "two", "three", 4])]  # fmt: skip
    results, _ = check(raw, [question(0)], {0: answer(text="x")})
    assert results[0]["improve"] == ["one", "two"]


def test_no_answered_question_means_no_request() -> None:
    model, llm = caller(["never sent"])
    rows = {0: answer("skipped"), 1: answer("asked"), 2: answer(text="  ")}
    qs = [question(0), question(1), question(2)]
    results, why = asyncio.run(
        scoring.score(model, qs, rows, "en", LINES, CFG, asyncio.Event())
    )
    assert (results, why, model.calls, llm.calls) == ({}, Counter(), 0, [])


def test_one_request_scores_every_answer() -> None:
    reply = json.dumps({"answers": [
        entry(0, [(0, "covered", ["keeps moving"]), (1, "missed", [])]),
        entry(1, [(0, "partly", ["resists"]), (1, "missed", [])]),
    ]})  # fmt: skip
    model, llm = caller([reply])
    rows = {0: answer(text="it keeps moving"), 1: answer(text="it resists")}
    results, why = asyncio.run(
        scoring.score(model, [question(0), question(1)], rows, "en", LINES, CFG,
                      asyncio.Event())
    )  # fmt: skip
    assert model.calls == 1 and set(results) == {0, 1} and not why


def test_the_prompt_asks_for_exact_quotes_wrong_statements_and_no_number() -> None:
    system = scoring.messages([question(0)], {0: answer(text="x")}, "hinglish", {0: {}})
    text = system[0].content
    assert "EXACTLY as they appear in the answer" in text
    assert "Devanagari or Roman" in text and "without fixing spelling" in text
    assert "factually WRONG" in text and "only ids listed for that question" in text
    assert "Never give a score or a number" in text
    assert '"wrong"' in text and '"improve"' in text  # the schema shows them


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
        LINES,
        CFG,
    )


@pytest.mark.parametrize(
    "end_reason, overall, counted",
    [
        # Not the student's choice: the question in flight is not counted.
        ("disconnect", 100 / 3, 3),
        ("server_restart", 100 / 3, 3),
        ("asr_cap", 100 / 3, 3),
        # The student ended it: the asked, unanswered question scores 0.
        ("student_ended", 25.0, 4),
    ],
)
def test_the_report_counts_answers_skips_and_excludes_what_was_not_asked(
    end_reason, overall, counted
) -> None:
    qs = [
        question(0),  # answered, all covered, hint used: capped at 50%
        question(1, lectures=("lecA", "lecB"), concept="Mix"),  # cross: half
        question(2),  # skipped
        question(3),  # asked, interview ended before an answer
        question(4),  # never asked
    ]
    rows = {
        0: answer(text="a", hint=1),
        1: answer(text="b"),
        2: answer("skipped"),
        3: answer("asked"),
    }
    results = {0: marks("covered", "covered"), 1: marks("covered", "missed")}
    built, scores = build(qs, rows, results, end_reason=end_reason)
    s = built["summary"]
    assert (s["overall_pct"], s["counted"], s["total"]) == (
        round(overall, 1), counted, 5)  # fmt: skip
    assert (s["answered"], s["skipped"], s["hints_used"]) == (2, 1, 1)
    assert (s["not_answered"], s["not_asked"]) == (1, 1)
    per = {x["lecture_id"]: x for x in s["per_lecture"]}
    assert per["lecB"]["score_pct"] == 50.0 and per["lecB"]["questions"] == 1
    entries = built["questions"]
    assert entries[0]["capped_by_hint"] and entries[0]["score_pct"] == 50.0
    assert entries[0]["verdict"] == "correct"  # judged before the hint cap
    assert not entries[1]["capped_by_hint"]
    assert [e["status"] for e in entries[3:]] == ["not_answered", "not_asked"]
    assert entries[3]["counted"] == (end_reason == "student_ended")
    assert set(scores) == ({0, 1, 2, 3} if counted == 4 else {0, 1, 2})
    assert built["version"] == 2
    assert built["scoring"]["corrections"] == {QUOTE_NOT_FOUND: 1}
    assert built["plan"]["dropped"] == {"key point count": 1}


@pytest.mark.parametrize(
    "results, wrong, status, expected",
    [
        (("covered", "covered"), [], "answered", "correct"),
        (("covered", "partly"), [], "answered", "correct"),  # 0.75 = strong_at
        (("covered", "covered"), ["x"], "answered", "partly correct"),
        (("covered", "missed"), [], "answered", "partly correct"),  # 0.5
        (("partly", "missed"), [], "answered", "incorrect"),  # 0.25
        (("partly", "missed"), ["x"], "answered", "incorrect"),
        (None, [], "skipped", "not answered"),
        (None, [], "not_answered", "not answered"),
        (None, [], "answered", None),  # unscored: no verdict
    ],
)
def test_the_verdict_comes_from_the_score_and_the_wrong_statements(
    results, wrong, status, expected
) -> None:
    raw = (
        None
        if results is None
        else question_score(marks(*results)["points"], False, 0.5)
    )
    assert report.verdict(status, raw, wrong, CFG) == expected


def test_strong_weak_missing_wrong_and_focus_next() -> None:
    qs = [
        question(0, concept="Inertia"),  # 100%
        question(1, concept="Friction"),  # 50%, a missed point and a wrong one
        question(2, concept="Momentum"),  # skipped: 0%
    ]
    rows = {0: answer(text="a"), 1: answer(text="b"), 2: answer("skipped")}
    wrong_one = {"quote": "b", "why": "No.", "correct": "Yes.",
                 "cites": [{"lecture_id": "lecA", "segment_id": 1}]}  # fmt: skip
    results = {
        0: marks("covered", "covered"),
        1: marks("missed", "covered", wrong=[wrong_one], improve=["Say more."]),
    }
    built, _ = build(qs, rows, results)
    s = built["summary"]
    assert [c["concept"] for c in s["strong"]] == ["Inertia"]
    assert [c["concept"] for c in s["weak"]] == ["Momentum"]  # 50% is not weak
    assert s["missing"] == [{"concept": "Friction", "lecture_id": "lecA",
        "title": "Newton", "topic": "First law", "score_pct": 50.0,
        "key_points": ["point 0"]}]  # fmt: skip
    assert s["wrong"] == [{"question": 1, "quote": "b", "why": "No.", "correct": "Yes.",
        "cites": [{"lecture_id": "lecA", "title": "Newton", "segment_id": 1,
                   "start_ms": 5_000}]}]  # fmt: skip
    # Lowest first: Momentum (weak, 0%), then Friction (missed a point, 50%).
    focus = s["focus_next"]
    assert [c["concept"] for c in focus] == ["Momentum", "Friction"]
    assert focus[1]["lines"] == [  # where it was taught, in recording order
        {"segment_id": 1, "start_ms": 5_000},
        {"segment_id": 0, "start_ms": 65_000},
    ]
    q1 = built["questions"][1]
    assert q1["verdict"] == "partly correct" and q1["improve"] == ["Say more."]


def test_skipped_and_dont_know_questions_are_in_focus_next_with_what_to_study():
    qs = [
        question(0, concept="Inertia"),  # answered, all covered: nothing to study
        question(1, concept="Mass"),  # skipped (the button)
        question(2, concept="Force"),  # "I don't know", a row from before buttons
        question(3, concept="Friction"),  # typed "I don't know": answered, all missed
    ]
    rows = {
        0: answer(text="a"),
        1: answer("skipped"),
        2: answer("dont_know"),
        3: answer(text="I don't know"),
    }
    results = {0: marks("covered", "covered"), 3: marks("missed", "missed")}
    built, _ = build(qs, rows, results)
    focus = {c["concept"]: c for c in built["summary"]["focus_next"]}
    assert set(focus) == {"Mass", "Force", "Friction"}
    for name in focus:
        assert focus[name]["score_pct"] == 0.0
        assert focus[name]["key_points"] == ["point 0", "point 1"]  # all of them
        assert focus[name]["lines"] == [  # where they were taught, with times
            {"segment_id": 1, "start_ms": 5_000},
            {"segment_id": 0, "start_ms": 65_000},
        ]
    assert built["questions"][2]["status"] == "skipped"  # dont_know: as skipped
    text = report_md.markdown(built, "2026-12-08T10:00:00+00:00")
    focus_md = text.split("## Focus next")[1].split("## Questions")[0]
    assert "- Mass (Newton, 0%), First law: line 1 at 0:05, line 0 at 1:05" in focus_md
    assert focus_md.count("  - point 0") == 3 and "Inertia" not in focus_md


def test_an_unscored_answer_is_shown_but_not_counted() -> None:
    built, scores = build([question(0)], {0: answer(text="a")}, {})
    assert built["summary"]["overall_pct"] is None and built["summary"]["unscored"] == 1
    assert built["questions"][0]["verdict"] is None
    assert scores == {}


@pytest.mark.parametrize("status", ["answered", "skipped"])
def test_markdown_has_every_part_and_an_ascii_filename(status) -> None:
    qs = [question(0), question(1, concept="Momentum")]
    rows = {0: answer(status, text="it resists change"), 1: answer("skipped")}
    wrong_one = {"quote": "it resists change", "why": "Too vague.",
                 "correct": "Inertia resists every change of motion.",
                 "cites": [{"lecture_id": "lecA", "segment_id": 1}]}  # fmt: skip
    results = (
        {0: marks("covered", "missed", wrong=[wrong_one], improve=["Name the law."])}
        if status == "answered"
        else {}
    )
    built, _ = build(qs, rows, results)
    text = report_md.markdown(built, "2026-12-08T10:00:00+00:00")
    assert "# Mock interview" in text and "## Questions" in text
    assert "Model answer outline (as taught):" in text
    assert "taught in: Newton lines [0]" in text
    assert "## Focus next" in text and "line 0 at 1:05" in text
    if status == "answered":
        assert "Verdict: partly correct" in text
        assert "## What was missing" in text and "## What was wrong" in text
        assert "Taught in: Newton line 1 at 0:05" in text
        assert "How to improve:" in text and "- Name the law." in text
    else:
        assert "Verdict: not answered" in text
    name = report_md.filename(
        {"id": "abcdef1234", "created_at": "2026-12-08T10:00:00+00:00"}
    )
    assert name == "interview-2026-12-08-abcdef12.md" and name.isascii()
    assert report_md._clock(3_723_000) == "1:02:03"
