"""Lecture mode's storage: the v1 -> v2 schema migration, the waitable
writer, restart recovery, and Groq's transcribe_segments over the wire.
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
from vaani.asr.groq import GroqRecognizer
from vaani.db import INSERT_SESSION, SCHEMA_PATH, DbWriter, open_db
from vaani.spend import RequestCap

LECTURE_TABLES = {"lectures", "lecture_topics", "lecture_chunks", "lecture_segments"}


def tables(conn) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}


def test_a_v1_file_is_migrated_to_v2_and_keeps_its_rows(tmp_path) -> None:
    path = tmp_path / "v.db"
    # A database exactly as dev's code left it: schema.sql only, version 1.
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.execute(
        INSERT_SESSION,
        {"id": "s1", "started_at": "2026-12-01", "persona": "default", "mode": "vad"},
    )
    conn.commit()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
    assert not LECTURE_TABLES & tables(conn)
    conn.close()

    conn = open_db(str(path))
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
    assert LECTURE_TABLES <= tables(conn)
    assert conn.execute("SELECT id FROM sessions").fetchall() == [("s1",)]
    conn.close()
    conn = open_db(str(path))  # a v2 file runs no script again
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
    conn.close()


def test_submit_runs_a_group_as_one_transaction(tmp_path) -> None:
    path = str(tmp_path / "v.db")
    writer = DbWriter(open_db(path), close_timeout_s=2.0)
    insert = (
        "INSERT INTO lecture_topics (lecture_id, idx, name, planned_minutes) "
        "VALUES (:id, :idx, 'x', 1)"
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
    segments = asyncio.run(recognizer.transcribe_segments(PCM, asyncio.Event()))
    assert [(s.start_ms, s.end_ms, s.text, s.language) for s in segments] == [
        (0, 2480, "pehla vakya", "hi"),
        (3000, 5500, "doosra", "hi"),
    ]
    # One request even with pick_language on: forced language, verbose_json.
    assert len(seen) == 1 and cap.used == 1
    assert seen[0]["response_format"] == b"verbose_json"
    assert seen[0]["language"] == b"hi"
