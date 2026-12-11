"""One analysis request to the language model, as all three stages make it.

`ModelCaller.ask` sends the messages, joins the streamed reply, and checks
it against a pydantic shape (prompts.py, judge.py, notes.py). An invalid
reply (broken JSON, the wrong shape) gets exactly ONE retry with the error
attached: a fresh answer can fix it. Nothing else is retried here. A failed
request is never resent: the provider chain has already made its overload
waits and failed over through every entry, and an error it raises at once
(a bad request, a bad key, any other 4xx, the spend cap) would only fail
again. So one report part costs at most two passes through the chain. A
failure raises StepFailed, and the caller decides what that costs: stage 1
fails the structure, one stage 2 call fails only its topic, stage 3 fails
only the notes.

OVERLOAD WAITS AND FAILOVER live in the provider chain since
feat/provider-chain (providers/chain.py): a busy Gemini entry is tried again
after 10 s, then 30 s, before the chain moves to its next provider. The
server's analysis chains hold the reply until it is complete, so an error
mid-stream fails over too, and no partial reply ever reaches this file.

EVERY PROVIDER USED UP. When the whole chain is skipped or fails over, the
server's chains say how long until the next budget reset
(ProvidersExhaustedError.retry_in_s). That raises Exhausted, NOT StepFailed:
no retry now (it would meet the same chain), and no stage records it as its
own error. The job (analyze.py, interviews/jobs.py) runs again later, when
ExhaustedRetry says: after the next reset if every entry was skipped for its
daily budget (nothing else can help); after [chains].failed_retry_s (10 min)
if any entry FAILED or was inside a Retry-After, at most failed_retries (6)
times in a row, then after the reset. A chain without a budget (a script)
has no reset time, so its exhaustion is an ordinary StepFailed.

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
from contextlib import aclosing
from time import monotonic, perf_counter

from pydantic import BaseModel, ValidationError

from vaani.lectures import prompts
from vaani.providers.base import (
    LLMProvider,
    Message,
    ProviderError,
    ProvidersExhaustedError,
)
from vaani.spend import SpendCapExceededError

log = logging.getLogger("vaani.lectures.model")


class StepFailed(Exception):
    """A model step could not produce a valid answer. Message is for the
    report: it names what failed, never a key or the transcript."""


class Cancelled(Exception):
    """The lecture was deleted, or the server is stopping."""


class Exhausted(Exception):
    """Every provider of the job's chain is used up or down (module doc).
    `retry_in_s`: seconds until the next daily budget reset. `budget_only`:
    every entry was skipped for its daily budget, none failed."""

    def __init__(self, message: str, retry_in_s: float, budget_only: bool) -> None:
        super().__init__(message)
        self.retry_in_s = retry_in_s
        self.budget_only = budget_only


class ExhaustedRetry:
    """When a job that met Exhausted runs again (module doc). One per job
    run: it counts the failed-error retries made since the last reset wait."""

    def __init__(self, retry_s: float, max_retries: int) -> None:
        self._retry_s = retry_s
        self._max_retries = max_retries
        self._retries = 0

    def wait_s(self, exc: Exhausted) -> float:
        if not exc.budget_only and self._retries < self._max_retries:
            self._retries += 1
            return self._retry_s  # a failure may clear in minutes
        self._retries = 0  # after a reset, a new round of retries
        return exc.retry_in_s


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
    def __init__(self, llm: LLMProvider | None, pacer: Pacer) -> None:
        self._llm = llm  # None: [llm].enabled is false; every step fails
        self._pacer = pacer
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
        """One request, parsed into `shape`; one retry only if the reply is
        invalid. `json_schema`: ask the provider for JSON mode (module doc)."""
        if self._llm is None:
            raise StepFailed("no language model: [llm].enabled is false")
        # A failed request raises here, never resent: the chain already
        # waited and failed over, or the error is ours (module doc).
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
        """The whole streamed reply as one string; a provider failure as
        StepFailed, or Exhausted when the chain is used up (module doc)."""
        try:
            return await self._request(messages, cancel, json_schema)
        except ProvidersExhaustedError as exc:
            if exc.retry_in_s is None:
                raise StepFailed(f"language model request failed: {exc}") from exc
            budget_only = all(a.error == "Skipped" for a in exc.attempts)
            raise Exhausted(str(exc), exc.retry_in_s, budget_only) from exc
        except (ProviderError, SpendCapExceededError) as exc:
            raise StepFailed(f"language model request failed: {exc}") from exc

    async def _request(
        self,
        messages: list[Message],
        cancel: asyncio.Event,
        json_schema: dict | None,
    ) -> str:
        """One request: the whole streamed reply as one string. A provider
        error propagates to _complete."""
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
