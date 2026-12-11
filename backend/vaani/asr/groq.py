"""Groq's hosted Whisper behind the Recognizer interface.

For a machine with no GPU: instead of running Whisper here, each turn's audio
is uploaded to Groq, which runs it on their hardware and sends the text back.
THE USER'S AUDIO LEAVES THIS MACHINE on every turn.

Request:  POST {base_url}/audio/transcriptions, OpenAI's API shape, sent as
          multipart/form-data: the form encoding a browser uses to upload a
          file, where one body carries several named fields, here the WAV
          file plus model, language, prompt, temperature, response_format.
Auth:     the same VAANI_GROQ_API_KEY as the LLM provider, in the
          `Authorization: Bearer <key>` header, never in the URL.
Response: {"text": "...", "x_groq": {...}} for response_format=json;
          verbose_json adds "language" ("English", "Urdu"...), the language
          Groq detected when none was given.

Language pick (pick_language, fix/language-and-login): forced "hi" writes
some English speech in Devanagari letters, and auto-detect writes pure Hindi
as Urdu, in Arabic script. So TWO requests go out at once for the same audio,
one auto-detected and one forced to [asr].language, and the auto one is kept
only if Groq says it heard English. Asking one after the other would add a
whole round trip to every Hindi turn; at once, the turn waits only for the
slower of the two. Both are counted against the cap before either is sent.

Daily budget (feat/provider-chain): a live instance given the process's
Budget counts every request it sends against "groq:<model>", the same
counter Observe's speech-to-text chain checks (asr/fallback.py). Counting
is a dict update and a queued write, never awaited. Live talk never SKIPS
on the budget: only Observe stops at 90%, so talk keeps the last 10%.

No thread pool, unlike whisper.py: the work happens on Groq's side, and
waiting on a socket does not block the event loop. So cancelling is
immediate: the request is aborted and transcribe() returns at once, which is
exactly what the runner's "wait until the work has really stopped" needs.
"""

import asyncio
import io
import logging
import wave
from time import monotonic

import httpx
from pydantic import SecretStr

from vaani.asr.base import AsrCapError, AsrError, Recognizer, Segment, Transcript
from vaani.config import AsrSettings
from vaani.providers.budget import Budget
from vaani.providers.streaming import Cancelled, until_cancelled
from vaani.spend import RequestCap, SpendCapExceededError

log = logging.getLogger("vaani.asr")

# How much of Groq's error message to keep in the server log.
_MAX_DETAIL = 200


def pcm_to_wav(pcm: bytes, sample_rate: int) -> bytes:
    """Wrap raw 16-bit mono PCM in a WAV header, in memory.

    Raw PCM is just numbers; it does not say its own rate or format, so Groq
    could not decode it. A WAV file is the same numbers behind a 44-byte
    header that does say so. Groq recommends WAV for the lowest latency (no
    decompression on their side). io.BytesIO is a file that lives in RAM, so
    nothing touches the disk.
    """
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)  # bytes per sample: 16-bit
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)
    return buffer.getvalue()


class GroqRecognizer(Recognizer):
    """One HTTP client to Groq, shared by every session in the process.

    The long-lived AsyncClient keeps the connection (and its TLS handshake)
    open between turns, as the LLM providers do. `client` is for tests only.
    """

    def __init__(
        self,
        cfg: AsrSettings,
        sample_rate: int,
        api_key: SecretStr,
        cap: RequestCap,
        client: httpx.AsyncClient | None = None,
        min_interval_s: float = 0.0,
        budget: Budget | None = None,  # live instance only (module doc)
    ) -> None:
        self._cfg = cfg.groq
        self._budget = budget
        self._language = cfg.language
        self._pick = cfg.groq.pick_language
        self._prompt = cfg.initial_prompt
        self._sample_rate = sample_rate
        self._api_key = api_key  # SecretStr: prints as '**********'
        self._cap = cap
        self._client = client or httpx.AsyncClient()
        self._url = f"{cfg.groq.base_url}/audio/transcriptions"
        # The runner's own timeout (asyncio.wait, then cancel) is the one that
        # normally fires first; this is httpx's limit on each step (connect,
        # send, wait for the answer), so a stuck socket cannot outlive it.
        self._timeout_s = cfg.timeout_s
        self._timeout = httpx.Timeout(cfg.timeout_s)
        # Lecture pacing (transcribe_segments only): the earliest moment the
        # next lecture request may start. 0.0 for the live instance.
        self._min_interval_s = min_interval_s
        self._next_at = 0.0

    async def transcribe(
        self, pcm: bytes, cancel: asyncio.Event, language: str | None = None
    ) -> Transcript | None:
        if cancel.is_set():
            return None  # abandoned before we began: send nothing, pay nothing
        # A language given for this call (an interview answered in English)
        # means ONE forced request, never the two-request pick.
        pick = self._pick and language is None
        forced = language or self._language
        try:
            # Checked and counted BEFORE anything is sent: a refused request
            # costs nothing. Both pick requests together, or neither.
            # Converted to AsrError (AsrCapError) because the runner turns
            # only AsrError into ASR_FAILED; any other exception would leave
            # the turn waiting for a transcript that never comes.
            self._cap.check_and_count(2 if pick else 1)
        except SpendCapExceededError as exc:
            raise AsrCapError(f"groq stt: {exc}") from exc
        if self._budget is not None:
            # Counted, never checked: talk uses Whisper past Observe's 90%.
            self._budget.count("groq", self._cfg.model, 2 if pick else 1)

        wav = pcm_to_wav(pcm, self._sample_rate)
        work = self._pick_language(wav) if pick else self._post(wav, forced)
        try:
            # Races the request(s) against the cancel token (providers/
            # streaming.py). If the token wins, the work is cancelled, which
            # closes every socket it has open, and Cancelled is raised here.
            result = await until_cancelled(work, cancel)
        except Cancelled:
            return None  # a barge-in or timeout: not an error
        if pick:
            return result
        text, _ = result
        # Forced, so Groq's json answer has no language field: report the
        # forced one, as faster-whisper does when the language is forced.
        return Transcript(text, forced)

    async def _pick_language(self, wav: bytes) -> Transcript:
        """Both requests at once; the auto one wins only if it heard English.

        asyncio.TaskGroup runs the two side by side, and if one fails it
        cancels the other before raising: no request is left running unowned.
        Being cancelled from outside (the token) cancels both the same way.
        """
        try:
            async with asyncio.TaskGroup() as group:
                auto = group.create_task(self._post(wav, None))
                forced = group.create_task(self._post(wav, self._language))
        except ExceptionGroup as failed:
            # TaskGroup wraps the failure; the runner expects a plain AsrError.
            raise failed.exceptions[0] from None
        auto_text, detected = auto.result()
        if detected.lower() == "english":
            return Transcript(auto_text, "en", picked="en")
        forced_text, _ = forced.result()
        return Transcript(forced_text, self._language, picked=self._language)

    async def _post(self, wav: bytes, language: str | None) -> tuple[str, str]:
        """One transcription request: (text, detected language or "").

        `language` None means auto-detect, asked for as verbose_json, the
        only format whose answer names the language Groq detected.
        """
        data = {
            "model": self._cfg.model,
            "prompt": self._prompt,
            "temperature": str(self._cfg.temperature),
            "response_format": "json" if language else "verbose_json",
        }
        if language:
            data["language"] = language
        try:
            response = await self._client.post(
                self._url,
                headers={"Authorization": f"Bearer {self._api_key.get_secret_value()}"},
                # (filename, bytes, content type): the filename's extension is
                # how Groq knows the format.
                files={"file": ("turn.wav", wav, "audio/wav")},
                data=data,
                timeout=self._timeout,
            )
        except httpx.TimeoutException as exc:
            raise AsrError(f"groq stt: no response within {self._timeout_s} s") from exc
        except httpx.HTTPError as exc:
            # Connection refused, DNS failure, connection reset.
            raise AsrError(f"groq stt: unreachable ({type(exc).__name__})") from exc

        if response.status_code != 200:
            raise self._error_for(response)
        try:
            body = response.json()
            return str(body["text"]).strip(), str(body.get("language") or "")
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise AsrError("groq stt: malformed response") from exc

    # --- lecture mode (vaani/lectures/transcribe.py) -------------------------

    async def transcribe_segments(
        self, pcm: bytes, cancel: asyncio.Event, pick_language: bool
    ) -> list[Segment] | None:
        """One request per lecture chunk, forced to [asr].language.

        `pick_language` is declined: Groq's pick sends every chunk twice, and
        its limits count requests and audio seconds (lecture-mode LLD,
        section 4). verbose_json is the format whose answer carries timed
        segments.

        Pacing: requests start at least min_interval_s apart. The slot is
        reserved before the wait, with no `await` in between, so two chunks
        transcribed at once still get different slots.
        """
        if cancel.is_set():
            return None
        start_at = max(monotonic(), self._next_at)
        self._next_at = start_at + self._min_interval_s
        try:
            # Sleeps until the slot, but wakes at once if cancelled.
            await asyncio.wait_for(cancel.wait(), start_at - monotonic())
            return None  # the lecture was deleted while waiting
        except TimeoutError:
            pass  # the slot has come
        try:
            self._cap.check_and_count()  # before anything is sent
        except SpendCapExceededError as exc:
            raise AsrCapError(f"groq stt: {exc}") from exc
        try:
            body = await until_cancelled(
                self._post_verbose(pcm_to_wav(pcm, self._sample_rate)), cancel
            )
        except Cancelled:
            return None
        try:
            return [
                Segment(
                    round(float(seg["start"]) * 1000),
                    round(float(seg["end"]) * 1000),
                    str(seg["text"]).strip(),
                    self._language,
                )
                for seg in body.get("segments") or []
                if str(seg["text"]).strip()
            ]
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise AsrError("groq stt: malformed segments") from exc

    async def _post_verbose(self, wav: bytes) -> dict:
        """One verbose_json request; the parsed body. Errors as in _post."""
        data = {
            "model": self._cfg.model,
            "prompt": self._prompt,
            "temperature": str(self._cfg.temperature),
            "response_format": "verbose_json",
            "language": self._language,
        }
        try:
            response = await self._client.post(
                self._url,
                headers={"Authorization": f"Bearer {self._api_key.get_secret_value()}"},
                files={"file": ("chunk.wav", wav, "audio/wav")},
                data=data,
                timeout=self._timeout,
            )
        except httpx.TimeoutException as exc:
            raise AsrError(f"groq stt: no response within {self._timeout_s} s") from exc
        except httpx.HTTPError as exc:
            raise AsrError(f"groq stt: unreachable ({type(exc).__name__})") from exc
        if response.status_code != 200:
            raise self._error_for(response)
        try:
            return response.json()
        except ValueError as exc:
            raise AsrError("groq stt: malformed response") from exc

    def _error_for(self, response: httpx.Response) -> AsrError:
        """A short AsrError for the browser; Groq's own detail goes to the log.

        The runner sends the AsrError text to the browser ("transcription
        failed: ..."), so it holds only the status and what to do. Groq's
        message can carry account details (organisation IDs), so it is
        logged on the server only, with the key redacted.
        """
        status = response.status_code
        log.warning("groq stt: HTTP %d %s", status, self._redact(_detail(response)))
        if status == 429:
            retry = response.headers.get("retry-after")
            after = f", retry after {retry} s" if retry else ""
            return AsrError(f"groq stt: rate limited (HTTP 429){after}")
        if status in (401, 403):
            return AsrError(
                f"groq stt: API key rejected (HTTP {status}); check VAANI_GROQ_API_KEY"
            )
        if status == 404:
            # Groq retires model IDs; a retired one answers 404.
            return AsrError(f"groq stt: model {self._cfg.model!r} not found (HTTP 404)")
        return AsrError(f"groq stt: HTTP {status}")

    def _redact(self, text: str) -> str:
        return text.replace(self._api_key.get_secret_value(), "[redacted]")


def _detail(response: httpx.Response) -> str:
    """Groq's `error.message`, trimmed, or "" if the body has none."""
    try:
        error = response.json().get("error") or {}
        return str(error.get("message", ""))[:_MAX_DETAIL]
    except (ValueError, AttributeError):
        return ""
