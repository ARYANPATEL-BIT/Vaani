"""The history page's API: /api/history (docs/contracts.md section 6).

One signed-in account's past voice conversations and lectures, newest first,
one page at a time; one conversation's turns; and deleting a conversation.
Lectures are opened and deleted through the lecture routes
(lectures/api.py), which are owner-only already.

Owner-only, like /api/lectures: the same router dependency
(lectures.api.signed_in) checks the cookie, and the Origin on DELETE, before
anything else, and stores the email. A conversation belongs to the account
whose email is on its sessions row (schema v6, written at session start by
turn_log.py). Someone else's id, and a session from before v6 (no owner),
answer 404 HISTORY_NOT_FOUND, exactly like an id that does not exist.

Reads open a short-lived read-only connection on a worker thread (as
lectures/store.py does); the delete goes through the process's one writer
thread (db.DbWriter), the turns and the session in one transaction.
"""

import asyncio
import sqlite3
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request

from vaani.db import DbWriter
from vaani.lectures.api import LectureError, signed_in
from vaani.lectures.sections import excerpt

# A conversation worth listing has at least one turn with the user's words.
_SPOKEN = "SELECT 1 FROM turns t WHERE t.session_id = s.id AND t.user_text IS NOT NULL"


def _iso(utc: str | None) -> str | None:
    """'2026-12-06 10:00:00.000' (UTC, as turn_log.py writes it) -> ISO 8601
    with a Z, which a browser's Date reads as UTC."""
    return utc.replace(" ", "T") + "Z" if utc else None


class HistoryStore:
    def __init__(self, writer: DbWriter, db_file: Path) -> None:
        self._writer = writer
        self._uri = f"{db_file.resolve().as_uri()}?mode=ro"  # read-only

    def _read_sync(self, sql: str, params: dict) -> list[dict]:
        conn = sqlite3.connect(self._uri, uri=True)
        try:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(sql, params)]
        finally:
            conn.close()

    async def _read(self, sql: str, **params) -> list[dict]:
        return await asyncio.to_thread(self._read_sync, sql, params)

    async def conversations(
        self, owner: str, offset: int, limit: int, line_chars: int
    ) -> dict:
        rows = await self._read(
            "SELECT s.id, s.started_at, s.persona, s.mode, "
            "(SELECT COUNT(*) FROM turns t WHERE t.session_id = s.id "
            " AND t.user_text IS NOT NULL) AS turn_count, "
            "(SELECT t.user_text FROM turns t WHERE t.session_id = s.id "
            " AND t.user_text IS NOT NULL ORDER BY t.turn_index LIMIT 1) "
            " AS first_line "
            f"FROM sessions s WHERE s.owner_email = :owner AND EXISTS ({_SPOKEN}) "
            "ORDER BY s.started_at DESC LIMIT :limit OFFSET :offset",
            owner=owner,
            limit=limit,
            offset=offset,
        )
        total = await self._read(
            "SELECT COUNT(*) AS n FROM sessions s "
            f"WHERE s.owner_email = :owner AND EXISTS ({_SPOKEN})",
            owner=owner,
        )
        items = [
            {
                **row,
                "started_at": _iso(row["started_at"]),
                "first_line": excerpt(row["first_line"], line_chars),
            }
            for row in rows
        ]
        return {
            "items": items,
            "total": total[0]["n"],
            "offset": offset,
            "limit": limit,
        }

    async def lectures(self, owner: str, offset: int, limit: int) -> dict:
        items = await self._read(
            "SELECT id, title, subject, status, scheduled_start, created_at "
            "FROM lectures WHERE owner_email = :owner "
            "ORDER BY created_at DESC LIMIT :limit OFFSET :offset",
            owner=owner,
            limit=limit,
            offset=offset,
        )
        total = await self._read(
            "SELECT COUNT(*) AS n FROM lectures WHERE owner_email = :owner",
            owner=owner,
        )
        return {
            "items": items,
            "total": total[0]["n"],
            "offset": offset,
            "limit": limit,
        }

    async def conversation(self, owner: str, session_id: str) -> dict | None:
        rows = await self._read(
            "SELECT id, started_at, ended_at, persona, mode FROM sessions "
            "WHERE id = :id AND owner_email = :owner",
            id=session_id,
            owner=owner,
        )
        if not rows:
            return None  # none, someone else's, or from before v6: all the same
        turns = await self._read(
            "SELECT turn_index, outcome, input, user_text, "
            "reply_generated AS reply FROM turns WHERE session_id = :id "
            "ORDER BY turn_index",
            id=session_id,
        )
        session = rows[0]
        return {
            **session,
            "started_at": _iso(session["started_at"]),
            "ended_at": _iso(session["ended_at"]),
            "turns": turns,
        }

    async def delete_conversation(self, session_id: str) -> None:
        """Turns first: their session_id REFERENCES sessions(id)."""
        params = {"id": session_id}
        await asyncio.wrap_future(
            self._writer.submit(
                "delete_conversation",
                [
                    ("DELETE FROM turns WHERE session_id = :id", params),
                    ("DELETE FROM sessions WHERE id = :id", params),
                ],
            )
        )


router = APIRouter(prefix="/api/history", dependencies=[Depends(signed_in)])


def _not_found() -> LectureError:
    return LectureError(404, "HISTORY_NOT_FOUND", "No such conversation.")


@router.get("")
async def history(
    request: Request,
    kind: Literal["all", "conversations", "lectures"] = "all",
    offset: int = Query(0, ge=0),
    limit: int | None = Query(None, ge=1),
) -> dict:
    """One page of conversations and/or lectures, newest first. `limit`
    defaults to [history].page_size and is cut to max_page_size."""
    cfg = request.app.state.settings.history
    limit = min(limit or cfg.page_size, cfg.max_page_size)
    store: HistoryStore = request.app.state.history_store
    owner = request.state.owner
    out: dict = {}
    if kind in ("all", "conversations"):
        out["conversations"] = await store.conversations(
            owner, offset, limit, cfg.first_line_chars
        )
    if kind in ("all", "lectures"):
        out["lectures"] = await store.lectures(owner, offset, limit)
    return out


@router.get("/conversations/{session_id}")
async def conversation(session_id: str, request: Request) -> dict:
    store: HistoryStore = request.app.state.history_store
    found = await store.conversation(request.state.owner, session_id)
    if found is None:
        raise _not_found()
    return found


@router.delete("/conversations/{session_id}")
async def delete_conversation(session_id: str, request: Request) -> dict:
    store: HistoryStore = request.app.state.history_store
    if await store.conversation(request.state.owner, session_id) is None:
        raise _not_found()
    await store.delete_conversation(session_id)
    return {"deleted": True}
