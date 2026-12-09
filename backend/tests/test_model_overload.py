"""ModelCaller's overload waits (lectures/model.py, OVERLOAD WAITS).

A busy provider (503 or 429) gets the request again after 10 s, then 30 s;
any other failure does not wait. The waits are inside one request, under
ask's existing retry. A fake provider fails on cue and a fake wait records
the delays, so nothing sleeps and no network is touched.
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
    Attempt,
    LLMProvider,
    Message,
    ProviderFailedError,
    ProvidersExhaustedError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    RateLimitedError,
    TextChunk,
)

GOOD = json.dumps({"strengths": ["clear", "calm"], "top_improvements": []})
WAITS = [10.0, 30.0]
ASK = [Message("user", "notes please")]


def busy_before_text(
    error: str = "ProviderUnavailableError",
) -> ProvidersExhaustedError:
    """What the one-provider analysis chain raises for a 503 before any text."""
    return ProvidersExhaustedError(
        [Attempt("gemini", error, "gemini: HTTP 503 UNAVAILABLE: high demand", 700.0)]
    )


class Scripted(LLMProvider):
    """The i-th request raises steps[i] (after a few words, like a reply cut
    mid-stream) or, for a string, answers it. The last step repeats."""

    def __init__(self, steps: list) -> None:
        self.steps = steps
        self.requests = 0

    async def stream(self, messages, cancel, json_schema=None):
        step = self.steps[min(self.requests, len(self.steps) - 1)]
        self.requests += 1
        if isinstance(step, Exception):
            yield TextChunk('{"strengths": [')
            raise step
        yield TextChunk(step)

    async def aclose(self) -> None:
        pass


def run(steps: list):
    """One ask() for stage 3's shape. Returns (answer or the error, the
    provider, the waits asked for)."""
    waited: list[float] = []

    async def fake_wait(cancel: asyncio.Event, seconds: float) -> None:
        waited.append(seconds)

    llm = Scripted(steps)
    caller = ModelCaller(llm, Pacer(0), WAITS, wait=fake_wait)
    try:
        result = asyncio.run(caller.ask(ASK, Notes, asyncio.Event()))
    except StepFailed as exc:
        result = exc
    assert caller.calls == llm.requests  # every request is counted
    return result, llm, waited


@pytest.mark.parametrize(
    "busy",
    [
        ProviderUnavailableError("gemini: stream error 503 UNAVAILABLE"),  # mid-reply
        busy_before_text(),  # before any text, through the chain
        RateLimitedError("gemini: HTTP 429"),
        busy_before_text("RateLimitedError"),
    ],
)
def test_a_busy_provider_is_tried_again_after_10_then_30_s(busy) -> None:
    answer, llm, waited = run([busy, busy, GOOD])
    assert answer.strengths == ["clear", "calm"]
    assert waited == [10.0, 30.0]
    assert llm.requests == 3


def test_one_busy_answer_costs_one_wait() -> None:
    answer, llm, waited = run([busy_before_text(), GOOD])
    assert isinstance(answer, Notes)
    assert waited == [10.0] and llm.requests == 2


def test_always_busy_still_ends_with_the_existing_retry_rules() -> None:
    """2 extra tries per request, and ask's own one resend gets its own
    waits: 6 requests, then StepFailed, as the step's failure."""
    answer, llm, waited = run([busy_before_text()])
    assert isinstance(answer, StepFailed)
    assert "language model request failed" in str(answer)
    assert waited == [10.0, 30.0, 10.0, 30.0]
    assert llm.requests == 6


@pytest.mark.parametrize(
    "other",
    [
        ProviderTimeoutError("gemini: no response within 60.0s"),
        ProviderFailedError("gemini: HTTP 400"),
        busy_before_text("ProviderTimeoutError"),
    ],
)
def test_any_other_failure_does_not_wait(other) -> None:
    """As before: ask resends once, then the step fails; no wait at all."""
    answer, llm, waited = run([other])
    assert isinstance(answer, StepFailed)
    assert waited == [] and llm.requests == 2


def test_no_waits_configured_means_the_old_behaviour() -> None:
    llm = Scripted([busy_before_text()])
    caller = ModelCaller(llm, Pacer(0), [])
    with pytest.raises(StepFailed):
        asyncio.run(caller.ask(ASK, Notes, asyncio.Event()))
    assert llm.requests == 2  # the first request and ask's one resend


def test_each_wait_is_one_log_line_naming_only_the_error_type(caplog) -> None:
    secret = ProviderUnavailableError("gemini: stream error 503 lecture words here")
    with caplog.at_level(logging.WARNING, logger="vaani.lectures.model"):
        run([secret, secret, GOOD])
    lines = [r.getMessage() for r in caplog.records if "overloaded" in r.getMessage()]
    assert lines == [
        "analysis model overloaded (ProviderUnavailableError), trying again in 10 s",
        "analysis model overloaded (ProviderUnavailableError), trying again in 30 s",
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
