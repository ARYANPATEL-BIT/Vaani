"""Daily budgets (providers/budget.py) and the chain's use of them
(providers/chain.py), the usage table (vaani/usage.py) and schema v11.

A fake clock (a list holding one datetime) is injected, so the day
boundaries are exact and nothing sleeps. Stub providers stand in for the
vendors: no network.
"""

import asyncio
import sqlite3
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from pydantic import SecretStr

from tests.test_asr_groq import KEY, PCM, groq_cfg, ok
from tests.test_lecture_db import V11_UNDO
from vaani.asr import build_recognizer
from vaani.asr.groq import GroqRecognizer
from vaani.config import BudgetSettings
from vaani.db import DbWriter, open_db
from vaani.providers.base import (
    LLMProvider,
    Message,
    ProvidersExhaustedError,
    RateLimitedError,
    RequestTooLargeError,
    TextChunk,
)
from vaani.providers.budget import Budget, load_rows
from vaani.providers.chain import Entry, ProviderChain
from vaani.spend import RequestCap
from vaani.usage import table

ASK = [Message("user", "hi")]
CFG = BudgetSettings(
    skip_at=0.9,
    caps={"groq:m": 10, "gemini:g": 10, "openrouter": 5},
    reset_zones={"gemini": "America/Los_Angeles"},
)


def clock(at: datetime):
    """A settable clock: now[0] is "now"."""
    now = [at]
    return now, lambda: now[0]


class Stub(LLMProvider):
    """Answers `text`, or raises `error` (after `after` chunks)."""

    def __init__(self, text="ok", error=None, after=0) -> None:
        self.text, self.error, self.after = text, error, after
        self.calls = 0

    async def stream(self, messages, cancel, json_schema=None):
        self.calls += 1
        if self.error is not None:
            for _ in range(self.after):
                yield TextChunk("part ")
            raise self.error
        yield TextChunk(self.text)

    async def aclose(self) -> None:
        pass


def collect(chain: ProviderChain) -> str:
    async def go() -> str:
        return "".join([c.text async for c in chain.stream(ASK, asyncio.Event())])

    return asyncio.run(go())


def used_up(budget: Budget, provider: str, model: str, n: int) -> None:
    for _ in range(n):
        budget.count(provider, model)


# --- the 90% rule and the two reset boundaries -------------------------------


def test_an_entry_is_skipped_from_90_percent_of_its_cap() -> None:
    _, now = clock(datetime(2026, 12, 10, 12, 0, tzinfo=UTC))
    budget = Budget(CFG, now=now)
    used_up(budget, "groq", "m", 8)
    assert budget.skip_reason("groq", "m") is None  # 8 of 10: still tried
    budget.count("groq", "m")
    assert budget.skip_reason("groq", "m") == ("Skipped", "9 of 10 requests used today")
    assert budget.skip_reason("cerebras", "x") is None  # no cap, never skipped


def test_groq_resets_at_midnight_utc() -> None:
    at, now = clock(datetime(2026, 12, 10, 23, 59, tzinfo=UTC))
    budget = Budget(CFG, now=now)
    used_up(budget, "groq", "m", 9)
    assert budget.skip_reason("groq", "m") is not None
    at[0] = datetime(2026, 12, 11, 0, 0, tzinfo=UTC)
    assert budget.skip_reason("groq", "m") is None
    assert budget.used("groq", "m") == 0


def test_gemini_resets_at_midnight_pacific_not_utc() -> None:
    # 2026-12-10 20:00 PST (UTC-8 in December) is 2026-12-11 04:00 UTC.
    at, now = clock(datetime(2026, 12, 11, 4, 0, tzinfo=UTC))
    budget = Budget(CFG, now=now)
    used_up(budget, "gemini", "g", 9)
    at[0] = datetime(2026, 12, 11, 7, 59, tzinfo=UTC)  # 23:59 PST: same day
    assert budget.skip_reason("gemini", "g") is not None
    at[0] = datetime(2026, 12, 11, 8, 0, tzinfo=UTC)  # 00:00 PST: reset
    assert budget.skip_reason("gemini", "g") is None


def test_the_next_reset_is_the_soonest_midnight_of_any_zone() -> None:
    _, now = clock(datetime(2026, 12, 10, 23, 0, tzinfo=UTC))
    assert Budget(CFG, now=now).seconds_to_reset() == 3600  # UTC first
    _, now = clock(datetime(2026, 12, 11, 1, 0, tzinfo=UTC))
    assert Budget(CFG, now=now).seconds_to_reset() == 7 * 3600  # then 08:00 UTC


def test_a_cap_for_the_whole_provider_counts_every_model() -> None:
    _, now = clock(datetime(2026, 12, 10, 12, 0, tzinfo=UTC))
    budget = Budget(CFG, now=now)
    used_up(budget, "openrouter", "a", 3)
    used_up(budget, "openrouter", "b", 2)
    assert budget.used("openrouter", "a") == 5
    assert budget.skip_reason("openrouter", "c") == (
        "Skipped",
        "5 of 5 requests used today",
    )


# --- Retry-After -------------------------------------------------------------


def test_a_429_with_retry_after_skips_that_entry_until_then() -> None:
    at, now = clock(datetime(2026, 12, 10, 12, 0, tzinfo=UTC))
    budget = Budget(CFG, now=now)
    first = Stub(error=RateLimitedError("groq: HTTP 429", retry_after_s=30))
    second = Stub("from gemini")
    chain = ProviderChain(
        [Entry("groq", first, "m"), Entry("gemini", second, "g")], budget
    )

    assert collect(chain) == "from gemini"
    assert first.calls == 1
    at[0] += timedelta(seconds=29)
    assert budget.skip_reason("groq", "m")[0] == "RetryAfter"  # not the budget
    assert collect(chain) == "from gemini"
    assert first.calls == 1  # skipped: nothing sent inside the Retry-After
    at[0] += timedelta(seconds=2)
    collect(chain)
    assert first.calls == 2  # tried again once the time is up


# --- the chain with a budget -------------------------------------------------


def test_a_skipped_entry_is_never_called_and_the_next_one_answers() -> None:
    _, now = clock(datetime(2026, 12, 10, 12, 0, tzinfo=UTC))
    budget = Budget(CFG, now=now)
    used_up(budget, "groq", "m", 9)
    first, second = Stub("groq"), Stub("gemini")
    chain = ProviderChain(
        [Entry("groq", first, "m"), Entry("gemini", second, "g")], budget
    )
    assert collect(chain) == "gemini"
    assert first.calls == 0
    assert budget.used("groq", "m") == 9 and budget.used("gemini", "g") == 1


def test_every_try_is_counted_even_a_failed_one() -> None:
    _, now = clock(datetime(2026, 12, 10, 12, 0, tzinfo=UTC))
    budget = Budget(CFG, now=now)
    chain = ProviderChain(
        [
            Entry("groq", Stub(error=RequestTooLargeError("groq: HTTP 413")), "m"),
            Entry("gemini", Stub("ok"), "g"),
        ],
        budget,
    )
    assert collect(chain) == "ok"  # a 413 fails over at once
    assert budget.used("groq", "m") == 1 and budget.used("gemini", "g") == 1


def test_failover_happens_only_before_the_first_chunk() -> None:
    _, now = clock(datetime(2026, 12, 10, 12, 0, tzinfo=UTC))
    budget = Budget(CFG, now=now)
    cut = Stub(error=RateLimitedError("groq: 429 mid-stream"), after=1)
    backup = Stub("gemini")
    chain = ProviderChain(
        [Entry("groq", cut, "m"), Entry("gemini", backup, "g")], budget
    )
    with pytest.raises(RateLimitedError):
        collect(chain)
    assert backup.calls == 0  # the user already heard "part ": no restart


def test_all_skipped_is_exhausted_with_the_time_to_the_next_reset() -> None:
    _, now = clock(datetime(2026, 12, 10, 23, 0, tzinfo=UTC))
    budget = Budget(CFG, now=now)
    used_up(budget, "groq", "m", 9)
    used_up(budget, "gemini", "g", 9)
    first, second = Stub(), Stub()
    chain = ProviderChain(
        [Entry("groq", first, "m"), Entry("gemini", second, "g")], budget
    )
    with pytest.raises(ProvidersExhaustedError) as caught:
        collect(chain)
    assert [a.error for a in caught.value.attempts] == ["Skipped", "Skipped"]
    assert caught.value.retry_in_s == 3600
    assert first.calls == second.calls == 0  # nothing was sent


# --- persisted through the one writer ----------------------------------------


def test_counts_are_written_and_read_back_after_a_restart(tmp_path) -> None:
    path = tmp_path / "v.db"
    _, now = clock(datetime(2026, 12, 10, 12, 0, tzinfo=UTC))
    db = DbWriter(open_db(str(path)), 2.0)
    budget = Budget(CFG, db, now=now)
    used_up(budget, "groq", "m", 3)
    budget.count("gemini", "g")
    db.close()  # finishes the queued upserts

    rows = load_rows(path, {"2026-12-10"})
    assert sorted((r["provider"], r["model"], r["requests"]) for r in rows) == [
        ("gemini", "g", 1),
        ("groq", "m", 3),
    ]
    again = Budget(CFG, rows=rows, now=now)  # the next process's start
    assert again.used("groq", "m") == 3


# --- python -m vaani.usage ---------------------------------------------------


def test_the_usage_table_is_plain_ascii_with_caps_and_counts() -> None:
    _, now = clock(datetime(2026, 12, 10, 12, 0, tzinfo=UTC))
    budget = Budget(CFG, now=now)
    used_up(budget, "groq", "m", 4)
    budget.count("cerebras", "gpt-oss-120b")
    text = table(budget, CFG)
    text.encode("ascii")  # raises if anything is not ASCII
    lines = text.splitlines()
    assert lines[0].split() == ["provider", "model", "today", "cap", "used",
                                "skips", "at", "resets", "(UTC)"]  # fmt: skip
    rows = {tuple(line.split()[:6]) for line in lines[2:]}
    assert ("groq", "m", "4", "10", "40%", "9") in rows
    assert ("cerebras", "gpt-oss-120b", "1", "-", "-", "-") in rows
    assert ("openrouter", "(all", "models)", "0", "5", "0%") in rows


# --- schema v11 --------------------------------------------------------------


def test_a_v10_file_migrates_to_v11_and_keeps_its_lectures(tmp_path) -> None:
    """On a temporary file only, never backend/data/vaani.db."""
    path = tmp_path / "v.db"
    open_db(str(path)).close()
    raw = sqlite3.connect(path)
    raw.executescript(
        V11_UNDO + "PRAGMA user_version = 10;"
        "INSERT INTO lectures (id, owner_email, title, subject, purpose, audience, "
        "expectations, report_language, scheduled_start, scheduled_end, status, "
        "created_at) VALUES ('L', 'a@b.c', 'T', 'S', 'classroom', 'A', '', 'en', "
        "'x', 'x', 'ready', 'x');"
    )
    raw.commit()
    raw.close()

    conn = open_db(str(path))
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 11
    assert conn.execute("SELECT id, transcribed_locally FROM lectures").fetchall() == [
        ("L", 0)
    ]
    assert conn.execute("SELECT COUNT(*) FROM provider_usage").fetchone()[0] == 0
    conn.close()


# --- live talk's Groq Whisper (asr/groq.py) ---------------------------------------


def live_whisper(budget: Budget, pick: bool) -> GroqRecognizer:
    client = httpx.AsyncClient(transport=httpx.MockTransport(ok()))
    return GroqRecognizer(
        groq_cfg(pick=pick), 16000, SecretStr(KEY), RequestCap(10), client,
        budget=budget,
    )  # fmt: skip


@pytest.mark.parametrize(("pick", "per_turn"), [(False, 1), (True, 2)])
def test_live_whisper_counts_every_request_it_sends(pick, per_turn) -> None:
    _, now = clock(datetime(2026, 12, 10, 12, 0, tzinfo=UTC))
    budget = Budget(
        CFG.model_copy(update={"caps": {"groq:whisper-large-v3": 10}}), now=now
    )
    rec = live_whisper(budget, pick)
    asyncio.run(rec.transcribe(PCM, asyncio.Event()))
    assert budget.used("groq", "whisper-large-v3") == per_turn  # Observe's counter


def test_live_whisper_never_skips_so_talk_keeps_the_last_10_percent() -> None:
    _, now = clock(datetime(2026, 12, 10, 12, 0, tzinfo=UTC))
    budget = Budget(
        CFG.model_copy(update={"caps": {"groq:whisper-large-v3": 10}}), now=now
    )
    used_up(budget, "groq", "whisper-large-v3", 9)  # Observe would skip now
    assert budget.skip_reason("groq", "whisper-large-v3") is not None
    text = asyncio.run(live_whisper(budget, False).transcribe(PCM, asyncio.Event()))
    assert text is not None and text.text  # talk still transcribed
    assert budget.used("groq", "whisper-large-v3") == 10


def test_build_recognizer_hands_the_budget_to_live_groq() -> None:
    budget = Budget(CFG)
    rec = build_recognizer(groq_cfg(), 16000, SecretStr(KEY), budget)
    assert rec._budget is budget
