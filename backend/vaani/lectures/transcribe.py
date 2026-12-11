"""The lecture worker: transcribes queued chunks in the background, then
starts the analysis once a finished lecture has no chunk left waiting.

A QUEUE decouples "audio arrived" from "audio transcribed". The upload or
chunk route only stores the audio, adds a 'queued' row and puts (lecture,
seq) on an asyncio.Queue; it answers 202 at once. A fixed number of
consumer tasks ([lecture].max_concurrent_chunks, 1 by default) take items
off the queue one at a time. However many chunks arrive, at most that many
are transcribed at once, so a 2-hour upload cannot crowd out live calls.

The slow parts never run on the event loop: decoding is asyncio.to_thread
(a worker thread), and the recogniser's transcribe_segments runs its own
thread (faster-whisper) or awaits a socket (Groq).

Per chunk: decode -> transcribe_segments -> Silero VAD over the chunk
(speech.py: where speech really is) -> drop the segments with too little
speech under them (hallucinations) and trim the rest to their speech ->
shift times by the chunk's offset -> loudness and the delivery numbers per
segment (delivery.py: pace, loudness spread, pitch spread) -> store
segments, speech runs and 'done' in one transaction -> delete the audio
(keep_audio = false). Everything measured from the audio is measured here,
because the audio is gone afterwards. Any failure gets ONE
retry after retry_delay_s; a second failure marks the chunk 'failed', and
the report shows its stretch as not transcribed.

Restart safety: the queue lives in memory, but the 'queued' rows live in
the database, so start() puts every still-queued chunk back on the queue,
and restarts any analysis a crash interrupted.

Cancellation: each lecture has a token (asyncio.Event). Deleting a lecture
sets it, which stops that lecture's transcription or analysis at the next
point it can stop. stop() (server shutdown) cancels the tasks instead; a
chunk interrupted that way is still 'queued', keeps its audio, and is redone
at the next start.
"""

import asyncio
import logging
import shutil
from pathlib import Path
from time import perf_counter

import numpy as np
import onnxruntime as ort

from vaani import vad
from vaani.asr.base import Recognizer
from vaani.config import LectureSettings
from vaani.lectures import audio, delivery, speech
from vaani.lectures.analyze import Analyzer
from vaani.lectures.completion import CompletionWait
from vaani.lectures.store import SEGMENTS_PER_CHUNK, LectureStore

log = logging.getLogger("vaani.lectures.transcribe")


class LectureWorker:
    def __init__(
        self,
        store: LectureStore,
        cfg: LectureSettings,
        audio_root: Path,
        recognizer: Recognizer | None,
        analyzer: Analyzer,
        vad_model: ort.InferenceSession,
        vad_threshold: float,
    ) -> None:
        self._store = store
        self._cfg = cfg
        self._root = audio_root
        self._recognizer = recognizer  # None: [asr].enabled is false
        # Silero, the same session that cuts uploads ([vad] model, threshold).
        self._vad = vad_model
        self._vad_threshold = vad_threshold
        self._analyzer = analyzer
        self._queue: asyncio.Queue[tuple[str, int]] = asyncio.Queue()
        self._consumers: list[asyncio.Task] = []
        self._analyses: dict[str, asyncio.Task] = {}  # lecture id -> its analysis
        self._tokens: dict[str, asyncio.Event] = {}  # lecture id -> cancel token
        self._locks: dict[str, asyncio.Lock] = {}  # lecture id -> its routes' lock
        # The wait for "which topics did you complete?" (completion.py).
        self.completion = CompletionWait(store, cfg, self.maybe_analyse, self.token)

    # --- files ----------------------------------------------------------------

    def lecture_dir(self, lecture_id: str) -> Path:
        return self._root / lecture_id

    def chunk_path(self, lecture_id: str, seq: int) -> Path:
        # One name whatever the format: FFmpeg reads the format from the bytes.
        return self.lecture_dir(lecture_id) / f"{seq}.audio"

    # --- lifecycle --------------------------------------------------------------

    async def start(self) -> None:
        """Start the consumers; re-queue what a restart left behind."""
        for i in range(self._cfg.max_concurrent_chunks):
            self._consumers.append(
                asyncio.create_task(self._consume(), name=f"lecture-worker-{i}")
            )
        waiting = await self._store.queued_chunks()
        for row in waiting:
            self.enqueue(row["lecture_id"], row["seq"])
        # A lecture left 'processing' with nothing queued was interrupted
        # mid-analysis: run it again (maybe_analyse skips those still waiting
        # for chunks or for the completion answer, whose timer restarts).
        processing = await self._store.processing_lectures()
        await self.completion.resume(processing)
        for lecture_id in processing:
            await self.maybe_analyse(lecture_id)
        if waiting:
            log.info("lecture worker: re-queued %d chunks", len(waiting))

    async def stop(self) -> None:
        """Server shutdown: stop every consumer and analysis, and wait.

        Task cancellation, NOT the lecture tokens: a token means "deleted",
        and the worker removes a deleted lecture's audio. A chunk stopped by
        shutdown must keep its audio, to be redone at the next start.
        """
        tasks = [*self._consumers, *self._analyses.values(), *self.completion.tasks()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def token(self, lecture_id: str) -> asyncio.Event:
        return self._tokens.setdefault(lecture_id, asyncio.Event())

    def lock(self, lecture_id: str) -> asyncio.Lock:
        """Serialises the audio routes of ONE lecture (api.py); other
        lectures' chunks never wait behind a long upload."""
        return self._locks.setdefault(lecture_id, asyncio.Lock())

    def cancel(self, lecture_id: str) -> None:
        """Delete: stop this lecture's work at the next safe point."""
        self.token(lecture_id).set()

    def enqueue(self, lecture_id: str, seq: int) -> None:
        self._queue.put_nowait((lecture_id, seq))  # unbounded: never waits

    # --- analysis trigger -------------------------------------------------------

    async def maybe_analyse(self, lecture_id: str) -> None:
        """Start the analysis if the lecture is finished and settled.

        Called after `finish`, after every chunk settles, and when the
        completion answer is in (or skipped, or timed out). The check and
        the start have no `await` between the dict lookup and the insert,
        so two callers on the one event loop cannot both start it.
        """
        lecture = await self._store.lecture(lecture_id)
        if lecture is None or lecture["status"] != "processing":
            return
        if lecture["completion"] == "waiting":
            return  # no answer yet: completion.py's timer ends the wait
        chunks = await self._store.chunks(lecture_id)
        if any(c["status"] == "queued" for c in chunks):
            return
        if lecture_id in self._analyses:
            return
        task = asyncio.create_task(
            self._analyzer.run(lecture_id, self.token(lecture_id))
        )
        self._analyses[lecture_id] = task
        task.add_done_callback(lambda _: self._analyses.pop(lecture_id, None))

    # --- transcription ----------------------------------------------------------

    async def _consume(self) -> None:
        while True:
            lecture_id, seq = await self._queue.get()
            try:
                await self._transcribe(lecture_id, seq)
                await self.maybe_analyse(lecture_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                # A bug, not a bad chunk (those are handled inside): log it
                # and keep the worker alive for the next chunk.
                log.exception("lecture %s chunk %d: worker error", lecture_id, seq)

    async def _transcribe(self, lecture_id: str, seq: int) -> None:
        chunk = await self._store.chunk(lecture_id, seq)
        if chunk is None or chunk["status"] != "queued":
            return  # deleted, or already done (queued twice by a restart)
        token = self.token(lecture_id)
        error = ""
        for attempt in (1, 2):  # one try, one retry
            try:
                if not token.is_set() and await self._attempt(lecture_id, chunk, token):
                    break
                # Cancelled: the lecture was deleted. The delete route removed
                # its folder, but on Windows a file this worker still had open
                # survives that, so remove it again now that it is closed.
                self.remove_audio(lecture_id)
                return
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
                log.warning(
                    "lecture %s chunk %d attempt %d failed: %s",
                    lecture_id,
                    seq,
                    attempt,
                    error,
                )
                if attempt == 1:
                    await asyncio.sleep(self._cfg.retry_delay_s)
        else:
            # Both attempts raised (the loop never hit `break`).
            await self._store.fail_chunk(lecture_id, seq, error)
        if not self._cfg.keep_audio:
            self.chunk_path(lecture_id, seq).unlink(missing_ok=True)

    async def _attempt(
        self, lecture_id: str, chunk: dict, token: asyncio.Event
    ) -> bool:
        """Decode, transcribe and store one chunk. False if cancelled."""
        if self._recognizer is None:
            raise RuntimeError("speech recognition is off ([asr].enabled = false)")
        seq, offset = chunk["seq"], chunk["offset_ms"]
        started = perf_counter()
        pcm = await asyncio.to_thread(
            audio.decode_pcm, self.chunk_path(lecture_id, seq)
        )
        decoded = perf_counter()
        found = await self._recognizer.transcribe_segments(
            pcm, token, self._cfg.pick_language
        )
        if found is None:
            return False
        transcribed = perf_counter()
        duration_ms = len(pcm) // 2 * 1000 // audio.SAMPLE_RATE  # 2 bytes a sample
        # Silero over the whole chunk, on a worker thread like decoding: about
        # 0.85 s of CPU for 30 s of audio (learning doc 37), and not on the
        # conversation path. It runs to the end once started; a delete that
        # comes meanwhile is honoured by finish_chunk, which writes nothing
        # for a chunk that no longer exists.
        probabilities = await asyncio.to_thread(
            vad.speech_probabilities, self._vad, np.frombuffer(pcm, dtype="<i2")
        )
        heard = speech.runs(probabilities, self._vad_threshold)
        checked = perf_counter()
        kept = []  # (segment, (start_ms, end_ms) trimmed to its speech)
        for s in found:
            # Whisper's end times can run past the end of the audio it was
            # given (seen: 31.9 s in a 30 s chunk). Clamped, or that stretch
            # would be counted twice: here and in the next chunk.
            start = min(s.start_ms, duration_ms)
            end = min(max(s.end_ms, start), duration_ms)
            span = speech.keep(start, end, heard, self._cfg.min_speech_fraction)
            if span is not None:  # None: no speech under it, a hallucination
                kept.append((s, span))
        spans = [(start, end, s.text) for s, (start, end) in kept]
        # The pitch tracker is numpy work (tens of ms a chunk): a worker
        # thread, like decoding, so the event loop never waits on it.
        features = await asyncio.to_thread(
            delivery.segment_features, pcm, spans, self._cfg
        )
        rows = [
            {
                "id": seq * SEGMENTS_PER_CHUNK + i,
                "start_ms": offset + start,
                "end_ms": offset + end,
                "text": s.text,
                "language": s.language,
                "loudness_db": audio.loudness_db(pcm, start, end),
                **feature,
            }
            for i, ((s, (start, end)), feature) in enumerate(
                zip(kept, features, strict=True)
            )
        ]
        # Observe's speech-to-text chain fell back to this machine's
        # faster-whisper (asr/fallback.py): the lecture says so.
        local = any(s.local for s in found)
        await self._store.finish_chunk(
            lecture_id,
            seq,
            duration_ms,
            rows,
            [[offset + a, offset + b] for a, b in heard],  # absolute, like rows
            local,
        )
        log.info(
            "lecture %s chunk %d: %d segments (%d dropped, no speech under "
            "them)%s, decode %.0f ms, asr %.0f ms, vad %.0f ms, delivery %.0f ms",
            lecture_id,
            seq,
            len(rows),
            len(found) - len(kept),
            ", transcribed locally" if local else "",
            (decoded - started) * 1000,
            (transcribed - decoded) * 1000,
            (checked - transcribed) * 1000,
            (perf_counter() - checked) * 1000,
        )
        return True

    def remove_audio(self, lecture_id: str) -> None:
        """Delete every file this lecture still has on disk."""
        shutil.rmtree(self.lecture_dir(lecture_id), ignore_errors=True)
