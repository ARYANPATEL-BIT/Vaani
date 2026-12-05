"""Vaani Observe analysis (feat/observe-analysis): the three model stages
with scripted replies (tests/lecture_fakes.py), the setup fields, and the
schema v4 migration.

Stage 1 one request or the windows by size; stage 2 one request per topic,
a failure costing only its topic; the mismatch computed in code; the
evidence check in stages 2 and 3; stage 3 never shown the transcript;
"ai_generated" on every model object; pacing; purpose validation.
"""

import asyncio
import sqlite3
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
from vaani.db import MIGRATIONS, open_db
from vaani.lectures import judge
from vaani.lectures import notes as notes_stage
from vaani.lectures import structure as stage1
from vaani.lectures.model import Cancelled, Pacer
from vaani.providers.base import RateLimitedError, TextChunk

# Two chunks (35 s): segments 0, 1 (chunk 0) and 1000, 1001 (chunk 1).
STRUCTURE = structure(
    {0: 0, 1: 0, 1000: 1, 1001: 1}, [pair([1000], [1001], "deferred", 1)]
)
TEXTS = ["call 1 part one", "call 1 part two", "call 2 part one", "call 2 part two"]


def run_lecture(tmp_path, replies, **lecture) -> tuple[dict, ScriptedAnalysisLLM]:
    llm = ScriptedAnalysisLLM(replies)
    with TestClient(make_app(tmp_path, llm=llm, **lecture)) as client:
        lecture_id = create_lecture(client)
        upload(client, lecture_id, seconds=35)
        client.post(f"/api/lectures/{lecture_id}/finish", headers=headers())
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
    ai = report["ai_assessment"]
    assert ai["assessment_unavailable"] == ["First law"]
    assert [t["name"] for t in ai["topics"]] == ["Second law"]
    assert "invalid twice" in report["errors"]["assessment.0"]
    assert set(report["errors"]) == {"assessment.0"}
    assert report["notes"] is not None and ai["overall"] is not None
    assert len(llm.calls) == report["llm_calls"] == 5  # 2 + 2 topics + 1 retry


def test_a_failed_request_is_retried_once(tmp_path) -> None:
    class FlakyLLM(ScriptedAnalysisLLM):
        async def stream(self, messages, cancel):
            self.calls.append(list(messages))
            if len(self.calls) == 2:  # topic 0's first request
                raise RateLimitedError("429")
            yield TextChunk(self.replies[min(len(self.calls), len(self.replies)) - 1])

    llm = FlakyLLM([STRUCTURE, "", judgement(), judgement(), notes()])
    with TestClient(make_app(tmp_path, llm=llm)) as client:
        lecture_id = create_lecture(client)
        upload(client, lecture_id, seconds=35)
        client.post(f"/api/lectures/{lecture_id}/finish", headers=headers())
        report = wait_for(client, lecture_id, "ready", "failed")["report"]
    assert report["errors"] == {}
    assert len(report["ai_assessment"]["topics"]) == 2
    assert report["llm_calls"] == 5


def test_a_topic_with_no_segments_gets_no_request(tmp_path) -> None:
    only_first = structure({0: 0, 1: 0, 1000: -1, 1001: -1})
    report, llm = run_lecture(tmp_path, [only_first, judgement(), notes()])
    ai = report["ai_assessment"]
    assert ai["not_found_in_recording"] == ["Second law"]
    assert [t["name"] for t in ai["topics"]] == ["First law"]
    assert len(llm.calls) == 3  # structure, ONE topic, notes


def test_the_judge_sees_only_its_topic_and_the_audience(tmp_path) -> None:
    replies = [STRUCTURE, judgement(), judgement(), notes()]
    _, llm = run_lecture(tmp_path, replies)
    system, user = llm.calls[2]  # topic 1's request
    assert "Audience: Class 9 A" in system.content
    assert PLAN["expectations"] in system.content
    assert "question [1000], answer [1001], outcome deferred" in system.content
    assert user.content == "[1000] call 2 part one\n[1001] call 2 part two"


def test_the_mismatch_is_computed_in_code() -> None:
    # 0.5: flagged under half or over one and a half times the suggestion.
    assert judge.mismatch(4.9, 10, 0.5) == "too_short"
    assert judge.mismatch(5.0, 10, 0.5) is None
    assert judge.mismatch(15.0, 10, 0.5) is None
    assert judge.mismatch(15.1, 10, 0.5) == "too_long"


def test_the_report_flags_time_against_the_suggested_minutes(tmp_path) -> None:
    # Topic 0 has 7 s of speech (0.1 min). Suggested 1 min: too short.
    # Suggested 0.1 min: matches. The model never says which.
    replies = [STRUCTURE, judgement(suggested=1.0), judgement(suggested=0.1), notes()]
    report, _ = run_lecture(tmp_path, replies)
    topics = report["ai_assessment"]["topics"]
    assert [(t["actual_minutes"], t["time_mismatch"]) for t in topics] == [
        (0.1, "too_short"),
        (0.1, None),
    ]


# --- evidence, stage 3 and the ai_generated tag ---------------------------------


def test_claims_citing_unknown_segments_are_dropped(tmp_path) -> None:
    replies = [
        STRUCTURE,
        # Topic 0: segment 1000 belongs to topic 1; a point with no ids at all.
        judgement(points=[("ok", [0]), ("wrong topic", [1000]), ("no ids", [])]),
        # A verdict on a question stage 1 never found.
        judgement(verdicts=[([1000], "deferred"), ([7], "correct")]),
        # Key points citing a segment that does not exist, or no topic.
        notes([(0, "ok", [0]), (0, "made up", [9999]), (5, "no topic", [0])]),
    ]
    report, _ = run_lecture(tmp_path, replies)
    ai = report["ai_assessment"]
    assert [p["point"] for p in ai["topics"][0]["covered_points"]] == ["ok"]
    assert [v["question_segment_ids"] for v in ai["qa_verdicts"]] == [[1000]]
    assert [p["point"] for p in report["notes"]["key_points"]] == ["ok"]
    assert report["dropped_findings"] == 5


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
        judgement(points=[("p", [0])]),
        judgement(verdicts=[([1000], "deferred")]),
        notes([(0, "k", [0])]),
    ]
    report, _ = run_lecture(tmp_path, replies)
    qa = report["notes"]["qa"]
    assert qa and all(q["ai_generated"] is False for q in qa)  # transcript

    def objects(value):
        if isinstance(value, dict):
            yield value
            for v in value.values():
                yield from objects(v)
        elif isinstance(value, list):
            for v in value:
                yield from objects(v)

    found = list(objects([report["ai_assessment"], report["notes"]["key_points"]]))
    tagged = [o for o in found if o is not report["ai_assessment"]]
    assert len(tagged) >= 5
    assert all(o["ai_generated"] is True for o in tagged)


def test_the_qa_list_is_the_transcript_and_survives_a_failed_stage3(
    tmp_path,
) -> None:
    replies = [STRUCTURE, judgement(), judgement(verdicts=[([1000], "deferred")])]
    replies += ["{}", "{}"]  # stage 3 invalid twice
    report, llm = run_lecture(tmp_path, replies)
    assert "invalid twice" in report["errors"]["notes"]
    assert report["notes"]["key_points"] is None
    assert report["ai_assessment"]["overall"] is None
    assert report["notes"]["qa"][0]["answer"] == "call 2 part two"
    assert report["notes"]["qa"][0]["verdict"] == "deferred"
    # Stage 3 is no longer asked for answers at all.
    assert "answer_summary" not in llm.calls[3][0].content


def test_a_long_answer_is_cut_at_a_word_with_an_ellipsis() -> None:
    assert notes_stage.excerpt("  short answer ", 300) == "short answer"
    said = "word " * 100  # 500 characters
    cut = notes_stage.excerpt(said, 300)
    assert cut.endswith("word...") and len(cut) <= 303
    assert notes_stage.excerpt("a" * 400, 300) == "a" * 300 + "..."  # no space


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


# --- setup fields and schema v4 ----------------------------------------------------


@pytest.mark.parametrize(
    "change, code",
    [
        ({"purpose": "caregiving"}, None),  # not yet: FastAPI's own 422
        ({"purpose": None}, None),
        ({"expectations": ""}, None),
        ({"expectations": "x" * 1001}, "LECTURE_BAD_PLAN"),
        (
            {"topics": [{"name": f"t{i}", "planned_minutes": 1} for i in range(13)]},
            "LECTURE_BAD_PLAN",
        ),
    ],
)
def test_the_setup_is_validated(tmp_path, change, code) -> None:
    plan = {k: v for k, v in {**PLAN, **change}.items() if v is not None}
    with TestClient(make_app(tmp_path)) as client:
        response = client.post("/api/lectures", json=plan, headers=headers())
    assert response.status_code == 422
    assert response.json().get("code") == code


def test_twelve_topics_and_1000_characters_are_accepted(tmp_path) -> None:
    plan = {
        **PLAN,
        "expectations": "x" * 1000,
        "topics": [{"name": f"t{i}", "planned_minutes": 1} for i in range(12)],
    }
    with TestClient(make_app(tmp_path)) as client:
        response = client.post("/api/lectures", json=plan, headers=headers())
    assert response.status_code == 201


def test_a_v3_file_is_migrated_to_v4_and_old_lectures_get_defaults(tmp_path) -> None:
    path = tmp_path / "v.db"
    conn = sqlite3.connect(path)
    for version in (1, 2, 3):  # a database as feat/lecture-quality left it
        conn.executescript(MIGRATIONS[version].read_text(encoding="utf-8"))
    conn.execute(
        "INSERT INTO lectures (id, owner_email, title, subject, audience, "
        "scheduled_start, scheduled_end, status, created_at) VALUES "
        "('l1', 'o', 't', 's', 'a', 'x', 'y', 'ready', 'z')"
    )
    conn.commit()
    conn.close()
    conn = open_db(str(path))
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 4
    assert conn.execute("SELECT purpose, expectations FROM lectures").fetchall() == [
        ("classroom", "")
    ]
    conn.close()
