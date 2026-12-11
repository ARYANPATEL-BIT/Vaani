"""The /api/interviews routes (INTERVIEW API v0.1): sign-in and owner-only,
the selectable list, every refusal at create, planning and scoring in the
background, the hidden answers before the end, the report and its download,
the retry after a failed scoring, and the restart rules. The analysis model
is scripted: no real request."""

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from tests.interview_fakes import (
    LECTURE_A,
    LECTURE_B,
    insert_answer,
    insert_lecture,
    make_app,
    plan_reply,
    pq,
    set_state,
    wait_state,
)
from tests.lecture_fakes import OTHER, OWNER, ScriptedAnalysisLLM, headers

H = headers(OWNER)
BODY = {"lecture_ids": ["lecA"], "question_count": 5, "input": "text"}
PLAN = plan_reply([pq(), pq(sources=[("L1", 0, "C2")], difficulty="hard")])
SCORES = json.dumps(
    {
        "answers": [
            {
                "question": 0,
                "points": [
                    {"point": 0, "result": "covered", "quotes": ["keeps moving"]},
                    {"point": 1, "result": "partly", "quotes": ["not said"]},
                ],
            }
        ]
    }
)


OPEN: list[TestClient] = []  # every client a test entered, closed after it


@pytest.fixture(autouse=True)
def _close_clients():
    yield
    while OPEN:
        close(OPEN[-1])


def close(client: TestClient) -> None:
    """Leave the client: the lifespan's shutdown stops the interview jobs."""
    OPEN.remove(client)
    client.__exit__(None, None, None)


def setup(tmp_path, replies=(PLAN, SCORES), lectures=True, **interview):
    llm = ScriptedAnalysisLLM(list(replies))
    app = make_app(tmp_path, llm=llm, **interview)
    client = TestClient(app)
    client.__enter__()  # runs the lifespan: the interview jobs start
    OPEN.append(client)
    if lectures:  # False: a restart on a database that has them already
        insert_lecture(app, "lecA", LECTURE_A, title="Newton")
        insert_lecture(app, "lecB", LECTURE_B, title="Friction")
    return app, client, llm


def planned(client) -> str:
    response = client.post("/api/interviews", json=BODY, headers=H)
    assert response.status_code == 202, response.text
    interview_id = response.json()["id"]
    assert wait_state(client, interview_id, H, ("planned",))["state"] == "planned"
    return interview_id


def test_every_route_needs_sign_in_and_post_an_allowed_origin(tmp_path) -> None:
    _, client, _ = setup(tmp_path)
    assert client.get("/api/interviews/lectures").status_code == 401
    no_origin = {"cookie": H["cookie"]}
    response = client.post("/api/interviews", json=BODY, headers=no_origin)
    assert response.status_code == 403


def test_someone_elses_lectures_and_interviews_do_not_exist(tmp_path) -> None:
    app, client, _ = setup(tmp_path)
    insert_lecture(app, "theirs", LECTURE_A, owner=OTHER)
    listed = [x["id"] for x in client.get("/api/interviews/lectures", headers=H).json()]
    assert "theirs" not in listed
    response = client.post(
        "/api/interviews", json={**BODY, "lecture_ids": ["theirs"]}, headers=H
    )
    assert response.status_code == 422 and "No such lecture" in response.text
    interview_id = planned(client)
    other = headers(OTHER)
    for path in ("", "/report", "/report.md"):
        response = client.get(f"/api/interviews/{interview_id}{path}", headers=other)
        assert response.json()["code"] == "INTERVIEW_NOT_FOUND"
    response = client.post(f"/api/interviews/{interview_id}/end", headers=other)
    assert response.status_code == 404
    assert client.get("/api/interviews", headers=other).json() == []


def test_the_lecture_list_says_why_one_cannot_be_picked(tmp_path) -> None:
    app, client, _ = setup(tmp_path)
    insert_lecture(app, "busy", None, status="processing")
    insert_lecture(app, "broke", None, status="failed")
    by_id = {
        x["id"]: x for x in client.get("/api/interviews/lectures", headers=H).json()
    }
    assert by_id["lecA"]["selectable"] and by_id["lecA"]["taught_concepts"] == 3
    assert (by_id["busy"]["selectable"], by_id["busy"]["reason"]) == (
        False,
        "not analysed yet",
    )
    assert by_id["broke"]["reason"] == "analysis failed"


@pytest.mark.parametrize(
    "change, code, says",
    [
        ({"lecture_ids": ["lecA", "lecA"]}, "INTERVIEW_BAD_REQUEST", "twice"),
        ({"lecture_ids": ["lecA", "lecB"]}, "INTERVIEW_BAD_REQUEST", "At most 1"),
        ({"question_count": 4}, "INTERVIEW_BAD_REQUEST", "5 to 15"),
        ({"question_count": 16}, "INTERVIEW_BAD_REQUEST", "5 to 15"),
        ({"lecture_ids": ["broke"]}, "INTERVIEW_BAD_REQUEST", "analysis failed"),
    ],
)
def test_create_refuses_a_bad_request(tmp_path, change, code, says) -> None:
    app, client, llm = setup(tmp_path, max_lectures=1)
    insert_lecture(app, "broke", None, title="Broken", status="failed")
    response = client.post("/api/interviews", json={**BODY, **change}, headers=H)
    assert response.status_code == 422
    assert response.json()["code"] == code and says in response.json()["message"]
    assert llm.calls == []  # refused before any request


def test_too_much_material_is_refused_before_any_request(tmp_path) -> None:
    _, client, llm = setup(tmp_path, planner_max_tokens=100)
    response = client.post("/api/interviews", json=BODY, headers=H)
    assert response.json()["code"] == "INTERVIEW_TOO_LARGE" and llm.calls == []


def test_planned_questions_hide_their_answers_until_the_end(tmp_path) -> None:
    app, client, llm = setup(tmp_path)
    interview_id = planned(client)
    body = client.get(f"/api/interviews/{interview_id}", headers=H).json()
    assert body["mode"] == "single" and body["input"] == "text"
    assert body["notice"] == "only 2 questions could be grounded"
    assert [q["difficulty"] for q in body["questions"]] == ["easy", "hard"]
    assert all("key_points" not in q and "hint" not in q for q in body["questions"])
    assert body["lectures"] == [{"lecture_id": "lecA", "title": "Newton", "quota": 3}]
    assert len(llm.calls) == 1  # one planner request
    report = client.get(f"/api/interviews/{interview_id}/report", headers=H)
    assert report.json()["code"] == "INTERVIEW_NOT_READY"
    # Nothing was dropped: no debug file.
    assert not (tmp_path / "debug").exists()


@pytest.mark.parametrize("sent, stored", [({}, True), ({"follow_ups": False}, False)])
def test_the_follow_up_setting_is_stored_on_by_default(tmp_path, sent, stored) -> None:
    app, client, llm = setup(tmp_path)
    response = client.post("/api/interviews", json={**BODY, **sent}, headers=H)
    assert response.status_code == 202, response.text
    interview_id = response.json()["id"]
    body = wait_state(client, interview_id, H, ("planned",))
    assert body["settings"]["follow_ups"] is stored


def test_a_plan_with_nothing_grounded_fails_and_says_why(tmp_path) -> None:
    reply = plan_reply([pq(sources=[("L1", 0, "C3")])])  # C3 is not taught
    _, client, _ = setup(tmp_path, replies=[reply])
    interview_id = client.post("/api/interviews", json=BODY, headers=H).json()["id"]
    body = wait_state(client, interview_id, H, ("plan_failed",))
    assert body["state"] == "plan_failed"
    assert body["error"] == "no question could be grounded in the selected lectures"
    # A question was dropped: the raw reply is kept, UTF-8, for debugging.
    debug = tmp_path / "debug" / f"plan_raw_{interview_id}.txt"
    assert debug.read_text(encoding="utf-8") == reply + "\n"


def test_end_then_scoring_then_the_report_and_its_download(tmp_path) -> None:
    app, client, llm = setup(tmp_path)
    interview_id = planned(client)
    insert_answer(app, interview_id, 0, answer_text="A body keeps moving.")
    insert_answer(app, interview_id, 1, status="skipped")
    response = client.post(f"/api/interviews/{interview_id}/end", headers=H)
    assert response.status_code == 202
    body = wait_state(client, interview_id, H, ("scored",))
    assert body["state"] == "scored" and body["end_reason"] == "student_ended"
    assert "key_points" in body["questions"][0]  # shown now it has ended
    report = client.get(f"/api/interviews/{interview_id}/report", headers=H).json()
    # Question 0: covered + (partly without a real quote -> missed) = 50%;
    # question 1 skipped = 0. Overall 25%.
    assert report["summary"]["overall_pct"] == 25.0 == body["score_pct"]
    assert report["scoring"]["corrections"] == {"quote not found -> missed": 1}
    assert len(llm.calls) == 2  # planner + one scoring request
    md = client.get(f"/api/interviews/{interview_id}/report.md", headers=H)
    assert md.headers["content-type"].startswith("text/markdown")
    assert "attachment" in md.headers["content-disposition"]
    assert "Overall: 25%" in md.text
    again = client.post(f"/api/interviews/{interview_id}/end", headers=H)
    assert again.json()["code"] == "INTERVIEW_CONFLICT"
    listed = client.get("/api/interviews", headers=H).json()
    assert listed[0]["id"] == interview_id and listed[0]["score_pct"] == 25.0
    assert listed[0]["lectures"] == ["Newton"] and listed[0]["question_count"] == 2


def test_a_report_from_an_earlier_version_is_refused_clearly(tmp_path) -> None:
    app, client, _ = setup(tmp_path)
    interview_id = planned(client)
    # A version 1 report, as stored before report version 2 (its summary has
    # "strongest" and "revise_next", no "focus_next"): written straight in.
    old = {"version": 1, "summary": {"overall_pct": 50.0, "strongest": []}}
    app.state.db.submit(
        "test_old_report",
        [
            (
                "UPDATE interviews SET state = 'scored', report_json = :r "
                "WHERE id = :id",
                {"id": interview_id, "r": json.dumps(old)},
            )
        ],
    ).result(timeout=5)
    for route in ("report", "report.md"):
        got = client.get(f"/api/interviews/{interview_id}/{route}", headers=H)
        assert got.status_code == 409  # never a 500
        assert got.json()["code"] == "INTERVIEW_REPORT_OUTDATED"
        assert "made by an earlier version" in got.json()["message"]


def test_a_failed_scoring_can_be_retried(tmp_path) -> None:
    app, client, _ = setup(tmp_path, replies=[PLAN, "bad", "still bad", SCORES])
    interview_id = planned(client)
    insert_answer(app, interview_id, 0, answer_text="A body keeps moving.")
    client.post(f"/api/interviews/{interview_id}/end", headers=H)
    assert wait_state(client, interview_id, H, ("score_failed",))["state"] == (
        "score_failed"
    )
    report = client.get(f"/api/interviews/{interview_id}/report", headers=H)
    assert report.json()["code"] == "INTERVIEW_SCORE_FAILED"
    assert (
        client.post(f"/api/interviews/{interview_id}/score", headers=H).status_code
        == 202
    )
    assert wait_state(client, interview_id, H, ("scored",))["state"] == "scored"
    second = client.post(f"/api/interviews/{interview_id}/score", headers=H)
    assert second.json()["code"] == "INTERVIEW_CONFLICT"


def test_a_failed_read_while_scoring_ends_in_score_failed(tmp_path) -> None:
    """A database read that fails inside the scoring job (here: the lecture
    lines, read only by that job) used to leave the interview in "scoring"
    until the next start. Now it is score_failed, which "Score again" can
    retry, and no model request is sent."""
    app, client, llm = setup(tmp_path)
    interview_id = planned(client)
    insert_answer(app, interview_id, 0, answer_text="A body keeps moving.")
    store = app.state.interview_store
    real_lines = store.lecture_lines

    async def broken(lecture_id):
        raise sqlite3.OperationalError("database is locked")

    store.lecture_lines = broken
    requests_before = llm.total
    client.post(f"/api/interviews/{interview_id}/end", headers=H)
    body = wait_state(client, interview_id, H, ("score_failed",))
    assert body["state"] == "score_failed"
    assert "database is locked" in body["error"]
    assert llm.total == requests_before  # nothing was sent to the model
    store.lecture_lines = real_lines  # the retry reads normally again
    retry = client.post(f"/api/interviews/{interview_id}/score", headers=H)
    assert retry.status_code == 202
    assert wait_state(client, interview_id, H, ("scored",))["state"] == "scored"


def test_an_ended_interview_with_no_answers_is_scored_without_a_request(
    tmp_path,
) -> None:
    _, client, llm = setup(tmp_path)
    interview_id = planned(client)
    client.post(f"/api/interviews/{interview_id}/end", headers=H)
    body = wait_state(client, interview_id, H, ("scored",))
    report = client.get(f"/api/interviews/{interview_id}/report", headers=H).json()
    assert body["state"] == "scored" and report["summary"]["overall_pct"] is None
    assert report["summary"]["not_asked"] == 2 and len(llm.calls) == 1


def test_a_restart_ends_a_live_interview_and_scores_what_was_answered(tmp_path) -> None:
    app, client, _ = setup(tmp_path)
    interview_id = planned(client)
    set_state(app, interview_id, "live")
    insert_answer(app, interview_id, 0, answer_text="A body keeps moving.")
    close(client)
    # A new process on the same database: its startup finds the live row.
    _, client2, _ = setup(tmp_path, replies=[SCORES], lectures=False)
    body = wait_state(client2, interview_id, H, ("scored",))
    assert (body["state"], body["end_reason"]) == ("scored", "server_restart")
    assert body["score_pct"] == 50.0  # only question 0 counted


def test_a_restart_fails_an_interview_still_planning(tmp_path) -> None:
    app, client, _ = setup(tmp_path)
    interview_id = planned(client)
    set_state(app, interview_id, "planning")
    close(client)
    _, client2, _ = setup(tmp_path, lectures=False)
    body = client2.get(f"/api/interviews/{interview_id}", headers=H).json()
    assert body["state"] == "plan_failed" and "restarted" in body["error"]
