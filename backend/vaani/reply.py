"""One turn's reply: guardrail, prompt, then the model's answer streamed out.

turns.py calls `Responder.start` once a turn's final transcript arrives (the
session is then in `thinking`). That runs `_answer` as a background task,
which in order:
  1. runs the input guardrail on the raw transcript (persona.py), BEFORE the
     transcript is placed in any prompt;
  2. assembles persona prompt + history + transcript;
  3. streams the provider chain's answer, sending each piece as agent.text
     and feeding it to the chunker (chunker.py). Each chunk the chunker
     cuts is spoken AT ONCE by speaker.py, while the model is still
     generating: waiting for the whole reply would add seconds;
  4. sends agent.done, waits for the audio to finish playing
     (speaker.finish), and only THEN records the exchange in history (day
     13: a barge-in records what the user heard instead); idle.

`speaking` is entered by speaker.py on the first AUDIO frame (day 12). With
[tts] disabled the reply is text only: thinking -> idle.

Cancellation: each reply gets its OWN asyncio.Event as its token. A barge-in
(turns.py) calls `cancel()`, which sets it. The chain then closes its HTTP
stream and `_answer` sends nothing more: every send below is directly
preceded by a `cancel.is_set()` check, with no `await` in between, and the
state is then the canceller's to move, never `_answer`'s.

Failure is never silence: any provider error sends LLM_FAILED and then idle;
a synthesis error stops the reply and sends TTS_FAILED. agent.text already
sent stays on screen, so the text can show more than was spoken. When every
[chains].talk provider was skipped or failed BEFORE saying anything, the
reply is the busy line ([reply_language.busy]), ended like an answer but
not kept in history; its turn row says failed (LLM_FAILED).

Each reply fills in a ReplyRecord (turn_log.py) as it goes: deltas,
provider, error, what was heard. The turn's database row is built from it.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from vaani.config import Settings
from vaani.language import turn_language
from vaani.persona import assemble, looks_like_injection
from vaani.protocol import ErrorCode, TurnState, agent_done, agent_text, error
from vaani.providers.base import LLMProvider, ProviderError, ProvidersExhaustedError
from vaani.reply_stream import say_line, stream_reply
from vaani.session import Session
from vaani.speaker import Speaker
from vaani.spend import SpendCapExceededError
from vaani.telemetry import Telemetry
from vaani.tts import Synthesizer, TtsError
from vaani.turn_log import ReplyRecord

log = logging.getLogger("vaani.reply")

SendJson = Callable[[dict], Awaitable[None]]
SendBytes = Callable[[bytes], Awaitable[None]]
# TurnStateMachine.move_to: checks the transition is legal, then sends turn.state.
MoveTo = Callable[[TurnState], Awaitable[None]]

# Deliberately vague. Naming the rule that matched would teach a person
# exactly what the filter catches and how to step around it.
REJECTED_MESSAGE = "that turn wasn't processed"
FAILED_MESSAGE = "the agent could not answer"
SPEAK_FAILED_MESSAGE = "the agent could not speak its answer"


class Responder:
    """Answers one session's turns. Built once per session, in turns.py."""

    def __init__(
        self,
        chain: LLMProvider,
        voices: dict[str, Synthesizer] | None,
        settings: Settings,
        session: Session,
        telemetry: Telemetry,
        send_json: SendJson,
        send_bytes: SendBytes,
        move_to: MoveTo,
    ) -> None:
        self._chain = chain
        # The persona's voice per language; None: [tts] disabled, text only.
        self._voices = voices
        self._chunker_cfg = settings.chunker
        self._frame_ms = settings.audio.frame_ms
        # Looked up once: the persona is fixed at session.start, and the
        # gateway has already refused a key that is not in config.
        self._system_prompt = settings.personas[session.persona]
        # Fixed at session.start too (v0.10): "any", "en" or "hi". It goes
        # into every prompt, and a forced one also picks every reply's voice
        # (None: "any", the first chunk's script picks it, speaker.py).
        self._reply_language = session.reply_language
        self._forced_voice = (
            None if session.reply_language == "any" else session.reply_language
        )
        self._history_turns = settings.llm.history_turns
        self._notes = settings.reply_language  # per-turn notes, retry, fallback
        self._zone = ZoneInfo(settings.llm.timezone)  # for the clock line
        self._patterns = settings.guardrail.patterns
        self._session = session
        self._telemetry = telemetry
        self._send = send_json
        self._send_bytes = send_bytes
        self._move_to = move_to
        # The latest reply's token. A fresh Event per reply: a set Event would
        # have to be cleared for the next turn, and a slow stream from the
        # previous turn would then read "not cancelled" and carry on.
        self._cancel: asyncio.Event | None = None
        # Reply tasks not yet ended: a barge-in does not wait for a cut one.
        self._tasks: set[asyncio.Task] = set()
        # The latest reply's turn, transcript and speaker (None: text only).
        # Read by a barge-in (barge_in.stop_reply) to work out what was heard.
        self.turn_id: str | None = None
        self.transcript = ""
        self.speaker: Speaker | None = None
        # The latest reply's record, for the turn's database row.
        self.record: ReplyRecord | None = None

    def start(
        self, turn_id: str, transcript: str, ended_at: float, picked: str | None = None
    ) -> None:
        """Begin replying in the background. Returns at once. `picked` is the
        language the ASR chose for this turn ("en"/"hi"), None when forced."""
        self._cancel = asyncio.Event()
        self.turn_id, self.transcript, self.speaker = turn_id, transcript, None
        self.record = ReplyRecord(turn_id, transcript)
        if self._voices is not None:
            self.speaker = Speaker(
                self._voices,
                self._forced_voice,
                self._frame_ms,
                turn_id,
                self._cancel,
                ended_at,
                self._telemetry,
                self._send,
                self._send_bytes,
                self._move_to,
            )
        # The record is passed in, like the token and the speaker, so a cut
        # reply still winding down can never write into the next one's.
        task = asyncio.create_task(
            self._answer(self.record, self._cancel, ended_at, self.speaker, picked)
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def cancel(self) -> None:
        """Set the current reply's token. From this line on it sends nothing.

        Synchronous on purpose, so the caller can set it BEFORE its own next
        await. A no-op when nothing has started (still transcribing).
        """
        if self._cancel is not None:
            self._cancel.set()

    def remember(self, transcript: str, said: str) -> None:
        """Record one exchange in history: `said` is what the user heard.
        Called for the latest reply only (played in full, or cut)."""
        self._session.remember(transcript, said, self._history_turns)
        if self.record is not None:
            self.record.heard = said

    async def wait(self) -> None:
        """Wait for every reply task to end (after cancel: streams closed)."""
        await asyncio.gather(*self._tasks)

    async def _answer(
        self,
        record: ReplyRecord,  # this reply's turn, transcript, and what it did
        cancel: asyncio.Event,
        ended_at: float,
        speaker: Speaker | None,  # None: [tts] disabled, the reply is text only
        picked: str | None = None,  # the ASR's language for this turn, if it chose
    ) -> None:
        """Reply to one transcript. `ended_at` is the turn_ended perf_counter."""
        sid = self._session.session_id
        turn_id, transcript = record.turn_id, record.transcript
        if cancel.is_set():
            return  # cancelled before this task even started running
        # 1. Guardrail, while the transcript is still a separate string.
        if looks_like_injection(transcript, self._patterns):
            log.warning("session %s: turn %s blocked by guardrail", sid, turn_id)
            await self._error_then_idle(
                ErrorCode.INPUT_REJECTED, REJECTED_MESSAGE, cancel, record
            )
            return

        # 2. Only now does the transcript meet the system prompt. This turn's
        # reply-language note: the forced language, or the one the ASR picked
        # (language.turn_language); None adds no note.
        language = turn_language(self._forced_voice, picked, transcript)
        reminder = self._notes.reminders[language] if language else None
        # The clock is read here, once per reply: the date and time line is
        # as fresh as the turn it answers.
        now = datetime.now(self._zone)

        # 3. Stream (reply_stream.py). A forced reply whose first chunk is in
        # the other script was shown and said to nobody: it gets ONE retry
        # with a sharper note, then the configured fallback line. Every
        # retry is another paid request, counted by the chain's cap.
        try:
            for attempt in (1, 2):
                note = (
                    reminder if attempt == 1 else f"{reminder} {self._notes.retry_note}"
                )
                messages = assemble(
                    self._system_prompt,
                    self._session.history,
                    transcript,
                    now,
                    self._reply_language,
                    note,
                )
                record.parts.clear()  # a retry replaces the failed attempt
                try:
                    if await stream_reply(
                        self._chain,
                        messages,
                        record,
                        cancel,
                        speaker,
                        self._chunker_cfg,
                        self._send,
                        self._telemetry,
                        ended_at,
                        self._forced_voice,
                    ):
                        break
                except ProvidersExhaustedError as exc:
                    # No provider left, and nothing said yet: the busy line
                    # is the reply (a TtsError goes to the handler below).
                    log.warning("session %s: turn %s: %s", sid, turn_id, exc)
                    record.error = ErrorCode.LLM_FAILED
                    line = self._notes.busy[self._forced_voice or "en"]
                    await say_line(line, record, cancel, speaker, self._send)
                    break
                log.warning(
                    "session %s: turn %s attempt %d in the wrong script",
                    sid,
                    turn_id,
                    attempt,
                )
            else:
                # Both attempts failed the check, so this is a forced session
                # with a speaker: say the fallback in the forced language.
                assert self._forced_voice is not None and speaker is not None
                fallback = self._notes.fallback[self._forced_voice]
                record.parts.append(fallback)
                if cancel.is_set():
                    return
                await self._send(agent_text(turn_id, fallback))
                await speaker.say(fallback)
        except (ProviderError, SpendCapExceededError) as exc:
            if cancel.is_set():
                return
            # Full detail in the server log only; it can name vendors and codes.
            log.warning("session %s: turn %s reply failed: %s", sid, turn_id, exc)
            await self._error_then_idle(
                ErrorCode.LLM_FAILED, FAILED_MESSAGE, cancel, record
            )
            return
        except TtsError as exc:
            # aclosing has already closed the model's stream on the way out.
            if cancel.is_set():
                return
            log.warning("session %s: turn %s speech failed: %s", sid, turn_id, exc)
            assert speaker is not None  # only a speaker raises TtsError
            await speaker.end_audio()
            await self._error_then_idle(
                ErrorCode.TTS_FAILED, SPEAK_FAILED_MESSAGE, cancel, record
            )
            return

        if cancel.is_set():
            return  # a cancelled stream ends quietly: no agent.done
        if not record.parts:
            # The model said nothing at all (e.g. its output was filtered).
            # Silence is not an answer.
            log.warning("session %s: turn %s got an empty reply", sid, turn_id)
            await self._error_then_idle(
                ErrorCode.LLM_FAILED, FAILED_MESSAGE, cancel, record
            )
            return

        # 4. Complete.
        reply = "".join(record.parts)
        await self._send(agent_done(turn_id, reply))
        if speaker is not None and not cancel.is_set():
            await speaker.finish()  # audio.end, then wait until it has played
        if cancel.is_set():
            return  # cut while playing: the barge-in recorded what was heard
        # Played in full. No await between the check above and the state
        # change, so a barge-in sees either this reply or `idle`, never both.
        if record.error is None:  # the busy line is no answer to remember
            self.remember(transcript, reply)
        await self._move_to(TurnState.IDLE)

    async def _error_then_idle(
        self, code: ErrorCode, message: str, cancel: asyncio.Event, record: ReplyRecord
    ) -> None:
        """The protocol's failure ending: error, then turn.state idle.

        Callers have just checked `cancel`. It is checked again after the
        send's await: if a barge-in landed meanwhile, it now owns the state.
        """
        record.error = code  # before idle: the turn's row is built at idle
        await self._send(error(code, message))
        if not cancel.is_set():
            await self._move_to(TurnState.IDLE)
