"""Report v3 (LECTURE API v0.4): the rules the report's readers rely on.

Discovered topics (named by stage 1, kept at 1 minute of speech or more, one
number across windows); needs_more_time set in code, only for a not_covered
concept; planned_for_later only with a scope note; summary.md built in code
from the report; schema v4 -> v5. Scripted replies from tests/lecture_fakes.py.
"""

import asyncio
import sqlite3

from fastapi.testclient import TestClient

from tests.lecture_fakes import (
    OTHER,
    ScriptedAnalysisLLM,
    create_lecture,
    headers,
    judgement,
    lecture_settings,
    make_app,
    notes,
    structure,
)
from tests.test_lecture_api import upload, wait_for
from tests.test_lecture_observe import STRUCTURE, run_lecture
from vaani.db import MIGRATIONS, open_db
from vaani.lectures import structure as stage1
from vaani.lectures.model import ModelCaller, Pacer

PLANNED = [{"idx": 0, "name": "First law", "scope_note": ""}]


def seg(sid: int, start_s: float, end_s: float) -> dict:
    return {"id": sid, "start_ms": int(start_s * 1000), "end_ms": int(end_s * 1000)}


def run_stage1(tmp_path, replies: list[str], segments: list[dict], **cfg):
    for s in segments:
        s["text"] = f"line {s['id']}"
    caller = ModelCaller(ScriptedAnalysisLLM(replies), Pacer(0.0), [])
    settings = lecture_settings(tmp_path, **cfg)
    return asyncio.run(
        stage1.run(caller, PLANNED, segments, [], settings, asyncio.Event())
    )


# --- discovered topics ---


def test_a_discovered_topic_needs_a_minute_of_speech(tmp_path) -> None:
    # Planned topic 0; new topics 1 (Friction, 60 s) and 2 (Weather, 50 s).
    segments = [
        seg(0, 0, 30),
        seg(1, 30, 60),
        seg(2, 60, 90),
        seg(3, 90, 120),
        seg(4, 120, 170),
    ]
    reply = structure(
        {0: 0, 1: 0, 2: 1, 3: 1, 4: 2},
        [
            {
                "question_segment_ids": [4],
                "answer_segment_ids": [],
                "outcome": "no_answer",
                "topic_idx": 2,
            }
        ],  # fmt: skip
        new_topics=["Friction", "Weather"],
    )
    found = run_stage1(tmp_path, [reply], segments)
    assert found.discovered == ["Friction"]
    # Weather's 50 s stay off topic, and so does the question about it.
    assert found.labels == {0: 0, 1: 0, 2: 1, 3: 1, 4: -1}
    assert found.questions[0]["topic_idx"] == -1
    assert found.dropped == 0


def test_windows_share_one_number_per_discovered_topic(tmp_path) -> None:
    # Window 0 (0-10 min) and window 1 (10-20 min): stage1_max_tokens = 1.
    segments = [seg(0, 0, 40), seg(1, 40, 80), seg(2, 600, 640), seg(3, 640, 690)]
    segments.append(seg(4, 700, 760))
    w0 = structure({0: 1, 1: 1}, new_topics=["Friction"])
    # Window 1 numbers its own list: 1 Weather, 2 "friction " (the same
    # topic, renamed by case and space), 3 a planned topic named again.
    w1 = structure({2: 2, 3: 1, 4: 3}, new_topics=["Weather", "friction ", "FIRST LAW"])
    found = run_stage1(tmp_path, [w0, w1], segments, stage1_max_tokens=1)
    assert found.requests == 2
    # Friction: 40 + 40 + 40 s, kept. Weather: 50 s, back to off topic.
    assert found.discovered == ["Friction"]
    assert found.labels == {0: 1, 1: 1, 2: 1, 3: -1, 4: 0}


def test_discovered_topics_are_judged_and_marked_in_the_report(tmp_path) -> None:
    # The fake's two segments a chunk are 3 s and 4 s: 9 chunks give the
    # discovered topic (chunks 2 to 8) 49 s. The threshold is lowered.
    labels = {0: 0, 1: 0, 1000: 1, 1001: 1}
    labels |= {k * 1000 + i: 2 for k in range(2, 9) for i in (0, 1)}
    replies = [
        structure(labels, new_topics=["Friction"]),
        judgement(),
        judgement(),
        judgement([("what friction is", "covered", [2000])]),
        notes(),
    ]
    report, llm = run_lecture(
        tmp_path, replies, seconds=270, discovered_min_minutes=0.5
    )
    rows = report["measured"]["topics"]
    assert [(r["name"], r["discovered"]) for r in rows][-1] == ("Friction", True)
    topic = report["class_summary"]["topics"][2]
    assert (topic["name"], topic["discovered"]) == ("Friction", True)
    assert "taught but was not in the plan" in llm.calls[3][0].content


# --- needs_more_time and planned_for_later ---


def test_needs_more_time_only_when_a_concept_is_not_covered(tmp_path) -> None:
    replies = [
        STRUCTURE,
        # Topic 0, no scope note: everything covered. No time comment.
        judgement([("inertia", "covered", [0]), ("examples", "covered", [1])]),
        # Topic 1, scope "only the definition today": one concept for later
        # (allowed by the note) and one missing.
        judgement(
            [
                ("definition", "covered", [1000]),
                ("worked example", "planned_for_later", []),
                ("units", "not_covered", []),
            ]
        ),
        notes(),
    ]
    report, _ = run_lecture(tmp_path, replies)
    first, second = report["class_summary"]["topics"]
    assert first["needs_more_time"] is False
    assert second["needs_more_time"] is True
    assert [c["status"] for c in second["concepts"]] == [
        "covered",
        "planned_for_later",
        "not_covered",
    ]
    # Feedback names exactly the not_covered concepts, and only that topic.
    assert report["educator_feedback"]["needs_more_time"] == [
        {"idx": 1, "name": "Second law", "not_covered": ["units"], "ai_generated": True}
    ]


def test_planned_for_later_needs_a_scope_note(tmp_path) -> None:
    replies = [
        STRUCTURE,
        # Topic 0 has no scope note: "for later" cannot be backed up.
        judgement([("inertia", "covered", [0]), ("mass", "planned_for_later", [])]),
        # Topic 1 has one: later is fine, and does not count as missing.
        judgement(
            [("definition", "covered", [1000]), ("f=ma", "planned_for_later", [])]
        ),
        notes(),
    ]
    report, _ = run_lecture(tmp_path, replies)
    first, second = report["class_summary"]["topics"]
    assert first["concepts"][1]["status"] == "not_covered"
    assert first["needs_more_time"] is True
    assert second["concepts"][1]["status"] == "planned_for_later"
    assert second["needs_more_time"] is False


# --- summary.md ---


def test_summary_md_is_the_report_in_markdown(tmp_path) -> None:
    llm = ScriptedAnalysisLLM(
        [
            STRUCTURE,
            judgement([("inertia", "covered", [0])]),
            judgement(
                [("definition", "covered", [1000]), ("units", "not_covered", [])],
                verdicts=[([1000], "partly_correct")],
            ),
            notes(),
        ]
    )
    with TestClient(make_app(tmp_path, llm=llm)) as client:
        lecture_id = create_lecture(client)
        url = f"/api/lectures/{lecture_id}/summary.md"
        early = client.get(url, headers=headers())
        upload(client, lecture_id, seconds=35)
        client.post(f"/api/lectures/{lecture_id}/finish", headers=headers())
        wait_for(client, lecture_id, "ready")
        response = client.get(url, headers=headers())
        stranger = client.get(url, headers=headers(OTHER))
    assert (early.status_code, early.json()["code"]) == (409, "LECTURE_NOT_READY")
    assert stranger.status_code == 404  # owner-only, like every route
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/markdown; charset=utf-8"
    assert (
        'filename="newton-s-laws-2026-12-03.md"'
        in (response.headers["content-disposition"])
    )
    text = response.text
    for part in (
        "# Newton's laws",
        "- Audience: Class 9 A",
        "## Timing (measured)",
        "## Class summary (AI assessment)",
        "- [x] inertia",
        "- [ ] not covered: units",
        "Today's scope: only the definition today",
        "## Study notes (AI, from the transcript)",
        "#### As taught",
        "- the teacher's words",
        "## Not taught in this lecture",
        "- Second law: units. what units is",
        '"call 2 part one"',  # the question, from the transcript
        'Teacher\'s answer: "call 2 part two"',  # the answer, as said
        "### Needed more time",
        "- Second law: not covered: units",
        "### Answers to improve",
        "A complete answer includes: the reason",
        "### Deferred questions",
    ):
        assert part in text, part
    assert text.rstrip().endswith("AI assessment, check against the transcript.")
    assert "planned" not in text.lower().replace("planned for later", "")


def test_summary_md_has_no_time_comment_when_nothing_is_missing(tmp_path) -> None:
    replies = [
        STRUCTURE,
        judgement([("inertia", "covered", [0])], tips=[]),
        judgement([("definition", "covered", [1000])], tips=[]),
        notes(),
    ]
    llm = ScriptedAnalysisLLM(replies)
    with TestClient(make_app(tmp_path, llm=llm)) as client:
        lecture_id = create_lecture(client)
        upload(client, lecture_id, seconds=35)
        client.post(f"/api/lectures/{lecture_id}/finish", headers=headers())
        wait_for(client, lecture_id, "ready")
        text = client.get(
            f"/api/lectures/{lecture_id}/summary.md", headers=headers()
        ).text
    assert "more time" not in text
    assert "### Tips" not in text  # no tips given: no empty section


# --- schema v5 ---


def test_a_v4_file_is_migrated_to_v5_without_planned_minutes(tmp_path) -> None:
    path = tmp_path / "v.db"
    conn = sqlite3.connect(path)
    for version in (1, 2, 3, 4):  # a database as feat/observe-analysis left it
        conn.executescript(MIGRATIONS[version].read_text(encoding="utf-8"))
    conn.execute(
        "INSERT INTO lecture_topics (lecture_id, idx, name, planned_minutes) "
        "VALUES ('l1', 0, 'First law', 10)"
    )
    conn.commit()
    conn.close()
    conn = open_db(str(path))
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 10  # on to v10
    columns = [row[1] for row in conn.execute("PRAGMA table_info(lecture_topics)")]
    assert columns == ["lecture_id", "idx", "name", "scope_note", "completed"]  # v9
    assert conn.execute("SELECT name, scope_note FROM lecture_topics").fetchall() == [
        ("First law", "")
    ]
    conn.close()
