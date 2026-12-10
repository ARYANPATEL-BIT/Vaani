"""The /api/lectures HTTP routes (LECTURE API v0.9, docs/contracts.md section 5).

Every route needs the vaani_session cookie (auth.py). POST and DELETE also
need an allowed Origin, like /auth/logout: a page on another site could
otherwise make the browser send our cookie with a request it forged.

Owner-only: every route that takes an {id} loads the lecture and compares
its owner_email with the cookie's email. Someone else's lecture answers
exactly like a lecture that does not exist (LECTURE_NOT_FOUND), so an id
cannot be probed to learn that it exists.

With [auth] enabled = false (local development) every request belongs to
one owner, "local".
"""

import asyncio
import json
import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from vaani.auth import COOKIE_NAME, LOCAL_OWNER, origin_allowed, read_cookie
from vaani.lectures import audio, completion, summary
from vaani.lectures.store import LectureStore
from vaani.lectures.transcribe import LectureWorker

MB = 1024 * 1024


class LectureError(Exception):
    """An error answer: HTTP status, stable code, message for the user.
    app.py turns it into the shared error shape."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def error_response(_request: Request, exc: LectureError) -> JSONResponse:
    body = {"type": "error", "code": exc.code, "message": exc.message}
    return JSONResponse(body, status_code=exc.status)


def _not_found() -> LectureError:
    return LectureError(404, "LECTURE_NOT_FOUND", "No such lecture.")


# --- request bodies -------------------------------------------------------------


class TopicIn(BaseModel):
    name: str = Field(min_length=1)
    # Optional: the part of the topic this session covers ("only the
    # introduction today"). Its limit is [lecture].max_scope_note_chars.
    scope_note: str = ""


class LectureIn(BaseModel):
    title: str = Field(min_length=1)
    subject: str = Field(min_length=1)
    # An enum of one, so "caregiving" can be added later; any other value
    # is refused with FastAPI's own 422.
    purpose: Literal["classroom"]
    # Who the session is for, in the owner's words ("class 10 cbse").
    audience: str = Field(min_length=1)
    # What the audience should be able to do afterwards. Optional: empty,
    # the analysis infers one bar from the plan (lectures/expectations.py).
    # Its length limit is [lecture].max_expectations_chars, checked in `create`.
    expectations: str = ""
    # The language the model writes the report's text in: tips, study notes,
    # stage 3, inferred expectations ("hi": Hindi in Devanagari). Measured
    # facts and section labels are not translated. Any other value: 422.
    report_language: Literal["en", "hi"] = "en"
    # ISO 8601. Without an offset, the time is read in [llm].timezone.
    scheduled_start: datetime
    scheduled_end: datetime
    topics: list[TopicIn] = Field(min_length=1)


class CompletionIn(BaseModel):
    """ "Which topics did you complete?": the indexes of the planned topics
    completed (any not listed continues next class), or skip = true."""

    completed_topics: list[int] = []
    skip: bool = False


# --- helpers --------------------------------------------------------------------


def signed_in(request: Request) -> None:
    """Runs before every route of this router, BEFORE the body or query is
    validated (a router dependency): a stranger gets 401 or 403, never a
    validation error that describes our API. Stores the owner's email.

    GET only reads; any other method changes something, so it must also
    come from an allowed Origin.
    """
    cfg = request.app.state.settings.auth
    if not cfg.enabled:
        request.state.owner = LOCAL_OWNER
        return
    if request.method != "GET" and not origin_allowed(
        request.headers.get("origin"), cfg
    ):
        raise LectureError(403, "AUTH_BAD_ORIGIN", "This page's origin is not allowed.")
    user = read_cookie(request.cookies.get(COOKIE_NAME), cfg)
    if user is None:
        raise LectureError(401, "AUTH_REQUIRED", "Sign in first.")
    request.state.owner = user["email"]


router = APIRouter(prefix="/api/lectures", dependencies=[Depends(signed_in)])


def _parts(request: Request) -> tuple[LectureStore, LectureWorker]:
    return request.app.state.lecture_store, request.app.state.lecture_worker


async def _own_lecture(request: Request, lecture_id: str) -> dict:
    owner = request.state.owner
    lecture = await request.app.state.lecture_store.lecture(lecture_id)
    if lecture is None or lecture["owner_email"] != owner:
        raise _not_found()
    return lecture


def _aware(value: datetime, request: Request) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=ZoneInfo(request.app.state.settings.llm.timezone))
    return value


def _require_recording(lecture: dict) -> None:
    if lecture["status"] != "recording":
        raise LectureError(
            409, "LECTURE_CONFLICT", "This lecture is finished: it takes no more audio."
        )


async def _receive(request: Request, path, limit_bytes: int) -> int:
    """Stream the request body into `path`; refuse past `limit_bytes`.

    The body arrives in pieces of at most 64 KB; each is written as it
    comes, so a 200 MB upload never sits in memory. A write of one piece is
    a page-cache copy, well under a millisecond, so it stays on the loop.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    with open(path, "wb") as out:
        async for piece in request.stream():
            size += len(piece)
            if size > limit_bytes:
                out.close()  # Windows cannot delete a file that is still open
                path.unlink(missing_ok=True)
                raise LectureError(
                    413, "LECTURE_TOO_LONG", f"Audio over {limit_bytes // MB} MB."
                )
            out.write(piece)
    if size == 0:
        path.unlink(missing_ok=True)
        raise LectureError(422, "LECTURE_BAD_AUDIO", "The request had no audio.")
    return size


# --- routes ---------------------------------------------------------------------


@router.post("", status_code=201)
async def create(body: LectureIn, request: Request) -> dict:
    owner = request.state.owner
    start = _aware(body.scheduled_start, request)
    end = _aware(body.scheduled_end, request)
    if end <= start:
        raise LectureError(
            422, "LECTURE_BAD_PLAN", "The scheduled end must be after the start."
        )
    cfg = request.app.state.settings.lecture
    if len(body.topics) > cfg.max_topics:
        raise LectureError(422, "LECTURE_BAD_PLAN", f"At most {cfg.max_topics} topics.")
    if len(body.expectations) > cfg.max_expectations_chars:
        raise LectureError(
            422,
            "LECTURE_BAD_PLAN",
            f"Expectations: at most {cfg.max_expectations_chars} characters.",
        )
    if any(len(t.scope_note) > cfg.max_scope_note_chars for t in body.topics):
        raise LectureError(
            422,
            "LECTURE_BAD_PLAN",
            f"Today's scope: at most {cfg.max_scope_note_chars} characters a topic.",
        )
    lecture_id = uuid.uuid4().hex
    store, _ = _parts(request)
    await store.create(
        {
            "id": lecture_id,
            "owner_email": owner,
            "title": body.title,
            "subject": body.subject,
            "purpose": body.purpose,
            "audience": body.audience,
            "expectations": body.expectations,
            "report_language": body.report_language,
            "scheduled_start": start.isoformat(),
            "scheduled_end": end.isoformat(),
            "created_at": datetime.now(UTC).isoformat(),
        },
        [t.model_dump() for t in body.topics],
    )
    return {"id": lecture_id}


@router.post("/{lecture_id}/chunks", status_code=202)
async def add_chunk(
    lecture_id: str,
    request: Request,
    seq: int = Query(ge=0),
    offset_ms: int = Query(ge=0),
    recording_started_at: datetime | None = None,
) -> dict:
    lecture = await _own_lecture(request, lecture_id)
    _require_recording(lecture)
    cfg = request.app.state.settings.lecture
    if offset_ms > cfg.max_lecture_minutes * 60_000:
        raise LectureError(
            413,
            "LECTURE_TOO_LONG",
            f"Lectures end at {cfg.max_lecture_minutes} minutes.",
        )
    store, worker = _parts(request)
    # One request at a time per lecture: "is this seq new?" and "store it"
    # must not interleave with a retry of the same seq (idempotency).
    async with worker.lock(lecture_id):
        if await store.chunk(lecture_id, seq) is not None:
            return {"seq": seq, "duplicate": True}
        await _receive(
            request, worker.chunk_path(lecture_id, seq), cfg.max_upload_mb * MB
        )
        await store.add_chunks(
            lecture_id, [{"seq": seq, "offset_ms": offset_ms, "duration_ms": 0}]
        )
    if recording_started_at is not None:
        at = _aware(recording_started_at, request).isoformat()
        await store.set_recording_started(lecture_id, at)
    worker.enqueue(lecture_id, seq)
    return {"seq": seq, "duplicate": False}


@router.post("/{lecture_id}/upload", status_code=202)
async def upload(
    lecture_id: str, request: Request, recording_started_at: datetime | None = None
) -> dict:
    lecture = await _own_lecture(request, lecture_id)
    _require_recording(lecture)
    cfg = request.app.state.settings.lecture
    store, worker = _parts(request)
    async with worker.lock(lecture_id):  # a second upload waits, then fails
        if await store.chunks(lecture_id):
            raise LectureError(
                409, "LECTURE_CONFLICT", "This lecture already has audio."
            )
        folder = worker.lecture_dir(lecture_id)
        source = folder / "upload.part"
        await _receive(request, source, cfg.max_upload_mb * MB)
        try:
            # Decoding and finding pauses take seconds of CPU: off the loop.
            chunks = await asyncio.to_thread(
                audio.split_file,
                source,
                folder,
                cfg,
                request.app.state.lecture_vad,
                request.app.state.settings.vad.threshold,
            )
        except (audio.BadAudioError, audio.TooLongError) as exc:
            worker.remove_audio(lecture_id)
            if isinstance(exc, audio.TooLongError):
                raise LectureError(
                    413, "LECTURE_TOO_LONG", f"Recording {exc}."
                ) from exc
            raise LectureError(422, "LECTURE_BAD_AUDIO", f"{exc}.") from exc
        finally:
            source.unlink(missing_ok=True)
        await store.add_chunks(lecture_id, [asdict(c) for c in chunks])
    if recording_started_at is not None:
        at = _aware(recording_started_at, request).isoformat()
        await store.set_recording_started(lecture_id, at)
    for c in chunks:
        worker.enqueue(lecture_id, c.seq)
    duration_ms = chunks[-1].offset_ms + chunks[-1].duration_ms
    return {"chunks": len(chunks), "duration_ms": duration_ms}


@router.post("/{lecture_id}/finish", status_code=202)
async def finish(
    lecture_id: str, request: Request, body: CompletionIn | None = None
) -> dict:
    """With a body (the upload form's checklist), the completion answer is
    in and the analysis can start. Without one (a live recording), the
    lecture waits for POST /completion, at most [lecture].completion_wait_s."""
    lecture = await _own_lecture(request, lecture_id)
    _require_recording(lecture)
    store, worker = _parts(request)
    if not await store.chunks(lecture_id):
        raise LectureError(
            409, "LECTURE_NOT_READY", "No audio yet: record or upload first."
        )
    count = len(await store.topics(lecture_id))
    done = None if body is None else _completed(body, count)
    at = completion.now_iso()
    await store.finish(lecture_id, at, done, count)
    if done is None:
        worker.completion.start(lecture_id, at)  # the wait can never hang
    await worker.maybe_analyse(lecture_id)  # starts now if nothing is waiting
    return {"status": "processing"}


@router.post("/{lecture_id}/completion", status_code=202)
async def answer_completion(
    lecture_id: str, body: CompletionIn, request: Request
) -> dict:
    """The teacher's answer after a live recording, or their skip."""
    await _own_lecture(request, lecture_id)
    store, worker = _parts(request)
    count = len(await store.topics(lecture_id))
    done = _completed(body, count)
    state = "skipped" if body.skip else "teacher"
    # Stored only while the lecture is waiting: once the timeout (or an
    # earlier answer) has settled it, the analysis already uses that one.
    if not await store.answer(lecture_id, state, done, count):
        raise LectureError(
            409,
            "LECTURE_CONFLICT",
            "The analysis has already started: this lecture is not waiting "
            "for an answer.",
        )
    await worker.maybe_analyse(lecture_id)
    return {"completion": state}


def _completed(body: CompletionIn, count: int) -> list[int]:
    """The completed topic indexes; skip means none. An index that is not a
    planned topic is refused (LECTURE_BAD_PLAN)."""
    if body.skip:
        return []
    if any(not 0 <= i < count for i in body.completed_topics):
        raise LectureError(
            422, "LECTURE_BAD_PLAN", f"A completed topic must be 0 to {count - 1}."
        )
    return sorted(set(body.completed_topics))


@router.get("")
async def list_lectures(request: Request) -> list[dict]:
    store, _ = _parts(request)
    return await store.list_for(request.state.owner)


@router.get("/{lecture_id}")
async def get_lecture(lecture_id: str, request: Request) -> dict:
    lecture = await _own_lecture(request, lecture_id)
    store, _ = _parts(request)
    chunks = await store.chunks(lecture_id)
    report = lecture.pop("report_json")
    lecture.pop("owner_email")
    lecture["completion"] = completion.view(lecture, request.app.state.settings.lecture)
    lecture.pop("finished_at")
    # v0.10: SQLite stores 0/1; the API says false/true.
    lecture["transcribed_locally"] = bool(lecture["transcribed_locally"])
    return {
        **lecture,
        "topics": await store.topics(lecture_id),
        "chunks": {
            status: sum(c["status"] == status for c in chunks)
            for status in ("queued", "done", "failed")
        },
        "report": json.loads(report) if report else None,
    }


@router.get("/{lecture_id}/transcript")
async def transcript(lecture_id: str, request: Request) -> list[dict]:
    await _own_lecture(request, lecture_id)
    store, _ = _parts(request)
    return await store.segments(lecture_id)


@router.get("/{lecture_id}/summary.md")
async def summary_markdown(lecture_id: str, request: Request) -> Response:
    """The whole report as Markdown, built in code (summary.py): no model."""
    lecture = await _own_lecture(request, lecture_id)
    report = json.loads(lecture["report_json"] or "null")
    if report is None or report.get("version") != summary.REPORT_VERSION:
        raise LectureError(
            409, "LECTURE_NOT_READY", "No report in this version to download yet."
        )
    return Response(
        summary.markdown(lecture, report),
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{summary.filename(lecture)}"'
        },
    )


@router.delete("/{lecture_id}")
async def delete(lecture_id: str, request: Request) -> dict:
    await _own_lecture(request, lecture_id)
    store, worker = _parts(request)
    worker.cancel(lecture_id)  # stop its transcription or analysis first
    await store.delete(lecture_id)
    worker.remove_audio(lecture_id)
    return {"deleted": True}
