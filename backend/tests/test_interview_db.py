"""Schema v10 (vaani/schema_v10.sql): a v9 file migrates with its rows
untouched, and the interview store's guarded state changes."""

import asyncio
import sqlite3

from tests.test_lecture_db import V10_UNDO
from vaani.db import SCHEMA_VERSION, DbWriter, open_db
from vaani.interviews.store import InterviewStore

V9_ROWS = (
    "INSERT INTO lectures (id, owner_email, title, subject, audience, "
    "scheduled_start, scheduled_end, status, created_at, report_json, "
    "completion) VALUES ('lec1', 'a@b.c', 'Newton', 'Physics', 'class 9', "
    "'2026-12-01T10:00:00+05:30', '2026-12-01T11:00:00+05:30', 'ready', "
    "'2026-12-01T05:00:00+00:00', '{\"version\": 3}', 'teacher');"
    "INSERT INTO lecture_topics (lecture_id, idx, name, scope_note, completed) "
    "VALUES ('lec1', 0, 'First law', '', 1);"
    "INSERT INTO sessions (id, started_at, persona, mode, owner_email) "
    "VALUES ('s1', '2026-12-01 10:00:00.000', 'default', 'vad', 'a@b.c');"
)
TABLES = (
    "lectures",
    "lecture_topics",
    "lecture_chunks",
    "lecture_segments",
    "sessions",
    "turns",
)


def dump(path) -> dict:
    conn = sqlite3.connect(path)
    try:
        return {t: conn.execute(f"SELECT * FROM {t}").fetchall() for t in TABLES}
    finally:
        conn.close()


def test_a_v9_file_migrates_to_v10_and_keeps_every_row(tmp_path) -> None:
    path = tmp_path / "v.db"
    conn = open_db(str(path))
    conn.executescript(
        V10_UNDO + "PRAGMA user_version = 9;" + V9_ROWS
    )  # a v9 file, as v9 left it
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
    conn.close()
    before = dump(path)
    conn = open_db(str(path))
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION == 11
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
    conn.close()
    assert {
        "interviews",
        "interview_lectures",
        "interview_questions",
        "interview_answers",
    } <= names
    after = dump(path)
    # v11 then adds lectures.transcribed_locally, 0 for every old lecture.
    assert [row[-1] for row in after["lectures"]] == [0] * len(before["lectures"])
    after["lectures"] = [row[:-1] for row in after["lectures"]]
    assert after == before
    assert before["lectures"] and before["sessions"]


def test_state_changes_are_guarded_so_only_one_caller_wins(tmp_path) -> None:
    path = tmp_path / "v.db"
    writer = DbWriter(open_db(str(path)), 2.0)
    store = InterviewStore(writer, path)

    async def scenario() -> None:
        await store.create(
            {
                "id": "i1",
                "owner_email": "a@b.c",
                "mode": "single",
                "input": "text",
                "settings_json": "{}",
                "created_at": "2026-12-08T10:00:00+00:00",
            },
            [{"lecture_id": "lec1", "title": "Newton"}],
        )
        # Not planned yet: nothing to end.
        assert not await store.end("i1", "student_ended")
        question = {
            "sources": [],
            "type": "conceptual",
            "difficulty": "easy",
            "text": "Why?",
            "hint": None,
            "key_points": [],
        }
        await store.planned("i1", [question], {"lec1": 1}, {"dropped": {}})
        await store.save_answer(
            "i1",
            0,
            {
                "status": "answered",
                "answer_text": "because",
                "follow_up_text": None,
                "follow_up_answer": None,
                "hint_used": 0,
                "repeats": 0,
            },
        )
        assert await store.end("i1", "student_ended")
        assert not await store.end("i1", "disconnect")  # the first end won
        row = await store.interview("i1")
        assert (row["state"], row["end_reason"]) == ("scoring", "student_ended")
        assert (await store.lectures("i1"))[0]["quota"] == 1
        assert (await store.answers("i1"))[0]["answer_text"] == "because"
        await store.score_failed("i1", "boom")
        assert await store.rescore("i1") and not await store.rescore("i1")

    asyncio.run(scenario())
    writer.close()
