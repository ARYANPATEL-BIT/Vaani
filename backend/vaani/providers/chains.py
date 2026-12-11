"""The server's per-job provider chains, built once at startup from [chains].

Each job (talk, judge, planner, scoring, observe_analysis) gets its own
ProviderChain (chain.py), built from its string in config.toml's [chains],
or from VAANI_CHAINS__<JOB> when that is set. The format:

    "groq:openai/gpt-oss-20b,gemini:gemini-3.5-flash-lite,openrouter"

Entries are split on ","; each entry on its FIRST ":" only, because model
IDs can contain ":" themselves (OpenRouter's "...:free"). A bare "provider"
uses that provider's configured model. observe_stt has the same format and
its own builder (asr/fallback.py).

AT STARTUP, never later, and first of all (`refuse_keys`): if any model
value or chain entry starts like an API key ([chains].secret_prefixes: gsk_,
sk-, csk-, AIza...), the server refuses to start, naming the variable and
never the value. A model ID is logged, stored in provider_usage and sent in
the request body, so a key pasted into the wrong variable would leak three
ways. Then:
  * a provider without its key (or OpenRouter without a model) is disabled:
    one info line names it, and its entries are dropped from every chain;
  * an unknown provider, or a malformed entry (": x", "groq:"), is dropped
    with one warning;
  * a chain left with no entry stops the server starting (ValueError).

All chains share ONE RequestCap (the per-process spend cap) and ONE Budget
(the daily counts), and each provider ONE httpx client, so its connections
are reused whichever job calls it.
"""

import logging
from collections.abc import Callable

import httpx

from vaani.config import Settings
from vaani.providers.base import LLMProvider
from vaani.providers.budget import Budget
from vaani.providers.chain import Entry, ProviderChain
from vaani.providers.gemini import GeminiProvider
from vaani.providers.groq import GroqProvider
from vaani.providers.openai_compat import OpenAICompatProvider
from vaani.spend import RequestCap

log = logging.getLogger("vaani.providers.chains")

LLM_JOBS = ("talk", "judge", "planner", "scoring", "observe_analysis")
# These wait out a busy provider and use [lecture].analysis_timeout_s.
ANALYSIS_JOBS = ("planner", "scoring", "observe_analysis")

# provider name -> function(model, timeout_s) that builds its LLMProvider.
Factory = Callable[[str, float], LLMProvider]


def parse(job: str, text: str) -> list[tuple[str, str | None]]:
    """A chain string as (provider, model or None) pairs; malformed entries
    are dropped with a warning (module doc)."""
    entries: list[tuple[str, str | None]] = []
    for raw in text.split(","):
        piece = raw.strip()
        if not piece:
            continue  # "a,,b" or a trailing comma: nothing to drop
        provider, colon, model = piece.partition(":")
        provider, model = provider.strip(), model.strip()
        if not provider or (colon and not model):
            log.warning("chain %s: malformed entry %r dropped", job, piece)
            continue
        entries.append((provider, model or None))
    return entries


def split_models(text: str) -> list[str]:
    """VAANI_OPENROUTER__MODEL: one ID, or several comma-separated."""
    return [m.strip() for m in text.split(",") if m.strip()]


def refuse_keys(settings: Settings) -> None:
    """Raise ValueError naming every variable whose model value or chain
    entry looks like an API key (module doc). The message never holds a
    value. Called before anything logs or sends a model ID."""
    models = {
        "VAANI_LLM__GROQ__MODEL": settings.llm.groq.model,
        "VAANI_LLM__GEMINI__MODEL": settings.llm.gemini.model,
        "VAANI_CEREBRAS__MODEL": settings.cerebras.model,
        "VAANI_OPENROUTER__MODEL": settings.openrouter.model,
        "VAANI_ASR__GROQ__MODEL": settings.asr.groq.model,
        "VAANI_ASR__WHISPER__MODEL": settings.asr.whisper.model,
        "VAANI_LOCAL_STT__MODEL": settings.local_stt.model,
    }
    for job in (*LLM_JOBS, "observe_stt"):
        models[f"VAANI_CHAINS__{job.upper()}"] = getattr(settings.chains, job)
    prefixes = tuple(settings.chains.secret_prefixes)
    bad = []
    for name, value in models.items():
        # Every comma-separated piece, and both sides of its first ":".
        pieces = [p.strip() for p in value.split(",")]
        parts = [part.strip() for p in pieces for part in p.partition(":")[::2]]
        if any(part.startswith(prefixes) for part in parts):
            bad.append(name)
    if bad:
        raise ValueError(
            f"{', '.join(sorted(bad))}: holds what looks like an API key, not a "
            "model ID. Put the key in the provider's API_KEY variable and a "
            "model ID here (the value is not shown)."
        )


def build_job_chains(
    settings: Settings, cap: RequestCap, budget: Budget
) -> dict[str, ProviderChain]:
    """job name -> its chain, for every job in LLM_JOBS (module doc)."""
    refuse_keys(settings)  # before any model ID is logged or sent
    factories = _factories(settings, cap)
    chains: dict[str, ProviderChain] = {}
    for job in LLM_JOBS:
        analysis = job in ANALYSIS_JOBS
        entries: list[Entry] = []
        for provider, model in parse(job, getattr(settings.chains, job)):
            if provider not in _KNOWN:
                log.warning("chain %s: unknown provider %r dropped", job, provider)
                continue
            factory = factories.get(provider)
            if factory is None:
                continue  # disabled: _factories already said so, once
            model = model or _default_model(settings, provider)
            timeout_s = (
                settings.lecture.analysis_timeout_s
                if analysis
                else _timeout_s(settings, provider)
            )
            waits = (
                tuple(settings.lecture.analysis_overload_waits_s)
                if analysis and provider in settings.chains.overload_wait_providers
                else ()
            )
            # OpenRouter's counted model is the one asked for (the first).
            counted = split_models(model)[0] if provider == "openrouter" else model
            entries.append(Entry(provider, factory(model, timeout_s), counted, waits))
        if not entries:
            raise ValueError(
                f"[chains].{job} has no usable provider (unknown, disabled or "
                f"malformed entries); set an API key or VAANI_CHAINS__{job.upper()}"
            )
        log.info("chain %s: %s", job, " -> ".join(e.label for e in entries))
        # Only talk shows text while it streams; every other job's chain
        # holds the reply, so it can fail over mid-stream (chain.py doc).
        chains[job] = ProviderChain(
            entries, budget, mid_stream_failover=(job != "talk")
        )
    return chains


_KNOWN = ("groq", "gemini", "cerebras", "openrouter")


def _factories(settings: Settings, cap: RequestCap) -> dict[str, Factory]:
    """A builder per ENABLED provider; one info line per disabled one."""
    factories: dict[str, Factory] = {}
    llm = settings.llm
    groq_key, gemini_key = settings.groq_api_key, settings.gemini_api_key
    if groq_key and groq_key.get_secret_value():
        groq_client = httpx.AsyncClient()

        def groq(model: str, timeout_s: float) -> LLMProvider:
            cfg = llm.groq.model_copy(update={"model": model, "timeout_s": timeout_s})
            return GroqProvider(cfg, groq_key, cap, groq_client)

        factories["groq"] = groq
    else:
        log.info("provider groq disabled: VAANI_GROQ_API_KEY is not set")
    if gemini_key and gemini_key.get_secret_value():
        gemini_client = httpx.AsyncClient()

        def gemini(model: str, timeout_s: float) -> LLMProvider:
            cfg = llm.gemini.model_copy(update={"model": model, "timeout_s": timeout_s})
            return GeminiProvider(cfg, gemini_key, cap, gemini_client)

        factories["gemini"] = gemini
    else:
        log.info("provider gemini disabled: VAANI_GEMINI_API_KEY is not set")
    for name in ("cerebras", "openrouter"):
        cfg = getattr(settings, name)
        if not (cfg.api_key and cfg.api_key.get_secret_value() and cfg.model):
            log.info(
                "provider %s disabled: VAANI_%s__API_KEY or its model is not set",
                name,
                name.upper(),
            )
            continue
        factories[name] = _openai_compat(name, cfg, cap)
    return factories


def _openai_compat(name: str, cfg, cap: RequestCap) -> Factory:
    """A builder for one OpenAI-compatible vendor, sharing one client.
    A separate function so each vendor's closure keeps its own cfg."""
    client = httpx.AsyncClient()

    def build(model: str, timeout_s: float) -> LLMProvider:
        return OpenAICompatProvider(
            name, cfg.base_url, cfg.api_key, split_models(model), timeout_s, cap, client
        )

    return build


def _default_model(settings: Settings, provider: str) -> str:
    if provider in ("groq", "gemini"):
        return getattr(settings.llm, provider).model
    return getattr(settings, provider).model


def _timeout_s(settings: Settings, provider: str) -> float:
    if provider in ("groq", "gemini"):
        return getattr(settings.llm, provider).timeout_s
    return getattr(settings, provider).timeout_s
