"""The /api/interviews HTTP routes (INTERVIEW API v0.1, docs/contracts.md
section 7).

Signed-in and owner-only, exactly like /api/lectures: the same router
dependency (lectures.api.signed_in) checks the cookie, and the Origin on
POST, before anything else. A lecture or an interview of someone else
answers exactly like one that does not exist.

Planning and scoring run in the background (jobs.py): POST /api/interviews
answers 202 with state 'planning', and the page polls GET .../{id}. Before
the interview has ended, GET .../{id} shows each question's text but never
its key points or hint: those are the answer.

The interview SESSION itself runs on the talk WebSocket (SHARED PROTOCOL
v0.14, interviews/interviewer.py); the end route also stops a live one.
"""

import json
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from vaani.interviews import planner, report_md, sources
from vaani.interviews.jobs import InterviewJobs
from vaani.interviews.report import REPORT_VERSION
from vaani.interviews.store import InterviewStore, now_iso
from vaani.lectures.api import LectureError, signed_in

ENDED = ("scoring", "scored", "score_failed")


class InterviewIn(BaseModel):
    lecture_ids: list[str] = Field(min_length=1)
    question_count: int
    difficulty: Literal["easy", "medium", "hard", "mixed"] = "mixed"
    # Affects speech recognition and scoring only: the interviewer speaks
    # English in v1.
    answer_language: Literal["en", "hi", "hinglish"] = "en"
    input: Literal["voice", "text"] = "voice"
    # One follow-up question on a partial answer (interviews/follow_up.py).
    follow_ups: bool = True


router = APIRouter(prefix="/api/interviews", dependencies=[Depends(signed_in)])


def _bad(message: str) -> LectureError:
    return LectureError(422, "INTERVIEW_BAD_REQUEST", message)


def _parts(request: Request) -> tuple[InterviewStore, InterviewJobs]:
    return request.app.state.interview_store, request.app.state.interview_jobs


async def _own(request: Request, interview_id: str) -> dict:
    interview = await request.app.state.interview_store.interview(interview_id)
    if interview is None or interview["owner_email"] != request.state.owner:
        raise LectureError(404, "INTERVIEW_NOT_FOUND", "No such interview.")
    return interview


@router.get("/lectures")
async def lectures(request: Request) -> list[dict]:
    """Every lecture of this account, and whether it can be picked."""
    store, _ = _parts(request)
    out = []
    for row in await store.owner_lectures(request.state.owner):
        reason, found = sources.selectable(row)
        out.append(
            {
                "id": row["id"],
                "title": row["title"],
                "subject": row["subject"],
                "created_at": row["created_at"],
                "selectable": reason is None,
                "reason": reason,
                "taught_concepts": (
                    sum(t["eligible"] for t in sources.material(found)) if found else 0
                ),
            }
        )
    return out


@router.post("", status_code=202)
async def create(body: InterviewIn, request: Request) -> dict:
    cfg = request.app.state.settings.interview
    ids = body.lecture_ids
    if len(set(ids)) != len(ids):
        raise _bad("A lecture is listed twice.")
    if len(ids) > cfg.max_lectures:
        raise _bad(f"At most {cfg.max_lectures} lectures.")
    if not cfg.min_questions <= body.question_count <= cfg.max_questions:
        raise _bad(
            f"question_count must be {cfg.min_questions} to {cfg.max_questions}."
        )
    store, jobs = _parts(request)
    owner = request.state.owner
    mine = {row["id"]: row for row in await store.owner_lectures(owner)}
    picked = []
    for lecture_id in ids:
        row = mine.get(lecture_id)
        if row is None:
            raise _bad(f"No such lecture: {lecture_id}.")
        reason, found = sources.selectable(row)
        if reason is not None:
            raise _bad(f"{row['title']}: {reason}.")
        picked.append(
            {
                "lecture_id": lecture_id,
                "title": row["title"],
                "subject": row["subject"],
                "report": found,
            }
        )
    settings = {
        "question_count": body.question_count,
        "difficulty": body.difficulty,
        "answer_language": body.answer_language,
        "follow_ups": body.follow_ups,
    }
    cat = planner.catalog(picked)
    goal = planner.targets(cat, settings, cfg)
    tokens = planner.estimate_tokens(planner.messages(cat, goal, settings, cfg))
    if tokens > cfg.planner_max_tokens:
        raise LectureError(
            422,
            "INTERVIEW_TOO_LARGE",
            f"These lectures are too much material for one interview (about "
            f"{tokens} tokens, the limit is {cfg.planner_max_tokens}): pick "
            "fewer lectures.",
        )
    interview_id = uuid.uuid4().hex
    await store.create(
        {
            "id": interview_id,
            "owner_email": owner,
            "mode": "single" if len(ids) == 1 else "multi",
            "input": body.input,
            "settings_json": json.dumps(settings),
            "created_at": now_iso(),
        },
        [{"lecture_id": p["lecture_id"], "title": p["title"]} for p in picked],
    )
    jobs.plan(interview_id, cat, goal, settings)
    return {"id": interview_id, "state": "planning"}


@router.get("")
async def history(request: Request) -> list[dict]:
    """This account's interviews, newest first."""
    store, _ = _parts(request)
    out = []
    for row in await store.list_for(request.state.owner):
        settings = json.loads(row.pop("settings_json"))
        titles = [x["title"] for x in await store.lectures(row["id"])]
        out.append({**row, "settings": settings, "lectures": titles})
    return out


@router.get("/{interview_id}")
async def get_interview(interview_id: str, request: Request) -> dict:
    interview = await _own(request, interview_id)
    store, _ = _parts(request)
    ended = interview["state"] in ENDED
    hidden = ("hint", "key_points")  # the answer: shown once it has ended
    questions = [
        q if ended else {k: v for k, v in q.items() if k not in hidden}
        for q in await store.questions(interview_id)
    ]
    plan = json.loads(interview["plan_json"] or "{}")
    return {
        **{
            k: interview[k]
            for k in (
                "id",
                "state",
                "mode",
                "input",
                "end_reason",
                "error",
                "score_pct",
                "created_at",
                "started_at",
                "ended_at",
                "scored_at",
            )
        },
        "settings": json.loads(interview["settings_json"]),
        "notice": plan.get("notice"),
        "lectures": await store.lectures(interview_id),
        "questions": questions,
    }


@router.post("/{interview_id}/end", status_code=202)
async def end(interview_id: str, request: Request) -> dict:
    """Ends a planned or live interview; scoring starts."""
    await _own(request, interview_id)
    store, jobs = _parts(request)
    if not await store.end(interview_id, "student_ended"):
        raise LectureError(409, "INTERVIEW_CONFLICT", "This interview is not running.")
    jobs.score(interview_id)
    # A live session hears it too: interview.ended, then it says nothing more.
    # One dict in this process: the server runs a single worker.
    session = request.app.state.live_interviews.get(interview_id)
    if session is not None:
        await session.stopped_by_route()
    return {"state": "scoring"}


@router.post("/{interview_id}/score", status_code=202)
async def rescore(interview_id: str, request: Request) -> dict:
    """Scoring again, after it failed (state score_failed)."""
    await _own(request, interview_id)
    store, jobs = _parts(request)
    if not await store.rescore(interview_id):
        raise LectureError(
            409, "INTERVIEW_CONFLICT", "Only a failed scoring can be retried."
        )
    jobs.score(interview_id)
    return {"state": "scoring"}


@router.get("/{interview_id}/report")
async def get_report(interview_id: str, request: Request) -> dict:
    interview = await _own(request, interview_id)
    return _report(interview)


@router.get("/{interview_id}/report.md")
async def report_markdown(interview_id: str, request: Request) -> Response:
    interview = await _own(request, interview_id)
    name = report_md.filename(interview)
    return Response(
        report_md.markdown(_report(interview), interview["created_at"]),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


def _report(interview: dict) -> dict:
    """The stored report, for both report routes. One built by an earlier
    report version has another shape: report_md.py and the page read only
    the current one, so it is refused with a clear message, never served
    half-readable or crashed on."""
    if interview["state"] == "scored":
        built = json.loads(interview["report_json"])
        if built.get("version") != REPORT_VERSION:
            raise LectureError(
                409,
                "INTERVIEW_REPORT_OUTDATED",
                "This report was made by an earlier version of Vaani and can no "
                "longer be shown. Start a new interview on the same lectures for "
                "a new report.",
            )
        return built
    if interview["state"] == "score_failed":
        raise LectureError(
            409,
            "INTERVIEW_SCORE_FAILED",
            "Scoring failed: retry with POST .../score.",
        )
    raise LectureError(409, "INTERVIEW_NOT_READY", "No report yet.")
