"""The /api/lectures routes end to end, with a fake recogniser and a scripted
model (tests/lecture_fakes.py): upload, chunks, finish, report, transcript,
delete, owner-only access, retries, and restart recovery.

TestClient is used as a context manager (`with`), which runs the app's
lifespan: that is what starts and stops the lecture worker.
"""

import io
import json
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
    make_app,
    tone,
)

LABELS = json.dumps(
    {
        "labels": [
            {"segment_id": 0, "topic_idx": 0},
            {"segment_id": 1, "topic_idx": 0},
            {"segment_id": 1000, "topic_idx": 1},
            {"segment_id": 1001, "topic_idx": -1},
            {"segment_id": 2000, "topic_idx": 1},
            {"segment_id": 2001, "topic_idx": 9},  # no topic 9: dropped
        ]
    }
)
QUESTIONS = json.dumps(
    {
        "questions": [
            {
                "question_segment_ids": [1000],
                "asked_by": "student",
                "answer_segment_ids": [1001],
                "outcome": "deferred",
            },
            {  # segment 5555 does not exist: dropped by the evidence check
                "question_segment_ids": [5555],
                "asked_by": "student",
                "answer_segment_ids": [],
                "outcome": "not_answered",
            },
        ],
        "addressed_open_items": [],
    }
)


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
    llm = ScriptedAnalysisLLM([LABELS, QUESTIONS])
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
    assert body["chunks"] == {"queued": 0, "done": 3, "failed": 0}
    # Chunk offsets (0, 30 s, 60 s) added to each chunk's own segment times.
    assert [(s["id"], s["start_ms"]) for s in transcript] == [
        (0, 1000), (1, 5000), (1000, 31000), (1001, 35000), (2000, 61000), (2001, 65000)
    ]  # fmt: skip
    # The last chunk is 5 s long; the fake says its 2nd segment ends at 9 s.
    # Clamped to the chunk: it ends where the audio does, at 65 s.
    assert transcript[-1]["end_ms"] == 65000
    report = body["report"]
    assert report["errors"] == {}
    assert report["note"] == "only speech the microphone picked up clearly is analysed"
    assert len(llm.calls) == 2  # one window: one topic and one question request
    assert [t["segment_ids"] for t in report["topics"]] == [[0, 1], [1000, 2000]]
    # 0.1 min of 2 planned: under missed_ratio, worded as what the audio shows.
    assert {t["status"] for t in report["topics"]} == {"not_found_in_recording"}
    assert report["coverage"]["not_found"] == ["First law", "Second law"]
    assert report["off_topic_minutes"] == 0.1  # 1001 (-1) and 2001 (dropped)
    assert report["dropped_findings"] == 2  # label for topic 9, question 5555
    assert report["questions"] == [
        {
            "outcome": "deferred",
            "asked_by": "student",
            "asked_by_is_guess": True,
            "question_segment_ids": [1000],
            "answer_segment_ids": [1001],
            "at_ms": 31000,
        }
    ]
    # The open item quotes OUR transcript, not the model.
    assert report["open_items"][0]["text"] == "call 2 part one"
    # Recording began 10:03 (+05:30 from [llm].timezone), speech 1 s later.
    assert report["timing"]["late_minutes"] == 3.0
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


def test_an_invalid_reply_is_retried_once_then_the_section_fails(tmp_path) -> None:
    # Topics: invalid, then valid. Questions: invalid twice.
    llm = ScriptedAnalysisLLM(["not json", LABELS, '{"questions": 3}', "{}"])
    with TestClient(make_app(tmp_path, llm=llm)) as client:
        lecture_id = create_lecture(client)
        upload(client, lecture_id, seconds=5)
        client.post(f"/api/lectures/{lecture_id}/finish", headers=headers())
        body = wait_for(client, lecture_id, "ready", "failed")
    report = body["report"]
    assert len(llm.calls) == 4
    assert "Your previous reply was not valid" in llm.calls[1][-1].content
    assert report["topics"] is not None
    assert report["questions"] is None
    assert "invalid twice" in report["errors"]["questions"]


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
    assert body["report"]["gaps_not_transcribed"] == [
        {"start_ms": 30_000, "end_ms": 35_000}
    ]
    assert body["report"]["errors"]["topics"].startswith("no language model")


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
        "audience": "a",
        "scheduled_start": "2026-12-03T10:00:00",
        "scheduled_end": "2026-12-03T09:00:00",  # before the start
        "topics": [{"name": "x", "planned_minutes": 1}],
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

    llm = ScriptedAnalysisLLM(['{"labels": []}', QUESTIONS])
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
