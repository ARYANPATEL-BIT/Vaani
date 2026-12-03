"""Lecture audio (vaani/lectures/audio.py): decode, split, loudness.

Every input file is a tone encoded here with PyAV (tests/lecture_fakes.py),
in the containers the design lists: webm/opus (a browser's MediaRecorder),
wav, mp3 and m4a (AAC, a phone's recorder).
"""

import math
from pathlib import Path

import numpy as np
import pytest

from tests.lecture_fakes import lecture_settings, make_audio, tone
from vaani import vad
from vaani.config import Settings
from vaani.lectures import audio
from vaani.vad import load_model

FIXTURES = Path(__file__).parent / "fixtures"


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


class ScriptedVad:
    """Stands in for the Silero session: `speech(t)` says whether the 32 ms
    chunk starting at sample t of the searched stretch is speech. It sees
    only what find_cut passes, so it counts calls to know where it is."""

    def __init__(self, speech) -> None:
        self.speech = speech
        self.i = 0

    def run(self, _outputs, inputs):
        if not inputs["state"].any():  # a fresh state: a new search began
            self.i = 0
        prob = 0.9 if self.speech(self.i) else 0.1
        self.i += 1
        return np.array([[prob]], dtype=np.float32), inputs["state"] + 1


def split(tmp_path, samples, vad, **cfg):
    src = tmp_path / "in.audio"
    audio.write_wav(src, samples)
    out = tmp_path / "out"
    out.mkdir()
    settings = lecture_settings(tmp_path, **cfg)
    return audio.split_file(src, out, settings, vad, 0.5), out


def test_split_offsets_add_up_and_a_hard_cut_when_there_is_no_pause(
    tmp_path,
) -> None:
    always = ScriptedVad(lambda i: True)  # speech everywhere: no pause
    chunks, out = split(
        tmp_path, tone(7.5), always, chunk_seconds=1, max_chunk_seconds=2
    )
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


def test_split_cuts_in_the_middle_of_the_first_long_enough_pause(tmp_path) -> None:
    # Searched stretch: 1 s of warm-up (chunks 0-30), then the search from
    # 2 s (chunk 31). Chunks 40-44 are quiet (160 ms: too short for 300 ms),
    # chunks 60-79 are quiet (640 ms): cut in their middle, chunk 70.
    def speech(i):
        return not (40 <= i < 45 or 60 <= i < 80)

    chunks, _ = split(
        tmp_path,
        tone(5.0),
        ScriptedVad(speech),
        chunk_seconds=2,
        max_chunk_seconds=4,
        split_min_pause_ms=300,
    )
    warm = 2 * audio.SAMPLE_RATE - audio.WARM_UP_SAMPLES
    cut = warm + 70 * vad.CHUNK_SAMPLES
    assert chunks[0].duration_ms == cut * 1000 // audio.SAMPLE_RATE  # 3.24 s
    assert chunks[1].offset_ms == chunks[0].duration_ms


def test_split_refuses_a_recording_over_the_limit(tmp_path) -> None:
    src = tmp_path / "in.audio"
    audio.write_wav(src, tone(61.0))
    out = tmp_path / "out"
    out.mkdir()
    cfg = lecture_settings(tmp_path, max_lecture_minutes=1)
    with pytest.raises(audio.TooLongError):
        audio.split_file(src, out, cfg, ScriptedVad(lambda i: True), 0.5)


def test_no_cut_lands_in_speech_on_the_synthetic_lecture(tmp_path) -> None:
    """The real Silero model and the committed [lecture] cut rules on the
    synthetic lecture (scripts/make_lecture_audio.py: 20 spoken lines,
    600 ms or 1.5 s apart, some of several sentences).

    "Not in speech" is checked on the audio itself, not with Silero (that
    would be the model grading its own answer): the voices' pauses are
    digital silence, so 150 ms either side of a cut must be silent. The
    .json's line times are not used: each line's audio carries the voice's
    own ~0.7 s of trailing silence, so a good cut can fall inside one.
    """
    cfg = Settings(_env_file=None)
    model = load_model(cfg.vad.model_path, cfg.vad.model_sha256)
    out = tmp_path / "out"
    out.mkdir()
    chunks = audio.split_file(
        FIXTURES / "synthetic_lecture.webm", out, cfg.lecture, model, cfg.vad.threshold
    )
    pcm = b"".join(audio.decode_pcm(out / f"{c.seq}.audio") for c in chunks)
    whole = audio.decode_pcm(FIXTURES / "synthetic_lecture.webm")
    assert pcm == whole  # nothing lost or repeated at a cut
    cuts = [c.offset_ms for c in chunks[1:]]
    assert len(cuts) >= 3
    for cut in cuts:
        assert audio.loudness_db(pcm, cut - 150, cut + 150) < -60, cut
    # Each chunk between chunk_seconds and max_chunk_seconds; the last shorter.
    for c in chunks[:-1]:
        assert 30_000 <= c.duration_ms <= 45_000


def test_loudness_of_silence_and_full_scale() -> None:
    silence = np.zeros(16000, dtype=np.int16).tobytes()
    assert audio.loudness_db(silence, 0, 1000) == audio.SILENCE_DB
    square = np.full(16000, 32767, dtype=np.int16).tobytes()
    assert audio.loudness_db(square, 0, 1000) == pytest.approx(
        20 * math.log10(32767 / 32768), abs=0.01
    )
