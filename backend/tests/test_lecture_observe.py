"""Vaani Observe analysis: the three model stages with scripted replies
(tests/lecture_fakes.py), and the setup fields.

Stage 1 one request or the windows by size; stage 2 one request per topic,
a failure costing only its topic; the evidence check in stages 2 and 3;
stage 3 never shown the transcript; "ai_generated" on every model object;
pacing; purpose, topic and scope-note validation. Report v3's own rules
(discovered topics, needs_more_time, scope notes, summary.md, schema v5)
are in tests/test_observe_report.py.
"""

import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from tests.lecture_fakes import (
    PLAN,
    ScriptedAnalysisLLM,
    create_lecture,
    headers,
    judgement,
    lecture_settings,
    make_app,
    notes,
    pair,
    structure,
)
from tests.test_lecture_api import upload, wait_for
from vaani.lectures import sections
from vaani.lectures import structure as stage1
from vaani.lectures.model import Cancelled, Pacer
from vaani.providers.base import RateLimitedError

# Two chunks (35 s): segments 0, 1 (chunk 0) and 1000, 1001 (chunk 1).
STRUCTURE = structure(
    {0: 0, 1: 0, 1000: 1, 1001: 1}, [pair([1000], [1001], "deferred", 1)]
)
TEXTS = ["call 1 part one", "call 1 part two", "call 2 part one", "call 2 part two"]


def run_lecture(
    tmp_path, replies, seconds=35, completed=None, **lecture
) -> tuple[dict, ScriptedAnalysisLLM]:
    # `replies`: the scripted replies, or a ready ScriptedAnalysisLLM.
    # `completed`: the topics the teacher completed, sent with finish (as
    # the upload form does); None: no answer, which times out at once.
    llm = (
        replies
        if isinstance(replies, ScriptedAnalysisLLM)
        else ScriptedAnalysisLLM(replies)
    )
    with TestClient(make_app(tmp_path, llm=llm, **lecture)) as client:
        lecture_id = create_lecture(client)
        upload(client, lecture_id, seconds=seconds)
        answer = None if completed is None else {"completed_topics": completed}
        client.post(
            f"/api/lectures/{lecture_id}/finish", headers=headers(), json=answer
        )
        body = wait_for(client, lecture_id, "ready", "failed")
    assert body["status"] == "ready", body["error"]
    return body["report"], llm


def seg(sid: int, text: str = "x" * 40) -> dict:
    return {"id": sid, "start_ms": sid * 1000, "end_ms": sid * 1000 + 900, "text": text}


# --- stage 1: one request or the windows --------------------------------------


def test_stage1_sends_one_request_under_the_limit_and_windows_over_it(
    tmp_path,
) -> None:
    # 700 segments 1 s apart: 11.7 minutes, so two 10-minute windows.
    segments = [seg(i) for i in range(700)]
    tokens = stage1.estimated_tokens(segments)  # characters / 4
    assert tokens == len("\n".join(f"[{s['id']}] {s['text']}" for s in segments)) // 4
    under = lecture_settings(tmp_path, stage1_max_tokens=tokens + 1)
    assert stage1.groups(segments, under) == [segments]
    over = lecture_settings(tmp_path, stage1_max_tokens=tokens)  # not under
    assert len(stage1.groups(segments, over)) == 2


# --- stage 2: per topic --------------------------------------------------------


def test_a_failed_topic_costs_only_that_topic(tmp_path) -> None:
    # Topic 0's reply is invalid twice; topic 1 and the notes still work.
    replies = [
        STRUCTURE,
        "{}",
        "{}",
        judgement(verdicts=[([1000], "deferred")]),
        notes(),
    ]
    report, llm = run_lecture(tmp_path, replies)
    summary = report["class_summary"]
    assert summary["assessment_unavailable"] == ["First law"]
    assert [t["name"] for t in summary["topics"]] == ["Second law"]
    assert "invalid twice" in report["errors"]["assessment.0"]
    assert set(report["errors"]) == {"assessment.0"}
    assert report["educator_feedback"]["overall"] is not None
    # Topic 0's notes still come: they need no judgement.
    assert [t["topic"] for t in report["notes"]["detailed"]] == [
        "First law",
        "Second law",
    ]
    # structure, 2 judges + 1 retry, 2 study notes, stage 3
    assert llm.total == report["llm_calls"] == 7


def test_a_failed_request_is_not_resent_and_fails_only_its_topic(tmp_path) -> None:
    """A failed request is never resent by ModelCaller (the chain already
    waited and failed over, or the error is ours): topic 0's assessment
    fails, topic 1 and the rest of the report are unaffected."""

    class FlakyLLM(ScriptedAnalysisLLM):
        async def stream(self, messages, cancel, json_schema=None):
            if len(self.calls) == 1 and "ONE topic of a recorded session" in (
                messages[0].content
            ):  # topic 0's judge request
                self.calls.append(list(messages))
                raise RateLimitedError("429")
            async for chunk in super().stream(messages, cancel, json_schema):
                yield chunk

    # Replies by request number: structure, (topic 0 fails), topic 1, stage 3.
    llm = FlakyLLM([STRUCTURE, "", judgement(), notes()])
    with TestClient(make_app(tmp_path, llm=llm)) as client:
        lecture_id = create_lecture(client)
        upload(client, lecture_id, seconds=35)
        client.post(f"/api/lectures/{lecture_id}/finish", headers=headers())
        report = wait_for(client, lecture_id, "ready", "failed")["report"]
    assert list(report["errors"]) == ["assessment.0"]
    assert len(report["class_summary"]["topics"]) == 1
    assert report["class_summary"]["assessment_unavailable"] == ["First law"]
    # structure, judge 0 (failed, not resent), judge 1, stage 3, 2 study notes
    assert report["llm_calls"] == 6


def test_a_topic_with_no_segments_gets_no_request(tmp_path) -> None:
    only_first = structure({0: 0, 1: 0, 1000: -1, 1001: -1})
    report, llm = run_lecture(tmp_path, [only_first, judgement(), notes()])
    summary = report["class_summary"]
    assert summary["topics_not_found"] == ["Second law"]
    assert [t["name"] for t in summary["topics"]] == ["First law"]
    assert len(llm.calls) == 3  # structure, ONE topic, stage 3
    assert len(llm.study_calls) == 1  # and ONE topic's study notes


def test_the_judge_sees_only_its_topic_and_the_audience(tmp_path) -> None:
    replies = [STRUCTURE, judgement(), judgement(), notes()]
    _, llm = run_lecture(tmp_path, replies)
    system, user = llm.calls[2]  # topic 1's request
    assert "Audience: Class 9 A" in system.content
    assert PLAN["expectations"] in system.content
    assert "question [1000], answer [1001], outcome deferred" in system.content
    # The other topics are named, so they are not listed as its concepts.
    assert "Other topics of this session, judged separately: First law." in (
        system.content
    )
    assert "Today's scope, as the teacher planned it: only the definition today" in (
        system.content
    )
    assert user.content == "[1000] call 2 part one\n[1001] call 2 part two"


# --- evidence, stage 3 and the ai_generated tag ---------------------------------


def test_claims_citing_unknown_segments_are_dropped_or_unverified(
    tmp_path,
) -> None:
    replies = [
        STRUCTURE,
        # Topic 0: segment 1000 belongs to topic 1; a covered concept with no
        # ids at all. Both keep their names, marked unverified.
        judgement(
            [
                ("ok", "covered", [0]),
                ("wrong topic", "covered", [1000]),
                ("no ids", "covered", []),
            ]
        ),
        # A verdict on a question stage 1 never found: dropped.
        judgement(verdicts=[([1000], "deferred"), ([7], "correct")]),
        notes(),
    ]
    report, _ = run_lecture(tmp_path, replies)
    summary = report["class_summary"]
    concepts = summary["topics"][0]["concepts"]
    assert [(c["concept"], c["status"], c["segment_ids"]) for c in concepts] == [
        ("ok", "covered", [0]),
        ("wrong topic", "unverified", []),
        ("no ids", "unverified", []),
    ]
    assert [q["verdict"] for q in summary["qa"]] == ["deferred"]
    assert report["dropped_findings"] == 1  # the verdict
    assert report["unverified_concepts"] == 2


def test_stage3_never_sees_the_transcript(tmp_path) -> None:
    replies = [STRUCTURE, judgement(), judgement(), notes()]
    _, llm = run_lecture(tmp_path, replies)
    sent = " ".join(m.content for m in llm.calls[3])  # the notes request
    assert "qa_pairs" in sent and "Second law" in sent
    for text in TEXTS:
        assert text not in sent
    # ...while stage 1 did see it.
    assert all(text in llm.calls[0][-1].content for text in TEXTS)


def test_every_model_object_is_tagged_ai_generated(tmp_path) -> None:
    replies = [
        STRUCTURE,
        judgement([("p", "covered", [0]), ("q", "not_covered", [])]),
        judgement(verdicts=[([1000], "partly_correct")]),
        notes(),
    ]
    report, _ = run_lecture(tmp_path, replies)
    summary, feedback = report["class_summary"], report["educator_feedback"]
    # The transcript's words: not the model's.
    copied = summary["qa"] + feedback["deferred_questions"]
    assert copied and all(q["ai_generated"] is False for q in copied)
    model = [
        *summary["topics"],
        *(c for t in summary["topics"] for c in t["concepts"]),
        *report["notes"]["detailed"],
        *(s for t in report["notes"]["detailed"] for s in t["sections"]),
        *report["notes"]["not_taught"]["not_covered"],
        *feedback["needs_more_time"],
        *feedback["answers_to_improve"],
        *feedback["improvement_tips"],
        feedback["overall"],
    ]
    assert len(model) >= 11
    assert all(o["ai_generated"] is True for o in model)


def test_the_qa_list_is_the_transcript_and_survives_a_failed_stage3(
    tmp_path,
) -> None:
    replies = [STRUCTURE, judgement(), judgement(verdicts=[([1000], "deferred")])]
    replies += ["{}", "{}"]  # stage 3 invalid twice
    report, llm = run_lecture(tmp_path, replies)
    assert "invalid twice" in report["errors"]["notes"]
    summary = report["class_summary"]
    assert report["educator_feedback"]["overall"] is None
    assert len(report["notes"]["detailed"]) == 2  # the notes do not need stage 3
    assert summary["qa"][0]["answer"] == "call 2 part two"
    assert summary["qa"][0]["verdict"] == "deferred"
    # Stage 3 is not asked for answers at all.
    assert "answer_summary" not in llm.calls[3][0].content


def test_a_long_answer_is_cut_at_a_word_with_an_ellipsis() -> None:
    assert sections.excerpt("  short answer ", 300) == "short answer"
    said = "word " * 100  # 500 characters
    cut = sections.excerpt(said, 300)
    assert cut.endswith("word...") and len(cut) <= 303
    assert sections.excerpt("a" * 400, 300) == "a" * 300 + "..."  # no space


# --- pacing ----------------------------------------------------------------------


def test_requests_are_paced_and_a_wait_can_be_cancelled() -> None:
    async def main() -> tuple[float, bool]:
        pacer = Pacer(0.2)
        cancel = asyncio.Event()
        began = time.monotonic()
        await pacer.wait(cancel)  # the first slot is now
        await pacer.wait(cancel)  # the next one 0.2 s later
        waited = time.monotonic() - began
        waiting = asyncio.create_task(pacer.wait(cancel))
        await asyncio.sleep(0.01)
        cancel.set()
        try:
            await waiting
        except Cancelled:
            return waited, True
        return waited, False

    waited, cancelled = asyncio.run(main())
    assert 0.18 <= waited < 0.5
    assert cancelled


# --- setup fields ------------------------------------------------------------------


@pytest.mark.parametrize(
    "change, code",
    [
        ({"purpose": "caregiving"}, None),  # not yet: FastAPI's own 422
        ({"purpose": None}, None),
        ({"topics": []}, None),
        ({"topics": [{"name": "t", "scope_note": 3}]}, None),
        ({"expectations": "x" * 1001}, "LECTURE_BAD_PLAN"),
        ({"topics": [{"name": f"t{i}"} for i in range(13)]}, "LECTURE_BAD_PLAN"),
        ({"topics": [{"name": "t", "scope_note": "x" * 301}]}, "LECTURE_BAD_PLAN"),
    ],
)
def test_the_setup_is_validated(tmp_path, change, code) -> None:
    plan = {k: v for k, v in {**PLAN, **change}.items() if v is not None}
    with TestClient(make_app(tmp_path)) as client:
        response = client.post("/api/lectures", json=plan, headers=headers())
    assert response.status_code == 422
    assert response.json().get("code") == code


def test_twelve_topics_and_the_longest_texts_are_accepted(tmp_path) -> None:
    plan = {
        **PLAN,
        "expectations": "x" * 1000,
        "topics": [{"name": f"t{i}", "scope_note": "y" * 300} for i in range(12)],
    }
    with TestClient(make_app(tmp_path)) as client:
        response = client.post("/api/lectures", json=plan, headers=headers())
        assert response.status_code == 201
        body = client.get(
            f"/api/lectures/{response.json()['id']}", headers=headers()
        ).json()
    assert body["topics"][0] == {
        "idx": 0,
        "name": "t0",
        "scope_note": "y" * 300,
        "completed": None,  # not answered yet: still recording
    }
