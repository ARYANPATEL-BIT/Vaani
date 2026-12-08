"""Topic completion (LECTURE API v0.9, completion.py): "which topics did you
complete?" decides how far each topic's notes and questions go.

With a scripted model. Topology (tests/test_lecture_observe.py STRUCTURE):
topic 0 "First law" is segments 0 and 1, topic 1 "Second law" (scope note
"only the definition today") is 1000 and 1001.
"""

import json
import sqlite3
import time

from fastapi.testclient import TestClient

from tests.lecture_fakes import (
    PLAN,
    ScriptedAnalysisLLM,
    create_lecture,
    headers,
    judgement,
    make_app,
    notes,
    question,
    structure,
    study,
)
from tests.test_lecture_api import upload, wait_for
from tests.test_lecture_observe import STRUCTURE
from vaani.lectures import summary

INFERRED = json.dumps({"expectations": "Students can state both laws."})
# Topic 0 has no scope note, so stage 2 could never keep a "for later"
# concept on it (judge.py): only topic 1 tests the teacher's override.
JUDGE_0 = judgement([("inertia", "covered", [0])], tips=[])
JUDGE_1 = judgement(
    [("definition", "covered", [1000]), ("units", "planned_for_later", [])]
)
LECTURE = {
    "title": "Newton's laws",
    "subject": "Physics",
    "audience": "Class 9 A",
    "scheduled_start": "2026-12-03T10:00:00+05:30",
}


def reply(messages) -> str:
    """Per topic: a section, a taught question, a beyond question on concept
    0, and one interview entry (kept only on a completed topic)."""
    first = int(messages[1].content.split("]", 1)[0].lstrip("["))
    out = json.loads(
        study(
            [("Notes", ["as said"], [first])],
            [
                question(text="taught?", ids=[first]),
                question(text="beyond?", scope="beyond", ids=[]),
            ],
        )
    )
    out["important_for_interviews"] = [{"concept": "momentum", "summary": "p = mv"}]
    return json.dumps(out)


def legacy_reply(messages) -> str:
    """`reply` without the interview list: the pre-v9 reply shape forbids it."""
    out = json.loads(reply(messages))
    del out["important_for_interviews"]
    return json.dumps(out)


def run(tmp_path, replies, finish=None, plan=None, then=None, **settings):
    """Create (PLAN with `plan` over it), upload, finish with body `finish`
    (None: no answer), call `then(client, lecture_id)` if given, and wait
    for the report. Returns (GET body, llm, summary.md text)."""
    llm = ScriptedAnalysisLLM(replies, study=reply)
    with TestClient(make_app(tmp_path, llm=llm, **settings)) as client:
        created = client.post(
            "/api/lectures", json={**PLAN, **(plan or {})}, headers=headers()
        )
        lecture_id = created.json()["id"]
        upload(client, lecture_id, seconds=35)
        client.post(
            f"/api/lectures/{lecture_id}/finish", headers=headers(), json=finish
        )
        if then:
            then(client, lecture_id)
        body = wait_for(client, lecture_id, "ready", "failed")
        md = client.get(f"/api/lectures/{lecture_id}/summary.md", headers=headers())
    assert body["status"] == "ready", body["error"]
    return body, llm, md.text


def topic(report: dict, idx: int) -> dict:
    return next(t for t in report["notes"]["detailed"] if t["topic_idx"] == idx)


def concepts(report: dict, idx: int) -> dict:
    t = next(t for t in report["class_summary"]["topics"] if t["idx"] == idx)
    return {c["concept"]: c["status"] for c in t["concepts"]}


# --- completed against not completed -------------------------------------------


def test_completed_and_not_completed_topics_get_different_questions(tmp_path) -> None:
    replies = [STRUCTURE, JUDGE_0, JUDGE_1, notes()]
    body, llm, _ = run(tmp_path, replies, finish={"completed_topics": [0]})
    report = body["report"]
    done, open_ = topic(report, 0), topic(report, 1)
    assert done["completed"] is True and open_["completed"] is False
    # Completed: taught and beyond, and the interview list.
    assert [q["scope"] for q in done["questions"]] == ["taught", "beyond"]
    assert [i["concept"] for i in done["important_for_interviews"]] == ["momentum"]
    assert done["important_for_interviews"][0]["from_class"] is False
    # Not completed: taught only, no interview list; both drops counted.
    assert [q["scope"] for q in open_["questions"]] == ["taught"]
    assert open_["important_for_interviews"] == []
    assert report["dropped_findings"] == 2
    # The prompts said so, in the existing request: no new one.
    first, second = (call[0].content for call in llm.study_calls)
    assert "marked this topic COMPLETED" in first
    assert "NOT COMPLETED" in second and "No beyond questions at all" in second
    assert report["llm_calls"] == llm.total == 6  # typed expectations: 2 + 2 x 2
    assert report["completion"] == {
        "source": "teacher",
        "topics": [
            {"idx": 0, "name": "First law", "discovered": False, "completed": True},
            {"idx": 1, "name": "Second law", "discovered": False, "completed": False},
        ],
    }


def test_a_not_completed_topic_keeps_planned_for_later_out_of_questions(
    tmp_path,
) -> None:
    def planned_question(messages):
        first = int(messages[1].content.split("]", 1)[0].lstrip("["))
        # concept 1 is "units", planned for later: a "taught" question on it
        # becomes beyond (questions.py), and beyond is dropped here.
        return study(
            [("Notes", ["as said"], [first])],
            [question(text="units?", concept_idx=1, ids=[first])],
        )

    llm = ScriptedAnalysisLLM(
        [STRUCTURE, JUDGE_0, JUDGE_1, notes()], study=planned_question
    )
    with TestClient(make_app(tmp_path, llm=llm)) as client:
        lecture_id = create_lecture(client)
        upload(client, lecture_id, seconds=35)
        client.post(
            f"/api/lectures/{lecture_id}/finish",
            headers=headers(),
            json={"completed_topics": []},
        )
        report = wait_for(client, lecture_id, "ready")["report"]
    assert concepts(report, 1) == {
        "definition": "covered",
        "units": "planned_for_later",
    }
    assert topic(report, 1)["questions"] == []


# --- the teacher's answer against stage 2's "for later" --------------------------


def test_completed_with_typed_expectations_turns_later_into_not_covered(
    tmp_path,
) -> None:
    replies = [STRUCTURE, JUDGE_0, JUDGE_1, notes()]
    body, _, _ = run(tmp_path, replies, finish={"completed_topics": [1]})
    report = body["report"]
    # Topic 1 has a scope note, so "units" could be for later; completed, it
    # was needed and not taught: not covered, and the time verdict turns on.
    assert concepts(report, 1) == {"definition": "covered", "units": "not_covered"}
    more = report["educator_feedback"]["needs_more_time"]
    assert [(t["name"], t["not_covered"]) for t in more] == [("Second law", ["units"])]
    # Typed expectations: the concept is NOT moved to the interview list.
    assert [i["concept"] for i in topic(report, 1)["important_for_interviews"]] == [
        "momentum"
    ]


def test_completed_with_inferred_expectations_moves_later_to_interviews(
    tmp_path,
) -> None:
    replies = [STRUCTURE, INFERRED, JUDGE_0, JUDGE_1, notes()]
    body, llm, _ = run(
        tmp_path, replies, finish={"completed_topics": [1]}, plan={"expectations": ""}
    )
    report = body["report"]
    assert report["expectations"]["source"] == "ai_inferred"
    # Out of the checklist, so no time verdict on a guessed bar ...
    assert concepts(report, 1) == {"definition": "covered"}
    assert report["educator_feedback"]["needs_more_time"] == []
    assert report["notes"]["not_taught"]["planned_for_later"] == []
    # ... and into the interview list, first, with stage 2's line.
    items = topic(report, 1)["important_for_interviews"]
    assert [(i["concept"], i["summary"]) for i in items] == [
        ("units", "what units is"),
        ("momentum", "p = mv"),
    ]
    # The prompt listed it after the checklist, numbered, as an interview one.
    assert "1: units (for_interviews)" in llm.study_calls[1][0].content
    assert report["llm_calls"] == llm.total == 7  # 3 + 2 x 2, as before


# --- no answer: skip, timeout, conflicts ----------------------------------------


def test_skip_after_a_live_recording_means_nothing_completed(tmp_path) -> None:
    seen = {}

    def skip(client, lecture_id):
        time.sleep(0.3)  # chunks long done: only the answer holds it back
        body = client.get(f"/api/lectures/{lecture_id}", headers=headers()).json()
        seen["status"], seen["completion"] = body["status"], body["completion"]
        seen["topics"] = [t["completed"] for t in body["topics"]]
        answer = client.post(
            f"/api/lectures/{lecture_id}/completion",
            headers=headers(),
            json={"skip": True},
        )
        assert answer.status_code == 202 and answer.json() == {"completion": "skipped"}

    replies = [STRUCTURE, JUDGE_0, JUDGE_1, notes()]
    body, llm, _ = run(tmp_path, replies, then=skip, completion_wait_s=300)
    assert seen["status"] == "processing" and seen["completion"]["state"] == "waiting"
    assert seen["completion"]["deadline"] is not None and seen["topics"] == [None, None]
    report = body["report"]
    assert report["completion"]["source"] == "skipped"
    assert [t["completed"] for t in body["topics"]] == [False, False]
    assert all(
        q["scope"] == "taught"
        for t in report["notes"]["detailed"]
        for q in t["questions"]
    )
    assert body["completion"] == {"state": "skipped", "deadline": None}


def test_no_answer_times_out_and_analysis_runs_not_completed(tmp_path) -> None:
    started = time.monotonic()
    replies = [STRUCTURE, JUDGE_0, JUDGE_1, notes()]
    body, _, md = run(tmp_path, replies, completion_wait_s=0.5)
    assert time.monotonic() - started >= 0.5  # it did wait for the answer
    assert body["report"]["completion"]["source"] == "timeout"
    assert "no answer in time: every topic continues next class" in md


def test_an_answer_after_the_timeout_is_refused(tmp_path) -> None:
    llm = ScriptedAnalysisLLM([STRUCTURE, JUDGE_0, JUDGE_1, notes()], study=reply)
    with TestClient(make_app(tmp_path, llm=llm)) as client:  # wait 0: at once
        lecture_id = create_lecture(client)
        upload(client, lecture_id, seconds=35)
        client.post(f"/api/lectures/{lecture_id}/finish", headers=headers())
        wait_for(client, lecture_id, "ready")
        late = client.post(
            f"/api/lectures/{lecture_id}/completion",
            headers=headers(),
            json={"completed_topics": [0]},
        )
    assert (late.status_code, late.json()["code"]) == (409, "LECTURE_CONFLICT")


def test_a_topic_index_outside_the_plan_is_refused(tmp_path) -> None:
    with TestClient(make_app(tmp_path, llm=ScriptedAnalysisLLM([STRUCTURE]))) as client:
        lecture_id = create_lecture(client)
        upload(client, lecture_id, seconds=35)
        bad = client.post(
            f"/api/lectures/{lecture_id}/finish",
            headers=headers(),
            json={"completed_topics": [5]},
        )
    assert (bad.status_code, bad.json()["code"]) == (422, "LECTURE_BAD_PLAN")


def test_a_restart_resumes_the_wait_and_a_passed_deadline_runs_at_once(
    tmp_path,
) -> None:
    replies = [STRUCTURE, JUDGE_0, JUDGE_1, notes()]
    llm = ScriptedAnalysisLLM(replies, study=reply)
    with TestClient(make_app(tmp_path, llm=llm, completion_wait_s=300)) as client:
        lecture_id = create_lecture(client)
        upload(client, lecture_id, seconds=35)
        client.post(f"/api/lectures/{lecture_id}/finish", headers=headers())
        time.sleep(0.3)
    assert llm.total == 0  # stopped while waiting: nothing analysed
    # The server comes back with a shorter wait: the stored finished_at is
    # already past it, so the timer expires at once and the analysis runs.
    llm = ScriptedAnalysisLLM(replies, study=reply)
    with TestClient(make_app(tmp_path, llm=llm, completion_wait_s=0.1)) as client:
        body = wait_for(client, lecture_id, "ready")
    assert body["report"]["completion"]["source"] == "timeout"


def test_deleting_a_waiting_lecture_stops_its_timer(tmp_path) -> None:
    llm = ScriptedAnalysisLLM([STRUCTURE], study=reply)
    with TestClient(make_app(tmp_path, llm=llm, completion_wait_s=0.5)) as client:
        lecture_id = create_lecture(client)
        upload(client, lecture_id, seconds=35)
        client.post(f"/api/lectures/{lecture_id}/finish", headers=headers())
        gone = client.delete(f"/api/lectures/{lecture_id}", headers=headers())
        time.sleep(0.8)  # past the deadline
        after = client.get(f"/api/lectures/{lecture_id}", headers=headers())
    assert gone.status_code == 200 and after.status_code == 404
    assert llm.total == 0


# --- unplanned topics and old lectures ----------------------------------------


def test_a_topic_found_outside_the_plan_counts_as_not_completed(tmp_path) -> None:
    labels = {0: 0, 1: 0, 1000: 1, 1001: 1}
    labels |= {k * 1000 + i: 2 for k in range(2, 9) for i in (0, 1)}
    replies = [
        structure(labels, new_topics=["Friction"]),
        JUDGE_0,
        JUDGE_1,
        judgement([("what friction is", "covered", [2000])]),
        notes(),
    ]
    llm = ScriptedAnalysisLLM(replies, study=reply)
    with TestClient(make_app(tmp_path, llm=llm, discovered_min_minutes=0.5)) as client:
        lecture_id = create_lecture(client)
        upload(client, lecture_id, seconds=270)
        client.post(
            f"/api/lectures/{lecture_id}/finish",
            headers=headers(),
            json={"completed_topics": [0, 1]},
        )
        # Nine chunks: give a busy machine more than the default 10 s.
        report = wait_for(client, lecture_id, "ready", timeout_s=30)["report"]
    friction = topic(report, 2)
    assert report["completion"]["topics"][2] == {
        "idx": 2,
        "name": "Friction",
        "discovered": True,
        "completed": False,
    }
    assert friction["completed"] is False
    assert [q["scope"] for q in friction["questions"]] == ["taught"]
    assert friction["important_for_interviews"] == []


def test_a_lecture_finished_before_v9_is_analysed_as_before(tmp_path) -> None:
    replies = [STRUCTURE, JUDGE_0, JUDGE_1, notes()]
    llm = ScriptedAnalysisLLM([STRUCTURE], study=reply)
    with TestClient(make_app(tmp_path, llm=llm)) as client:
        lecture_id = create_lecture(client)
        upload(client, lecture_id, seconds=35)
        wait_for(client, lecture_id, "recording")
        time.sleep(0.3)  # let the chunks finish
    # As a pre-v9 server left it: processing, completion and finished_at NULL.
    raw = sqlite3.connect(tmp_path / "v.db")
    raw.execute("UPDATE lectures SET status = 'processing'")
    raw.commit()
    raw.close()
    llm = ScriptedAnalysisLLM(replies, study=legacy_reply)
    with TestClient(make_app(tmp_path, llm=llm)) as client:  # restart resumes it
        body = wait_for(client, lecture_id, "ready")
    report = body["report"]
    assert "completion" not in report and body["completion"] is None
    first = topic(report, 0)
    assert "completed" not in first and "important_for_interviews" not in first
    assert [q["scope"] for q in first["questions"]] == ["taught", "beyond"]  # as before
    assert concepts(report, 1)["units"] == "planned_for_later"
    assert "important_for_interviews" not in llm.study_calls[0][0].content


# --- summary.md -----------------------------------------------------------------


def test_summary_md_shows_completion_and_the_interview_list(tmp_path) -> None:
    replies = [STRUCTURE, JUDGE_0, JUDGE_1, notes()]
    body, _, md = run(tmp_path, replies, finish={"completed_topics": [0]})
    assert "## Topics completed\n\nFrom the teacher's answer." in md
    assert "- First law: completed\n- Second law: continues next class" in md
    assert "### First law (completed)" in md
    assert "### Second law (continues next class)" in md
    block = md.split("### First law (completed)")[1].split("### Second law")[0]
    assert "#### Not taught in this class, important for interviews (AI)" in block
    assert "- momentum: p = mv" in block
    # The same report without the v0.9 fields: no section, no error.
    old = json.loads(json.dumps(body["report"]))
    del old["completion"]
    for t in old["notes"]["detailed"]:
        del t["completed"], t["important_for_interviews"]
    text = summary.markdown(LECTURE, old)
    assert "Topics completed" not in text and "important for interviews" not in text
    assert "### First law\n" in text


def test_a_completed_topic_stage_2_could_not_judge_still_gets_beyond_questions(
    tmp_path,
) -> None:
    replies = [STRUCTURE, "{}", "{}", JUDGE_1, notes()]  # topic 0: invalid twice
    body, llm, _ = run(tmp_path, replies, finish={"completed_topics": [0]})
    first = topic(body["report"], 0)
    assert "assessment.0" in body["report"]["errors"]
    assert "write only beyond questions" in llm.study_calls[0][0].content
    # No checklist: concept 0 is the first interview entry, so the "taught"
    # question on it becomes beyond; both name "momentum".
    assert [(q["concept"], q["scope"]) for q in first["questions"]] == [
        ("momentum", "beyond"),
        ("momentum", "beyond"),
    ]
