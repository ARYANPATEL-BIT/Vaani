"""Lecture rows in SQLite: every read and write lecture mode makes.

WRITES go through the process's one DbWriter (vaani/db.py), like the turn
log's, so they never compete with it for SQLite's single write lock. Unlike
the turn log, a lecture route waits for its write to be committed
(`DbWriter.submit` returns a Future): "201 created" must mean the row is
really there for the next request.

READS open their own short-lived, read-only connection on a worker thread
(asyncio.to_thread). WAL mode lets a reader run while the writer writes, and
a fresh connection per read means no connection is ever shared between
threads.

Raw audio never comes here: only text and numbers (schema_v2.sql).
"""

import asyncio
import json
import sqlite3
from pathlib import Path

from vaani.db import DbWriter, Statement

# Segment ids are seq * SEGMENTS_PER_CHUNK + index within the chunk: unique
# and in time order, and a retried chunk gets the same ids again. Whisper
# gives a few dozen segments for 30 s of speech, far below this.
SEGMENTS_PER_CHUNK = 1000

_INSERT_SEGMENT = (
    "INSERT OR REPLACE INTO lecture_segments "
    "(lecture_id, id, start_ms, end_ms, text, language, loudness_db, "
    "wpm, loudness_sd_db, pitch_sd_st) "
    "SELECT :lecture_id, :id, :start_ms, :end_ms, :text, :language, :loudness_db, "
    ":wpm, :loudness_sd_db, :pitch_sd_st "
    # Only while the chunk still exists: a lecture deleted mid-transcription
    # leaves no orphan segments behind (the writer runs in order, so this is
    # exact, not a race).
    "WHERE EXISTS (SELECT 1 FROM lecture_chunks "
    "WHERE lecture_id = :lecture_id AND seq = :seq)"
)


class LectureStore:
    def __init__(self, writer: DbWriter, db_file: Path) -> None:
        self._writer = writer
        # mode=ro: these connections can only read; as_uri() escapes spaces.
        self._uri = f"{db_file.resolve().as_uri()}?mode=ro"

    # --- plumbing -------------------------------------------------------------

    async def _write(self, name: str, statements: list[Statement]) -> int:
        """Queue on the writer thread and wait until committed; rows changed."""
        return await asyncio.wrap_future(self._writer.submit(name, statements))

    def _read_sync(self, sql: str, params: dict) -> list[dict]:
        conn = sqlite3.connect(self._uri, uri=True)
        try:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(sql, params)]
        finally:
            conn.close()

    async def _read(self, sql: str, **params) -> list[dict]:
        return await asyncio.to_thread(self._read_sync, sql, params)

    # --- lectures -------------------------------------------------------------

    async def create(self, lecture: dict, topics: list[dict]) -> None:
        statements: list[Statement] = [
            (
                "INSERT INTO lectures (id, owner_email, title, subject, purpose, "
                "audience, expectations, report_language, scheduled_start, "
                "scheduled_end, status, created_at) VALUES (:id, :owner_email, "
                ":title, :subject, :purpose, :audience, :expectations, "
                ":report_language, :scheduled_start, :scheduled_end, "
                "'recording', :created_at)",
                lecture,
            )
        ]
        statements += [
            (
                "INSERT INTO lecture_topics (lecture_id, idx, name, scope_note) "
                "VALUES (:lecture_id, :idx, :name, :scope_note)",
                {"lecture_id": lecture["id"], "idx": i, **topic},
            )
            for i, topic in enumerate(topics)
        ]
        await self._write("create_lecture", statements)

    async def lecture(self, lecture_id: str) -> dict | None:
        rows = await self._read("SELECT * FROM lectures WHERE id = :id", id=lecture_id)
        return rows[0] if rows else None

    async def list_for(self, owner: str) -> list[dict]:
        return await self._read(
            "SELECT id, title, subject, purpose, audience, status, scheduled_start, "
            "created_at FROM lectures WHERE owner_email = :owner "
            "ORDER BY created_at DESC",
            owner=owner,
        )

    async def topics(self, lecture_id: str) -> list[dict]:
        return await self._read(
            "SELECT idx, name, scope_note FROM lecture_topics "
            "WHERE lecture_id = :id ORDER BY idx",
            id=lecture_id,
        )

    async def set_status(
        self,
        lecture_id: str,
        status: str,
        error: str | None = None,
        report_json: str | None = None,
    ) -> None:
        await self._write(
            f"lecture_{status}",
            [
                (
                    "UPDATE lectures SET status = :status, error = :error, "
                    "report_json = :report WHERE id = :id",
                    {
                        "id": lecture_id,
                        "status": status,
                        "error": error,
                        "report": report_json,
                    },
                )
            ],
        )

    async def set_recording_started(self, lecture_id: str, at: str) -> None:
        """The first value given wins: offset 0 happens only once."""
        await self._write(
            "recording_started",
            [
                (
                    "UPDATE lectures SET recording_started_at = :at "
                    "WHERE id = :id AND recording_started_at IS NULL",
                    {"id": lecture_id, "at": at},
                )
            ],
        )

    async def processing_lectures(self) -> list[str]:
        rows = await self._read("SELECT id FROM lectures WHERE status = 'processing'")
        return [row["id"] for row in rows]

    async def earlier_reports(
        self, owner: str, subject: str, audience: str, before: str
    ) -> list[dict]:
        """Earlier finished lectures of the same class, oldest first."""
        return await self._read(
            "SELECT id, report_json FROM lectures WHERE owner_email = :owner "
            "AND subject = :subject AND audience = :audience AND status = 'ready' "
            "AND created_at < :before ORDER BY created_at",
            owner=owner,
            subject=subject,
            audience=audience,
            before=before,
        )

    async def delete(self, lecture_id: str) -> None:
        params = {"id": lecture_id}
        await self._write(
            "delete_lecture",
            [
                (f"DELETE FROM {table} WHERE lecture_id = :id", params)
                for table in ("lecture_segments", "lecture_chunks", "lecture_topics")
            ]
            + [("DELETE FROM lectures WHERE id = :id", params)],
        )

    # --- chunks ---------------------------------------------------------------

    async def add_chunks(self, lecture_id: str, chunks: list[dict]) -> int:
        """Queue chunks {seq, offset_ms, duration_ms}; a seq that already
        exists is left as it is. Returns how many were new."""
        return await self._write(
            "add_chunks",
            [
                (
                    "INSERT OR IGNORE INTO lecture_chunks "
                    "(lecture_id, seq, offset_ms, duration_ms, status) "
                    "VALUES (:lecture_id, :seq, :offset_ms, :duration_ms, 'queued')",
                    {"lecture_id": lecture_id, **chunk},
                )
                for chunk in chunks
            ],
        )

    async def chunk(self, lecture_id: str, seq: int) -> dict | None:
        rows = await self._read(
            "SELECT * FROM lecture_chunks WHERE lecture_id = :id AND seq = :seq",
            id=lecture_id,
            seq=seq,
        )
        return rows[0] if rows else None

    async def chunks(self, lecture_id: str) -> list[dict]:
        return await self._read(
            "SELECT seq, offset_ms, duration_ms, status, error, speech_json "
            "FROM lecture_chunks WHERE lecture_id = :id ORDER BY seq",
            id=lecture_id,
        )

    async def queued_chunks(self) -> list[dict]:
        """Every chunk still waiting, oldest lecture first (startup re-queue)."""
        return await self._read(
            "SELECT c.lecture_id, c.seq FROM lecture_chunks c "
            "JOIN lectures l ON l.id = c.lecture_id "
            "WHERE c.status = 'queued' ORDER BY l.created_at, c.seq"
        )

    async def finish_chunk(
        self,
        lecture_id: str,
        seq: int,
        duration_ms: int,
        segments: list[dict],
        speech: list[list[int]],
    ) -> None:
        """The chunk's segments, its speech runs (absolute [start_ms, end_ms]
        pairs, lectures/speech.py) and its 'done' mark, in one transaction."""
        key = {"lecture_id": lecture_id, "seq": seq}
        statements: list[Statement] = [
            (_INSERT_SEGMENT, {**key, **segment}) for segment in segments
        ]
        statements.append(
            (
                "UPDATE lecture_chunks SET status = 'done', error = NULL, "
                "duration_ms = :duration_ms, speech_json = :speech "
                "WHERE lecture_id = :lecture_id AND seq = :seq",
                {**key, "duration_ms": duration_ms, "speech": json.dumps(speech)},
            )
        )
        await self._write("finish_chunk", statements)

    async def fail_chunk(self, lecture_id: str, seq: int, error: str) -> None:
        await self._write(
            "fail_chunk",
            [
                (
                    "UPDATE lecture_chunks SET status = 'failed', error = :error "
                    "WHERE lecture_id = :lecture_id AND seq = :seq",
                    {"lecture_id": lecture_id, "seq": seq, "error": error},
                )
            ],
        )

    # --- segments -------------------------------------------------------------

    async def segments(self, lecture_id: str) -> list[dict]:
        return await self._read(
            "SELECT id, start_ms, end_ms, text, language, loudness_db, "
            "wpm, loudness_sd_db, pitch_sd_st "
            "FROM lecture_segments WHERE lecture_id = :id ORDER BY start_ms, id",
            id=lecture_id,
        )
