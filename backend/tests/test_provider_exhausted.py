"""What each job does when its chain has nothing left (feat/provider-chain),
and Observe's speech-to-text fallback (asr/fallback.py).

  judge     4 s for the WHOLE chain; exhausted = no follow-up, like a timeout
  analysis  Observe's report waits for the next budget reset, then runs again
  scoring   stays 'scoring', waits for the reset, then scores again
  planner   plan_failed with the busy message
  stt       Groq, then local; local segments set transcribed_locally
Talk's busy line is in tests/test_turn_llm.py.

Fakes only: no network, no model load, no real sleep.
"""

import asyncio
import time
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from tests.interview_fakes import interview_settings
from tests.lecture_fakes import SegmentRecognizer, create_lecture, headers, make_app
from tests.test_lecture_api import upload
from tests.test_provider_budget import CFG, Stub, clock, used_up
from vaani.asr import fallback
from vaani.asr.base import AsrError, Recognizer, Segment
from vaani.config import Settings
from vaani.interviews import follow_up, jobs
from vaani.lectures import analyze
from vaani.lectures.model import (
    Exhausted,
    ExhaustedRetry,
    ModelCaller,
    Pacer,
    StepFailed,
)
from vaani.lectures.notes import Notes
from vaani.providers.base import (
    Attempt,
    LLMProvider,
    Message,
    ProvidersExhaustedError,
    ProviderUnavailableError,
    TextChunk,
)
from vaani.providers.budget import Budget
from vaani.providers.chain import Entry, ProviderChain

CHAINS = Settings(_env_file=None).chains  # failed_retry_s 600, failed_retries 6
QUESTION = {"text": "What is inertia?", "key_points": [{"text": "resists change"}]}
PARTIAL = '{"verdict": "partial", "follow_up": "Can you say more about that?"}'


class Hang(LLMProvider):
    """Never answers: waits for its token, like a model gone quiet."""

    def __init__(self) -> None:
        self.calls = 0

    async def stream(self, messages, cancel, json_schema=None):
        self.calls += 1
        await asyncio.Event().wait()  # until the timeout cancels it
        yield TextChunk("never")

    async def aclose(self) -> None:
        pass


def exhausted(retry_in_s: float | None = 60.0) -> ProvidersExhaustedError:
    return ProvidersExhaustedError(
        [Attempt("groq:m", "Skipped", "9 of 10 requests used today", 0.0)],
        retry_in_s,
    )


# --- the interview judge -------------------------------------------------------------


class HalfThenHang(LLMProvider):
    """Sends the start of a reply, then goes quiet until cancelled."""

    def __init__(self) -> None:
        self.calls = 0

    async def stream(self, messages, cancel, json_schema=None):
        self.calls += 1
        yield TextChunk('{"verd')
        await asyncio.Event().wait()  # until the timeout cancels it

    async def aclose(self) -> None:
        pass


def judge(chain, timeout_s: float = 0.2) -> tuple[str | None, float]:
    cfg = interview_settings(judge_timeout_s=timeout_s)
    started = time.monotonic()
    result = asyncio.run(
        follow_up.judge(chain, QUESTION, "it stays", cfg, asyncio.Event())
    )
    return result, time.monotonic() - started


def test_the_judge_timeout_covers_the_whole_chain() -> None:
    first, second = Hang(), Stub(PARTIAL)
    result, took = judge(ProviderChain([Entry("groq", first), Entry("gemini", second)]))
    assert result is None  # moved on
    assert took < 1.0  # one timeout for the chain, not one per provider
    assert first.calls == 1 and second.calls == 0


def test_a_skipped_judge_entry_costs_no_time() -> None:
    _, now = clock(datetime(2026, 12, 10, 12, 0, tzinfo=UTC))
    budget = Budget(CFG, now=now)
    used_up(budget, "groq", "m", 9)
    first, second = Hang(), Stub(PARTIAL)
    chain = ProviderChain(
        [Entry("groq", first, "m"), Entry("gemini", second, "g")], budget
    )
    result, _ = judge(chain)
    assert result == "Can you say more about that?"
    assert first.calls == 0


def test_a_mid_stream_503_fails_over_within_the_4_s_total() -> None:
    """The judge's chain holds the reply: Groq's '{"verd' then a 503 is
    dropped and Gemini answers, inside the one 4 s timeout. Had the partial
    text been kept, '{"verd' + Gemini's reply would not parse."""
    cut = Stub(error=ProviderUnavailableError("groq: 503 mid-stream"), after=1)
    backup = Stub(PARTIAL)
    chain = ProviderChain(
        [Entry("groq", cut), Entry("gemini", backup)], mid_stream_failover=True
    )
    result, took = judge(chain, timeout_s=4.0)
    assert result == "Can you say more about that?"
    assert cut.calls == 1 and backup.calls == 1  # judge entries have no waits
    assert took < 4.0


def test_a_judge_entry_quiet_after_some_text_still_ends_at_the_timeout() -> None:
    first, second = HalfThenHang(), Stub(PARTIAL)
    chain = ProviderChain(
        [Entry("groq", first), Entry("gemini", second)], mid_stream_failover=True
    )
    result, took = judge(chain)  # 0.2 s for the whole chain
    assert result is None and took < 1.0
    assert second.calls == 0


def test_an_exhausted_judge_moves_on_with_no_follow_up() -> None:
    _, now = clock(datetime(2026, 12, 10, 12, 0, tzinfo=UTC))
    budget = Budget(CFG, now=now)
    used_up(budget, "groq", "m", 9)
    used_up(budget, "gemini", "g", 9)
    chain = ProviderChain(
        [Entry("groq", Stub(PARTIAL), "m"), Entry("gemini", Stub(PARTIAL), "g")], budget
    )
    result, _ = judge(chain)
    assert result is None  # not the generic line: no follow-up at all


# --- ModelCaller: exhaustion is not a step failure ----------------------------------


class Raises(LLMProvider):
    def __init__(self, error) -> None:
        self.error, self.calls = error, 0

    async def stream(self, messages, cancel, json_schema=None):
        self.calls += 1
        raise self.error
        yield  # an async generator

    async def aclose(self) -> None:
        pass


def test_exhausted_with_a_reset_time_raises_exhausted_without_a_retry() -> None:
    llm = Raises(exhausted(120.0))
    with pytest.raises(Exhausted) as caught:
        asyncio.run(
            ModelCaller(llm, Pacer(0)).ask(
                [Message("user", "x")], Notes, asyncio.Event()
            )
        )
    assert caught.value.retry_in_s == 120.0
    assert llm.calls == 1  # no resend: it would meet the same chain


def test_exhausted_says_whether_every_entry_was_only_over_budget() -> None:
    def ask(attempts) -> Exhausted:
        llm = Raises(ProvidersExhaustedError(attempts, 60.0))
        with pytest.raises(Exhausted) as caught:
            asyncio.run(
                ModelCaller(llm, Pacer(0)).ask(
                    [Message("user", "x")], Notes, asyncio.Event()
                )
            )
        return caught.value

    skipped = Attempt("gemini:g", "Skipped", "450 of 500", 0.0)
    failed = Attempt("groq:m", "ProviderUnavailableError", "503", 80.0)
    waiting = Attempt("groq:m", "RetryAfter", "Retry-After until 12:01", 0.0)
    assert ask([skipped, skipped]).budget_only is True
    assert ask([skipped, failed]).budget_only is False
    assert ask([skipped, waiting]).budget_only is False  # minutes, not midnight


def test_a_failure_retries_every_10_min_6_times_then_waits_for_the_reset() -> None:
    retry = ExhaustedRetry(CHAINS.failed_retry_s, CHAINS.failed_retries)
    failed = Exhausted("503 everywhere", 7200.0, budget_only=False)
    waits = [retry.wait_s(failed) for _ in range(8)]
    assert waits == [600.0] * 6 + [7200.0, 600.0]  # a new round after the reset
    assert (
        ExhaustedRetry(600.0, 6).wait_s(
            Exhausted("over budget", 7200.0, budget_only=True)
        )
        == 7200.0
    )  # only the reset helps


def test_observe_analysis_after_a_failure_retries_in_10_minutes(monkeypatch) -> None:
    store, waits, tries = Store(), [], []

    async def report(self, lecture_id, cancel):
        tries.append(1)
        if len(tries) < 3:
            raise Exhausted("503 everywhere", 7200.0, budget_only=False)
        return {"llm_calls": 1, "errors": {}, "dropped_findings": 0}

    async def fake_wait(cancel, seconds):
        waits.append(seconds)

    monkeypatch.setattr(analyze.Analyzer, "_report", report)
    monkeypatch.setattr(analyze, "wait_or_cancel", fake_wait)
    analyzer = analyze.Analyzer(
        store, Settings(_env_file=None).lecture, None, Pacer(0), chains=CHAINS
    )
    asyncio.run(analyzer.run("L", asyncio.Event()))
    assert waits == [600.0, 600.0]
    assert [w[1] for w in store.writes] == ["ready"]


def test_exhausted_without_a_budget_is_an_ordinary_step_failure() -> None:
    llm = Raises(exhausted(None))  # a script's chain has no budget
    with pytest.raises(StepFailed):
        asyncio.run(
            ModelCaller(llm, Pacer(0)).ask(
                [Message("user", "x")], Notes, asyncio.Event()
            )
        )


# --- Observe analysis and interview scoring wait for the reset ---------------------


class Store:
    """Records the states a job writes."""

    def __init__(self) -> None:
        self.writes: list[tuple] = []

    async def set_status(self, lecture_id, status, error=None, report_json=None):
        self.writes.append(("status", status, error))

    async def plan_failed(self, interview_id, error, plan=None):
        self.writes.append(("plan_failed", error))


def test_observe_analysis_waits_for_the_reset_then_runs_again(monkeypatch) -> None:
    store, waits, tries = Store(), [], []

    async def report(self, lecture_id, cancel):
        tries.append(1)
        if len(tries) == 1:
            raise Exhausted("all used", 300.0, budget_only=True)
        return {"llm_calls": 1, "errors": {}, "dropped_findings": 0}

    async def fake_wait(cancel, seconds):
        waits.append(seconds)

    monkeypatch.setattr(analyze.Analyzer, "_report", report)
    monkeypatch.setattr(analyze, "wait_or_cancel", fake_wait)
    analyzer = analyze.Analyzer(
        store, Settings(_env_file=None).lecture, None, Pacer(0), chains=CHAINS
    )
    asyncio.run(analyzer.run("L", asyncio.Event()))
    assert waits == [300.0] and len(tries) == 2
    assert [w[1] for w in store.writes] == ["ready"]  # never 'failed'


def test_scoring_stays_scoring_and_runs_again_after_the_reset(monkeypatch) -> None:
    waits, tries = [], []

    async def score_once(self, interview_id):
        tries.append(1)
        if len(tries) == 1:
            raise Exhausted("all used", 900.0, budget_only=True)

    async def fake_wait(cancel, seconds):
        waits.append(seconds)

    monkeypatch.setattr(jobs.InterviewJobs, "_score_once", score_once)
    monkeypatch.setattr(jobs, "wait_or_cancel", fake_wait)
    store = Store()
    interview_jobs = jobs.InterviewJobs(
        store, interview_settings(), None, None, Pacer(0), CHAINS
    )
    asyncio.run(interview_jobs._score("I"))
    assert waits == [900.0] and len(tries) == 2
    assert store.writes == []  # no score_failed: the row stayed 'scoring'


def test_an_exhausted_planner_fails_the_plan_with_the_busy_message(monkeypatch) -> None:
    async def plan(*args):
        raise Exhausted("all used", 60.0, budget_only=True)

    monkeypatch.setattr(jobs.planner, "plan", plan)
    store = Store()
    interview_jobs = jobs.InterviewJobs(
        store, interview_settings(), None, None, Pacer(0), CHAINS
    )
    asyncio.run(interview_jobs._plan("I", {}, {}, {}))
    assert store.writes == [("plan_failed", jobs.BUSY)]
    assert "busy" in jobs.BUSY and "try again later" in jobs.BUSY


# --- Observe speech-to-text: Groq, then local ---------------------------------------


class Rec(Recognizer):
    def __init__(self, error: Exception | None = None) -> None:
        self.error, self.calls = error, 0

    async def transcribe(self, pcm, cancel, language=None):
        raise AssertionError("lecture only")

    async def transcribe_segments(self, pcm, cancel, pick_language):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return None if cancel.is_set() else [Segment(0, 1000, "hello", "en")]


def ready(rec):
    async def get():
        return rec

    return get


def stt(groq: Rec, local: Rec, budget: Budget | None = None) -> fallback.SttChain:
    return fallback.SttChain(
        [("groq", "whisper-large-v3", ready(groq)), ("local", "small", ready(local))],
        budget,
    )


def segments(chain, cancel=None):
    return asyncio.run(
        chain.transcribe_segments(b"\0\0", cancel or asyncio.Event(), False)
    )


def test_groq_answers_and_local_is_not_touched() -> None:
    groq, local = Rec(), Rec()
    found = segments(stt(groq, local))
    assert [s.local for s in found] == [False]
    assert local.calls == 0


def test_a_groq_failure_falls_back_to_local_and_marks_the_segments() -> None:
    groq, local = Rec(AsrError("groq stt: rate limited (HTTP 429)")), Rec()
    found = segments(stt(groq, local))
    assert [s.local for s in found] == [True]
    assert groq.calls == local.calls == 1


def test_a_groq_over_its_daily_budget_is_skipped_and_counted_locally() -> None:
    cfg = CFG.model_copy(update={"caps": {"groq:whisper-large-v3": 10}})
    _, now = clock(datetime(2026, 12, 10, 12, 0, tzinfo=UTC))
    budget = Budget(cfg, now=now)
    used_up(budget, "groq", "whisper-large-v3", 9)
    groq, local = Rec(), Rec()
    found = segments(stt(groq, local, budget))
    assert found[0].local and groq.calls == 0
    assert budget.used("local", "small") == 1  # shown by python -m vaani.usage


def test_every_recogniser_failing_is_one_asr_error() -> None:
    chain = stt(Rec(AsrError("groq down")), Rec(AsrError("local broke")))
    with pytest.raises(AsrError, match="every recogniser failed"):
        segments(chain)


def test_a_cancelled_chunk_returns_none() -> None:
    cancel = asyncio.Event()
    cancel.set()
    assert segments(stt(Rec(), Rec()), cancel) is None


def test_local_is_the_live_model_on_a_faster_whisper_machine() -> None:
    s = Settings(_env_file=None)  # committed [asr].engine is faster-whisper
    live = Rec()
    chain = fallback.build_observe_stt(s, live, None)  # no Groq key: local only
    ((provider, _, get),) = chain._entries
    assert provider == "local" and asyncio.run(get()) is live


def test_on_a_groq_server_local_loads_lazily_and_once(monkeypatch) -> None:
    loads = []

    def fake_build(cfg_json, sample_rate):
        loads.append(cfg_json)
        return Rec()

    monkeypatch.setattr(fallback, "_build_whisper", fake_build)
    s = Settings(_env_file=None)
    s = s.model_copy(
        update={
            "asr": s.asr.model_copy(update={"engine": "groq"}),
            "groq_api_key": SecretStr("k"),
        }
    )
    chain = fallback.build_observe_stt(s, Rec(), None)
    assert [p for p, _, _ in chain._entries] == ["groq", "local"]
    assert loads == []  # nothing loaded at startup
    get = chain._entries[1][2]
    asyncio.run(get())
    assert len(loads) == 1
    assert '"device":"cpu"' in loads[0] and '"compute_type":"int8"' in loads[0]


# --- the flag, end to end through the lecture API -------------------------------------


class LocalSecondChunk(SegmentRecognizer):
    """The second chunk "fell back": its segments are marked local."""

    async def transcribe_segments(self, pcm, cancel, pick_language):
        found = await super().transcribe_segments(pcm, cancel, pick_language)
        if self.calls == 2:
            found = [s.__class__(**{**s.__dict__, "local": True}) for s in found]
        return found


def test_get_lecture_says_transcribed_locally(tmp_path) -> None:
    with TestClient(make_app(tmp_path, recognizer=LocalSecondChunk())) as client:
        lecture_id = create_lecture(client)
        url = f"/api/lectures/{lecture_id}"
        assert client.get(url, headers=headers()).json()["transcribed_locally"] is False
        assert upload(client, lecture_id).status_code == 202
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            body = client.get(url, headers=headers()).json()
            if body["chunks"]["done"] == 3:
                break
            time.sleep(0.02)
    assert body["chunks"]["done"] == 3
    assert body["transcribed_locally"] is True
