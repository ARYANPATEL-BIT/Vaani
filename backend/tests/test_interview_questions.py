"""Interview questions in the study notes (questions.py, study_notes.py).

The checks are tested on `questions.check` directly, then one whole lecture
runs with a scripted model to show the end-to-end rules: no extra request, a
bad question never costs the notes, the prompt carries the concept list, and
summary.md shows the questions (and an old report without them still works).
Topology (tests/test_lecture_observe.py STRUCTURE): topic 0 is segments 0
and 1, topic 1 is 1000 and 1001.
"""

import json

from tests.lecture_fakes import (
    ScriptedAnalysisLLM,
    judgement,
    lecture_settings,
    notes,
    question,
    study,
)
from tests.test_lecture_observe import STRUCTURE, run_lecture
from vaani.lectures import questions, study_notes, summary

COVERED = {"concept": "inertia", "status": "covered"}
MISSING = {"concept": "mass", "status": "not_covered"}
LATER = {"concept": "units", "status": "planned_for_later"}
OWN = {0, 1}  # topic 0's segment ids


def check(raw, tmp_path, concepts=(COVERED, MISSING), **cfg):
    return questions.check(raw, list(concepts), OWN, lecture_settings(tmp_path, **cfg))


# --- the schema ---------------------------------------------------------------


def test_the_prompt_schema_describes_a_question_with_plain_string_fields() -> None:
    shown = study_notes.StudyNotes.model_json_schema()["properties"]["questions"]
    fields = shown["items"]["properties"]
    assert shown["type"] == "array"
    assert set(fields) == {
        "concept_idx",
        "level",
        "scope",
        "question",
        "key_points",
        "segment_ids",
    }
    # No enum: a wrong level or scope must not make the whole reply invalid.
    assert fields["level"] == {"title": "Level", "type": "string"}
    assert fields["scope"] == {"title": "Scope", "type": "string"}


def test_a_reply_with_no_or_junk_questions_still_parses() -> None:
    sections = '"sections":[{"heading":"h","points":["p"],"segment_ids":[0]}]'
    absent = study_notes.StudyNotes.model_validate_json("{" + sections + "}")
    junk = study_notes.StudyNotes.model_validate_json(
        "{" + sections + ',"questions":{"not":"a list"}}'
    )
    assert absent.questions == []
    assert junk.questions == {"not": "a list"}  # questions.check turns it into []


# --- the checks ---------------------------------------------------------------


def test_a_malformed_list_becomes_empty_and_counts_once(tmp_path) -> None:
    assert check({"not": "a list"}, tmp_path) == ([], 1)
    assert check("text", tmp_path) == ([], 1)


def test_unknown_level_or_scope_or_concept_drops_only_that_question(tmp_path) -> None:
    raw = [
        question(text="kept"),
        question(level="expert"),
        question(scope="maybe"),
        question(concept_idx=7),
        {"question": "missing every other field"},
        question(text="kept too", level="advanced", scope="beyond", ids=[]),
    ]
    kept, dropped = check(raw, tmp_path)
    assert [q["question"] for q in kept] == ["kept", "kept too"]
    assert dropped == 4


def test_a_question_is_stored_with_the_concept_name_not_the_index(tmp_path) -> None:
    kept, _ = check([question(concept_idx=0, ids=[1])], tmp_path)
    assert kept == [
        {
            "concept": "inertia",
            "level": "basic",
            "question": "What is it?",
            "key_points": ["point one", "point two"],
            "scope": "taught",
            "segment_ids": [1],
            "ai_generated": True,
        }
    ]


def test_evidence_check_drops_ungrounded_taught_questions(tmp_path) -> None:
    raw = [
        question(ids=[0, 1], text="own lines"),
        question(ids=[1000], text="another topic's line"),
        question(ids=[9999], text="a line that does not exist"),
        question(ids=[], text="no lines at all"),
    ]
    kept, dropped = check(raw, tmp_path)
    assert [q["question"] for q in kept] == ["own lines"]
    assert dropped == 3


def test_beyond_questions_cite_nothing_and_skip_the_evidence_check(tmp_path) -> None:
    kept, dropped = check([question(scope="beyond", ids=[9999])], tmp_path)
    assert (kept[0]["scope"], kept[0]["segment_ids"], dropped) == ("beyond", [], 0)


def test_concepts_not_taught_get_only_beyond_questions(tmp_path) -> None:
    raw = [question(concept_idx=1, ids=[0]), question(concept_idx=2, ids=[1])]
    kept, dropped = check(raw, tmp_path, concepts=(COVERED, MISSING, LATER))
    assert [(q["concept"], q["scope"], q["segment_ids"]) for q in kept] == [
        ("mass", "beyond", []),
        ("units", "beyond", []),
    ]
    assert dropped == 0


def test_key_points_need_at_least_two_and_are_cut_at_five(tmp_path) -> None:
    raw = [
        question(text="thin", points=["only one", "  "]),
        question(text="long", points=[f"p{i}" for i in range(7)]),
    ]
    kept, dropped = check(raw, tmp_path)
    assert [(q["question"], len(q["key_points"])) for q in kept] == [("long", 5)]
    assert dropped == 1


def test_taught_come_first_basic_to_scenario_then_beyond(tmp_path) -> None:
    raw = [
        question(text="b-basic", scope="beyond", ids=[]),
        question(text="t-scenario", level="scenario"),
        question(text="t-basic"),
        question(text="b-advanced", level="advanced", scope="beyond", ids=[]),
        question(text="t-intermediate", level="intermediate"),
    ]
    kept, _ = check(raw, tmp_path, questions_per_concept_max=10)  # one concept
    assert [q["question"] for q in kept] == [
        "t-basic",
        "t-intermediate",
        "t-scenario",
        "b-basic",
        "b-advanced",
    ]


def test_caps_per_concept_and_per_topic_keep_taught_first(tmp_path) -> None:
    beyond = [question(text=f"b{i}", scope="beyond", ids=[]) for i in range(3)]
    taught = [question(text=f"t{i}") for i in range(5)]
    kept, dropped = check(beyond + taught, tmp_path)
    # Concept 0 holds at most 4 (config), and the taught ones win.
    assert [q["question"] for q in kept] == ["t0", "t1", "t2", "t3"]
    assert dropped == 0  # capping is not a dropped finding

    many = [question(concept_idx=i % 2, scope="beyond", ids=[]) for i in range(20)]
    kept, _ = check(many, tmp_path, questions_per_concept_max=10)
    assert len(kept) == 12  # questions_per_topic_max


# --- a whole lecture ----------------------------------------------------------

REPLIES = [
    STRUCTURE,
    judgement([("inertia", "covered", [0]), ("mass", "not_covered", [])]),
    judgement([("definition", "covered", [1000])]),
    notes(),
]


def test_one_bad_question_costs_neither_the_notes_nor_the_others(tmp_path) -> None:
    def reply(messages):
        if "[0]" in messages[1].content:
            return study(
                [("Inertia", ["as said"], [0])],
                [
                    question(text="good taught", ids=[0]),
                    question(text="bad level", level="hard"),
                    question(text="good beyond", concept_idx=1, scope="beyond", ids=[]),
                ],
            )
        return study([("Definition", ["as said"], [1000])], {"broken": True})

    llm = ScriptedAnalysisLLM(REPLIES, study=reply)
    report, _ = run_lecture(tmp_path, llm, completed=[0, 1])  # beyond allowed
    first, second = report["notes"]["detailed"]
    assert [s["heading"] for s in first["sections"]] == ["Inertia"]
    assert [q["question"] for q in first["questions"]] == ["good taught", "good beyond"]
    assert [s["heading"] for s in second["sections"]] == ["Definition"]
    assert second["questions"] == []  # the malformed list, emptied
    assert report["dropped_findings"] == 2  # the bad level, the malformed list
    assert report["notes"]["unavailable"] == [] and "notes.0" not in report["errors"]
    # No retry and no extra request: one study-notes call per topic.
    assert len(llm.study_calls) == 2
    # Typed expectations: 2 + 2 x 2 topics, exactly as before questions.
    assert report["llm_calls"] == llm.total == 6


def test_the_prompt_lists_the_topics_concepts_and_the_rules(tmp_path) -> None:
    llm = ScriptedAnalysisLLM(REPLIES)
    run_lecture(tmp_path, llm, completed=[0])
    system = llm.study_calls[0][0].content
    assert "0: inertia (covered)\n1: mass (not_covered)" in system
    assert "4 per concept and 12 in all" in system
    assert "A basic question (a fact, a name, a number) may have 1" in system
    assert "needs 2 to 5" in system and "What does a DNS resolver do?" in system
    assert "Write every text value in English." in system


def test_a_lecture_from_before_v9_keeps_its_prompt_word_for_word(tmp_path) -> None:
    """completed None (no answer stored, schema before v9): the old text,
    and the old schema, with no interview list in it."""
    cfg = lecture_settings(tmp_path)
    row = {"name": "T", "scope_note": "", "completed": None}
    concepts = [{"concept": "inertia", "status": "covered"}]
    lecture = {"audience": "a", "report_language": "en"}
    system = study_notes.messages(lecture, row, [], concepts, cfg)[0].content
    assert "at most 12 in all" in system and "get ONLY beyond questions" in system
    assert "important_for_interviews" not in system
    assert "Important For Interviews" not in system


def test_a_topic_stage_2_could_not_judge_gets_notes_and_no_questions(tmp_path) -> None:
    def reply(messages):
        first = int(messages[1].content.split("]", 1)[0].lstrip("["))
        return study([("Notes", ["as said"], [first])], [question(ids=[first])])

    replies = [STRUCTURE, "{}", "{}", judgement([("definition", "covered", [1000])])]
    llm = ScriptedAnalysisLLM([*replies, notes()], study=reply)
    report, _ = run_lecture(tmp_path, llm)
    first, second = report["notes"]["detailed"]
    assert "questions: an empty list" in llm.study_calls[0][0].content
    assert first["sections"] and first["questions"] == []
    assert [q["concept"] for q in second["questions"]] == ["definition"]


# --- summary.md -----------------------------------------------------------------

LECTURE = {
    "title": "Newton's laws",
    "subject": "Physics",
    "audience": "Class 9 A",
    "scheduled_start": "2026-12-03T10:00:00+05:30",
}


def test_summary_md_shows_questions_grouped_and_an_old_report_still_works(
    tmp_path,
) -> None:
    def reply(messages):
        if "[0]" not in messages[1].content:
            return study([("Definition", ["as said"], [1000])])
        return study(
            [("Inertia", ["as said"], [0])],
            [
                question(text="Beyond one?", concept_idx=1, scope="beyond", ids=[]),
                question(text="Taught one?", points=["k1", "k2"]),
            ],
        )

    llm = ScriptedAnalysisLLM(REPLIES, study=reply)
    report, _ = run_lecture(tmp_path, llm, completed=[0, 1])
    text = summary.markdown(LECTURE, report)
    block = text.split("#### Interview questions (AI)")[1].split("### Second law")[0]
    assert block.index("**Taught in class**") < block.index("Taught one?")
    assert block.index("Taught one?") < block.index("**Beyond this class")
    assert "- inertia\n  - (basic) Taught one?\n    - k1\n    - k2" in block
    assert "- mass\n  - (basic) Beyond one?" in block

    old = json.loads(json.dumps(report))
    for topic in old["notes"]["detailed"]:
        del topic["questions"]  # a report written before LECTURE API v0.8
    old_text = summary.markdown(LECTURE, old)
    assert "Interview questions" not in old_text
    assert "#### Inertia" in old_text


# --- topic completion (LECTURE API v0.9) ----------------------------------------


def test_a_completed_topic_keeps_slots_for_beyond_questions(tmp_path) -> None:
    concepts = [{"concept": f"c{i}", "status": "covered"} for i in range(8)]
    taught = [question(concept_idx=i % 8, text=f"t{i}") for i in range(12)]
    beyond = [
        question(concept_idx=i, scope="beyond", ids=[], text=f"b{i}") for i in range(5)
    ]
    cfg = lecture_settings(tmp_path)
    kept, _ = questions.check(taught + beyond, concepts, OWN, cfg, completed=True)
    assert [q["scope"] for q in kept].count("beyond") == 4  # questions_beyond_reserved
    assert len(kept) == 12
    # Not completed: taught only, every beyond one dropped and counted.
    kept, dropped = questions.check(
        taught + beyond, concepts, OWN, cfg, completed=False
    )
    assert {q["scope"] for q in kept} == {"taught"} and dropped == 5


def test_the_interview_list_keeps_positions_caps_and_counts(tmp_path) -> None:
    cfg = lecture_settings(tmp_path, interview_concepts_max=3)
    moved = [{"concept": "units", "what_it_is": "what units is"}]
    raw = [
        {"concept": "momentum", "summary": "p = mv"},
        {"concept": "no summary"},  # malformed: dropped and counted
        {"concept": "impulse", "summary": "F dt"},
        {"concept": "over the cap", "summary": "x"},  # capped: not counted
    ]
    items, dropped = questions.interview_concepts(raw, moved, True, cfg)
    assert [i and i["concept"] for i in items] == [
        "units",
        "momentum",
        None,
        "impulse",
        None,
    ]
    assert items[0]["summary"] == "what units is" and dropped == 1
    # A topic not completed has no list: whatever the model wrote is dropped.
    assert questions.interview_concepts(raw, moved, False, cfg) == ([], 4)
    # A question naming a dropped entry by its index is dropped too.
    named = [
        COVERED,
        *[None if i is None else {**i, "status": "for_interviews"} for i in items],
    ]
    kept, lost = questions.check(
        [question(concept_idx=3, scope="beyond", ids=[])], named, OWN, cfg, True
    )
    assert kept == [] and lost == 1


def test_null_segment_ids_on_a_beyond_question_mean_none(tmp_path) -> None:
    raw = [{**question(scope="beyond", ids=[]), "segment_ids": None}]
    kept, dropped = check(raw, tmp_path)
    assert (len(kept), kept[0]["segment_ids"], dropped) == (1, [], 0)
    # A taught one with null still cites nothing: dropped by the evidence check.
    kept, dropped = check([{**question(), "segment_ids": None}], tmp_path)
    assert (kept, dropped) == ([], 1)


def test_one_key_point_is_enough_only_for_a_basic_question(tmp_path) -> None:
    one = ["newtons"]
    raw = [
        question(text="basic", points=one),
        question(text="intermediate", level="intermediate", points=one),
        question(text="scenario", level="scenario", points=one),
    ]
    cfg = lecture_settings(tmp_path)
    for completed in (True, False):
        kept, dropped = questions.check(raw, [COVERED], OWN, cfg, completed)
        assert ([q["question"] for q in kept], dropped) == (["basic"], 2)
    # A lecture from before schema v9 keeps the 2-point minimum everywhere.
    kept, dropped = questions.check(raw, [COVERED], OWN, cfg, None)
    assert (kept, dropped) == ([], 3)


def test_v9_reads_missing_segment_ids_and_odd_key_points_leniently(tmp_path) -> None:
    raw = question(scope="beyond", ids=[], points=["a", None, {"x": 1}, "b"])
    del raw["segment_ids"]  # beyond questions often leave it out
    cfg = lecture_settings(tmp_path)
    kept, dropped = questions.check([raw], [COVERED], OWN, cfg, True)
    assert (kept[0]["key_points"], kept[0]["segment_ids"], dropped) == (
        ["a", "b"],
        [],
        0,
    )
    # A lecture from before v9 checks the shape as it always did.
    kept, dropped = questions.check([raw], [COVERED], OWN, cfg, None)
    assert (kept, dropped) == ([], 1)
