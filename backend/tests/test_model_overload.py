"""Overload waits (providers/chain.py, since feat/provider-chain).

A busy entry (503 or 429 before any text) of an analysis chain is tried
again after 10 s, then 30 s, then the chain moves to its next entry. Any
other failure does not wait. In a chain that does not hold the reply (the
default, as talk's), a failure mid-reply is raised by the chain and
ModelCaller's one resend handles it. The server's analysis chains HOLD the
reply (mid_stream_failover), so a mid-reply failure is waited and failed
over like any other, and its partial text never reaches ModelCaller.
ModelCaller never resends a failed request (the chain already waited and
failed over, or the error is ours); only an invalid reply gets one retry.
Fake providers fail on cue and a fake wait records the delays, so nothing
sleeps and no network is touched.
"""

import asyncio
import json
import logging

import pytest

from vaani.config import Settings
from vaani.lectures.model import (
    Cancelled,
    ModelCaller,
    Pacer,
    StepFailed,
    wait_or_cancel,
)
from vaani.lectures.notes import Notes
from vaani.providers.base import (
    AuthenticationError,
    LLMProvider,
    Message,
    ProviderFailedError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    RateLimitedError,
    TextChunk,
)
from vaani.providers.chain import Entry, ProviderChain
from vaani.spend import SpendCapExceededError

GOOD = json.dumps({"strengths": ["clear", "calm"], "top_improvements": []})
WAITS = (10.0, 30.0)
ASK = [Message("user", "notes please")]


class Scripted(LLMProvider):
    """The i-th request raises steps[i] before any text, or, for a string,
    answers it. ("mid", error) raises after a few words. The last step
    repeats."""

    def __init__(self, steps: list) -> None:
        self.steps = steps
        self.requests = 0

    async def stream(self, messages, cancel, json_schema=None):
        step = self.steps[min(self.requests, len(self.steps) - 1)]
        self.requests += 1
        if isinstance(step, tuple):
            yield TextChunk('{"strengths": [')
            raise step[1]
        if isinstance(step, Exception):
            raise step
        yield TextChunk(step)

    async def aclose(self) -> None:
        pass


def run(steps: list, backup_steps: list | None = None, hold: bool = False):
    """One ask() for stage 3's shape through a gemini entry with the waits
    and, optionally, a groq entry after it. `hold`: the chain holds the
    reply, as the server's analysis chains do. Returns (answer or the error,
    the gemini provider, the backup, the waits asked for)."""
    waited: list[float] = []

    async def fake_wait(cancel: asyncio.Event, seconds: float) -> None:
        waited.append(seconds)

    gemini = Scripted(steps)
    backup = Scripted(backup_steps) if backup_steps is not None else None
    entries = [Entry("gemini", gemini, "m", WAITS)]
    if backup is not None:
        entries.append(Entry("groq", backup, "g"))
    chain = ProviderChain(entries, wait=fake_wait, mid_stream_failover=hold)
    caller = ModelCaller(chain, Pacer(0))
    try:
        result = asyncio.run(caller.ask(ASK, Notes, asyncio.Event()))
    except StepFailed as exc:
        result = exc
    run.replies = caller.replies  # every complete reply ModelCaller received
    return result, gemini, backup, waited


@pytest.mark.parametrize(
    "busy",
    [
        ProviderUnavailableError("gemini: HTTP 503 UNAVAILABLE"),
        RateLimitedError("gemini: HTTP 429"),
    ],
)
def test_a_busy_entry_is_tried_again_after_10_then_30_s(busy) -> None:
    answer, gemini, _, waited = run([busy, busy, GOOD])
    assert answer.strengths == ["clear", "calm"]
    assert waited == [10.0, 30.0]
    assert gemini.requests == 3


def test_one_busy_answer_costs_one_wait() -> None:
    answer, gemini, _, waited = run([ProviderUnavailableError("503"), GOOD])
    assert isinstance(answer, Notes)
    assert waited == [10.0] and gemini.requests == 2


def test_still_busy_after_the_waits_moves_to_the_next_entry() -> None:
    answer, gemini, backup, waited = run([ProviderUnavailableError("503")], [GOOD])
    assert isinstance(answer, Notes)
    assert waited == [10.0, 30.0]
    assert gemini.requests == 3 and backup.requests == 1


def test_always_busy_with_no_entry_left_is_a_step_failure() -> None:
    """No budget (a script's chain): the chain's exhaustion is StepFailed.
    The chain already waited and failed over, so ask does NOT resend: one
    pass, 3 requests (it was 6 before the outer retry stopped here)."""
    answer, gemini, _, waited = run([ProviderUnavailableError("503")])
    assert isinstance(answer, StepFailed)
    assert "language model request failed" in str(answer)
    assert waited == [10.0, 30.0]
    assert gemini.requests == 3


@pytest.mark.parametrize(
    ("other", "requests"),
    [
        # A timeout fails over; with no entry left the chain is exhausted.
        (ProviderTimeoutError("gemini: no response within 60.0s"), 1),
        # Our side, raised by the chain at once: never resent.
        (ProviderFailedError("gemini: HTTP 400"), 1),
        (AuthenticationError("gemini: HTTP 401"), 1),
        (SpendCapExceededError("cap of 10 requests reached"), 1),
    ],
)
def test_any_other_failure_does_not_wait(other, requests) -> None:
    answer, gemini, _, waited = run([other])
    assert isinstance(answer, StepFailed)
    assert waited == [] and gemini.requests == requests


def test_busy_mid_reply_in_a_streaming_chain_is_raised_and_not_resent() -> None:
    """A chain that does not hold the reply (talk's kind) raises a
    mid-reply error at once; ModelCaller does not resend it. The server's
    analysis chains hold the reply instead (the tests below)."""
    mid = ("mid", ProviderUnavailableError("gemini: stream error 503"))
    answer, gemini, backup, waited = run([mid, GOOD], [GOOD])
    assert isinstance(answer, StepFailed)
    assert waited == [] and gemini.requests == 1 and backup.requests == 0


# --- A holding chain (the server's analysis jobs): mid-stream fails over -------


def test_a_mid_stream_503_waits_then_fails_over_and_drops_the_partial_reply() -> None:
    """The real run: Gemini sends '{"strengths": [' then a 503, every time.
    The waits run, Groq answers, and ModelCaller only ever sees Groq's reply."""
    mid = ("mid", ProviderUnavailableError("gemini: stream error 503"))
    answer, gemini, backup, waited = run([mid], [GOOD], hold=True)
    assert isinstance(answer, Notes) and answer.strengths == ["clear", "calm"]
    assert waited == [10.0, 30.0]
    assert gemini.requests == 3 and backup.requests == 1
    assert run.replies == [GOOD]  # no '{"strengths": [' anywhere


def test_a_mid_stream_503_on_the_last_entry_too_is_exhausted_with_no_resend() -> None:
    mid = ("mid", ProviderUnavailableError("503"))
    answer, gemini, backup, waited = run([mid], [mid], hold=True)
    assert isinstance(answer, StepFailed)  # no budget: exhaustion is StepFailed
    assert "ProvidersExhausted" in repr(answer.__cause__)
    assert waited == [10.0, 30.0]
    assert gemini.requests == 3 and backup.requests == 1  # one pass, no resend
    assert run.replies == []  # no partial reply was ever handed over


def test_bad_json_gets_exactly_one_retry() -> None:
    answer, gemini, _, waited = run(["not json at all", GOOD])
    assert isinstance(answer, Notes)
    assert gemini.requests == 2 and waited == []


def test_bad_json_then_a_failed_request_is_not_retried_again() -> None:
    """The one retry is for the invalid reply; when that retry's request
    fails, nothing more is sent."""
    answer, gemini, _, _ = run(["not json at all", ProviderFailedError("HTTP 400")])
    assert isinstance(answer, StepFailed)
    assert gemini.requests == 2


def test_bad_json_twice_fails_after_two_requests() -> None:
    answer, gemini, _, _ = run(["not json at all"])
    assert isinstance(answer, StepFailed) and "invalid twice" in str(answer)
    assert gemini.requests == 2


def test_each_wait_is_one_log_line_naming_only_the_error_type(caplog) -> None:
    secret = ProviderUnavailableError("gemini: stream error 503 lecture words here")
    with caplog.at_level(logging.WARNING, logger="vaani.providers.chain"):
        run([secret, secret, GOOD])
    lines = [r.getMessage() for r in caplog.records if "busy" in r.getMessage()]
    assert lines == [
        "gemini:m busy (ProviderUnavailableError), trying it again in 10 s",
        "gemini:m busy (ProviderUnavailableError), trying it again in 30 s",
    ]
    assert "lecture words here" not in "\n".join(lines)


def test_the_real_wait_wakes_at_once_when_the_lecture_is_deleted() -> None:
    async def go() -> float:
        cancel = asyncio.Event()
        cancel.set()  # deleted before the wait
        loop = asyncio.get_running_loop()
        started = loop.time()
        with pytest.raises(Cancelled):
            await wait_or_cancel(cancel, 30.0)
        return loop.time() - started

    assert asyncio.run(go()) < 1.0  # not 30 s


def test_the_real_wait_returns_after_its_time() -> None:
    asyncio.run(wait_or_cancel(asyncio.Event(), 0.01))  # no Cancelled


def test_the_committed_waits_are_10_then_30_seconds() -> None:
    assert Settings(_env_file=None).lecture.analysis_overload_waits_s == [10.0, 30.0]
