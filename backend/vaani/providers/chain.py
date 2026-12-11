"""ProviderChain: try providers in the configured order, failing over between them.

The rule, in one line: fail over when THEIR side is broken; surface the error
when OUR side is wrong.

- Fail over on: RateLimitedError, RequestTooLargeError, ProviderTimeoutError,
  ProviderUnavailableError. The vendor is overloaded, too small for this
  request, slow or down; another vendor may be fine.
- Do NOT fail over on: AuthenticationError, ProviderFailedError,
  SpendCapExceededError. A bad key, a bad request or an exhausted budget is
  our problem; trying the next vendor would hide it (and spend money).
- Talk (mid_stream_failover=False) only fails over BEFORE the first chunk.
  Once text has been yielded, the user may already be hearing it, so a later
  failure is raised, not restarted.
- Every other job (mid_stream_failover=True: judge, planner, scoring,
  observe_analysis; set in chains.py) shows nothing while it streams. Its
  chain HOLDS each entry's chunks and hands them over only once that entry
  has finished. A mid-stream failure then discards what was held and is
  handled exactly like one before the first chunk: overload waits, then the
  next entry. The caller never sees partial output.

Since feat/provider-chain each entry is one provider AND model, and the
chain may have a Budget (budget.py). Before an entry is tried:
- skipped if the budget says so (near its daily cap, or inside a 429's
  Retry-After); nothing is sent, and the next entry is tried at once;
- otherwise counted, then tried.
An entry may have overload waits (analysis jobs only, [chains]
overload_wait_providers): a busy error (429, 503) before the first chunk (or,
in a holding chain, at any point) waits 10 s, then 30 s, retrying the SAME
entry, before moving on.

The chain is itself an LLMProvider, so callers cannot tell it from a single
provider: same `stream(messages, cancel)`, same error types, plus
ProvidersExhaustedError when every entry was skipped or failed over.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import aclosing
from dataclasses import dataclass, replace
from time import perf_counter

import httpx
from pydantic import SecretStr

from vaani.config import Settings
from vaani.providers.base import (
    Attempt,
    AuthenticationError,
    LLMProvider,
    Message,
    ProvidersExhaustedError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    RateLimitedError,
    RequestTooLargeError,
    TextChunk,
)
from vaani.providers.budget import Budget
from vaani.providers.gemini import GeminiProvider
from vaani.providers.groq import GroqProvider
from vaani.spend import RequestCap

log = logging.getLogger("vaani.providers.chain")

# The errors that mean "their side is broken, try the next one".
_FAIL_OVER_ON = (
    RateLimitedError,
    RequestTooLargeError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
# The errors that mean "busy right now": worth an overload wait.
_BUSY = (RateLimitedError, ProviderUnavailableError)


@dataclass(frozen=True)
class Entry:
    """One step of a chain: which provider, which model, how to call it."""

    provider: str  # "groq", "gemini", "cerebras", "openrouter"
    llm: LLMProvider  # already built for `model`
    model: str = ""  # the budget's key and the logs' name
    overload_waits_s: tuple[float, ...] = ()  # analysis jobs only

    @property
    def label(self) -> str:
        return f"{self.provider}:{self.model}" if self.model else self.provider


async def wait_or_cancel(cancel: asyncio.Event, seconds: float) -> None:
    """Sleep `seconds`, waking at once if `cancel` is set."""
    try:
        await asyncio.wait_for(cancel.wait(), seconds)
    except TimeoutError:
        pass  # the wait is over


class ProviderChain(LLMProvider):
    """Streams from the first entry that manages to start answering."""

    def __init__(
        self,
        entries: Sequence[Entry],
        budget: Budget | None = None,  # None: no daily budget (tests, scripts)
        wait: Callable[[asyncio.Event, float], Awaitable[None]] = wait_or_cancel,
        mid_stream_failover: bool = False,  # True for every job but talk (module doc)
    ) -> None:
        if not entries:
            raise ValueError("ProviderChain needs at least one entry")
        self.entries = list(entries)  # read by build_analysis_llm (scripts)
        self._budget = budget
        self._wait = wait  # a fake in tests, so nothing really sleeps
        self.mid_stream_failover = mid_stream_failover

    async def aclose(self) -> None:
        for entry in self.entries:
            await entry.llm.aclose()

    async def stream(
        self,
        messages: Sequence[Message],
        cancel: asyncio.Event,
        json_schema: dict | None = None,
    ) -> AsyncIterator[TextChunk]:
        attempts: list[Attempt] = []
        for index, entry in enumerate(self.entries):
            waits = list(entry.overload_waits_s)
            while True:  # one pass per try of THIS entry (overload waits)
                # Cancelled between attempts: do not start the next one.
                if cancel.is_set():
                    return
                budget = self._budget
                skip = (
                    budget.skip_reason(entry.provider, entry.model) if budget else None
                )
                if skip is not None:
                    kind, reason = skip  # "Skipped" (daily budget) or "RetryAfter"
                    attempts.append(Attempt(entry.label, kind, reason, 0.0))
                    log.info("chain: %s skipped (%s)", entry.label, reason)
                    break  # to the next entry, without sending anything
                if budget is not None:
                    budget.count(entry.provider, entry.model)
                started_at = perf_counter()
                yielded = False
                held: list[TextChunk] = []  # a holding chain's chunks so far
                try:
                    # aclosing: if our caller stops early, the provider's
                    # stream (and its HTTP connection) is closed immediately.
                    async with aclosing(
                        entry.llm.stream(messages, cancel, json_schema)
                    ) as chunks:
                        async for chunk in chunks:
                            # Tagged with the provider that answered, for the
                            # turn's database row (turn_log.py).
                            chunk = replace(chunk, provider=entry.provider)
                            if self.mid_stream_failover:
                                held.append(chunk)  # handed over once complete
                                continue
                            yielded = True
                            yield chunk
                except _FAIL_OVER_ON as exc:
                    elapsed_ms = (perf_counter() - started_at) * 1000
                    if yielded:
                        # Talk, mid-stream: part of the answer is already out.
                        log.warning(
                            "%s failed mid-stream after %.0f ms (%s); not failing over",
                            entry.label,
                            elapsed_ms,
                            type(exc).__name__,
                        )
                        raise
                    if held:
                        # A holding chain, mid-stream: nothing was handed
                        # over, so this is like a failure before the first
                        # chunk. The partial reply is dropped, never used.
                        log.warning(
                            "%s failed mid-stream after %.0f ms (%s); "
                            "%d partial chunks discarded",
                            entry.label,
                            elapsed_ms,
                            type(exc).__name__,
                            len(held),
                        )
                    attempts.append(
                        Attempt(entry.label, type(exc).__name__, str(exc), elapsed_ms)
                    )
                    after = getattr(exc, "retry_after_s", None)
                    if budget is not None and after:
                        budget.back_off(entry.provider, entry.model, after)
                    if waits and isinstance(exc, _BUSY):
                        seconds = waits.pop(0)
                        log.warning(
                            "%s busy (%s), trying it again in %.0f s",
                            entry.label,
                            type(exc).__name__,
                            seconds,
                        )
                        await self._wait(cancel, seconds)
                        continue  # the same entry again
                    is_last = index == len(self.entries) - 1
                    log.warning(
                        "failover: %s %s after %.0f ms -> %s",
                        entry.label,
                        type(exc).__name__,
                        elapsed_ms,
                        "none left" if is_last else self.entries[index + 1].label,
                    )
                    break
                # Any other exception (auth, failed request, spend cap) is NOT
                # caught above, so it propagates straight to the caller.
                else:
                    # Finished normally OR cancelled (a cancelled provider
                    # ends quietly). Either way, we are done. A holding chain
                    # hands over its complete reply now, and nothing at all
                    # after a cancel: its caller throws a cut reply away.
                    if not cancel.is_set():
                        for chunk in held:
                            yield chunk
                    return
        retry_in_s = self._budget.seconds_to_reset() if self._budget else None
        raise ProvidersExhaustedError(attempts, retry_in_s)


def build_chain(
    settings: Settings,
    cap: RequestCap,
    clients: Mapping[str, httpx.AsyncClient] | None = None,
) -> ProviderChain:
    """SCRIPTS ONLY (ask.py, measure_llm.py, build_analysis_llm): a chain
    from [llm].provider_order, with no budget. The server builds its per-job
    chains from [chains] in chains.py.

    Fails fast (AuthenticationError) if any listed provider has no key.
    `clients` lets a caller swap in a test HTTP client for one provider by
    name (ask.py's --simulate-429 uses this).
    """
    clients = clients or {}
    entries: list[Entry] = []
    for name in settings.llm.provider_order:
        client = clients.get(name)
        if name == "gemini":
            key = _require_key(settings.gemini_api_key, name, "VAANI_GEMINI_API_KEY")
            cfg = settings.llm.gemini
            entries.append(
                Entry(name, GeminiProvider(cfg, key, cap, client), cfg.model)
            )
        elif name == "groq":
            key = _require_key(settings.groq_api_key, name, "VAANI_GROQ_API_KEY")
            cfg = settings.llm.groq
            entries.append(Entry(name, GroqProvider(cfg, key, cap, client), cfg.model))
        else:
            raise ValueError(f"unknown provider in provider_order: {name!r}")
    return ProviderChain(entries)


def _require_key(key: SecretStr | None, name: str, env_var: str) -> SecretStr:
    if key is None or not key.get_secret_value():
        raise AuthenticationError(
            f"{name}: {env_var} is not set (env or backend/.env); set it, or "
            f"remove {name!r} from [llm] provider_order in config.toml"
        )
    return key
