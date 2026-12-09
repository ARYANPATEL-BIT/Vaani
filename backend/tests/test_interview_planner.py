"""The interview planner (vaani/interviews/sources.py, planner.py,
plan_checks.py): which lectures can be picked, which concepts are eligible,
the quotas, every drop reason, the cross-lecture and not-completed rules,
the pick and the order. No real model: replies are scripted."""

import asyncio
import json

import pytest

from tests.interview_fakes import (
    LECTURE_A,
    LECTURE_B,
    caller,
    interview_settings,
    plan_reply,
    pq,
    stored_question,
)
from vaani.interviews import plan_checks, planner, sources
from vaani.interviews.plan_checks import (
    BAD_SOURCES,
    DIFFICULTY,
    DUPLICATE,
    KEY_POINT_COUNT,
    MALFORMED,
    NO_CITE,
    NOT_TAUGHT,
    ONE_SIDED,
    OUTSIDE,
    OVER_CROSS,
    UNKNOWN,
    UNKNOWN_LABEL,
)

CFG = interview_settings()
MIXED = {"question_count": 5, "difficulty": "mixed", "answer_language": "en"}


def cat_of(*reports) -> dict:
    return planner.catalog(
        [
            {"lecture_id": f"lec{i}", "title": f"T{i}", "subject": "S", "report": r}
            for i, r in enumerate(reports, 1)
        ]
    )


def run(raw, reports=(LECTURE_A,), settings=MIXED, goal=None):
    cat = cat_of(*reports)
    goal = goal or planner.targets(cat, settings, CFG)
    return plan_checks.pick(raw, cat, goal, settings, CFG)


# --- quotas -------------------------------------------------------------------


@pytest.mark.parametrize(
    "counts, total, want",
    [
        ([10, 5], 12, [8, 4]),  # proportional
        ([1, 10], 6, [1, 5]),  # never above a lecture's own concepts
        ([2, 3], 9, [2, 3]),  # more asked than taught: all of them
        ([5, 1], 3, [3, 0]),  # tie on the fraction: more concepts first
        ([0, 4], 2, [0, 2]),
        ([3, 3, 3], 4, [2, 1, 1]),  # tie on everything: the earlier lecture
    ],
)
def test_quotas_are_proportional_to_taught_concepts(counts, total, want) -> None:
    assert sources.quotas(counts, total) == want


def test_targets_cap_the_total_and_reserve_cross_only_in_multi_mode() -> None:
    single = planner.targets(cat_of(LECTURE_A), {**MIXED, "question_count": 15}, CFG)
    # Lecture A teaches 3 concepts (Inertia, Law statement, Force equation).
    assert single == {"total": 3, "cross": 0, "quota": [3], "ask": [3]}
    multi = planner.targets(cat_of(LECTURE_A, LECTURE_B), MIXED, CFG)
    assert multi["total"] == 5 and multi["cross"] == 2
    assert sum(multi["quota"]) == 3
    assert multi["ask"] == [q + 1 for q in multi["quota"]]  # one spare each


# --- selectable and eligible --------------------------------------------------


def row(status="ready", report=LECTURE_A) -> dict:
    return {"status": status, "report_json": json.dumps(report)}


def test_selectable_names_the_reason_a_lecture_cannot_be_picked() -> None:
    old = json.loads(json.dumps(LECTURE_A))
    for topic in old["notes"]["detailed"]:
        del topic["questions"]  # analysed before LECTURE API v0.8
    nothing = json.loads(json.dumps(LECTURE_B))
    nothing["class_summary"]["topics"] = nothing["class_summary"]["topics"][1:]
    assert sources.selectable(row())[0] is None
    assert sources.selectable(row("failed"))[0] == sources.ANALYSIS_FAILED
    assert sources.selectable(row("processing"))[0] == sources.NOT_ANALYSED
    assert sources.selectable(row(report=old))[0] == sources.NEEDS_REANALYSIS
    assert sources.selectable(row(report={"version": 2}))[0] == sources.NEEDS_REANALYSIS
    failed_stage1 = {**LECTURE_A, "class_summary": None}
    assert sources.selectable(row(report=failed_stage1))[0] == sources.ANALYSIS_FAILED
    assert sources.selectable(row(report=nothing))[0] == sources.NOTHING_TAUGHT


def test_only_covered_concepts_with_lines_are_eligible() -> None:
    topics = sources.material(LECTURE_A)
    eligible = [c["name"] for t in topics for c in t["concepts"] if c["eligible"]]
    assert eligible == ["Inertia", "Law statement", "Force equation"]
    # Stored beyond questions are general knowledge: never material.
    assert [q["concept"] for q in topics[0]["questions"]] == ["Inertia"]


def test_the_prompt_lists_not_taught_concepts_and_only_useful_notes() -> None:
    cat = cat_of(LECTURE_A, LECTURE_B)
    goal = planner.targets(cat, MIXED, CFG)
    text = planner.messages(cat, goal, MIXED, CFG)[1].content
    assert "NOT TAUGHT (never ask): C3: Momentum (not_covered)" in text
    assert "C5: Units (planned_for_later)" in text
    assert "C9: Drag" in text
    # A topic with no taught concept sends no study notes at all.
    assert "SECRET-DRAG-SECTION" not in text
    assert "Force is mass times acceleration" in text


def test_each_taught_concept_shows_the_study_notes_on_its_lines() -> None:
    report = json.loads(json.dumps(LECTURE_A))
    # A second notes section in T0, on line 3: no taught concept's line.
    report["notes"]["detailed"][0]["sections"].append(
        {"heading": "Aside", "points": ["An aside"], "segment_ids": [3]}
    )
    cat = cat_of(report)
    text = planner.messages(cat, planner.targets(cat, MIXED, CFG), MIXED, CFG)[1]
    lines = text.content.splitlines()
    # C1 (lines 1, 2) and C2 (line 2) both share lines with section "Inertia".
    for concept in ("C1: Inertia [lines [1, 2]]", "C2: Law statement [lines [2]]"):
        at = lines.index(f"      {concept}")
        assert lines[at + 1 : at + 3] == [
            "        notes [lines [1, 2]]:",
            "          - A body keeps its state of motion",
        ]
    # The aside is on no taught concept's line: shown once, apart.
    assert "    Other study notes (what the teacher said):" in lines
    assert text.content.count("An aside") == 1


def test_only_an_easy_question_may_have_one_key_point() -> None:
    one = [("A body keeps its state of motion", [("L1", [1])])]
    picked = run([pq(points=one)])  # easy, C1
    assert len(picked.questions) == 1 and not picked.dropped
    assert CFG.min_outline_points_easy == 1 and CFG.min_outline_points == 2
    for level in ("medium", "hard"):
        assert run([pq(points=one, difficulty=level)]).dropped == {KEY_POINT_COUNT: 1}


# --- every drop reason --------------------------------------------------------


@pytest.mark.parametrize(
    "item, reason",
    [
        ({"question": "no other fields"}, MALFORMED),
        (pq(kind="trivia"), UNKNOWN_LABEL),
        (pq(difficulty="extreme"), UNKNOWN_LABEL),
        (pq(text="  "), MALFORMED),
        (pq(sources=[]), BAD_SOURCES),
        (pq(sources=[("L1", 0, "C1"), ("L1", 1, "C4")]), BAD_SOURCES),
        (pq(sources=[("L9", 0, "C1")]), UNKNOWN),
        (pq(sources=[("L1", 1, "C1")]), UNKNOWN),  # C1 is in topic 0
        (pq(sources=[("L1", 0, "C99")]), UNKNOWN),
        (pq(sources=[("L1", 0, "C3")]), NOT_TAUGHT),  # not_covered
        # One key point: only an easy question may have it.
        (pq(points=[("only", [("L1", [1])])], difficulty="medium"), KEY_POINT_COUNT),
        (pq(points=[("only", [("L1", [1])])], difficulty="hard"), KEY_POINT_COUNT),
        (pq(points=[]), KEY_POINT_COUNT),  # easy, none at all
        (pq(points=[(f"p{i}", [("L1", [1])]) for i in range(6)]), KEY_POINT_COUNT),
        (pq(points=[("a", [("L1", [1])]), ("b", [("L1", [])])]), NO_CITE),
        (pq(points=[("a", [("L1", [1])]), ("b", [])]), NO_CITE),
        (pq(points=[("a", [("L1", [1])]), ("b", [("L1", [1000])])]), OUTSIDE),
        (pq(points=[("a", [("L1", [1])]), ("b", [("L1", [999])])]), OUTSIDE),
        (pq(points=[("a", [("L1", [1])]), ("b", [("L2", [5])])]), OUTSIDE),
    ],
)
def test_each_bad_question_is_dropped_and_its_reason_counted(item, reason) -> None:
    picked = run([item, pq(sources=[("L1", 0, "C2")])])
    assert picked.dropped == {reason: 1}
    assert len(picked.questions) == 1  # the good one stays


def test_a_fixed_difficulty_drops_the_other_levels() -> None:
    hard = {**MIXED, "difficulty": "hard"}
    items = [pq(difficulty="easy"), pq(sources=[("L1", 0, "C2")], difficulty="hard")]
    picked = run(items, settings=hard)
    assert picked.dropped == {DIFFICULTY: 1}
    assert [q["difficulty"] for q in picked.questions] == ["hard"]


def test_a_topic_not_completed_gets_questions_on_covered_concepts_only() -> None:
    later = pq(sources=[("L1", 1, "C5")], points=[("a", [("L1", [1000])])] * 2)
    unverified = pq(sources=[("L1", 1, "C6")], points=[("a", [("L1", [1000])])] * 2)
    covered = pq(sources=[("L1", 1, "C4")], points=[("a", [("L1", [1000])])] * 2)
    picked = run([later, unverified, covered])
    assert picked.dropped == {NOT_TAUGHT: 2}
    assert [q["sources"][0]["concept"] for q in picked.questions] == ["Force equation"]


# --- cross-lecture questions ---------------------------------------------------

CROSS_POINTS = [("inertia part", [("L1", [1])]), ("friction part", [("L2", [5])])]


def cross(points=CROSS_POINTS, concepts=("C1", "C7")):
    return pq(
        sources=[("L1", 0, concepts[0]), ("L2", 0, concepts[1])],
        points=points,
        difficulty="hard",
    )


def test_a_cross_question_must_cite_both_lectures() -> None:
    one_sided = cross([("a", [("L1", [1])]), ("b", [("L1", [2])])])
    picked = run([cross(), one_sided], reports=(LECTURE_A, LECTURE_B))
    assert picked.dropped == {ONE_SIDED: 1}
    kept = picked.questions[0]
    assert [s["lecture_id"] for s in kept["sources"]] == ["lec1", "lec2"]
    cites = kept["key_points"][1]["cites"]
    assert cites == [{"lecture_id": "lec2", "segment_ids": [5]}]


def test_cross_questions_are_capped_and_absent_in_single_mode() -> None:
    third = pq(
        sources=[("L1", 1, "C4"), ("L2", 0, "C7")],
        points=[("force", [("L1", [1000])]), ("friction", [("L2", [5])])],
    )
    three = [cross(), cross(concepts=("C2", "C8")), third]
    assert run(three, reports=(LECTURE_A, LECTURE_B)).dropped == {OVER_CROSS: 1}
    single_goal = {"total": 5, "cross": 0, "quota": [3, 2], "ask": [4, 3]}
    picked = run([cross()], reports=(LECTURE_A, LECTURE_B), goal=single_goal)
    assert picked.dropped == {OVER_CROSS: 1}


# --- the pick -----------------------------------------------------------------


def test_one_question_per_concept() -> None:
    picked = run([pq(), pq(text="Another on inertia?")])
    assert picked.dropped == {DUPLICATE: 1}


def test_quotas_are_filled_first_and_spares_only_fill_empty_slots() -> None:
    goal = {"total": 2, "cross": 0, "quota": [1, 1], "ask": [2, 2]}
    a1, a2 = pq(), pq(sources=[("L1", 0, "C2")])
    b1 = pq(sources=[("L2", 0, "C7")], points=[("f", [("L2", [5])])] * 2)
    picked = run([a1, a2, b1], reports=(LECTURE_A, LECTURE_B), goal=goal)
    assert [q["sources"][0]["lecture_id"] for q in picked.questions] == ["lec1", "lec2"]
    assert picked.unused_spares == 1 and not picked.dropped
    # Lecture B's only question is bad: lecture A's spare takes the slot.
    bad_b = pq(sources=[("L2", 0, "C7")], points=[("f", [("L2", [99])])] * 2)
    picked = run([a1, a2, bad_b], reports=(LECTURE_A, LECTURE_B), goal=goal)
    assert len(picked.questions) == 2 and picked.dropped == {OUTSIDE: 1}


def test_questions_are_ordered_easy_to_hard_and_never_padded() -> None:
    items = [
        pq(difficulty="hard"),
        pq(sources=[("L1", 0, "C2")], difficulty="easy"),
        pq(
            sources=[("L1", 1, "C4")],
            difficulty="medium",
            points=[("f", [("L1", [1000])])] * 2,
        ),
    ]
    picked = run(items)
    assert [q["difficulty"] for q in picked.questions] == ["easy", "medium", "hard"]
    assert picked.notice == "only 3 questions could be grounded"


def test_a_hint_that_repeats_a_key_point_is_removed_not_the_question() -> None:
    giveaway = pq(hint="Remember: first point is the answer.")
    giveaway["key_points"][0]["text"] = "first point is the answer here"
    picked = run([giveaway])
    assert picked.questions[0]["hint"] is None and picked.hints_removed == 1


def test_stored_questions_name_their_concept_by_id_in_the_prompt() -> None:
    report = json.loads(json.dumps(LECTURE_A))
    stored = [stored_question("Law statement", [2])]
    report["notes"]["detailed"][0]["questions"] = stored
    cat = cat_of(report)
    text = planner.messages(cat, planner.targets(cat, MIXED, CFG), MIXED, CFG)[1]
    assert "(C2) What is Law statement? | lines [2]" in text.content


def test_stored_questions_come_without_their_single_key_point() -> None:
    # Shown with it, the model copied the pattern: one key point per question,
    # every question dropped (planner.py module doc, step 3).
    report = json.loads(json.dumps(LECTURE_A))
    report["notes"]["detailed"][0]["questions"] = [stored_question("Inertia", [1])]
    cat = cat_of(report)
    system, user = planner.messages(cat, planner.targets(cat, MIXED, CFG), MIXED, CFG)
    assert "Inertia point" not in user.content
    assert "2 to 5 points a good answer contains" in system.content
    assert "Several key points may cite the same line" in system.content
    assert planner.EXAMPLE in system.content
    example = json.loads(planner.EXAMPLE.split("\n", 1)[1])
    assert len(example["key_points"]) == 3  # the shape asked for, within 2 to 5
    assert plan_checks.PlannedQuestion.model_validate(example)  # the schema's shape


def test_plan_retries_once_on_an_invalid_reply_then_checks() -> None:
    model, llm = caller(["not json at all", plan_reply([pq(), {"bad": 1}])])
    cat = cat_of(LECTURE_A)
    goal = planner.targets(cat, MIXED, CFG)
    picked = asyncio.run(planner.plan(model, cat, goal, MIXED, CFG, asyncio.Event()))
    assert model.calls == 2 and len(llm.calls) == 2
    assert len(picked.questions) == 1 and picked.dropped == {MALFORMED: 1}
    # Every reply's text is kept, in order, for the debug file (jobs.py).
    assert model.replies[0] == "not json at all" and len(model.replies) == 2
