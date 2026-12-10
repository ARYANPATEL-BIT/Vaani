"""The interview's two background jobs: planning and scoring.

Both are one model request (plus ModelCaller's retries) that can take tens
of seconds, so a route never waits for them: it stores the state
('planning', 'scoring'), starts the job as an asyncio task and answers at
once; the page polls GET /api/interviews/{id}.

Planning uses [chains].planner, scoring [chains].scoring (providers/
chains.py), with the process's ONE Pacer, shared with Vaani Observe's
analysis (app.py), so interviews and lecture reports together stay inside
the providers' requests-a-minute limits. A busy Gemini is tried again after
10 s, then 30 s, inside the chain.

EVERY PROVIDER USED UP (lectures/model.Exhausted): planning ends in
plan_failed with the BUSY message (the student is waiting; "try again
later" beats a silent wait until midnight). Scoring stays 'scoring' and
runs again later (lectures/model.ExhaustedRetry: 10 min after a failure,
at most 6 times, else after the next budget reset); a restart re-runs it.

A FAILED READ while scoring (the database, before any request) also ends in
score_failed, like a failed request.

RESTART (`start`). A job does not survive the process. At startup:
  planning  -> plan_failed: the request is gone; the student creates the
               interview again (the catalog it needs was built by the route)
  live      -> ended with reason server_restart, then scored: answers are
               stored as they happen, so what was said is still scored
  scoring   -> scored again
Shutdown (`stop`) cancels the tasks; asyncio cancellation closes the HTTP
stream (aclosing in ModelCaller), and the row stays in its state for the
next start.

DEBUG FILE. When code's checks drop at least one planned question, the
planner's raw replies (retries included) are written, UTF-8, to
[interview].plan_debug_dir/plan_raw_<interview id>.txt (under backend/,
gitignored), so the reason can be read later. They hold lecture content,
so they are never logged or printed; the log names the file only.
"""

import asyncio
import json
import logging

from vaani.config import ChainSettings, InterviewSettings
from vaani.db import resolve
from vaani.interviews import planner, report, scoring
from vaani.interviews.store import InterviewStore
from vaani.lectures.model import (
    Cancelled,
    Exhausted,
    ExhaustedRetry,
    ModelCaller,
    Pacer,
    StepFailed,
    wait_or_cancel,
)
from vaani.providers.base import LLMProvider

log = logging.getLogger("vaani.interviews.jobs")

RESTARTED = "the server restarted while planning: create the interview again"
NOTHING_GROUNDED = "no question could be grounded in the selected lectures"
BUSY = "Vaani is busy right now. Please try again later."


class InterviewJobs:
    def __init__(
        self,
        store: InterviewStore,
        cfg: InterviewSettings,
        planner_llm: LLMProvider | None,  # None: [llm].enabled is false
        scoring_llm: LLMProvider | None,  # jobs then fail
        pacer: Pacer,
        chains: ChainSettings,  # failed_retry_s, failed_retries
    ) -> None:
        self._store = store
        self._chains = chains
        self._cfg = cfg
        self._planner_llm = planner_llm
        self._scoring_llm = scoring_llm
        self._pacer = pacer
        self._tasks: dict[str, asyncio.Task] = {}  # interview id -> its job

    async def start(self) -> None:
        for interview_id in await self._store.by_state("planning"):
            await self._store.plan_failed(interview_id, RESTARTED)
        for interview_id in await self._store.by_state("live"):
            await self._store.end(interview_id, "server_restart")
        for interview_id in await self._store.by_state("scoring"):
            self.score(interview_id)

    async def stop(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def plan(self, interview_id: str, cat: dict, goal: dict, settings: dict) -> None:
        self._run(interview_id, self._plan(interview_id, cat, goal, settings))

    def score(self, interview_id: str) -> None:
        self._run(interview_id, self._score(interview_id))

    async def wait(self, interview_id: str) -> None:
        """Tests and scripts: wait for this interview's job, if one runs."""
        task = self._tasks.get(interview_id)
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)

    def _run(self, interview_id: str, job) -> None:
        if interview_id in self._tasks:
            job.close()  # one job per interview at a time; never started
            return
        task = asyncio.create_task(job)
        self._tasks[interview_id] = task
        task.add_done_callback(lambda _: self._tasks.pop(interview_id, None))

    async def _plan(
        self, interview_id: str, cat: dict, goal: dict, settings: dict
    ) -> None:
        # Never set: a job is stopped by task cancellation (stop), not a token.
        caller = ModelCaller(self._planner_llm, self._pacer)
        try:
            picked = await planner.plan(
                caller, cat, goal, settings, self._cfg, asyncio.Event()
            )
        except Exhausted as exc:
            log.warning(
                "interview %s: no planner provider left (%s)", interview_id, exc
            )
            await self._store.plan_failed(interview_id, BUSY)
            return
        except (StepFailed, Cancelled) as exc:
            await self._store.plan_failed(interview_id, f"planning failed: {exc}")
            return
        except Exception as exc:  # anything unexpected: the state says so
            log.exception("interview %s: planning failed", interview_id)
            await self._store.plan_failed(interview_id, f"planning failed: {exc}")
            return
        plan = {
            "requested": settings["question_count"],
            "target": goal["total"],
            "cross_target": goal["cross"],
            "kept": len(picked.questions),
            "dropped": dict(picked.dropped),
            "unused_spares": picked.unused_spares,
            "hints_removed": picked.hints_removed,
            "notice": picked.notice,
            "llm_calls": caller.calls,
        }
        log.info(
            "interview %s: %d questions kept, dropped %s, %d model requests",
            interview_id,
            len(picked.questions),
            plan["dropped"],
            caller.calls,
        )
        if picked.dropped:
            await self._save_raw(interview_id, caller.replies)
        if not picked.questions:
            await self._store.plan_failed(interview_id, NOTHING_GROUNDED, plan)
            return
        quota = {
            lec["lecture_id"]: n
            for lec, n in zip(cat["lectures"], goal["quota"], strict=True)
        }
        await self._store.planned(interview_id, picked.questions, quota, plan)

    async def _save_raw(self, interview_id: str, replies: list[str]) -> None:
        """The planner's raw replies, to the debug file (module doc). On a
        worker thread: the event loop never waits for the disk. A failed
        write is logged and planning goes on."""
        path = resolve(self._cfg.plan_debug_dir) / f"plan_raw_{interview_id}.txt"
        text = "\n\n----- next request -----\n\n".join(replies) + "\n"

        def write() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")

        try:
            await asyncio.to_thread(write)
        except OSError:
            log.exception("interview %s: planner reply not written", interview_id)
            return
        log.info("interview %s: planner reply written to %s", interview_id, path)

    async def _score(self, interview_id: str) -> None:
        """Score once; when every provider is used up, wait as
        ExhaustedRetry says and score again (module doc). Stopped by task
        cancellation (stop), never by the token, which nothing sets."""
        retry = ExhaustedRetry(self._chains.failed_retry_s, self._chains.failed_retries)
        while True:
            try:
                await self._score_once(interview_id)
                return
            except Exhausted as exc:
                seconds = retry.wait_s(exc)
                log.warning(
                    "interview %s: no scoring provider left (%s); "
                    "scoring again in %.0f s",
                    interview_id,
                    exc,
                    seconds,
                )
                await wait_or_cancel(asyncio.Event(), seconds)

    async def _score_once(self, interview_id: str) -> None:
        caller = ModelCaller(self._scoring_llm, self._pacer)
        # The reads are inside the try too: a read that fails (a locked or
        # damaged file) ends in score_failed, which "Score again" can retry,
        # instead of leaving the interview in scoring, retried only at the
        # next server start. score_failed changes only a row still scoring.
        try:
            interview = await self._store.interview(interview_id)
            if interview is None or interview["state"] != "scoring":
                return
            questions = await self._store.questions(interview_id)
            answers = await self._store.answers(interview_id)
            lectures = await self._store.lectures(interview_id)
            settings = json.loads(interview["settings_json"])
            # Each lecture's lines, in the interview's lecture order (L1,
            # L2...): the scoring prompt shows the ones key points cite; the
            # report turns their start_ms into times.
            lines = {
                lec["lecture_id"]: await self._store.lecture_lines(lec["lecture_id"])
                for lec in lectures
            }
            results, corrections = await scoring.score(
                caller,
                questions,
                answers,
                settings["answer_language"],
                lines,
                self._cfg,
                asyncio.Event(),
            )
            built, scores = report.build(
                interview,
                lectures,
                questions,
                answers,
                results,
                corrections,
                caller.calls,
                lines,
                self._cfg,
            )
        except Exhausted:
            raise  # _score waits for the reset; the row stays 'scoring'
        except (StepFailed, Cancelled) as exc:
            await self._store.score_failed(interview_id, f"scoring failed: {exc}")
            return
        except Exception as exc:
            log.exception("interview %s: scoring failed", interview_id)
            await self._store.score_failed(interview_id, f"scoring failed: {exc}")
            return
        await self._store.scored(interview_id, built, scores)
        log.info(
            "interview %s: scored, %s%% overall, %d model requests, corrections %s",
            interview_id,
            built["summary"]["overall_pct"],
            caller.calls,
            dict(corrections),
        )
