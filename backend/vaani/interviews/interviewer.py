"""The interviewer: the agent's side of an interview session.

It plugs into the talk pipeline in the RESPONDER'S place. turns.py and
barge_in.stop_reply use a responder through a few names only (start,
cancel, wait, turn_id, transcript, speaker, remember), and this class
offers the same ones. So VAD, endpointing, speech recognition, Piper,
barge-in and user.text all work unchanged: they never know which of the two
answers the turn. What it says is decided in flow.py; this file runs it.

One reply = one task with its own cancellation token and Speaker, exactly
as reply.py does: a barge-in sets the token, the speech stops at once, and
the task sends nothing more. The voice is always the English one: the
interviewer speaks English in v1, whatever the student answers in.

SILENCE NUDGE (`on_state`, the state machine's on_change hook): once the
agent is idle after a question or a follow-up, a timer of
[interview].silence_nudge_s starts; any other state (the student speaking,
a reply) cancels it. If it fires, the agent opens a turn itself and says
lines.nudge, ONCE per question or follow-up. No auto-skip.
"""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from vaani import protocol as p
from vaani.config import InterviewSettings, Settings
from vaani.interviews import commands
from vaani.interviews.flow import ASKING, InterviewFlow, Reply
from vaani.interviews.jobs import InterviewJobs
from vaani.interviews.store import InterviewStore
from vaani.protocol import ErrorCode, TurnState
from vaani.providers.base import LLMProvider
from vaani.session import Session
from vaani.speaker import Speaker
from vaani.telemetry import Telemetry
from vaani.tts import Synthesizer, TtsError

log = logging.getLogger("vaani.interviews.interviewer")

# TurnPipeline._agent_turn: opens a turn the AGENT starts (idle -> thinking)
# and calls the function it is given with that turn's id and start time.
AgentTurn = Callable[[Callable[[str, float], None]], Awaitable[None]]


@dataclass
class InterviewSetup:
    """What a session needs to run one interview (gateway.py builds it)."""

    interview_id: str
    questions: list[dict]
    answer_language: str  # "en", "hi", "hinglish": speech recognition only
    store: InterviewStore
    jobs: InterviewJobs
    live: dict  # app.state.live_interviews: interview id -> its Interviewer
    cfg: InterviewSettings

    @property
    def asr_language(self) -> str | None:
        """English answers: one forced English request per turn. Hindi and
        Hinglish: None, the recogniser's own language pick."""
        return "en" if self.answer_language == "en" else None


async def open_setup(state, owner: str, interview_id: str):
    """An InterviewSetup, or (error code, message) when this socket may not
    start it. The row moves planned -> live here with a guarded UPDATE: of
    two sockets racing for one interview, only one wins."""
    store = getattr(state, "interview_store", None)
    row = await store.interview(interview_id) if store else None
    if row is None or row["owner_email"] != owner:
        return ErrorCode.INTERVIEW_NOT_FOUND, "No such interview."
    if (
        getattr(state, "llm", None) is None
        or getattr(state, "recognizer", None) is None
    ):
        return ErrorCode.INTERVIEW_NOT_STARTABLE, "This server cannot run interviews."
    if row["state"] != "planned" or not await store.start(interview_id):
        return (
            ErrorCode.INTERVIEW_NOT_STARTABLE,
            f"This interview is {row['state']}: an interview runs only once.",
        )
    return InterviewSetup(
        interview_id,
        await store.questions(interview_id),
        json.loads(row["settings_json"])["answer_language"],
        store,
        state.interview_jobs,
        state.live_interviews,
        state.settings.interview,
    )


class Interviewer:
    def __init__(
        self,
        setup: InterviewSetup,
        chain: LLMProvider,
        voices: dict[str, Synthesizer] | None,  # None: [tts] off, text only
        settings: Settings,
        session: Session,
        telemetry: Telemetry,
        send_json,
        send_bytes,
        move_to,
        agent_turn: AgentTurn,
    ) -> None:
        self._cfg = setup.cfg
        self._voices = voices
        self._frame_ms = settings.audio.frame_ms
        self._session, self._telemetry = session, telemetry
        self._send, self._send_bytes, self._move_to = send_json, send_bytes, move_to
        self._agent_turn = agent_turn
        self.flow = InterviewFlow(setup, chain, settings.guardrail.patterns, send_json)
        self._cancel: asyncio.Event | None = None
        self._tasks: set[asyncio.Task] = set()
        self._timer: asyncio.Task | None = None
        # Read by barge_in.stop_reply. `transcript` stays "": the answer is
        # already recorded, so a barge-in must never carry it again.
        self.turn_id: str | None = None
        self.transcript = ""
        self.speaker: Speaker | None = None
        setup.live[setup.interview_id] = self

    # --- the responder's surface (turns.py, barge_in.py) ----------------------------

    def start(
        self, turn_id: str, transcript: str, ended_at: float, picked=None
    ) -> None:
        """The student's turn (spoken or typed) is over: answer it."""
        self._run(turn_id, ended_at, lambda r: self.flow.on_turn(r, transcript))

    def cancel(self) -> None:
        if self._cancel is not None:
            self._cancel.set()

    async def wait(self) -> None:
        await asyncio.gather(*self._tasks)

    def remember(self, transcript: str, said: str) -> None:
        """No conversation history: the judge sees one answer at a time."""

    # --- turns the agent opens, and the ends ----------------------------------------

    def begin(self, turn_id: str, ended_at: float) -> None:
        self._run(turn_id, ended_at, self.flow.greet)

    def nudge(self, turn_id: str, ended_at: float) -> None:
        self._run(turn_id, ended_at, lambda r: r.say(self._cfg.lines.nudge))

    def end_now(self, turn_id: str, reason: str, ended_at: float) -> None:
        """Say the goodbye and end (the speech-to-text cap was hit)."""
        self._run(turn_id, ended_at, lambda r: self.flow.close(r, reason))

    async def end_quietly(self, reason: str) -> None:
        self._stop_timer()
        await self.flow.end(reason)

    async def stopped_by_route(self) -> None:
        """POST .../end already ended the row and started scoring."""
        if not self.flow.ended:
            self._stop_timer()
            self.flow.finish()
            await self._send(p.interview_ended("student_ended", *self.flow.counts()))

    async def close(self) -> None:
        """The socket closed: a disconnect, unless it had ended already."""
        self._stop_timer()
        await self.flow.end("disconnect", notify=False)

    def command_text(self, command: str) -> str:
        return commands.phrase_for(command, self._cfg)

    def on_state(self, old: TurnState, new: TurnState) -> None:
        """TurnStateMachine.on_change (synchronous): the silence-nudge timer."""
        if new is not TurnState.IDLE:
            self._stop_timer()
        elif self.flow.phase in ASKING and not self.flow.nudged and self._timer is None:
            self._timer = asyncio.create_task(self._nudge_later())

    # --- one reply --------------------------------------------------------------------

    def _run(self, turn_id: str, ended_at: float, body) -> None:
        self._cancel = asyncio.Event()  # a fresh token per reply, as reply.py
        self.turn_id, self.speaker = turn_id, None
        if self._voices is not None:
            self.speaker = Speaker(
                self._voices, "en", self._frame_ms, turn_id, self._cancel, ended_at,
                self._telemetry, self._send, self._send_bytes, self._move_to,
            )  # fmt: skip
        reply = Reply(turn_id, self._cancel, self.speaker, self._send)
        task = asyncio.create_task(self._speak(reply, body))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _speak(self, r: Reply, body) -> None:
        """Run `body`, then end the reply as reply.py does: agent.done, wait
        for the audio to play, idle. A cancelled reply ends silently."""
        try:
            await body(r)
        except TtsError as exc:
            if r.cancel.is_set():
                return
            log.warning("session %s: interviewer speech failed: %s", self._sid(), exc)
            await r.speaker.end_audio()
            await self._send(
                p.error(ErrorCode.TTS_FAILED, "the interviewer could not speak")
            )
            r.said = []
        except Exception:  # never leave the session stuck in thinking
            log.exception("session %s: interviewer turn failed", self._sid())
            r.said = []
        if r.cancel.is_set():
            return  # a barge-in owns the state now
        if r.said:
            await self._send(p.agent_done(r.turn_id, " ".join(r.said)))
            if r.speaker is not None:
                await r.speaker.finish()  # audio.end, then wait until it has played
        if not r.cancel.is_set():
            await self._move_to(TurnState.IDLE)

    async def _nudge_later(self) -> None:
        await asyncio.sleep(self._cfg.silence_nudge_s)
        self._timer = None  # first: the turn it opens cancels timers on its way
        if self.flow.ended or self.flow.nudged:
            return
        self.flow.nudged = True
        await self._agent_turn(self.nudge)

    def _stop_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _sid(self) -> str:
        return self._session.session_id
