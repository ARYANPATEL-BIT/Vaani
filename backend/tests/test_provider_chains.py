"""Per-job chains (providers/chains.py), the OpenAI-compatible provider
(providers/openai_compat.py) and the new HTTP error mappings (413,
Retry-After). Every HTTP call goes to an httpx.MockTransport: no network.
Fake keys only ("k"); no real key is read (Settings(_env_file=None)).
"""

import asyncio
import json
import logging

import httpx
import pytest
from pydantic import SecretStr

from vaani.asr.fallback import build_observe_stt
from vaani.config import Settings
from vaani.providers.base import (
    Message,
    ProviderUnavailableError,
    RateLimitedError,
    RequestTooLargeError,
)
from vaani.providers.budget import Budget
from vaani.providers.chains import build_job_chains, parse, refuse_keys
from vaani.providers.groq import GroqProvider
from vaani.providers.openai_compat import OpenAICompatProvider, request_body
from vaani.spend import RequestCap

ASK = [Message("system", "be brief"), Message("user", "hi")]


def settings(monkeypatch=None, **env) -> Settings:
    """config.toml's values, no backend/.env, plus `env` as VAANI_ vars."""
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return Settings(_env_file=None)


def labels(chain) -> list[str]:
    return [e.label for e in chain.entries]


# --- the chain strings -------------------------------------------------------


def test_parse_splits_entries_on_commas_and_models_on_the_first_colon() -> None:
    assert parse("t", " groq:openai/gpt-oss-20b , gemini:g,openrouter ") == [
        ("groq", "openai/gpt-oss-20b"),
        ("gemini", "g"),
        ("openrouter", None),
    ]
    # OpenRouter IDs can hold a ":" of their own.
    assert parse("t", "openrouter:meta/llama-3.3:free") == [
        ("openrouter", "meta/llama-3.3:free")
    ]


def test_malformed_entries_are_dropped_with_a_warning(caplog) -> None:
    with caplog.at_level(logging.WARNING, logger="vaani.providers.chains"):
        assert parse("talk", ":x, groq:, ,,gemini") == [("gemini", None)]
    warnings = [r.getMessage() for r in caplog.records]
    assert warnings == [
        "chain talk: malformed entry ':x' dropped",
        "chain talk: malformed entry 'groq:' dropped",
    ]


def test_the_committed_default_chains() -> None:
    chains = Settings(_env_file=None).chains
    assert chains.talk == (
        "groq:openai/gpt-oss-20b,gemini:gemini-3.5-flash-lite,cerebras:gpt-oss-120b"
    )
    assert chains.judge == "groq:openai/gpt-oss-20b,gemini:gemini-3.5-flash-lite"
    analysis = "gemini:gemini-3.5-flash-lite,groq:openai/gpt-oss-20b,openrouter"
    assert chains.planner == chains.scoring == chains.observe_analysis == analysis
    assert chains.observe_stt == "groq:whisper-large-v3,local"


def test_an_env_var_overrides_one_chain(monkeypatch) -> None:
    s = settings(monkeypatch, VAANI_CHAINS__JUDGE="gemini")
    assert s.chains.judge == "gemini"
    assert s.chains.talk.startswith("groq:")  # the others unchanged


# --- building the chains at startup ------------------------------------------


def build(s: Settings, **keys):
    s = s.model_copy(update=keys)
    return build_job_chains(s, RequestCap(10), Budget(s.budget))


def test_disabled_providers_are_dropped_with_one_info_line_each(caplog) -> None:
    with caplog.at_level(logging.INFO, logger="vaani.providers.chains"):
        chains = build(
            Settings(_env_file=None),
            groq_api_key=SecretStr("k"),
            gemini_api_key=SecretStr("k"),
        )
    assert labels(chains["talk"]) == [
        "groq:openai/gpt-oss-20b",
        "gemini:gemini-3.5-flash-lite",
    ]
    assert labels(chains["judge"]) == labels(chains["talk"])
    assert labels(chains["scoring"]) == [
        "gemini:gemini-3.5-flash-lite",
        "groq:openai/gpt-oss-20b",
    ]
    disabled = [r.getMessage() for r in caplog.records if "disabled" in r.getMessage()]
    assert len(disabled) == 2  # cerebras and openrouter, once each
    assert all("VAANI_" in line for line in disabled)


def test_an_unknown_provider_is_dropped_with_a_warning(monkeypatch, caplog) -> None:
    s = settings(monkeypatch, VAANI_CHAINS__TALK="foo:bar,groq")
    with caplog.at_level(logging.WARNING, logger="vaani.providers.chains"):
        chains = build(s, groq_api_key=SecretStr("k"), gemini_api_key=SecretStr("k"))
    assert labels(chains["talk"]) == ["groq:openai/gpt-oss-20b"]
    assert "chain talk: unknown provider 'foo' dropped" in caplog.messages


def test_a_chain_left_empty_stops_the_server_starting() -> None:
    with pytest.raises(ValueError, match="talk"):
        build(Settings(_env_file=None))  # no key at all


def test_only_gemini_in_analysis_jobs_waits_and_analysis_uses_its_timeout() -> None:
    chains = build(
        Settings(_env_file=None),
        groq_api_key=SecretStr("k"),
        gemini_api_key=SecretStr("k"),
    )
    gemini, groq = chains["observe_analysis"].entries
    assert gemini.overload_waits_s == (10.0, 30.0)
    assert groq.overload_waits_s == ()  # a Groq 429 moves on at once
    assert all(e.overload_waits_s == () for e in chains["talk"].entries)
    assert all(e.overload_waits_s == () for e in chains["judge"].entries)
    assert groq.llm._settings.timeout_s == 60.0  # [lecture].analysis_timeout_s
    assert chains["talk"].entries[0].llm._settings.timeout_s == 10.0


def test_only_talk_streams_through_every_other_job_holds_its_reply() -> None:
    """Talk is spoken as it streams, so it never fails over mid-stream; the
    other jobs show nothing until the end, so they do (chain.py doc)."""
    chains = build(
        Settings(_env_file=None),
        groq_api_key=SecretStr("k"),
        gemini_api_key=SecretStr("k"),
    )
    assert chains["talk"].mid_stream_failover is False
    for job in ("judge", "planner", "scoring", "observe_analysis"):
        assert chains[job].mid_stream_failover is True, job


def test_openrouter_takes_its_model_list_from_the_env(monkeypatch) -> None:
    s = settings(
        monkeypatch,
        VAANI_OPENROUTER__API_KEY="k",
        VAANI_OPENROUTER__MODEL="a/one:free, b/two ,c/three",
        VAANI_CHAINS__TALK="openrouter",
    )
    chains = build(s, groq_api_key=SecretStr("k"), gemini_api_key=SecretStr("k"))
    (entry,) = chains["talk"].entries
    assert entry.model == "a/one:free"  # what the budget counts
    assert entry.llm._models == ["a/one:free", "b/two", "c/three"]


# --- the OpenAI-compatible body ----------------------------------------------


def test_a_list_of_one_model_sends_only_model() -> None:
    body = request_body(ASK, ["gpt-oss-120b"], None)
    assert body["model"] == "gpt-oss-120b"
    assert "models" not in body  # Cerebras never sees OpenRouter's field
    assert body["messages"] == [
        {"role": "system", "content": "be brief"},
        {"role": "user", "content": "hi"},
    ]
    assert body["stream"] is True and "response_format" not in body


def test_a_list_of_three_sends_the_first_as_model_and_all_as_models() -> None:
    body = request_body(ASK, ["a", "b", "c"], {"type": "object"})
    assert body["model"] == "a"
    assert body["models"] == ["a", "b", "c"]
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "reply", "schema": {"type": "object"}},
    }


# --- the OpenAI-compatible provider over a fake transport --------------------


def provider(handler, models=("x/first", "x/second")) -> OpenAICompatProvider:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return OpenAICompatProvider(
        "openrouter",
        "https://example.test/api/v1",
        SecretStr("k"),
        list(models),
        5.0,
        RequestCap(5),
        client,
    )


def run(p) -> list:
    async def go() -> list:
        return [c async for c in p.stream(ASK, asyncio.Event())]

    return asyncio.run(go())


def sse(*events: dict) -> bytes:
    lines = [": OPENROUTER PROCESSING", ""]
    for event in events:
        lines += [f"data: {json.dumps(event)}", ""]
    return "\n".join([*lines, "data: [DONE]", ""]).encode()


def test_streams_text_and_logs_which_model_answered(caplog) -> None:
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(
            200,
            content=sse(
                {"model": "x/second", "choices": [{"delta": {"content": "Hel"}}]},
                {"model": "x/second", "choices": [{"delta": {"content": "lo"}}]},
                {"model": "x/second", "choices": [], "usage": {}},
            ),
        )

    with caplog.at_level(logging.INFO, logger="vaani.providers.openai_compat"):
        chunks = run(provider(handler))
    assert "".join(c.text for c in chunks) == "Hello"
    assert sent[0]["models"] == ["x/first", "x/second"]
    assert "openrouter answered with model x/second" in caplog.messages


@pytest.mark.parametrize(
    ("status", "headers", "error"),
    [
        (429, {"retry-after": "12"}, RateLimitedError),
        (413, {}, RequestTooLargeError),
        (503, {}, ProviderUnavailableError),
    ],
)
def test_http_errors_map_to_typed_errors(status, headers, error) -> None:
    p = provider(lambda r: httpx.Response(status, headers=headers, json={}))
    with pytest.raises(error) as caught:
        run(p)
    if status == 429:
        assert caught.value.retry_after_s == 12.0


def test_groq_413_moves_on_and_its_429_carries_retry_after() -> None:
    def groq(status, headers):
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(status, headers=headers, json={})
            )
        )
        cfg = Settings(_env_file=None).llm.groq
        return GroqProvider(cfg, SecretStr("k"), RequestCap(5), client)

    with pytest.raises(RequestTooLargeError):
        run(groq(413, {}))
    with pytest.raises(RateLimitedError) as caught:
        run(groq(429, {"retry-after": "7"}))
    assert caught.value.retry_after_s == 7.0
    with pytest.raises(RateLimitedError) as caught:
        run(groq(429, {"retry-after": "Wed, 21 Oct 2026 07:28:00 GMT"}))
    assert caught.value.retry_after_s is None  # a date: not read


# --- the startup guard: a key in a model variable ------------------------------

FAKE = "-not-a-real-key-0123456789"  # every prefix + this: shaped like a key


@pytest.mark.parametrize("prefix", ["gsk_", "sk-", "sk-or-", "csk-", "AIza"])
def test_a_key_in_a_model_variable_stops_startup_naming_only_the_variable(
    monkeypatch, prefix
) -> None:
    s = settings(monkeypatch, VAANI_OPENROUTER__API_KEY="k",
                 VAANI_OPENROUTER__MODEL="meta/a:free," + prefix + FAKE)  # fmt: skip
    with pytest.raises(ValueError) as caught:
        build(s, groq_api_key=SecretStr("k"), gemini_api_key=SecretStr("k"))
    message = str(caught.value)
    assert message.startswith("VAANI_OPENROUTER__MODEL:")
    assert FAKE not in message and prefix + FAKE not in message


@pytest.mark.parametrize(
    "chain", ["gsk_" + FAKE, "groq:gsk_" + FAKE, "groq, openrouter:AIza" + FAKE]
)
def test_a_key_in_a_chain_entry_stops_startup(monkeypatch, chain) -> None:
    s = settings(monkeypatch, VAANI_CHAINS__JUDGE=chain)
    with pytest.raises(ValueError, match="^VAANI_CHAINS__JUDGE:") as caught:
        refuse_keys(s)
    assert FAKE not in str(caught.value)


def test_every_offending_variable_is_named_and_nothing_is_logged_first(
    monkeypatch, caplog
) -> None:
    s = settings(
        monkeypatch,
        VAANI_CEREBRAS__MODEL="csk-" + FAKE,
        VAANI_CHAINS__OBSERVE_STT="groq:gsk_" + FAKE,
    )
    with caplog.at_level(logging.INFO), pytest.raises(ValueError) as caught:
        build(s, groq_api_key=SecretStr("k"), gemini_api_key=SecretStr("k"))
    assert str(caught.value).startswith(
        "VAANI_CEREBRAS__MODEL, VAANI_CHAINS__OBSERVE_STT:"
    )
    assert FAKE not in caplog.text  # refused before any chain line was logged


def test_the_observe_stt_chain_is_guarded_too(monkeypatch) -> None:
    s = settings(monkeypatch, VAANI_CHAINS__OBSERVE_STT="local:sk-" + FAKE)
    with pytest.raises(ValueError, match="VAANI_CHAINS__OBSERVE_STT"):
        build_observe_stt(s, object(), None)


def test_the_committed_config_passes_the_guard() -> None:
    refuse_keys(Settings(_env_file=None))  # no error
