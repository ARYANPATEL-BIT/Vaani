"""Lecture audio (vaani/lectures/audio.py): decode, split, loudness.

Every input file is a tone encoded here with PyAV (tests/lecture_fakes.py),
in the containers the design lists: webm/opus (a browser's MediaRecorder),
wav, mp3 and m4a (AAC, a phone's recorder).
"""

import math

import numpy as np
import pytest

from tests.lecture_fakes import make_audio, tone
from vaani.lectures import audio


@pytest.mark.parametrize(
    "name, codec",
    [
        ("a.webm", "libopus"),
        ("a.wav", "pcm_s16le"),
        ("a.mp3", "libmp3lame"),
        ("a.m4a", "aac"),
    ],
)
def test_each_format_decodes_to_16k_mono(tmp_path, name, codec) -> None:
    src = make_audio(tmp_path / name, seconds=2.0, codec=codec)
    pcm = audio.decode_pcm(src)
    seconds = len(pcm) / 2 / audio.SAMPLE_RATE
    # Lossy codecs add a few ms of encoder padding; never lose real audio.
    assert 1.99 <= seconds <= 2.1
    # A -10.5 dBFS sine (0.3 of full scale) stays about that loud.
    assert audio.loudness_db(pcm, 500, 1500) == pytest.approx(-13.5, abs=1.0)


def test_not_audio_is_bad_audio(tmp_path) -> None:
    junk = tmp_path / "junk.webm"
    junk.write_bytes(b"this is not a recording" * 50)
    with pytest.raises(audio.BadAudioError):
        audio.decode_pcm(junk)


def test_split_offsets_add_up_and_the_last_chunk_is_short(tmp_path) -> None:
    src = tmp_path / "in.audio"
    audio.write_wav(src, tone(7.5))
    out = tmp_path / "out"
    out.mkdir()
    chunks = audio.split_file(src, out, chunk_seconds=2, max_seconds=60)
    assert [(c.seq, c.offset_ms, c.duration_ms) for c in chunks] == [
        (0, 0, 2000),
        (1, 2000, 2000),
        (2, 4000, 2000),
        (3, 6000, 1500),
    ]
    # Each chunk file decodes back to exactly its own length.
    for c in chunks:
        pcm = audio.decode_pcm(out / f"{c.seq}.audio")
        assert len(pcm) // 2 * 1000 // audio.SAMPLE_RATE == c.duration_ms
    total = sum(len(audio.decode_pcm(out / f"{c.seq}.audio")) for c in chunks)
    assert total == len(tone(7.5)) * 2


def test_split_refuses_a_recording_over_the_limit(tmp_path) -> None:
    src = tmp_path / "in.audio"
    audio.write_wav(src, tone(3.0))
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(audio.TooLongError):
        audio.split_file(src, out, chunk_seconds=1, max_seconds=2)


def test_loudness_of_silence_and_full_scale() -> None:
    silence = np.zeros(16000, dtype=np.int16).tobytes()
    assert audio.loudness_db(silence, 0, 1000) == audio.SILENCE_DB
    square = np.full(16000, 32767, dtype=np.int16).tobytes()
    assert audio.loudness_db(square, 0, 1000) == pytest.approx(
        20 * math.log10(32767 / 32768), abs=0.01
    )
