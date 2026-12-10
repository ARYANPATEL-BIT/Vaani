"""One analysis request to the language model, as all three stages make it.

`ModelCaller.ask` sends the messages, joins the streamed reply, and checks
it against a pydantic shape (prompts.py, judge.py, notes.py). Anything that
goes wrong gets ONE retry: an invalid reply is retried with the error
attached, a failed request (a 429, a timeout, an error mid-stream) is sent
again. A second failure raises StepFailed, and the caller decides what that
costs: stage 1 fails the structure, one stage 2 call fails only its topic,
stage 3 fails only the notes.

OVERLOAD WAITS. A request the provider refuses because it is busy (a 503
"high demand", or a 429 rate limit) is sent again after a wait:
[lecture].analysis_overload_waits_s, 10 s then 30 s, so at most 2 extra
requests per request. Only those two errors: another failure (a timeout, a
bad request, the spend cap) is not helped by waiting. This sits INSIDE one
request (`_complete`), under the retry rules above, so `ask`'s one resend
also gets its own waits. Each wait is logged (one line, the error's type
only) and wakes at once if the lecture is deleted. Analysis only: talk does
not use ModelCaller, and a waiting reply would be silence.

JSON MODE. A caller may pass `json_schema` (json_schemas.py): the provider
then constrains the reply to JSON of that shape (gemini.py). The reply is
still parsed and validated here: JSON mode makes broken JSON rare, not
impossible (a stream can still stop half way).

PARSING (`parse_reply`; the interview's live judge, interviews/follow_up.py,
uses it too). The reply is read from its first "{" as exactly ONE JSON
value (json.JSONDecoder.raw_decode). Anything after that value (a closing
``` fence, a sentence, or the object written a second time, which is what
"trailing characters at line 2 column 1" was) is ignored and its length
logged. The value is then validated against the shape in full.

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
import json
import logging
from collections.abc import Awaitable, Callable, Sequence
from contextlib import aclosing
from time import monotonic, perf_counter

from pydantic import BaseModel, ValidationError

from vaani.lectures import prompts
from vaani.providers.base import (
    LLMProvider,
    Message,
    ProviderError,
    ProvidersExhaustedError,
    ProviderUnavailableError,
    RateLimitedError,
)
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


async def wait_or_cancel(cancel: asyncio.Event, seconds: float) -> None:
    """Sleep `seconds`, but raise Cancelled at once if `cancel` is set."""
    try:
        await asyncio.wait_for(cancel.wait(), seconds)
    except TimeoutError:
        return  # the wait is over
    raise Cancelled


class ModelCaller:
    def __init__(
        self,
        llm: LLMProvider | None,
        pacer: Pacer,
        overload_waits_s: Sequence[float],
        wait: Callable[[asyncio.Event, float], Awaitable[None]] = wait_or_cancel,
    ) -> None:
        self._llm = llm  # None: [llm].enabled is false; every step fails
        self._pacer = pacer
        # Seconds to wait before each extra try of an overloaded request
        # (module doc); `wait` is replaced by a fake in tests.
        self._overload_waits_s = list(overload_waits_s)
        self._wait = wait
        self.calls = 0  # requests sent for this lecture, retries included
        # Every complete reply's text, in order, retries included. Kept for
        # debugging only (the interview planner writes them to a file when
        # it drops a question); never logged.
        self.replies: list[str] = []

    async def ask(
        self,
        messages: list[Message],
        shape: type[BaseModel],
        cancel: asyncio.Event,
        json_schema: dict | None = None,
    ):
        """One request, parsed into `shape`; one retry if anything fails.
        `json_schema`: ask the provider for JSON mode (module doc)."""
        if self._llm is None:
            raise StepFailed("no language model: [llm].enabled is false")
        try:
            reply = await self._complete(messages, cancel, json_schema)
        except StepFailed as exc:
            log.warning("%s request failed, retrying once: %s", shape.__name__, exc)
            # A second failure raises.
            reply = await self._complete(messages, cancel, json_schema)
        try:
            return parse_reply(reply, shape)
        except InvalidReply as exc:
            first_error = str(exc)  # where and what, never the reply's text
            log.warning(
                "invalid %s reply, retrying once: %s", shape.__name__, first_error
            )
        retry = [
            *messages,
            Message("assistant", reply),
            prompts.retry_message(first_error),
        ]
        reply = await self._complete(retry, cancel, json_schema)
        try:
            return parse_reply(reply, shape)
        except InvalidReply as exc:
            raise StepFailed(
                f"the model's {shape.__name__} reply was invalid twice: {exc}"
            ) from exc

    async def _complete(
        self,
        messages: list[Message],
        cancel: asyncio.Event,
        json_schema: dict | None,
    ) -> str:
        """The whole streamed reply as one string; an overloaded provider is
        tried again after each of the overload waits (module doc)."""
        waits = list(self._overload_waits_s)
        while True:
            try:
                return await self._request(messages, cancel, json_schema)
            except (ProviderError, SpendCapExceededError) as exc:
                if not waits or not overloaded(exc):
                    raise StepFailed(f"language model request failed: {exc}") from exc
                seconds = waits.pop(0)
                log.warning(
                    "analysis model overloaded (%s), trying again in %.0f s",
                    type(exc).__name__,
                    seconds,
                )
                await self._wait(cancel, seconds)

    async def _request(
        self,
        messages: list[Message],
        cancel: asyncio.Event,
        json_schema: dict | None,
    ) -> str:
        """One request: the whole streamed reply as one string. A provider
        error propagates to _complete, which decides whether to wait."""
        await self._pacer.wait(cancel)
        self.calls += 1
        started = perf_counter()
        parts: list[str] = []
        # aclosing: if we stop early, the stream (and its HTTP response) is
        # closed now, not whenever the garbage collector gets to it.
        async with aclosing(self._llm.stream(messages, cancel, json_schema)) as chunks:
            async for chunk in chunks:
                parts.append(chunk.text)
        if cancel.is_set():
            raise Cancelled  # a cancelled stream simply ends early
        log.info(
            "analysis request answered in %.0f ms", (perf_counter() - started) * 1000
        )
        self.replies.append("".join(parts))
        return self.replies[-1]


# The errors that mean "busy, try again later".
_BUSY = (ProviderUnavailableError, RateLimitedError)


def overloaded(exc: Exception) -> bool:
    """Is this the provider saying it is busy? The analysis model is a
    one-provider chain (analyze.build_analysis_llm): busy BEFORE any text
    comes out of it as ProvidersExhaustedError naming the busy error; busy
    mid-reply comes out as the error itself."""
    if isinstance(exc, ProvidersExhaustedError):
        names = {cls.__name__ for cls in _BUSY}
        return bool(exc.attempts) and all(a.error in names for a in exc.attempts)
    return isinstance(exc, _BUSY)


class InvalidReply(Exception):
    """A reply that is not valid JSON of the shape. The message says where
    and what went wrong, never the reply's text (it holds lecture content)."""


def parse_reply(reply: str, shape: type[BaseModel]) -> BaseModel:
    """The reply's first JSON value, validated against `shape` (module doc)."""
    start = reply.find("{")
    if start < 0:
        raise InvalidReply("reply: no JSON object in the reply")
    try:
        # raw_decode reads ONE value starting at `start` and says where it
        # ended, instead of failing on whatever follows it.
        value, end = json.JSONDecoder().raw_decode(reply, start)
    except json.JSONDecodeError as exc:
        where = exc.pos - start
        raise InvalidReply(
            f"reply: invalid JSON, {exc.msg} at character {where} of the object"
        ) from exc
    trailing = len(reply[end:].strip())
    if trailing:
        log.info(
            "%s reply: %d characters after the JSON ignored", shape.__name__, trailing
        )
    try:
        return shape.model_validate(value)
    except ValidationError as exc:
        raise InvalidReply(_short(exc)) from exc


def _short(exc: ValidationError) -> str:
    """The first problem pydantic found, without echoing the reply's text."""
    first = exc.errors(include_input=False)[0]
    where = ".".join(str(p) for p in first["loc"]) or "reply"
    return f"{where}: {first['msg']}"
