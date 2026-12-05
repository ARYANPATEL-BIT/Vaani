"""Detailed study notes (study_notes.py), with a scripted model.

Each topic's request carries ONLY that topic's lines; a section citing a
segment outside them is dropped and counted; a topic whose request fails
twice costs only its own notes; "Not taught in this lecture" splits stage
2's not_covered concepts (with their "what it is" line) from the planned for
later ones. Two segments a chunk (tests/lecture_fakes.py): topic 0 is
segments 0 and 1, topic 1 is 1000 and 1001 (STRUCTURE).
"""

from tests.lecture_fakes import ScriptedAnalysisLLM, judgement, notes, study
from tests.test_lecture_observe import STRUCTURE, run_lecture
from vaani.lectures import study_notes


def run(tmp_path, study_reply, replies=None):
    replies = replies or [STRUCTURE, judgement(), judgement(), notes()]
    llm = ScriptedAnalysisLLM(replies, study=study_reply)
    report, _ = run_lecture(tmp_path, llm)
    return report, llm


def test_each_topic_is_sent_only_its_own_lines(tmp_path) -> None:
    def reply(messages):
        first = messages[1].content.split("]", 1)[0].lstrip("[")
        return study([("Definition", ["as said"], [int(first)])])

    report, llm = run(tmp_path, reply)
    users = [call[1].content for call in llm.study_calls]
    assert users == [
        "[0] call 1 part one\n[1] call 1 part two",
        "[1000] call 2 part one\n[1001] call 2 part two",
    ]
    system = llm.study_calls[1][0].content
    assert "Topic: Second law. Today's scope: only the definition today." in system
    assert "write ONLY what the teacher said" in system
    assert "[unclear in recording]" in system
    detailed = report["notes"]["detailed"]
    assert [(t["topic"], t["sections"][0]["segment_ids"]) for t in detailed] == [
        ("First law", [0]),
        ("Second law", [1000]),
    ]
    assert all(t["ai_generated"] and t["sections"][0]["ai_generated"] for t in detailed)


def test_sections_citing_other_or_unknown_segments_are_dropped(tmp_path) -> None:
    def reply(messages):
        return study(
            [
                ("Kept", ["a point"], [0]),
                ("Another topic's line", ["x"], [1000]),  # topic 1's segment
                ("Made up", ["y"], [9999]),
                ("No ids", ["z"], []),
            ]
            if "[0]" in messages[1].content
            else [("Kept", ["b"], [1001])]
        )

    report, _ = run(tmp_path, reply)
    first, second = report["notes"]["detailed"]
    assert [s["heading"] for s in first["sections"]] == ["Kept"]
    assert [s["heading"] for s in second["sections"]] == ["Kept"]
    assert report["dropped_findings"] == 3


def test_a_failed_topic_costs_only_its_own_notes(tmp_path) -> None:
    def reply(messages):
        return "{}" if "[0]" in messages[1].content else study([("K", ["p"], [1000])])

    report, llm = run(tmp_path, reply)
    assert report["notes"]["unavailable"] == ["First law"]
    assert [t["topic"] for t in report["notes"]["detailed"]] == ["Second law"]
    assert "invalid twice" in report["errors"]["notes.0"]
    assert len(llm.study_calls) == 3  # topic 0 twice (one retry), topic 1 once
    assert report["educator_feedback"]["overall"] is not None


def test_not_taught_splits_missing_from_planned_for_later(tmp_path) -> None:
    replies = [
        STRUCTURE,
        judgement([("inertia", "covered", [0]), ("mass", "not_covered", [])]),
        judgement(
            [("units", "not_covered", []), ("worked example", "planned_for_later", [])]
        ),
        notes(),
    ]
    report, _ = run(tmp_path, None, replies)
    taught = report["notes"]["not_taught"]
    assert [
        (c["topic"], c["concept"], c["what_it_is"]) for c in taught["not_covered"]
    ] == [
        ("First law", "mass", "what mass is"),
        ("Second law", "units", "what units is"),
    ]
    assert [(c["topic"], c["concept"]) for c in taught["planned_for_later"]] == [
        ("Second law", "worked example")
    ]
    assert all(c["ai_generated"] for c in taught["not_covered"])
    # Covered concepts are never listed as not taught.
    assert "inertia" not in str(taught)


def test_not_taught_is_built_in_code_from_stage_2() -> None:
    concept = {
        "concept": "c",
        "status": "covered",
        "segment_ids": [1],
        "what_it_is": "w",
    }
    assessment = {"topics": [{"idx": 0, "name": "T", "concepts": [concept]}]}
    assert study_notes.not_taught(assessment) == {
        "not_covered": [],
        "planned_for_later": [],
    }
