"""The /api/lectures routes end to end, with a fake recogniser and a scripted
model (tests/lecture_fakes.py): upload, chunks, finish, report, transcript,
delete, owner-only access, retries, and restart recovery.

TestClient is used as a context manager (`with`), which runs the app's
lifespan: that is what starts and stops the lecture worker.
"""

import io
import time
import wave

import pytest
from fastapi.testclient import TestClient

from tests.lecture_fakes import (
    OTHER,
    ScriptedAnalysisLLM,
    SegmentRecognizer,
    create_lecture,
    headers,
    judgement,
    make_app,
    notes,
    pair,
    structure,
    tone,
)

# Stage 1: one request (the transcript is small). Label for topic 9 and the
# pair citing segment 5555 do not exist: both dropped by the evidence check.
STRUCTURE = structure(
    {0: 0, 1: 0, 1000: 1, 1001: -1, 2000: 1, 2001: 9},
    [pair([1000], [1001], "deferred", 1), pair([5555], [], "no_answer", 1)],
)
# Stage 2, topic 0 then topic 1. Topic 1's covered concept cites segment 0,
# which is not one of topic 1's segments: kept, but marked unverified.
JUDGE_0 = judgement([("what inertia is", "covered", [0, 1])])
JUDGE_1 = judgement([("F = ma", "covered", [0])], verdicts=[([1000], "deferred")])
NOTES = notes()


def wav_bytes(seconds: float) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(tone(seconds).tobytes())
    return buffer.getvalue()


def wait_for(
    client: TestClient, lecture_id: str, *statuses: str, timeout_s: float = 10
) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        body = client.get(f"/api/lectures/{lecture_id}", headers=headers()).json()
        if body["status"] in statuses:
            return body
        time.sleep(0.02)
    raise AssertionError(f"lecture stayed {body['status']}")


def upload(client, lecture_id, seconds=65.0, **params):
    return client.post(
        f"/api/lectures/{lecture_id}/upload",
        content=wav_bytes(seconds),
        params=params,
        headers=headers(),
    )


def test_upload_finish_and_the_report(tmp_path) -> None:
    llm = ScriptedAnalysisLLM([STRUCTURE, JUDGE_0, JUDGE_1, NOTES])
    with TestClient(make_app(tmp_path, llm=llm)) as client:
        lecture_id = create_lecture(client)
        response = upload(
            client, lecture_id, recording_started_at="2026-12-03T10:03:00"
        )
        assert response.status_code == 202
        assert response.json() == {"chunks": 3, "duration_ms": 65_000}
        assert client.post(
            f"/api/lectures/{lecture_id}/finish", headers=headers()
        ).json() == {"status": "processing"}
        body = wait_for(client, lecture_id, "ready", "failed")
        transcript = client.get(
            f"/api/lectures/{lecture_id}/transcript", headers=headers()
        ).json()

    assert body["status"] == "ready", body["error"]
    assert body["purpose"] == "classroom"
    assert body["expectations"] == "explain and apply Newton's first two laws"
    assert body["chunks"] == {"queued": 0, "done": 3, "failed": 0}
    # Chunk offsets (0, 30 s, 60 s) added to each chunk's own segment times.
    assert [(s["id"], s["start_ms"]) for s in transcript] == [
        (0, 1000), (1, 5000), (1000, 31000), (1001, 35000), (2000, 61000), (2001, 65000)
    ]  # fmt: skip
    # The last chunk is 5 s long; the fake says its 2nd segment ends at 9 s.
    # Clamped to the chunk: it ends where the audio does, at 65 s.
    assert transcript[-1]["end_ms"] == 65000
    report = body["report"]
    assert report["version"] == 3
    assert report["errors"] == {}
    assert report["note"] == "only speech the microphone picked up clearly is analysed"
    # 1 structure + 2 judges + 2 study notes + 1 stage 3, no retries: the
    # 2 + 2 x topics budget (no inference: expectations were typed).
    assert llm.total == report["llm_calls"] == 6
    measured = report["measured"]
    assert [t["segment_ids"] for t in measured["topics"]] == [[0, 1], [1000, 2000]]
    assert [t["actual_minutes"] for t in measured["topics"]] == [0.1, 0.1]
    assert "planned_minutes" not in measured["topics"][0]
    assert measured["off_topic_minutes"] == 0.1  # 1001 (-1) and 2001 (dropped)
    # Label for topic 9 and pair 5555 dropped; topic 1's concept unverified.
    assert report["dropped_findings"] == 2
    assert report["unverified_concepts"] == 1
    assert measured["questions"] == [
        {
            "outcome": "deferred",
            "topic_idx": 1,
            "question_segment_ids": [1000],
            "answer_segment_ids": [1001],
            "at_ms": 31000,
        }
    ]
    # The open item quotes OUR transcript, not the model.
    assert measured["open_items"][0]["text"] == "call 2 part one"
    summary = report["class_summary"]
    assert [t["name"] for t in summary["topics"]] == ["First law", "Second law"]
    assert summary["topics"][1]["concepts"] == [
        {
            "concept": "F = ma",
            "status": "unverified",
            "segment_ids": [],
            "what_it_is": "what F = ma is",
            "ai_generated": True,
        }
    ]
    assert summary["topics"][1]["scope_note"] == "only the definition today"
    feedback = report["educator_feedback"]
    assert feedback["overall"]["strengths"] == ["clear start", "good pace"]
    assert [q["question"] for q in feedback["deferred_questions"]] == [
        "call 2 part one"
    ]
    # The Q&A list is our transcript, not model text: question AND answer.
    assert summary["qa"] == [
        {
            "question_segment_ids": [1000],
            "at_ms": 31000,
            "topic_idx": 1,
            "outcome": "deferred",
            "question": "call 2 part one",
            "answer_segment_ids": [1001],
            "answer": "call 2 part two",
            "verdict": "deferred",  # stage 2's, copied in code
            "ai_generated": False,
        }
    ]
    # Recording began 10:03 (+05:30 from [llm].timezone), speech 1 s later.
    assert measured["timing"]["late_minutes"] == 3.0
    # Audio is gone once transcribed (keep_audio = false).
    assert not any((tmp_path / "audio" / lecture_id).glob("*.audio"))


def test_chunks_add_their_offset_and_a_repeated_seq_is_ignored(tmp_path) -> None:
    recognizer = SegmentRecognizer()
    with TestClient(make_app(tmp_path, recognizer=recognizer)) as client:
        lecture_id = create_lecture(client)
        url = f"/api/lectures/{lecture_id}/chunks"
        for seq, offset in ((0, 0), (1, 30_000), (1, 30_000)):
            response = client.post(
                url,
                params={"seq": seq, "offset_ms": offset},
                content=wav_bytes(10),
                headers=headers(),
            )
            assert response.status_code == 202
        assert response.json() == {"seq": 1, "duplicate": True}
        client.post(f"/api/lectures/{lecture_id}/finish", headers=headers())
        wait_for(client, lecture_id, "ready", "failed")
        transcript = client.get(
            f"/api/lectures/{lecture_id}/transcript", headers=headers()
        ).json()
    assert [s["start_ms"] for s in transcript] == [1000, 5000, 31000, 35000]
    assert recognizer.calls == 2  # the repeated seq was never transcribed


def test_another_users_lecture_is_not_found(tmp_path) -> None:
    with TestClient(make_app(tmp_path)) as client:
        lecture_id = create_lecture(client)
        theirs = headers(OTHER)
        for method, path in (
            ("GET", ""),
            ("GET", "/transcript"),
            ("POST", "/finish"),
            ("POST", "/upload"),
            ("DELETE", ""),
        ):
            response = client.request(
                method, f"/api/lectures/{lecture_id}{path}", headers=theirs
            )
            assert response.status_code == 404, (method, path)
            assert response.json()["code"] == "LECTURE_NOT_FOUND"
        assert client.get("/api/lectures", headers=theirs).json() == []
        assert len(client.get("/api/lectures", headers=headers()).json()) == 1


def test_sign_in_and_origin_are_required(tmp_path) -> None:
    with TestClient(make_app(tmp_path)) as client:
        response = client.get("/api/lectures")
        assert (response.status_code, response.json()["code"]) == (401, "AUTH_REQUIRED")
        bad_origin = {**headers(), "origin": "https://evil.example"}
        response = client.post("/api/lectures", json={}, headers=bad_origin)
        assert (response.status_code, response.json()["code"]) == (
            403,
            "AUTH_BAD_ORIGIN",
        )


def test_bad_audio_too_long_and_state_errors(tmp_path) -> None:
    with TestClient(make_app(tmp_path, max_lecture_minutes=1)) as client:
        lecture_id = create_lecture(client)
        finish = f"/api/lectures/{lecture_id}/finish"
        response = client.post(finish, headers=headers())
        assert (response.status_code, response.json()["code"]) == (
            409,
            "LECTURE_NOT_READY",
        )
        response = client.post(
            f"/api/lectures/{lecture_id}/upload", content=b"x" * 500, headers=headers()
        )
        assert (response.status_code, response.json()["code"]) == (
            422,
            "LECTURE_BAD_AUDIO",
        )
        response = upload(client, lecture_id, seconds=61)
        assert (response.status_code, response.json()["code"]) == (
            413,
            "LECTURE_TOO_LONG",
        )
        assert upload(client, lecture_id, seconds=5).status_code == 202
        response = upload(client, lecture_id, seconds=5)  # a second upload
        assert response.json()["code"] == "LECTURE_CONFLICT"
        client.post(finish, headers=headers())
        response = client.post(
            f"/api/lectures/{lecture_id}/chunks",
            params={"seq": 9, "offset_ms": 0},
            content=wav_bytes(1),
            headers=headers(),
        )
        assert response.json()["code"] == "LECTURE_CONFLICT"


def test_an_invalid_structure_is_retried_once_then_the_model_stages_stop(
    tmp_path,
) -> None:
    llm = ScriptedAnalysisLLM(["not json", '{"labels": 3}'])
    with TestClient(make_app(tmp_path, llm=llm)) as client:
        lecture_id = create_lecture(client)
        upload(client, lecture_id, seconds=5)
        client.post(f"/api/lectures/{lecture_id}/finish", headers=headers())
        body = wait_for(client, lecture_id, "ready", "failed")
    report = body["report"]
    assert len(llm.calls) == report["llm_calls"] == 2
    assert "Your previous reply was not valid" in llm.calls[1][-1].content
    assert "invalid twice" in report["errors"]["structure"]
    # No structure: nothing to judge, but the code-only facts are still there.
    assert report["class_summary"] is None and report["educator_feedback"] is None
    assert report["measured"]["topics"] is None
    assert [e["kind"] for e in report["measured"]["timeline"]] == ["speech"]
    assert report["measured"]["timeline"][0]["topic_idx"] is None


def test_a_chunk_is_retried_once_then_shown_as_a_gap(tmp_path) -> None:
    # Chunk 0 fails, then succeeds on its retry; chunk 1 fails twice.
    recognizer = SegmentRecognizer(fail_calls={1, 3, 4})
    with TestClient(make_app(tmp_path, recognizer=recognizer)) as client:
        lecture_id = create_lecture(client)
        upload(client, lecture_id, seconds=35)
        client.post(f"/api/lectures/{lecture_id}/finish", headers=headers())
        body = wait_for(client, lecture_id, "ready", "failed")
    assert body["chunks"] == {"queued": 0, "done": 1, "failed": 1}
    # Chunk 1 is the upload's last 5 s: its length is known from the split.
    assert body["report"]["measured"]["gaps_not_transcribed"] == [
        {"start_ms": 30_000, "end_ms": 35_000}
    ]
    assert body["report"]["errors"]["structure"].startswith("no language model")


def test_delete_removes_rows_and_audio(tmp_path) -> None:
    recognizer = SegmentRecognizer()
    recognizer.gate.clear()  # hold transcription: the audio is still on disk
    with TestClient(make_app(tmp_path, recognizer=recognizer)) as client:
        lecture_id = create_lecture(client)
        upload(client, lecture_id, seconds=35)
        assert (tmp_path / "audio" / lecture_id).exists()
        response = client.delete(f"/api/lectures/{lecture_id}", headers=headers())
        assert response.json() == {"deleted": True}
        response = client.get(f"/api/lectures/{lecture_id}", headers=headers())
        assert response.json()["code"] == "LECTURE_NOT_FOUND"
        # The worker may still hold chunk 0 open; it removes it once closed.
        folder = tmp_path / "audio" / lecture_id
        deadline = time.monotonic() + 5
        while folder.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert not folder.exists()


def test_a_bad_plan_is_refused_and_sign_in_off_means_owner_local(tmp_path) -> None:
    plan = {
        "title": "t",
        "subject": "s",
        "purpose": "classroom",
        "audience": "a",
        "expectations": "e",
        "scheduled_start": "2026-12-03T10:00:00",
        "scheduled_end": "2026-12-03T09:00:00",  # before the start
        "topics": [{"name": "x"}],
    }
    with TestClient(make_app(tmp_path, auth=False)) as client:
        response = client.post("/api/lectures", json=plan)
        assert (response.status_code, response.json()["code"]) == (
            422,
            "LECTURE_BAD_PLAN",
        )
        plan["scheduled_end"] = "2026-12-03T11:00:00"
        lecture_id = client.post("/api/lectures", json=plan).json()["id"]
        body = client.get(f"/api/lectures/{lecture_id}").json()
    # No offset given: read in [llm].timezone (Asia/Kolkata).
    assert body["scheduled_start"] == "2026-12-03T10:00:00+05:30"


@pytest.mark.slow
def test_a_real_recording_end_to_end(tmp_path) -> None:
    """The real Whisper model from config.toml on the committed speech
    fixture, through upload, the worker and the report. The model replies
    are scripted: this test spends nothing. Run with: uv run pytest -m slow
    """
    from tests.test_asr_whisper import FIXTURE, real_recognizer

    llm = ScriptedAnalysisLLM([structure({}), NOTES])  # no topics: no judge
    app = make_app(tmp_path, recognizer=real_recognizer(), llm=llm)
    with TestClient(app) as client:
        lecture_id = create_lecture(client)
        response = client.post(
            f"/api/lectures/{lecture_id}/upload",
            content=FIXTURE.read_bytes(),
            headers=headers(),
        )
        assert response.status_code == 202
        client.post(f"/api/lectures/{lecture_id}/finish", headers=headers())
        body = wait_for(client, lecture_id, "ready", "failed", timeout_s=300)
        transcript = client.get(
            f"/api/lectures/{lecture_id}/transcript", headers=headers()
        ).json()
    assert body["status"] == "ready"
    assert transcript and all(s["text"] for s in transcript)
    assert all(s["end_ms"] > s["start_ms"] for s in transcript)
