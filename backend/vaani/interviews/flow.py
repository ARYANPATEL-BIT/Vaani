"""The interview's conversation rules: what the interviewer says next, and
what is recorded. interviewer.py runs each reply; this decides its content.

CODE DRIVES THE INTERVIEW. Every line is a canned English line from
[interview.lines] or a stored question, hint or checked follow-up, in an
order decided here:

  greeting -> question 1 -> (one follow-up) -> question 2 -> ... -> closing

A turn of the student's (spoken or typed) is, in this order:
  * a command (commands.py: repeat, skip, hint, I don't know, end);
  * blocked by the guardrail (persona.looks_like_injection, as talk does);
  * an answer: recorded at once, "Okay." said at once, then the judge
    (follow_up.py) decides between ONE follow-up and the next question.
    A follow-up's answer is recorded and the interview moves on.
If a barge-in cuts the reply while the judge runs, nothing advances: the
student's next words are added to the same answer and it is judged again.

State (the question index, each answer row) changes BEFORE the speech that
announces it, and every row change is written at once (store.save_answer),
so an interview cut short keeps everything said.

ENDING (`end`, at most once): the row goes to 'scoring' with its reason
(completed, student_ended, disconnect, asr_cap), scoring starts and
interview.ended is sent. On a goodbye the end comes FIRST, so a socket that
drops mid-goodbye cannot change the reason.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from vaani import protocol as p
from vaani.interviews import commands, follow_up
from vaani.persona import looks_like_injection
from vaani.protocol import ErrorCode
from vaani.providers.base import LLMProvider

log = logging.getLogger("vaani.interviews.flow")

SendJson = Callable[[dict], Awaitable[None]]
ASKING = ("question", "follow_up")  # phases in which the student answers


class Reply:
    """One thing the interviewer says: its turn, token and Speaker."""

    def __init__(self, turn_id: str, cancel: asyncio.Event, speaker, send) -> None:
        self.turn_id, self.cancel, self.speaker = turn_id, cancel, speaker
        self._send = send
        self.said: list[str] = []

    async def say(self, text: str) -> bool:
        """Show and speak one line. False once a barge-in has cut the reply."""
        if self.cancel.is_set():
            return False
        self.said.append(text)
        await self._send(p.agent_text(self.turn_id, text + " "))
        if self.speaker is not None:
            await self.speaker.say(text)
        return not self.cancel.is_set()


class InterviewFlow:
    def __init__(
        self, setup, chain: LLMProvider, patterns: list[str], send_json: SendJson
    ) -> None:
        self._setup, self._cfg, self._lines = setup, setup.cfg, setup.cfg.lines
        self._questions = setup.questions
        self._chain, self._patterns, self._send = chain, patterns, send_json
        self.idx = -1  # the question being asked
        self.phase = "greeting"  # greeting, question, follow_up, closing, ended
        self.rows: dict[int, dict] = {}  # question index -> its answer row
        self.ended = False
        self.nudged = False  # the silence nudge was said for this question

    async def greet(self, r: Reply) -> None:
        await self._send(p.interview_started(len(self._questions)))
        await self._phase_to("greeting")
        if await r.say(self._lines.greeting.format(total=len(self._questions))):
            await self._next(r, first=True)

    async def on_turn(self, r: Reply, text: str) -> None:
        if self.phase == "greeting":
            # The student talked over the greeting: no question was asked
            # yet, so their words answer nothing. Ask the first one now.
            await self._next(r, first=True)
            return
        if self.ended or self.phase not in ASKING:
            return  # nothing to answer: back to idle, silently
        command = commands.match(text, self._cfg)
        if command is not None:
            await getattr(self, f"_{command}")(r)
            return
        if looks_like_injection(text, self._patterns):
            # As reply.py does: before the text meets any prompt; nothing kept.
            log.warning("interview answer blocked by the guardrail")
            await self._send(
                p.error(ErrorCode.INPUT_REJECTED, "that turn wasn't processed")
            )
            await r.say(self._lines.off_topic)
            return
        answer = commands.strip_done(text, self._cfg)
        if not answer:
            await r.say(self._lines.empty)
        elif self.phase == "follow_up":
            await self._follow_up_answer(r, answer)
        else:
            await self._answer(r, answer)

    async def _answer(self, r: Reply, answer: str) -> None:
        row = self.rows[self.idx]
        row["answer_text"] = _join(row["answer_text"], answer)
        row["status"] = "answered"
        await self._save()
        if not await r.say(self._lines.ack):  # heard while the judge runs
            return
        question = self._questions[self.idx]
        verdict, text = await follow_up.judge(
            self._chain, question, row["answer_text"], self._cfg, r.cancel
        )
        if r.cancel.is_set():
            return  # the student went on: their next words join this answer
        if verdict == "partial" and row["follow_up_text"] is None:
            row["follow_up_text"] = text
            await self._save()
            self.nudged = False
            await self._phase_to("follow_up")
            await self._send(p.interview_follow_up(self.idx, text))
            await r.say(text)
            return
        await self._next(r)

    async def _follow_up_answer(self, r: Reply, answer: str) -> None:
        row = self.rows[self.idx]
        row["follow_up_answer"] = _join(row["follow_up_answer"], answer)
        await self._save()
        if await r.say(self._lines.ack):
            await self._next(r)

    async def _next(self, r: Reply, first: bool = False) -> None:
        """Ask the next question, or close after the last one."""
        self.idx += 1
        total = len(self._questions)
        if self.idx >= total:
            await self.close(r, "completed")
            return
        self.nudged = False
        self.rows[self.idx] = {
            "status": "asked", "answer_text": None, "follow_up_text": None,
            "follow_up_answer": None, "hint_used": 0, "repeats": 0,
        }  # fmt: skip
        await self._save()
        text = self._questions[self.idx]["text"]
        await self._phase_to("question")
        await self._send(p.interview_question(self.idx, total, text, False))
        if await r.say(
            self._lines.first_question if first else self._lines.next_question
        ):
            await r.say(text)

    # --- commands (method names match commands.COMMANDS) ---------------------------

    async def _repeat(self, r: Reply) -> None:
        row = self.rows[self.idx]
        row["repeats"] += 1
        await self._save()
        if self.phase == "follow_up":
            text = row["follow_up_text"]
            await self._send(p.interview_follow_up(self.idx, text))
        else:
            text = self._questions[self.idx]["text"]
            total = len(self._questions)
            await self._send(p.interview_question(self.idx, total, text, True))
        if await r.say(self._lines.repeat):
            await r.say(text)

    async def _hint(self, r: Reply) -> None:
        hint = self._questions[self.idx]["hint"]
        if hint is None:  # the planner's checks removed it (it gave a point away)
            await r.say(self._lines.hint_none)
            return
        row = self.rows[self.idx]
        again = bool(row["hint_used"])
        row["hint_used"] = 1  # scoring caps this question at [interview].hint_cap
        await self._save()
        await self._send(p.interview_hint(self.idx, hint))
        if not again or await r.say(self._lines.hint_again):
            await r.say(hint)

    async def _skip(self, r: Reply) -> None:
        await self._move_on(r, "skipped", self._lines.skip)

    async def _dont_know(self, r: Reply) -> None:
        await self._move_on(r, "dont_know", self._lines.dont_know)

    async def _move_on(self, r: Reply, status: str, line: str) -> None:
        """Skip or "I don't know": that status only if nothing was answered."""
        row = self.rows[self.idx]
        if row["status"] == "asked":
            row["status"] = status
            await self._save()
        if await r.say(line):
            await self._next(r)

    async def _end(self, r: Reply) -> None:
        await self.close(r, "student_ended")

    # --- ending -----------------------------------------------------------------------

    async def close(self, r: Reply, reason: str) -> None:
        """End first, then say goodbye."""
        if self.ended:
            return
        await self._phase_to("closing")
        await self.end(reason)
        line = {"completed": self._lines.closing_completed,
                "student_ended": self._lines.closing_student,
                "asr_cap": self._lines.closing_asr_cap}[reason]  # fmt: skip
        await r.say(line)

    async def end(self, reason: str, notify: bool = True) -> None:
        if self.ended:
            return
        self.finish()
        # Shielded: when the socket's own task is being cancelled (the
        # client vanished), the end must still reach the database and start
        # scoring. Without the shield, the cancel would abandon the write
        # half-way (the row says 'scoring' but scoring never starts).
        await asyncio.shield(self._end_in_db(reason))
        if notify:
            await self._send(p.interview_ended(reason, *self.counts()))

    async def _end_in_db(self, reason: str) -> None:
        setup = self._setup
        try:
            if await setup.store.end(setup.interview_id, reason):
                setup.jobs.score(setup.interview_id)  # scores what was answered
        except Exception:
            log.exception("interview %s: could not be ended", setup.interview_id)
        log.info("interview %s ended: %s", setup.interview_id, reason)

    def finish(self) -> None:
        """No more questions; the end route's way in (the row is ended)."""
        self.ended = True
        self.phase = "ended"
        self._setup.live.pop(self._setup.interview_id, None)

    def counts(self) -> tuple[int, int]:
        """(questions answered, questions planned), for interview.ended."""
        answered = sum(row["status"] == "answered" for row in self.rows.values())
        return answered, len(self._questions)

    async def _phase_to(self, phase: str) -> None:
        self.phase = phase
        await self._send(p.interview_phase(phase))

    async def _save(self) -> None:
        """Write the current question's row now. A failed write is logged and
        the interview goes on: the student must not be stopped by our disk."""
        try:
            await self._setup.store.save_answer(
                self._setup.interview_id, self.idx, self.rows[self.idx]
            )
        except Exception:
            log.exception("interview %s: answer not saved", self._setup.interview_id)


def _join(first: str | None, more: str) -> str:
    return f"{first} {more}" if first else more
