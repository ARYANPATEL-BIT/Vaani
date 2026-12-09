"""One analysis request to the language model, as all three stages make it.

`ModelCaller.ask` sends the messages, joins the streamed reply, and checks
it against a pydantic shape (prompts.py, judge.py, notes.py). Anything that
goes wrong gets ONE retry: an invalid reply is retried with the error
attached, a failed request (a 429, a timeout) is sent again. A second
failure raises StepFailed, and the caller decides what that costs: stage 1
fails the structure, one stage 2 call fails only its topic, stage 3 fails
only the notes.

PACING. Every analysis request, from every lecture being analysed, takes a
start slot at least [lecture].analysis_min_interval_s after the previous
one (the same idea as the Groq lecture pacing in asr/groq.py). A slot is
reserved before the wait, with no `await` in between, so two lectures on the
one event loop never get the same slot. A deleted lecture wakes its wait at
once (the cancellation token) and nothing is sent.

COUNTING. One ModelCaller per analysed lecture: `calls` is how many requests
that lecture's report cost, retries included. analyze.py logs it and puts it
in the report.
"""

import asyncio
import logging
from contextlib import aclosing
from time import monotonic, perf_counter

from pydantic import BaseModel, ValidationError

from vaani.lectures import prompts
from vaani.providers.base import LLMProvider, Message, ProviderError
from vaani.spend import SpendCapExceededError

log = logging.getLogger("vaani.lectures.model")


class StepFailed(Exception):
    """A model step could not produce a valid answer. Message is for the
    report: it names what failed, never a key or the transcript."""


class Cancelled(Exception):
    """The lecture was deleted, or the server is stopping."""


class Pacer:
    """Start slots at least `min_interval_s` apart. ONE per process."""

    def __init__(self, min_interval_s: float) -> None:
        self._min_interval_s = min_interval_s
        self._next_at = 0.0

    async def wait(self, cancel: asyncio.Event) -> None:
        """Wait for this request's slot; raise Cancelled if cancelled."""
        start_at = max(monotonic(), self._next_at)
        self._next_at = start_at + self._min_interval_s  # reserved, no await
        try:
            # Sleeps until the slot, but wakes at once if cancelled.
            await asyncio.wait_for(cancel.wait(), start_at - monotonic())
        except TimeoutError:
            return  # the slot has come
        raise Cancelled


class ModelCaller:
    def __init__(self, llm: LLMProvider | None, pacer: Pacer) -> None:
        self._llm = llm  # None: [llm].enabled is false; every step fails
        self._pacer = pacer
        self.calls = 0  # requests sent for this lecture, retries included
        # Every complete reply's text, in order, retries included. Kept for
        # debugging only (the interview planner writes them to a file when
        # it drops a question); never logged.
        self.replies: list[str] = []

    async def ask(
        self, messages: list[Message], shape: type[BaseModel], cancel: asyncio.Event
    ):
        """One request, parsed into `shape`; one retry if anything fails."""
        if self._llm is None:
            raise StepFailed("no language model: [llm].enabled is false")
        try:
            reply = await self._complete(messages, cancel)
        except StepFailed as exc:
            log.warning("%s request failed, retrying once: %s", shape.__name__, exc)
            reply = await self._complete(messages, cancel)  # second failure raises
        try:
            return shape.model_validate_json(_json_part(reply))
        except ValidationError as exc:
            first_error = _short(exc)  # where and what, never the reply's text
            log.warning(
                "invalid %s reply, retrying once: %s", shape.__name__, first_error
            )
        retry = [
            *messages,
            Message("assistant", reply),
            prompts.retry_message(first_error),
        ]
        reply = await self._complete(retry, cancel)
        try:
            return shape.model_validate_json(_json_part(reply))
        except ValidationError as exc:
            raise StepFailed(
                f"the model's {shape.__name__} reply was invalid twice: {_short(exc)}"
            ) from exc

    async def _complete(self, messages: list[Message], cancel: asyncio.Event) -> str:
        """The whole streamed reply as one string."""
        await self._pacer.wait(cancel)
        self.calls += 1
        started = perf_counter()
        parts: list[str] = []
        try:
            # aclosing: if we stop early, the stream (and its HTTP response)
            # is closed now, not whenever the garbage collector gets to it.
            async with aclosing(self._llm.stream(messages, cancel)) as chunks:
                async for chunk in chunks:
                    parts.append(chunk.text)
        except (ProviderError, SpendCapExceededError) as exc:
            raise StepFailed(f"language model request failed: {exc}") from exc
        if cancel.is_set():
            raise Cancelled  # a cancelled stream simply ends early
        log.info(
            "analysis request answered in %.0f ms", (perf_counter() - started) * 1000
        )
        self.replies.append("".join(parts))
        return self.replies[-1]


def _json_part(reply: str) -> str:
    """The reply from its first { to its last }: drops a ```json fence or a
    sentence around the object, which models add despite being told not to."""
    start, end = reply.find("{"), reply.rfind("}")
    return reply[start : end + 1] if 0 <= start < end else reply


def _short(exc: ValidationError) -> str:
    """The first problem pydantic found, without echoing the reply's text."""
    first = exc.errors(include_input=False)[0]
    where = ".".join(str(p) for p in first["loc"]) or "reply"
    return f"{where}: {first['msg']}"
