"""The provider-neutral interface every speech recogniser implements.

Callers (vaani/asr/runner.py) depend on `Recognizer`, `Transcript` and
`AsrError` here — never on faster-whisper. Adding the intended fallback, a
hosted recogniser such as Sarvam's saaras, means writing one new class.

The shape is chosen to fit BOTH kinds of recogniser:
  * local (faster-whisper): CPU/GPU work on a worker thread, which cannot be
    interrupted mid-decode;
  * hosted (an HTTPS upload): network I/O, which can be aborted at once.
So the unit of work is one whole utterance in, one text out. Streaming
recognition is not part of the interface: Whisper cannot do it (partials are
made by calling transcribe() again on the longer buffer).
"""

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class Transcript:
    """What a recogniser heard in one piece of audio.

    `text` may be empty: silence, or speech too unclear to decode.
    `language` is what the recogniser reports, or None if it does not say.
    `picked` is "en" or "hi" when the recogniser CHOSE between the two for
    this audio (pick_language on), and None when the language was simply
    forced: a forced "hi" says nothing about what was actually spoken.
    """

    text: str
    language: str | None
    picked: str | None = None


@dataclass(frozen=True)
class Segment:
    """One timed piece of a lecture transcript (transcribe_segments).

    Times are milliseconds from the start of the audio that was passed in;
    lecture mode adds the chunk's offset to make them absolute.
    """

    start_ms: int
    end_ms: int
    text: str
    language: str  # "hi" | "en": what the decode was forced or picked to
    # True when Observe's speech-to-text chain fell back to (or is set to)
    # faster-whisper on this machine (asr/fallback.py); the lecture's
    # transcribed_locally flag is set from it.
    local: bool = False


class AsrError(Exception):
    """A transcription failed. The message never contains a secret."""


class AsrCapError(AsrError):
    """The per-process request cap is used up: nothing was sent, and no
    later request will be either until the process restarts. An AsrError, so
    every caller that handles AsrError still does; the runner can tell it
    apart (an interview ends with reason asr_cap instead of hanging)."""


class Recognizer(ABC):
    """Turns one utterance of audio into text."""

    @abstractmethod
    async def transcribe(
        self, pcm: bytes, cancel: asyncio.Event, language: str | None = None
    ) -> Transcript | None:
        """Transcribe `pcm`: 16 kHz mono 16-bit little-endian samples.

        `language` (mock interview, answer_language "en"): force this one
        language for this call, with no language pick, so it costs a single
        decode or request. None (the default, and every talk turn): the
        engine's own configured behaviour, unchanged. The runner passes it
        only when it is set, so a recogniser written without it still works
        for talk.

        `cancel` is the cancellation token. Once it is set, the implementation
        stops the underlying work as soon as it safely can and returns None
        (a cancelled transcription is not an error). It returns only when that
        work has really stopped: for an HTTP call that is at once; for local
        inference it is the next point the engine can stop at. The caller
        relies on this to know when a worker thread is free again.

        If the awaiting task itself is cancelled (session teardown), the
        implementation stops waiting at once and lets the work wind down on
        its own.

        Raises AsrError on failure.
        """

    async def transcribe_segments(
        self, pcm: bytes, cancel: asyncio.Event, pick_language: bool
    ) -> list[Segment] | None:
        """Lecture mode: transcribe `pcm` into timed segments.

        Same audio format and same cancel contract as transcribe(): None when
        cancelled, AsrError on failure. Times are relative to the start of
        `pcm`. `pick_language` is [lecture].pick_language: choose English or
        [asr].language for this chunk, whatever the live setting is (an
        engine whose pick costs extra requests may decline it). Not
        abstract, so the test stand-ins written before lecture mode still
        build; an engine without it refuses with AsrError.
        """
        raise AsrError(f"{type(self).__name__} cannot transcribe lectures")
