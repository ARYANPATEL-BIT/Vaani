"""Any vendor that copies OpenAI's chat API: Cerebras and OpenRouter today.

Request:  POST {base_url}/chat/completions with "stream": true, the key in
          the `Authorization: Bearer <key>` HEADER (never the URL), the
          model in the body. The same shape groq.py sends; Groq keeps its
          own file for its reasoning fields and its 404 hint.
Stream:   lines `data: {json}` with the text in `choices[0].delta.content`,
          ended by `data: [DONE]`. OpenRouter also sends comment lines
          (": OPENROUTER PROCESSING") while it waits; they carry no data and
          are skipped.

JSON mode: a job that wants JSON passes `json_schema`; it is sent as
`response_format: {type: json_schema, ...}`. The caller still validates the
reply (lectures/model.py), as for Gemini.

OpenRouter model fallback: `models` is a list. The first is sent as
"model"; when there is more than one, the whole list also goes as "models",
and OpenRouter tries them in order INSIDE this one request
(https://openrouter.ai/docs/guides/routing/model-fallbacks). To our chain it
is still one entry: if the whole request fails, the chain moves on. The
model that actually answered (the "model" field of the stream) is logged
once per call, by name only.

Everything vendor-shaped stays in this file and is configuration
([cerebras], [openrouter] in config.toml): no vendor SDK.
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Sequence
from contextlib import aclosing

import httpx
from pydantic import SecretStr

from vaani.providers.base import (
    AuthenticationError,
    LLMProvider,
    Message,
    ProviderError,
    ProviderFailedError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    RateLimitedError,
    RequestTooLargeError,
    TextChunk,
)
from vaani.providers.streaming import retry_after_s, stream_lines
from vaani.spend import RequestCap

log = logging.getLogger("vaani.providers.openai_compat")

_MAX_DETAIL = 200  # how much of the vendor's error message we keep
_UNAVAILABLE = (500, 502, 503, 529)  # their side is broken or full


class OpenAICompatProvider(LLMProvider):
    """Streams answers from one OpenAI-compatible vendor."""

    def __init__(
        self,
        name: str,  # "cerebras", "openrouter": for logs and error messages
        base_url: str,
        api_key: SecretStr,
        models: list[str],  # first = asked for; the rest: OpenRouter's fallbacks
        timeout_s: float,
        cap: RequestCap,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key.get_secret_value() or not models:
            raise AuthenticationError(f"{name}: API key or model is empty")
        self._name = name
        self._api_key = api_key  # SecretStr: prints as '**********'
        self._models = models
        self._timeout_s = timeout_s
        self._cap = cap
        self._client = client or httpx.AsyncClient()
        self._url = f"{base_url}/chat/completions"

    async def aclose(self) -> None:
        await self._client.aclose()

    async def stream(
        self,
        messages: Sequence[Message],
        cancel: asyncio.Event,
        json_schema: dict | None = None,
    ) -> AsyncIterator[TextChunk]:
        if cancel.is_set():
            return
        self._cap.check_and_count()  # the process cap, before dispatch
        request = self._client.build_request(
            "POST",
            self._url,
            headers={"Authorization": f"Bearer {self._api_key.get_secret_value()}"},
            json=request_body(messages, self._models, json_schema),
            timeout=httpx.Timeout(self._timeout_s),
        )
        answered_by: str | None = None  # the model the vendor says answered
        try:
            async with aclosing(
                stream_lines(
                    self._client,
                    request,
                    cancel,
                    self._error_for,
                    self._name,
                    self._timeout_s,
                )
            ) as lines:
                async for line in lines:
                    chunk = self._parse_line(line)
                    if chunk is not None:
                        answered_by = chunk.model or answered_by
                        yield chunk
        finally:
            # Names only, never text. No await, so it runs on every ending.
            if answered_by is not None:
                log.info("%s answered with model %s", self._name, answered_by)

    def _parse_line(self, line: str) -> TextChunk | None:
        """One SSE line as a text chunk, or None for a line without text."""
        if not line.startswith("data:"):
            return None  # blank separators and ": comment" keep-alives
        data = line[len("data:") :].strip()
        if data == "[DONE]":
            return None
        try:
            payload = json.loads(data)
        except json.JSONDecodeError as exc:
            raise ProviderFailedError(f"{self._name}: malformed stream event") from exc
        if "error" in payload:
            # A failure reported inside a 200 stream.
            detail = self._redact(_describe(payload))
            raise ProviderFailedError(f"{self._name}: stream error ({detail})")
        choices = payload.get("choices") or [{}]
        # `delta.reasoning` (gpt-oss thinking) is never spoken, as in groq.py.
        text = choices[0].get("delta", {}).get("content")
        return TextChunk(text=text, model=payload.get("model")) if text else None

    def _error_for(self, response: httpx.Response) -> ProviderError:
        """Map an HTTP error response to one of our typed errors."""
        status = response.status_code
        detail = self._redact(_error_detail(response))
        message = f"{self._name}: HTTP {status} {detail}".rstrip()
        log.warning("%s", message)
        if status == 429:
            return RateLimitedError(message, retry_after_s(response))
        if status == 413:
            return RequestTooLargeError(message)
        if status in (401, 403):
            return AuthenticationError(message)
        if status in (408, 504):
            return ProviderTimeoutError(message)
        if status in _UNAVAILABLE:
            return ProviderUnavailableError(message)
        # 400, 402 (no credits), 404 (unknown model): our side is wrong.
        return ProviderFailedError(message)

    def _redact(self, text: str) -> str:
        return text.replace(self._api_key.get_secret_value(), "[redacted]")


def request_body(
    messages: Sequence[Message], models: list[str], json_schema: dict | None
) -> dict:
    """The OpenAI-style body. Our role names are OpenAI's, so no mapping."""
    body: dict = {
        "model": models[0],
        "messages": [{"role": m.role, "content": m.content} for m in messages],
        "stream": True,
    }
    if len(models) > 1:
        # OpenRouter's fallback list (module doc). Never sent for one model,
        # so a vendor without this field (Cerebras) never sees it.
        body["models"] = list(models)
    if json_schema is not None:
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "reply", "schema": json_schema},
        }
    return body


def _describe(payload: dict) -> str:
    """The vendor's error code and a trimmed message, if present."""
    error = payload.get("error") or {}
    if not isinstance(error, dict):
        return ""
    code = str(error.get("code", "") or error.get("type", ""))
    message = str(error.get("message", ""))[:_MAX_DETAIL]
    return f"{code}: {message}" if message else code


def _error_detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except (json.JSONDecodeError, AttributeError):
        return ""
    return _describe(payload) if isinstance(payload, dict) else ""
