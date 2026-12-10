"""The history API (vaani/history.py) and the session owner (schema v6).

Rows are written straight into a throwaway database, as the turn log would
leave them, then read through /api/history with test cookies. Who owns a
live session's row is tested in test_turn_log.py (sign-in off: "local") and
here through auth.owner_of (sign-in on: the cookie's email).
"""

import sqlite3
import time

from fastapi.testclient import TestClient

from tests.lecture_fakes import OTHER, OWNER, SECRET, create_lecture, headers, make_app
from vaani.auth import COOKIE_NAME, LOCAL_OWNER, owner_of, sign_cookie
from vaani.config import AuthSettings
from vaani.db import MIGRATIONS, open_db


def add_session(db_file, sid, owner, started, turns=()) -> None:
    """A session row and its turns: (user_text, reply) pairs."""
    conn = sqlite3.connect(db_file)
    conn.execute(
        "INSERT INTO sessions (id, started_at, persona, mode, owner_email) "
        "VALUES (?, ?, 'default', 'vad', ?)",
        (sid, started, owner),
    )
    for i, (said, reply) in enumerate(turns, 1):
        conn.execute(
            "INSERT INTO turns (id, session_id, turn_index, outcome, user_text, "
            "reply_generated) VALUES (?, ?, ?, 'replied', ?, ?)",
            (f"{sid}-{i}", sid, i, said, reply),
        )
    conn.commit()
    conn.close()


def seeded(tmp_path) -> TestClient:
    """An app whose database holds: two of OWNER's conversations, one of
    OTHER's, one from before v6 (no owner) and one of OWNER's with no words."""
    client = TestClient(make_app(tmp_path))
    client.__enter__()  # runs the lifespan: the database exists from here
    db = tmp_path / "v.db"
    add_session(db, "mine-1", OWNER, "2026-12-06 09:00:00.000", [("hello", "hi")])
    add_session(
        db,
        "mine-2",
        OWNER,
        "2026-12-06 10:00:00.000",
        [("what is inertia " * 20, "It is..."), ("thanks", "Welcome.")],
    )
    add_session(db, "theirs", OTHER, "2026-12-06 11:00:00.000", [("yo", "hey")])
    add_session(db, "old", None, "2026-12-06 12:00:00.000", [("before", "v6")])
    add_session(db, "silent", OWNER, "2026-12-06 13:00:00.000", [(None, None)])
    return client


def test_the_list_is_mine_newest_first_and_paginated(tmp_path) -> None:
    client = seeded(tmp_path)
    try:
        create_lecture(client)
        page = client.get("/api/history", headers=headers()).json()
        first = client.get(
            "/api/history?kind=conversations&limit=1&offset=1", headers=headers()
        ).json()
    finally:
        client.__exit__(None, None, None)
    convs = page["conversations"]
    # Not OTHER's, not the one with no owner (before v6), not the silent one.
    assert [c["id"] for c in convs["items"]] == ["mine-2", "mine-1"]
    assert convs["total"] == 2
    newest = convs["items"][0]
    assert newest["started_at"] == "2026-12-06T10:00:00.000Z"
    assert (newest["persona"], newest["mode"], newest["turn_count"]) == (
        "default",
        "vad",
        2,
    )
    assert newest["first_line"].endswith("...") and len(newest["first_line"]) <= 123
    assert [lec["title"] for lec in page["lectures"]["items"]] == ["Newton's laws"]
    assert first == {
        "conversations": {
            "items": [first["conversations"]["items"][0]],
            "total": 2,
            "offset": 1,
            "limit": 1,
        }
    }
    assert first["conversations"]["items"][0]["id"] == "mine-1"


def test_one_conversation_has_every_turn_in_order(tmp_path) -> None:
    client = seeded(tmp_path)
    try:
        body = client.get("/api/history/conversations/mine-2", headers=headers()).json()
    finally:
        client.__exit__(None, None, None)
    assert [
        (t["turn_index"], t["user_text"][:4], t["reply"]) for t in body["turns"]
    ] == [
        (1, "what", "It is..."),
        (2, "than", "Welcome."),
    ]


def test_another_account_gets_404_and_cannot_delete(tmp_path) -> None:
    client = seeded(tmp_path)
    try:
        url = "/api/history/conversations/mine-1"
        seen = client.get(url, headers=headers(OTHER))
        gone = client.delete(url, headers=headers(OTHER))
        old = client.get("/api/history/conversations/old", headers=headers())
        theirs = client.get("/api/history", headers=headers(OTHER)).json()
        still = client.get(url, headers=headers())
    finally:
        client.__exit__(None, None, None)
    for response in (seen, gone, old):  # no owner: not even its owner's
        assert (response.status_code, response.json()["code"]) == (
            404,
            "HISTORY_NOT_FOUND",
        )
    assert [c["id"] for c in theirs["conversations"]["items"]] == ["theirs"]
    assert theirs["lectures"]["items"] == []
    assert still.status_code == 200


def test_delete_removes_the_session_and_its_turns(tmp_path) -> None:
    client = seeded(tmp_path)
    try:
        url = "/api/history/conversations/mine-2"
        deleted = client.delete(url, headers=headers())
        after = client.get(url, headers=headers())
    finally:
        client.__exit__(None, None, None)
    assert deleted.json() == {"deleted": True}
    assert after.status_code == 404
    conn = sqlite3.connect(tmp_path / "v.db")
    left = conn.execute("SELECT session_id FROM turns ORDER BY session_id").fetchall()
    conn.close()
    assert ("mine-2",) not in left and ("mine-1",) in left


def test_history_needs_sign_in(tmp_path) -> None:
    with TestClient(make_app(tmp_path)) as client:
        response = client.get("/api/history")
    assert (response.status_code, response.json()["code"]) == (401, "AUTH_REQUIRED")


def test_the_owner_comes_from_the_cookie() -> None:
    on = AuthSettings(
        enabled=True,
        google_client_id="id",
        session_secret=SECRET,
        allowed_emails=[OWNER],
        allowed_origins=["http://x"],
    )
    good = sign_cookie("sub", OWNER, "T", time.time() + 60, SECRET)
    assert owner_of(good, on) == OWNER
    assert owner_of("tampered.value", on) is None
    assert owner_of(None, AuthSettings(enabled=False)) == LOCAL_OWNER
    assert COOKIE_NAME  # the name the gateway reads it from


def test_a_v5_file_is_migrated_to_v6_and_old_sessions_have_no_owner(tmp_path) -> None:
    path = tmp_path / "v.db"
    conn = sqlite3.connect(path)
    for version in range(1, 6):  # a database as feat/observe-ui left it
        conn.executescript(MIGRATIONS[version].read_text(encoding="utf-8"))
    conn.execute(
        "INSERT INTO sessions (id, started_at, persona, mode) "
        "VALUES ('s1', '2026-12-01 10:00:00.000', 'default', 'vad')"
    )
    conn.commit()
    conn.close()
    conn = open_db(str(path))
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 11  # on to v11
    assert conn.execute("SELECT owner_email FROM sessions").fetchall() == [(None,)]
    conn.close()
