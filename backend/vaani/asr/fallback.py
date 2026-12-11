"""Observe's speech-to-text chain: Groq's hosted Whisper, then faster-whisper
on this machine.

[chains].observe_stt (default "groq:whisper-large-v3,local") lists the
recognisers a lecture chunk is offered to, in order. For each entry:
  * skipped if the daily budget says so (providers/budget.py: near its cap);
  * otherwise counted and tried. ANY AsrError (a 429, a timeout, the
    per-process cap, Groq unreachable) moves on to the next entry.
The chunk's segments come from the first entry that answers. Those from
"local" are marked `local` (asr/base.Segment), and the lecture worker sets
the lecture's transcribed_locally flag from them (lectures/transcribe.py).
When every entry fails, the AsrError goes to the worker, whose one retry
and 'failed' chunk are unchanged.

WHICH LOCAL MODEL. Where the live recogniser is already faster-whisper (a
laptop, [asr].engine = "faster-whisper"), "local" IS that model: a second
copy would double the RAM. Elsewhere (the server, engine "groq") it is
[local_stt] (model VAANI_LOCAL_STT__MODEL, "small"; CPU; int8), loaded the
first time it is needed, on a worker thread so the event loop (and so every
live conversation) never waits for the load, and then kept.

This is lecture mode only: a live talk turn never uses this chain.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import replace

from vaani.asr import _build_whisper
from vaani.asr.base import AsrError, Recognizer, Segment, Transcript
from vaani.asr.groq import GroqRecognizer
from vaani.config import Settings
from vaani.providers.budget import Budget
from vaani.providers.chains import parse, refuse_keys
from vaani.spend import RequestCap

log = logging.getLogger("vaani.asr.fallback")

# An entry's recogniser, fetched when the entry is tried (local: lazily).
Getter = Callable[[], Awaitable[Recognizer]]


class SttChain(Recognizer):
    """Lecture chunks: the first recogniser of the chain that answers."""

    def __init__(
        self, entries: list[tuple[str, str, Getter]], budget: Budget | None
    ) -> None:
        self._entries = entries  # (provider, model, getter), in chain order
        self._budget = budget

    async def transcribe(self, pcm, cancel, language=None) -> Transcript | None:
        raise AsrError("the Observe speech-to-text chain transcribes lectures only")

    async def transcribe_segments(
        self, pcm: bytes, cancel: asyncio.Event, pick_language: bool
    ) -> list[Segment] | None:
        failures: list[str] = []
        for provider, model, get in self._entries:
            budget = self._budget
            skip = budget.skip_reason(provider, model) if budget else None
            if skip is not None:
                failures.append(f"{provider}:{model} skipped ({skip[1]})")
                continue
            if budget is not None:
                # Local is counted too: `python -m vaani.usage` then shows
                # how many chunks fell back. It has no cap.
                budget.count(provider, model)
            try:
                recognizer = await get()
                found = await recognizer.transcribe_segments(pcm, cancel, pick_language)
            except AsrError as exc:
                log.warning("observe stt: %s:%s failed (%s)", provider, model, exc)
                failures.append(f"{provider}:{model}: {exc}")
                continue
            if found is None:
                return None  # cancelled: the lecture was deleted
            if provider == "local":
                found = [replace(s, local=True) for s in found]
            return found
        raise AsrError("observe stt: every recogniser failed: " + "; ".join(failures))


def build_observe_stt(
    settings: Settings, live: Recognizer, budget: Budget | None
) -> SttChain:
    """The chain [chains].observe_stt names (module doc). `live` is the
    live recogniser app.py has already built and warmed up."""
    refuse_keys(settings)  # before any model ID is logged or counted
    entries: list[tuple[str, str, Getter]] = []
    for provider, model in parse("observe_stt", settings.chains.observe_stt):
        if provider == "groq":
            key = settings.groq_api_key
            if key is None or not key.get_secret_value():
                log.info("observe stt: groq dropped, VAANI_GROQ_API_KEY is not set")
                continue
            model = model or settings.asr.groq.model
            asr = settings.asr.model_copy(deep=True)
            asr.groq.model = model
            # Lecture mode's own cap and pacing, as before this chain, so a
            # long upload never uses up the live calls' cap.
            groq = GroqRecognizer(
                asr,
                settings.audio.sample_rate,
                key,
                RequestCap(settings.lecture.groq_max_requests_per_process),
                min_interval_s=settings.lecture.groq_min_interval_s,
            )
            entries.append(("groq", model, _ready(groq)))
        elif provider == "local":
            entries.append(_local_entry(settings, live, model))
        else:
            log.warning("chain observe_stt: unknown provider %r dropped", provider)
    if not entries:
        raise ValueError(
            "[chains].observe_stt has no usable recogniser; set "
            "VAANI_CHAINS__OBSERVE_STT=local or VAANI_GROQ_API_KEY"
        )
    log.info("chain observe_stt: %s", " -> ".join(f"{p}:{m}" for p, m, _ in entries))
    return SttChain(entries, budget)


def _ready(recognizer: Recognizer) -> Getter:
    async def get() -> Recognizer:
        return recognizer

    return get


def _local_entry(
    settings: Settings, live: Recognizer, model: str | None
) -> tuple[str, str, Getter]:
    """ "local": the live faster-whisper, or a lazily loaded [local_stt]."""
    if settings.asr.engine != "groq":
        return ("local", settings.asr.whisper.model, _ready(live))
    asr = settings.asr.model_copy(deep=True)
    asr.engine = "faster-whisper"
    asr.whisper.model = model or settings.local_stt.model
    asr.whisper.device = settings.local_stt.device
    asr.whisper.compute_type = settings.local_stt.compute_type
    cfg_json = asr.model_dump_json()
    lock = asyncio.Lock()  # two chunks falling back at once load it once

    async def get() -> Recognizer:
        async with lock:
            # _build_whisper is cached: the load (seconds) happens once, on
            # a worker thread; later calls return the loaded model at once.
            return await asyncio.to_thread(
                _build_whisper, cfg_json, settings.audio.sample_rate
            )

    return ("local", asr.whisper.model, get)
