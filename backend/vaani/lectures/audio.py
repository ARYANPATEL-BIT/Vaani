"""Lecture audio: any recording in, 16 kHz mono PCM out, cut into chunks.

An upload is cut at PAUSES, not every fixed 30 s: a cut in the middle of a
word loses that word in both chunks (Whisper hears half of it twice), and a
cut in the middle of a sentence ("I'll tell / you tomorrow") hides it from
the analysis. Silero VAD (vaani/vad.py, the same model as live turns) finds
the pauses.

Recordings arrive compressed: webm/opus from a browser, mp3 or m4a (AAC)
from a phone, sometimes wav. Whisper needs raw samples: 16,000 numbers a
second, one channel, 16-bit. Turning one into the other is DECODING (undo
the compression) plus RESAMPLING (change the rate, e.g. 48 kHz to 16 kHz,
and mix stereo down to mono).

PyAV does both. It is Python's binding to FFmpeg, the C library nearly every
media tool uses, and it is already installed: faster-whisper depends on it to
read audio files. FFmpeg guesses the format from the bytes themselves, so a
file's name or Content-Type does not matter.

Everything here is blocking CPU work: callers run it with asyncio.to_thread.
"""

import math
import wave
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import av
import numpy as np
import onnxruntime as ort

from vaani import vad
from vaani.config import LectureSettings

SAMPLE_RATE = 16000  # what every recogniser in vaani/asr/ expects
# Loudness of pure digital silence (log of 0 is minus infinity).
SILENCE_DB = -120.0
# Silero starts each search from an empty memory, and its first answers can
# read speech as silence. So it first hears the second of audio before the
# search, and those answers are thrown away.
WARM_UP_SAMPLES = SAMPLE_RATE


class BadAudioError(Exception):
    """The bytes are not audio FFmpeg can decode, or hold no samples."""


class TooLongError(Exception):
    """The recording is longer than [lecture].max_lecture_minutes."""


@dataclass(frozen=True)
class ChunkFile:
    """One piece of a split upload, written to disk as a WAV file."""

    seq: int
    offset_ms: int
    duration_ms: int


def _blocks(path: Path) -> Iterator[np.ndarray]:
    """Decode `path` frame by frame; yield int16 arrays at 16 kHz mono.

    A generator, so a 2-hour file never sits in memory whole: each FFmpeg
    frame (a few ms of audio) is resampled and handed on, then forgotten.
    """
    try:
        with av.open(str(path)) as container:
            if not container.streams.audio:
                raise BadAudioError("the file has no audio track")
            resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
            for frame in container.decode(container.streams.audio[0]):
                for out in resampler.resample(frame):
                    yield out.to_ndarray().reshape(-1)  # (1, n) -> (n,)
            for out in resampler.resample(None):  # flush what it still holds
                yield out.to_ndarray().reshape(-1)
    except av.FFmpegError as exc:
        raise BadAudioError(f"cannot decode the audio ({type(exc).__name__})") from exc


def decode_pcm(path: Path) -> bytes:
    """The whole file as 16-bit little-endian PCM bytes. For one chunk."""
    blocks = list(_blocks(path))
    pcm = np.concatenate(blocks).astype("<i2").tobytes() if blocks else b""
    if not pcm:
        raise BadAudioError("the audio holds no samples")
    return pcm


def split_file(
    src: Path,
    out_dir: Path,
    cfg: LectureSettings,
    vad_model: ort.InferenceSession,
    vad_threshold: float,
) -> list[ChunkFile]:
    """Decode `src` and write it as `<seq>.audio` WAV chunks into `out_dir`,
    each cut at a pause (find_cut) between chunk_seconds and
    max_chunk_seconds.

    Raises TooLongError as soon as the decoded audio passes
    max_lecture_minutes (the chunks written so far are left for the caller
    to delete), and BadAudioError if nothing decodes.
    """
    target = cfg.chunk_seconds * SAMPLE_RATE
    longest = cfg.max_chunk_seconds * SAMPLE_RATE
    limit = cfg.max_lecture_minutes * 60 * SAMPLE_RATE
    chunks: list[ChunkFile] = []
    pending: list[np.ndarray] = []  # decoded, not yet written
    pending_n = 0
    total = 0  # samples decoded so far
    written = 0  # samples already written to chunks: the next offset

    def write(samples: np.ndarray) -> None:
        nonlocal written
        seq = len(chunks)
        write_wav(out_dir / f"{seq}.audio", samples)
        offset_ms = written * 1000 // SAMPLE_RATE
        chunks.append(ChunkFile(seq, offset_ms, len(samples) * 1000 // SAMPLE_RATE))
        written += len(samples)

    for block in _blocks(src):
        total += len(block)
        if total > limit:
            raise TooLongError(f"longer than {cfg.max_lecture_minutes} minutes")
        pending.append(block)
        pending_n += len(block)
        # Only once the whole stretch from target to longest has arrived can
        # the search see every pause in it. Then cut, keep the rest.
        while pending_n >= longest:
            joined = np.concatenate(pending)
            cut = find_cut(
                joined,
                target,
                longest,
                vad_model,
                vad_threshold,
                cfg.split_min_pause_ms,
            )
            write(joined[:cut])
            pending, pending_n = [joined[cut:]], pending_n - cut
    if pending_n:
        write(np.concatenate(pending))  # the last chunk, at most `longest`
    if not chunks:
        raise BadAudioError("the audio holds no samples")
    return chunks


def find_cut(
    samples: np.ndarray,
    start: int,
    end: int,
    vad_model: ort.InferenceSession,
    threshold: float,
    min_pause_ms: int,
) -> int:
    """Where to cut `samples` (sample index): the middle of the first pause
    between `start` and `end`, or `end` itself if there is no pause.

    A pause is a run of Silero chunks (32 ms each) whose speech probability
    stays under `threshold` for at least `min_pause_ms`. Cutting in its
    middle leaves a little silence on both sides of the cut.
    """
    warm = max(0, start - WARM_UP_SAMPLES)
    quiet = vad.speech_probabilities(vad_model, samples[warm:end]) < threshold
    need = math.ceil(min_pause_ms * SAMPLE_RATE / 1000 / vad.CHUNK_SAMPLES)
    i = (start - warm) // vad.CHUNK_SAMPLES  # the first chunk of the search
    while i < len(quiet):
        if not quiet[i]:
            i += 1
            continue
        j = i
        while j < len(quiet) and quiet[j]:
            j += 1  # j: the first speech chunk after this quiet run
        if j - i >= need:
            return warm + (i + j) // 2 * vad.CHUNK_SAMPLES
        i = j
    return end  # no pause: the hard cut


def write_wav(path: Path, samples: np.ndarray) -> None:
    """16 kHz mono 16-bit samples -> a WAV file (a 44-byte header + the
    samples), which FFmpeg reads back without guessing."""
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(samples.astype("<i2").tobytes())


def loudness_db(pcm: bytes, start_ms: int, end_ms: int) -> float:
    """RMS loudness of pcm[start_ms:end_ms] in dBFS.

    RMS (root mean square): square every sample, average, take the root; a
    steady measure of how much energy the audio carries. dBFS: decibels
    relative to "full scale", the loudest a 16-bit sample can be, so 0 dBFS
    is the maximum and normal speech sits around -20 to -30. Decibels are
    logarithmic: +6 dB is about twice the amplitude.
    """
    samples = np.frombuffer(pcm, dtype="<i2")
    a = start_ms * SAMPLE_RATE // 1000
    b = max(end_ms * SAMPLE_RATE // 1000, a + 1)
    window = samples[a:b].astype(np.float64)
    if window.size == 0:
        return SILENCE_DB
    rms = math.sqrt(float(np.mean(window * window)))
    return SILENCE_DB if rms == 0 else max(SILENCE_DB, 20 * math.log10(rms / 32768))
