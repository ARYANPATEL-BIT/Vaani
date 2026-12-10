"""The interview's rules: what each button does, what the interviewer says,
and what is recorded. interviewer.py runs each spoken turn; this decides
its content.

ONE QUESTION AT A TIME, AND ONLY THE STUDENT MOVES ON. Nothing advances on
its own: there is no timer.

  start   question 1 is opened (saved, interview.question), then the
          greeting and the question are spoken
  piece   one push-to-talk press or one typed text: ADDED to the current
          answer, saved, and sent back whole as interview.answer. The
          interviewer says nothing
  next    with an answer: the next question (but see FOLLOW-UPS). With
          none: exactly as skip
  skip    the question is skipped (0 points). A partial answer is cleared,
          so what is stored is what is scored. Then the next question
  redo    the answer is cleared (interview.answer with "")
  repeat  the question is spoken again (and counted)
  hint    the stored hint is shown (interview.hint) and spoken; the question
          is capped at [interview] hint_cap. No stored hint (the planner's
          checks removed it): lines.hint_none, and nothing is capped
  end     the interview ends: student_ended
After the last question, next or skip ends it: completed.

FOLLOW-UPS (the interview's settings: follow_ups; off = all of the above,
unchanged, no model request). "next" on an answer, on a question with no
follow-up yet, first asks the live judge (follow_up.py): interview.judging
is sent, lines.judging_ack ("Okay.") is spoken WHILE the request runs, and
then:
  partial              the follow-up is saved (follow_up_text), sent as
                       interview.follow_up and spoken. The question stays
                       open and pieces now build the FOLLOW-UP's answer
  anything else        complete, no_answer, any failure or timeout: the
                       next question, as without follow-ups
  the turn was cut     (end, or any button or press while judging): nothing
                       changes; whatever cut it owns the question now
While a follow-up is open: next always moves on (no second judge, so at
most one follow-up per question); redo clears only the follow-up's answer;
skip clears it too and moves on, KEEPING the original answer; repeat says
the follow-up again; hint and end as always.

State (the question index, each answer row) changes BEFORE the speech that
announces it, and every change is written at once (store.save_answer), so
an interview cut short (a button that cuts the speech, a dropped socket)
keeps every answer given so far.

ENDING (`end`, at most once): the row goes to 'scoring' with its reason
(completed, student_ended, disconnect, asr_cap), scoring starts and
interview.ended is sent. On a goodbye the end comes FIRST, so a socket that
drops mid-goodbye cannot change the reason.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from vaani import protocol as p
from vaani.interviews import follow_up
from vaani.persona import looks_like_injection
from vaani.protocol import ErrorCode

log = logging.getLogger("vaani.interviews.flow")

SendJson = Callable[[dict], Awaitable[None]]


class Reply:
    """One thing the interviewer says: its turn, token and Speaker."""

    def __init__(self, turn_id: str, cancel: asyncio.Event, speaker, send) -> None:
        self.turn_id, self.cancel, self.speaker = turn_id, cancel, speaker
        self._send = send
        self.said: list[str] = []

    async def say(self, text: str) -> bool:
        """Show and speak one line. False once a button or a press has cut
        the reply."""
        if self.cancel.is_set():
            return False
        self.said.append(text)
        await self._send(p.agent_text(self.turn_id, text + " "))
        if self.speaker is not None:
            await self.speaker.say(text)
        return not self.cancel.is_set()


class InterviewFlow:
    def __init__(self, setup, patterns: list[str], send_json: SendJson) -> None:
        self._setup, self._lines = setup, setup.cfg.lines
        self._questions = setup.questions
        self._patterns, self._send = patterns, send_json
        self.idx = -1  # the question open now
        self.rows: dict[int, dict] = {}  # question index -> its answer row
        self.ended = False

    async def greet(self, r: Reply) -> None:
        """Question 1 is open BEFORE the greeting is spoken: a student who
        presses to talk over the greeting is already answering it."""
        await self._open_next()
        typed = self._setup.input == "text"
        greeting = self._lines.greeting_typed if typed else self._lines.greeting
        if await r.say(greeting.format(total=len(self._questions))):
            await r.say(self._question()["text"])

    async def add_piece(self, text: str) -> None:
        """One transcribed press, or one typed text: added to the answer."""
        if self.ended:  # after interview.ended nothing more is recorded
            return
        if looks_like_injection(text, self._patterns):
            # As reply.py does: blocked before it can reach any prompt (the
            # answers go into the scoring prompt later). Nothing is kept.
            log.warning("interview answer piece blocked by the guardrail")
            await self._send(
                p.error(ErrorCode.INPUT_REJECTED, "that part of the answer wasn't kept")
            )
            return
        row = self.rows[self.idx]
        # Once a follow-up was asked, pieces answer the follow-up.
        key = "follow_up_answer" if row["follow_up_text"] else "answer_text"
        row[key] = _join(row[key], text)
        row["status"] = "answered"
        await self._save()
        await self._send(p.interview_answer(self.idx, row[key]))

    async def command(self, r: Reply, command: str) -> None:
        """A button, already checked by protocol.InterviewCommand: next,
        redo, repeat, hint, skip or end. After the end, buttons do nothing."""
        if not self.ended:
            await getattr(self, f"_{command}")(r)

    # --- the buttons (method names match protocol.InterviewCommand) ---------------

    async def _next(self, r: Reply) -> None:
        row = self.rows[self.idx]
        if not row["answer_text"]:
            await self._skip(r)  # next with nothing said is a skip
            return
        if self._setup.follow_ups and row["follow_up_text"] is None:
            asked = await self._judge(r, row["answer_text"])
            if r.cancel.is_set():
                return  # cut while judging: the result is not used
            if asked is not None:
                await self._ask_follow_up(r, asked)
                return
        await self._advance(r)

    async def _skip(self, r: Reply) -> None:
        row = self.rows[self.idx]
        if row["follow_up_text"]:
            row["follow_up_answer"] = None  # the original answer still counts
        else:
            row["status"], row["answer_text"] = "skipped", None
        await self._save()
        await self._advance(r)

    async def _redo(self, r: Reply) -> None:
        row = self.rows[self.idx]
        if row["follow_up_text"]:
            row["follow_up_answer"] = None  # only the follow-up's answer
        else:
            row["status"], row["answer_text"] = "asked", None
        await self._save()
        await self._send(p.interview_answer(self.idx, ""))

    async def _repeat(self, r: Reply) -> None:
        row = self.rows[self.idx]
        row["repeats"] += 1
        await self._save()
        await r.say(row["follow_up_text"] or self._question()["text"])

    async def _hint(self, r: Reply) -> None:
        hint = self._question()["hint"]
        if hint is None:  # the planner's checks removed it (it gave a point away)
            await r.say(self._lines.hint_none)
            return
        self.rows[self.idx]["hint_used"] = 1  # scoring caps it at hint_cap
        await self._save()
        await self._send(p.interview_hint(self.idx, hint))
        await r.say(hint)

    async def _end(self, r: Reply) -> None:
        await self.close(r, "student_ended")

    # --- the follow-up ----------------------------------------------------------------

    async def _judge(self, r: Reply, answer: str) -> str | None:
        """The live judge's follow-up, or None. "Okay." is spoken while the
        request runs, so the student does not wait in silence."""
        await self._send(p.interview_judging(self.idx))
        # Its own task, so the request runs WHILE r.say speaks; it shares the
        # turn's token, so a cut stops both.
        task = asyncio.create_task(
            follow_up.judge(
                self._setup.llm, self._question(), answer, self._setup.cfg, r.cancel
            )
        )
        try:
            if not await r.say(self._lines.judging_ack):
                return None  # cut: the finally below stops the request
            return await task
        finally:
            # A no-op once it has finished. Otherwise (a cut, a speech error,
            # this turn's own task cancelled) the request is stopped now and
            # its HTTP stream closed (follow_up.py's aclosing).
            task.cancel()

    async def _ask_follow_up(self, r: Reply, text: str) -> None:
        """Saved first, then sent, then spoken: the state changes before the
        speech that announces it, as for a question."""
        self.rows[self.idx]["follow_up_text"] = text
        await self._save()
        await self._send(p.interview_follow_up(self.idx, text))
        await r.say(text)

    # --- moving on --------------------------------------------------------------------

    async def _advance(self, r: Reply) -> None:
        """The next question, or the closing after the last one."""
        if self.idx + 1 >= len(self._questions):
            await self.close(r, "completed")
            return
        await self._open_next()
        await r.say(self._question()["text"])

    async def _open_next(self) -> None:
        """Open the next question: its row saved, then interview.question."""
        self.idx += 1
        self.rows[self.idx] = {
            "status": "asked", "answer_text": None, "follow_up_text": None,
            "follow_up_answer": None, "hint_used": 0, "repeats": 0,
        }  # fmt: skip
        await self._save()
        total = len(self._questions)
        await self._send(
            p.interview_question(self.idx, total, self._question()["text"])
        )

    def _question(self) -> dict:
        return self._questions[self.idx]

    # --- ending -----------------------------------------------------------------------

    async def close(self, r: Reply, reason: str) -> None:
        """End first, then say goodbye."""
        if self.ended:
            return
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
        self._setup.live.pop(self._setup.interview_id, None)

    def counts(self) -> tuple[int, int]:
        """(questions answered, questions planned), for interview.ended."""
        answered = sum(row["status"] == "answered" for row in self.rows.values())
        return answered, len(self._questions)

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
