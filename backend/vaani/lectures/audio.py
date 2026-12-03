"""Lecture audio: any recording in, 16 kHz mono PCM out, cut into chunks.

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

SAMPLE_RATE = 16000  # what every recogniser in vaani/asr/ expects
# Loudness of pure digital silence (log of 0 is minus infinity).
SILENCE_DB = -120.0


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
    src: Path, out_dir: Path, chunk_seconds: int, max_seconds: int
) -> list[ChunkFile]:
    """Decode `src` and write it as `<seq>.audio` WAV chunks into `out_dir`.

    Raises TooLongError as soon as the decoded audio passes `max_seconds`
    (the chunks written so far are left for the caller to delete), and
    BadAudioError if nothing decodes.
    """
    per_chunk = chunk_seconds * SAMPLE_RATE
    limit = max_seconds * SAMPLE_RATE
    chunks: list[ChunkFile] = []
    pending: list[np.ndarray] = []  # decoded, not yet written
    pending_n = 0
    total = 0  # samples decoded so far

    def write(samples: np.ndarray) -> None:
        seq = len(chunks)
        # Every earlier chunk is exactly per_chunk samples long.
        offset_ms = seq * per_chunk * 1000 // SAMPLE_RATE
        write_wav(out_dir / f"{seq}.audio", samples)
        chunks.append(ChunkFile(seq, offset_ms, len(samples) * 1000 // SAMPLE_RATE))

    for block in _blocks(src):
        total += len(block)
        if total > limit:
            raise TooLongError(f"longer than {max_seconds // 60} minutes")
        pending.append(block)
        pending_n += len(block)
        # A block can straddle a chunk boundary: cut it there, keep the rest.
        while pending_n >= per_chunk:
            joined = np.concatenate(pending)
            write(joined[:per_chunk])
            pending, pending_n = [joined[per_chunk:]], pending_n - per_chunk
    if pending_n:
        write(np.concatenate(pending))  # the last, shorter chunk
    if not chunks:
        raise BadAudioError("the audio holds no samples")
    return chunks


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
