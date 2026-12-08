"""Topic completion: "which topics did you complete?", and the wait for it.

After class the teacher ticks the planned topics they finished. The answer
decides how far each topic's notes and interview questions go
(study_notes.py, questions.py, judge.py). It comes one of two ways:
  * on the upload form: sent with `finish`, so nothing waits;
  * after a live recording: `finish` first, then the answer from the
    Processing screen (POST /completion), or Skip.

THE WAIT. A lecture finished without an answer is 'waiting', and the
analysis does not start (LectureWorker.maybe_analyse checks). So that it can
never get stuck, `CompletionWait` runs one timer task per waiting lecture:
at finished_at + [lecture].completion_wait_s it stores 'timeout' (every
topic not completed) and starts the analysis. The deadline is computed from
the stored finished_at, so a server restart resumes the timer (`resume`),
or expires it at once if the deadline has passed.

A RACE an answer and the timer could have at the same instant is settled
in the database, not here: both store their result only "WHERE completion =
'waiting'" (store.answer), so the first one wins and the second changes no
row. The API answers that second one 409.

State, stored in lectures.completion (schema v9): NULL (finished before v9:
analysed exactly as before), 'waiting', 'teacher', 'skipped', 'timeout'.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

from vaani.config import LectureSettings
from vaani.lectures.store import LectureStore

log = logging.getLogger("vaani.lectures.completion")


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def deadline(finished_at: str, cfg: LectureSettings) -> datetime:
    return datetime.fromisoformat(finished_at) + timedelta(
        seconds=cfg.completion_wait_s
    )


def view(lecture: dict, cfg: LectureSettings) -> dict | None:
    """GET /api/lectures/{id}'s `completion`: the state and, while waiting,
    when the analysis starts on its own. None for a lecture from before v9
    or still recording."""
    if lecture["completion"] is None:
        return None
    waiting = lecture["completion"] == "waiting"
    return {
        "state": lecture["completion"],
        "deadline": deadline(lecture["finished_at"], cfg).isoformat()
        if waiting
        else None,
    }


def flags(lecture: dict, planned: list[dict], discovered: int) -> list[bool | None]:
    """completed per topic, planned then discovered, for the analysis.
    All None for a lecture from before v9: everything as before. A topic
    stage 1 discovered is never completed: the teacher never listed it."""
    if lecture["completion"] is None:
        return [None] * (len(planned) + discovered)
    return [bool(t["completed"]) for t in planned] + [False] * discovered


class CompletionWait:
    """One timer per waiting lecture. `settled(lecture_id)` is called once
    the wait is over (LectureWorker.maybe_analyse); `token(lecture_id)` is
    the lecture's cancel token: a deleted lecture's timer stops at once."""

    def __init__(
        self,
        store: LectureStore,
        cfg: LectureSettings,
        settled: Callable[[str], Awaitable[None]],
        token: Callable[[str], asyncio.Event],
    ) -> None:
        self._store = store
        self._cfg = cfg
        self._settled = settled
        self._token = token
        self._timers: dict[str, asyncio.Task] = {}

    def start(self, lecture_id: str, finished_at: str) -> None:
        """Wait for this lecture's answer until its deadline."""
        if lecture_id in self._timers:
            return
        left = (deadline(finished_at, self._cfg) - datetime.now(UTC)).total_seconds()
        task = asyncio.create_task(self._expire(lecture_id, max(0.0, left)))
        self._timers[lecture_id] = task
        task.add_done_callback(lambda _: self._timers.pop(lecture_id, None))

    async def resume(self, lecture_ids: list[str]) -> None:
        """Server start: restart the timer of each lecture still waiting."""
        for lecture_id in lecture_ids:
            lecture = await self._store.lecture(lecture_id)
            if lecture and lecture["completion"] == "waiting":
                self.start(lecture_id, lecture["finished_at"])

    def tasks(self) -> list[asyncio.Task]:
        """For shutdown: the timers still running."""
        return list(self._timers.values())

    async def _expire(self, lecture_id: str, seconds: float) -> None:
        try:
            # Sleeps until the deadline, but wakes at once if deleted.
            await asyncio.wait_for(self._token(lecture_id).wait(), seconds)
            return  # deleted: nothing to analyse
        except TimeoutError:
            pass
        count = len(await self._store.topics(lecture_id))
        # No row changes if the teacher answered first: their answer stands.
        if await self._store.answer(lecture_id, "timeout", [], count):
            log.info(
                "lecture %s: no completion answer in %.0f s, every topic not completed",
                lecture_id,
                self._cfg.completion_wait_s,
            )
        await self._settled(lecture_id)
