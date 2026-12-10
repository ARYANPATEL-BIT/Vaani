"""Gemini, called over its REST API with httpx, streaming via Server-Sent Events.

Request:  POST {base_url}/models/{model}:streamGenerateContent?alt=sse
          `alt=sse` asks Gemini to stream: instead of one JSON body at the end,
          the response body is a series of lines `data: {json}`, each sent as
          soon as the model has produced it.
Auth:     the API key goes in the `x-goog-api-key` HEADER, never in the URL.
          URLs are printed by httpx's own logging and appear in exception
          messages; headers are not.

Errors mid-stream: once the 200 headers are sent, Gemini can no longer
answer with an HTTP error status. If it fails later (overloaded, 503), it
sends one more event, `data: {"error": {"code": 503, ...}}`, and ends the
body. That event raises the same typed error an HTTP 503 would; ignored, the
reply would just stop early and look complete.

JSON mode: a caller that needs JSON (lecture analysis) passes `json_schema`.
The request then asks for `responseMimeType: application/json` with that
schema as `responseJsonSchema`: Gemini constrains its output to text that
parses as JSON of that shape. Talk passes nothing; its request is unchanged.

One info line per call, at its end: why the model stopped (`finishReason`:
STOP, MAX_TOKENS, SAFETY...; "none" if the stream ended without one) and the
token counts Gemini reports (prompt, output, thinking, total). Never the
reply's text.

Everything Gemini-specific (URL shape, JSON field names, role names, status
codes) stays in this file.
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Sequence
from contextlib import aclosing

import httpx
from pydantic import SecretStr

from vaani.config import GeminiSettings
from vaani.providers.base import (
    AuthenticationError,
    LLMProvider,
    Message,
    ProviderError,
    ProviderFailedError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    RateLimitedError,
    TextChunk,
)
from vaani.providers.streaming import retry_after_s, stream_lines
from vaani.spend import RequestCap

log = logging.getLogger("vaani.providers.gemini")

# Our role names -> Gemini's. "system" is not here: Gemini takes system text
# in a separate `systemInstruction` field, not as a message.
_ROLES = {"user": "user", "assistant": "model"}

# How much of Google's error message to keep in our exception text.
_MAX_DETAIL = 200


class GeminiProvider(LLMProvider):
    """Streams answers from one Gemini model.

    `client` is normally left as None and a long-lived httpx.AsyncClient is
    made here: reusing it keeps the connection (and its TLS handshake) open
    between calls, which saves latency. Tests pass a client whose transport is
    a fake, so no network is touched.
    """

    def __init__(
        self,
        settings: GeminiSettings,
        api_key: SecretStr,
        cap: RequestCap,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        # A copied-but-unfilled .env gives "" rather than None. Refuse it here,
        # before any request is counted or sent.
        if not api_key.get_secret_value():
            raise AuthenticationError("gemini: API key is empty")
        self._settings = settings
        # Kept as SecretStr: printing or logging it shows '**********'.
        self._api_key = api_key
        self._cap = cap
        self._client = client or httpx.AsyncClient()
        self._url = f"{settings.base_url}/models/{settings.model}:streamGenerateContent"
        # One number for every step: connect, write, wait for a byte, pool.
        self._timeout = httpx.Timeout(settings.timeout_s)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def stream(
        self,
        messages: Sequence[Message],
        cancel: asyncio.Event,
        json_schema: dict | None = None,
    ) -> AsyncIterator[TextChunk]:
        # Already cancelled: send nothing and count nothing.
        if cancel.is_set():
            return
        # Spend check BEFORE dispatch. Raises SpendCapExceededError if used up.
        self._cap.check_and_count()

        request = self._client.build_request(
            "POST",
            self._url,
            params={"alt": "sse"},
            headers={"x-goog-api-key": self._api_key.get_secret_value()},
            json=_request_body(messages, self._settings.thinking_level, json_schema),
            timeout=self._timeout,
        )
        # Why the model stopped and what it cost: both come in the last
        # event(s). Local to this call: one provider serves many at once.
        finish: str | None = None
        usage: dict = {}
        try:
            # aclosing: if OUR caller stops early, the inner line stream is
            # closed right away too (closing the connection), not whenever
            # Python gets round to garbage-collecting it.
            async with aclosing(
                stream_lines(
                    self._client,
                    request,
                    cancel,
                    self._error_for,
                    "gemini",
                    self._settings.timeout_s,
                )
            ) as lines:
                async for line in lines:
                    payload = self._event(line)
                    if payload is None:
                        continue
                    candidate = (payload.get("candidates") or [{}])[0]
                    finish = candidate.get("finishReason") or finish
                    usage = payload.get("usageMetadata") or usage
                    for chunk in _chunks(candidate, payload.get("modelVersion")):
                        yield chunk
        finally:
            # On every ending: complete, cancelled, failed, or closed early by
            # the caller. No await here, so it also runs on a closed generator.
            log.info(
                "gemini call: finish %s, tokens prompt %s, output %s, thinking %s, "
                "total %s, json mode %s",
                finish or "none",
                usage.get("promptTokenCount", "-"),
                usage.get("candidatesTokenCount", "-"),
                usage.get("thoughtsTokenCount", "-"),
                usage.get("totalTokenCount", "-"),
                "on" if json_schema else "off",
            )

    def _event(self, line: str) -> dict | None:
        """One SSE line as its JSON payload, or None for a line with none.

        Gemini sends one `data: {json}` line per event, separated by blank
        lines. Blank lines and anything that is not `data:` carry nothing.
        Raises on an error event or a blocked prompt.
        """
        if not line.startswith("data:"):
            return None
        try:
            payload = json.loads(line[len("data:") :])
        except json.JSONDecodeError as exc:
            raise ProviderFailedError("gemini: malformed stream event") from exc

        error = payload.get("error")
        if error:
            # A failure after the 200 headers (module doc): the same typed
            # error the HTTP status would have given, so the chain and every
            # caller treat a mid-stream 503 exactly like an up-front one.
            status = error.get("code")
            detail = self._redact(_detail_of(error))
            raise self._typed(
                status, f"gemini: stream error {status} {detail}".rstrip()
            )

        block = payload.get("promptFeedback", {}).get("blockReason")
        if block:
            # Nothing will be said. Surfacing it beats silently yielding nothing.
            raise ProviderFailedError(f"gemini: prompt blocked ({block})")
        return payload

    def _error_for(self, response: httpx.Response) -> ProviderError:
        """Map an HTTP error response to one of our typed errors."""
        status = response.status_code
        detail = self._redact(_error_detail(response))
        error = self._typed(status, f"gemini: HTTP {status} {detail}".rstrip())
        if isinstance(error, RateLimitedError):
            error.retry_after_s = retry_after_s(response)
        return error

    def _typed(self, status: int | None, message: str) -> ProviderError:
        """The typed error for a status code, from an HTTP response or from
        an error event mid-stream (the chain fails over on the first three)."""
        log.warning("%s", message)
        if status == 429:
            return RateLimitedError(message)
        if status in (401, 403):
            return AuthenticationError(message)
        if status == 504:
            return ProviderTimeoutError(message)
        if status in (500, 502, 503):
            return ProviderUnavailableError(message)  # their side is broken
        # 402 (credits depleted), 400, 404 (bad model ID): our side is wrong.
        return ProviderFailedError(message)

    def _redact(self, text: str) -> str:
        """Belt and braces: if Google ever echoes the key back, blank it out."""
        return text.replace(self._api_key.get_secret_value(), "[redacted]")


def _chunks(candidate: dict, model: str | None) -> list[TextChunk]:
    """The answer's text parts of one event's candidate."""
    parts = candidate.get("content", {}).get("parts", [])
    # `thought` parts are the model's reasoning, not its answer: never speak
    # them. (With default settings Gemini does not send them at all.)
    return [
        TextChunk(text=part["text"], model=model)
        for part in parts
        if part.get("text") and not part.get("thought")
    ]


def _request_body(
    messages: Sequence[Message], thinking_level: str, json_schema: dict | None
) -> dict:
    """Build Gemini's JSON body from our provider-neutral messages."""
    system = [m.content for m in messages if m.role == "system"]
    config: dict = {"thinkingConfig": {"thinkingLevel": thinking_level}}
    if json_schema is not None:
        # JSON mode (module doc). The schema is plain JSON Schema, written
        # out by hand next to the pydantic shape it describes.
        config["responseMimeType"] = "application/json"
        config["responseJsonSchema"] = json_schema
    body: dict = {
        "contents": [
            {"role": _ROLES[m.role], "parts": [{"text": m.content}]}
            for m in messages
            if m.role != "system"
        ],
        "generationConfig": config,
    }
    if system:
        body["systemInstruction"] = {"parts": [{"text": "\n\n".join(system)}]}
    return body


def _error_detail(response: httpx.Response) -> str:
    """Google's `error.status` and a trimmed `error.message`, if present."""
    try:
        error = response.json().get("error", {})
    except (json.JSONDecodeError, AttributeError):
        return ""
    return _detail_of(error)


def _detail_of(error: dict) -> str:
    """`status: message` of one Google error object, the message trimmed."""
    status = error.get("status", "")
    message = str(error.get("message", ""))[:_MAX_DETAIL]
    return f"{status}: {message}" if message else status
