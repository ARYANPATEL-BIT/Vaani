"""Broken JSON from the analysis model (pre-demo fix, items 3 and 4).

* the hand-written JSON-mode schemas (vaani/lectures/json_schemas.py)
  match their pydantic shapes: same fields, required fields, types,
  allowed values and list sizes (a drift test);
* model._parse reads the reply's FIRST JSON value and ignores what
  follows, still validating it in full;
* stage 2 checks improvement tips one by one: a bad tip is dropped and
  counted, and the topic keeps its concepts;
* the analysis sends the schema of each stage that has one.
"""

import asyncio
import json

import pytest

from tests.lecture_fakes import ScriptedAnalysisLLM, judgement, notes
from tests.test_lecture_observe import STRUCTURE, run_lecture
from vaani.lectures import json_schemas
from vaani.lectures.judge import TopicJudgement
from vaani.lectures.model import ModelCaller, Pacer, StepFailed
from vaani.lectures.notes import Notes
from vaani.lectures.study_notes import StudyNotes, StudyNotesCompletion
from vaani.providers.base import Message

# --- the schemas match their shapes ---------------------------------------------


def skeleton(node: dict, defs: dict) -> dict:
    """What must agree between two schemas of one shape, with pydantic's
    "$ref"s followed: type, allowed values, list sizes, and per object its
    fields and which are required."""
    if "$ref" in node:
        node = defs[node["$ref"].rsplit("/", 1)[-1]]
    out = {k: node[k] for k in ("type", "minItems", "maxItems") if k in node}
    if "enum" in node:
        out["enum"] = sorted(node["enum"])
    if node.get("type") == "object":
        props = node.get("properties", {})
        out["properties"] = {k: skeleton(v, defs) for k, v in props.items()}
        out["required"] = sorted(node.get("required", []))
    if node.get("type") == "array":
        out["items"] = skeleton(node.get("items", {}), defs)
    return out


def no_refs(schema: object) -> bool:
    text = json.dumps(schema)
    return "$ref" not in text and "$defs" not in text


@pytest.mark.parametrize(
    ("shape", "schema"),
    [
        (TopicJudgement, json_schemas.TOPIC_JUDGEMENT),
        (StudyNotes, json_schemas.STUDY_NOTES),
        (StudyNotesCompletion, json_schemas.STUDY_NOTES_COMPLETION),
        (Notes, json_schemas.NOTES),
    ],
)
def test_each_hand_written_schema_matches_its_pydantic_shape(shape, schema) -> None:
    pydantic_schema = shape.model_json_schema()
    defs = pydantic_schema.get("$defs", {})
    assert skeleton(schema, {}) == skeleton(pydantic_schema, defs)
    assert no_refs(schema)  # Gemini gets a flat schema


# --- the first JSON value, validated in full --------------------------------------


NOTES_JSON = notes()  # a valid stage 3 reply


def ask(replies: list[str]):
    """One ModelCaller.ask for stage 3's shape, on scripted replies."""
    llm = ScriptedAnalysisLLM(replies)
    caller = ModelCaller(llm, Pacer(0), [])
    message = [Message("user", "notes please")]
    answer = asyncio.run(caller.ask(message, Notes, asyncio.Event()))
    return answer, llm


@pytest.mark.parametrize(
    "reply",
    [
        NOTES_JSON + "\n" + NOTES_JSON,  # the object twice ("trailing characters")
        "```json\n" + NOTES_JSON + "\n```",  # a fence around it
        "Here are the notes:\n" + NOTES_JSON + "\nHope this helps.",
    ],
)
def test_text_after_the_first_json_value_is_ignored(reply) -> None:
    answer, llm = ask([reply])
    assert answer.strengths == ["clear start", "good pace"]
    assert len(llm.calls) == 1  # no retry was needed


def test_a_cut_off_reply_is_retried_with_where_it_broke_but_not_its_text() -> None:
    cut = NOTES_JSON[:30]  # stopped mid-way, as a dropped stream does
    answer, llm = ask([cut, NOTES_JSON])
    assert answer.top_improvements == ["add an example"]
    retry_note = llm.calls[1][-1].content
    assert "invalid JSON" in retry_note and "at character" in retry_note
    assert cut not in retry_note  # the reply's text is never echoed


def test_the_first_value_is_still_validated_in_full() -> None:
    one_strength = json.dumps({"strengths": ["only one"], "top_improvements": []})
    with pytest.raises(StepFailed, match="invalid twice: strengths"):
        ask([one_strength, one_strength])


def test_a_reply_with_no_object_is_invalid() -> None:
    with pytest.raises(StepFailed, match="no JSON object"):
        ask(["I cannot help with that.", "Still no."])


# --- stage 2: improvement tips one by one -----------------------------------------


def judged(tmp_path, tips) -> dict:
    """A whole analysis (two topics) whose topic 0 judgement has `tips`."""
    replies = [
        STRUCTURE,
        judgement(concepts=[("inertia", "not_covered", [])], tips=tips),
        judgement(verdicts=[([1000], "deferred")]),
        notes(),
    ]
    report, _ = run_lecture(tmp_path, replies)
    return report


def test_bad_tips_are_dropped_and_counted_and_the_concepts_stay(tmp_path) -> None:
    clean = judged(tmp_path / "clean", ["good tip"])
    bad = judged(
        tmp_path / "bad", [{"tip": "an object"}, "good tip", 5, "  ", "b", "c", "d"]
    )
    topic = bad["class_summary"]["topics"][0]
    assert topic["name"] == "First law"
    assert [c["concept"] for c in topic["concepts"]] == ["inertia"]  # kept
    assert "assessment.0" not in bad["errors"]
    tips = [t["tip"] for t in bad["educator_feedback"]["improvement_tips"]]
    assert "good tip" in tips and "b" in tips and "c" in tips and "d" not in tips
    # Dropped: the object, the number, the blank one and "d" (a 4th tip).
    assert bad["dropped_findings"] - clean["dropped_findings"] == 4


# --- the schemas are sent -----------------------------------------------------------


def test_the_analysis_sends_each_stages_schema(tmp_path) -> None:
    llm = ScriptedAnalysisLLM(
        [STRUCTURE, judgement(), judgement(verdicts=[([1000], "deferred")]), notes()]
    )
    run_lecture(tmp_path, llm)
    sent = [json.dumps(s, sort_keys=True) if s else None for s in llm.schemas]
    expect = {
        None: 1,  # stage 1 (structure): no JSON mode
        json.dumps(json_schemas.TOPIC_JUDGEMENT, sort_keys=True): 2,
        json.dumps(json_schemas.STUDY_NOTES_COMPLETION, sort_keys=True): 2,
        json.dumps(json_schemas.NOTES, sort_keys=True): 1,
    }
    assert {k: sent.count(k) for k in expect} == expect
    assert len(sent) == sum(expect.values())
