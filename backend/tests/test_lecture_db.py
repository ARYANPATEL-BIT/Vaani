"""Lecture mode's storage: the v1 -> v2 schema migration, the waitable
writer, restart recovery, and Groq's transcribe_segments over the wire
(one forced request, paced, with lecture mode's own cap).
"""

import asyncio
import json
import sqlite3
import time

import httpx
from fastapi.testclient import TestClient
from pydantic import SecretStr

from tests.lecture_fakes import (
    SegmentRecognizer,
    create_lecture,
    headers,
    make_app,
)
from tests.test_asr_groq import KEY, PCM, form_fields, groq_cfg
from tests.test_lecture_api import upload, wait_for
from vaani.asr import build_lecture_recognizer
from vaani.asr.groq import GroqRecognizer
from vaani.config import Settings
from vaani.db import SCHEMA_PATH, DbWriter, open_db
from vaani.spend import RequestCap

LECTURE_TABLES = {"lectures", "lecture_topics", "lecture_chunks", "lecture_segments"}


def tables(conn) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}


def test_a_v1_file_is_migrated_to_v2_and_keeps_its_rows(tmp_path) -> None:
    path = tmp_path / "v.db"
    # A database exactly as dev's code left it: schema.sql only, version 1.
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    # A v1 row: no owner_email column yet (that is v6), so not INSERT_SESSION.
    conn.execute(
        "INSERT INTO sessions (id, started_at, persona, mode) "
        "VALUES ('s1', '2026-12-01', 'default', 'vad')"
    )
    conn.commit()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
    assert not LECTURE_TABLES & tables(conn)
    conn.close()

    conn = open_db(str(path))  # v1 -> v2 -> v3 (input) -> v4 (purpose) ... -> v9
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 11
    assert LECTURE_TABLES <= tables(conn)
    assert conn.execute("SELECT id FROM sessions").fetchall() == [("s1",)]
    conn.close()
    conn = open_db(str(path))  # a file at the newest version runs no script
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 11
    conn.close()


def test_a_v7_file_gets_speech_json_null_for_its_old_chunks(tmp_path) -> None:
    path = tmp_path / "v.db"
    open_db(str(path)).close()
    # Back to v7 by hand: drop what v9 and v8 added, as a v7 file has it.
    raw = sqlite3.connect(path)
    raw.executescript(
        V9_UNDO + "ALTER TABLE lecture_chunks DROP COLUMN speech_json;"
        "PRAGMA user_version = 7;"
        "INSERT INTO lecture_chunks (lecture_id, seq, offset_ms, duration_ms, "
        "status) VALUES ('L', 0, 0, 30000, 'done');"
    )
    raw.commit()
    raw.close()
    conn = open_db(str(path))
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 11
    # NULL: nothing measured, so the report counts no pause in this chunk.
    assert conn.execute("SELECT speech_json FROM lecture_chunks").fetchall() == [
        (None,)
    ]
    conn.close()


def test_submit_runs_a_group_as_one_transaction(tmp_path) -> None:
    path = str(tmp_path / "v.db")
    writer = DbWriter(open_db(path), close_timeout_s=2.0)
    insert = (
        "INSERT INTO lecture_topics (lecture_id, idx, name) VALUES (:id, :idx, 'x')"
    )
    ok = writer.submit(
        "two", [(insert, {"id": "a", "idx": 0}), (insert, {"id": "a", "idx": 1})]
    )
    assert ok.result(timeout=2) == 2
    # The second row repeats a primary key: the first must roll back too.
    bad = writer.submit(
        "dup", [(insert, {"id": "b", "idx": 0}), (insert, {"id": "b", "idx": 0})]
    )
    assert isinstance(bad.exception(timeout=2), sqlite3.IntegrityError)
    writer.close()
    conn = sqlite3.connect(path)
    rows = conn.execute("SELECT lecture_id, idx FROM lecture_topics").fetchall()
    assert rows == [("a", 0), ("a", 1)]
    conn.close()


def test_a_restart_requeues_the_chunks_still_queued(tmp_path) -> None:
    held = SegmentRecognizer()
    held.gate.clear()  # nothing finishes before the "crash"
    with TestClient(make_app(tmp_path, recognizer=held)) as client:
        lecture_id = create_lecture(client)
        upload(client, lecture_id, seconds=65)
        client.post(f"/api/lectures/{lecture_id}/finish", headers=headers())
        deadline = time.monotonic() + 5
        while held.calls == 0 and time.monotonic() < deadline:
            time.sleep(0.01)
    # Leaving `with` stopped the server mid-chunk: all 3 are still queued,
    # and their audio is still on disk.
    assert len(list((tmp_path / "audio" / lecture_id).glob("*.audio"))) == 3

    fresh = SegmentRecognizer()
    with TestClient(make_app(tmp_path, recognizer=fresh)) as client:
        body = wait_for(client, lecture_id, "ready", "failed")
    assert body["chunks"] == {"queued": 0, "done": 3, "failed": 0}
    assert fresh.calls == 3
    assert json.dumps(body["report"])  # analysis ran after the restart too


def test_groq_segments_are_one_forced_verbose_request() -> None:
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(form_fields(request))
        return httpx.Response(
            200,
            json={
                "text": "ignored",
                "segments": [
                    {"start": 0.0, "end": 2.48, "text": " pehla vakya "},
                    {"start": 2.48, "end": 3.0, "text": "  "},  # empty: skipped
                    {"start": 3.0, "end": 5.5, "text": " doosra"},
                ],
            },
        )

    cap = RequestCap(10)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    recognizer = GroqRecognizer(groq_cfg(pick=True), 16000, SecretStr(KEY), cap, client)
    # pick_language=True ([lecture].pick_language) is declined: one request.
    segments = asyncio.run(recognizer.transcribe_segments(PCM, asyncio.Event(), True))
    assert [(s.start_ms, s.end_ms, s.text, s.language) for s in segments] == [
        (0, 2480, "pehla vakya", "hi"),
        (3000, 5500, "doosra", "hi"),
    ]
    # One request even with pick_language on: forced language, verbose_json.
    assert len(seen) == 1 and cap.used == 1
    assert seen[0]["response_format"] == b"verbose_json"
    assert seen[0]["language"] == b"hi"


def test_groq_lecture_requests_are_paced_and_a_wait_can_be_cancelled() -> None:
    sent: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(time.monotonic())
        return httpx.Response(200, json={"text": "", "segments": []})

    cap = RequestCap(10)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    recognizer = GroqRecognizer(
        groq_cfg(), 16000, SecretStr(KEY), cap, client, min_interval_s=0.3
    )

    async def scenario() -> list | None:
        await recognizer.transcribe_segments(PCM, asyncio.Event(), True)
        await recognizer.transcribe_segments(PCM, asyncio.Event(), True)
        # A third call must wait 0.3 s for its slot; the lecture is deleted
        # (token set) during that wait: nothing is sent, nothing counted.
        cancel = asyncio.Event()
        asyncio.get_running_loop().call_later(0.05, cancel.set)
        return await recognizer.transcribe_segments(PCM, cancel, True)

    assert asyncio.run(scenario()) is None
    assert len(sent) == 2 and cap.used == 2
    assert sent[1] - sent[0] >= 0.29  # monotonic clock, small rounding


def test_lecture_recognizer_is_separate_for_groq_and_shared_for_whisper() -> None:
    lecture = Settings(_env_file=None).lecture
    live = GroqRecognizer(groq_cfg(), 16000, SecretStr(KEY), RequestCap(200))
    built = build_lecture_recognizer(groq_cfg(), lecture, 16000, SecretStr(KEY), live)
    assert built is not live
    assert built._cap is not live._cap
    assert built._cap.limit == lecture.groq_max_requests_per_process
    assert built._min_interval_s == lecture.groq_min_interval_s
    whisper_cfg = groq_cfg(engine="faster-whisper")
    shared = SegmentRecognizer()  # stands in for the loaded Whisper model
    assert build_lecture_recognizer(whisper_cfg, lecture, 16000, None, shared) is shared


# What schema_v11.sql adds, dropped again: a file as v10 left it.
V11_UNDO = (
    "DROP TABLE provider_usage; ALTER TABLE lectures DROP COLUMN transcribed_locally;"
)
# What schema_v10.sql adds, dropped again, after V11_UNDO: a file as v9 left it.
V10_UNDO = V11_UNDO + (
    "DROP TABLE interview_answers; DROP TABLE interview_questions; "
    "DROP TABLE interview_lectures; DROP TABLE interviews;"
)
# What schema_v9.sql adds, dropped again, after V10_UNDO (a new file starts
# at the newest version): a file as v8 left it.
V9_UNDO = V10_UNDO + (
    "ALTER TABLE lectures DROP COLUMN completion;"
    "ALTER TABLE lectures DROP COLUMN finished_at;"
    "ALTER TABLE lecture_topics DROP COLUMN completed;"
)


def test_a_v8_file_gets_completion_null_for_its_old_lectures(tmp_path) -> None:
    path = tmp_path / "v.db"
    open_db(str(path)).close()
    raw = sqlite3.connect(path)
    raw.executescript(
        V9_UNDO + "PRAGMA user_version = 8;"
        "INSERT INTO lectures (id, owner_email, title, subject, purpose, audience, "
        "expectations, report_language, scheduled_start, scheduled_end, status, "
        "created_at) VALUES ('L', 'o', 't', 's', 'classroom', 'a', '', 'en', "
        "'2026-12-01T10:00', '2026-12-01T11:00', 'ready', '2026-12-01');"
        "INSERT INTO lecture_topics (lecture_id, idx, name) VALUES ('L', 0, 'T');"
    )
    raw.commit()
    raw.close()
    conn = open_db(str(path))
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 11
    # NULL everywhere: an old lecture is analysed exactly as before v9.
    assert conn.execute("SELECT completion, finished_at FROM lectures").fetchall() == [
        (None, None)
    ]
    assert conn.execute("SELECT completed FROM lecture_topics").fetchall() == [(None,)]
    conn.close()
