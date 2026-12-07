"""Pauses and the hallucination check on REAL audio through the real Silero
model: 20 s of lecture speech, 30 s of silence or room noise, 20 s more.

The speech is the committed synthetic lecture (tests/fixtures). The room
noise is made here: noise with most of its energy low (like a fan or the
rumble of a room) plus 50 Hz mains hum, at -45 dBFS (a quiet room) and
-29 dBFS (the level of the stretch the server's hallucination covered,
learning doc 37). Whisper is a scripted stand-in that writes words over
the gap, as Groq did, so the check has something to drop.
"""

import io
import json
import time
import wave
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from tests.lecture_fakes import (
    ScriptedAnalysisLLM,
    create_lecture,
    headers,
    lecture_settings,
    make_app,
)
from vaani import vad
from vaani.asr.base import Recognizer, Segment
from vaani.config import Settings
from vaani.lectures import audio, speech

SR = 16000
CHUNK = 30 * SR  # the fixed 30 s cuts lecture_settings asks for


def lecture_speech() -> tuple[np.ndarray, np.ndarray]:
    """Two 20 s stretches of continuous speech from the synthetic lecture."""
    path = Path(__file__).parent / "fixtures" / "synthetic_lecture.webm"
    pcm = np.frombuffer(audio.decode_pcm(path), dtype="<i2")
    return pcm[2 * SR : 22 * SR], pcm[22 * SR : 42 * SR]


def room_noise(seconds: float, level_db: float, seed: int) -> np.ndarray:
    """Seeded noise shaped 1/f (energy piled at low frequencies) + hum."""
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    spectrum = np.fft.rfft(rng.standard_normal(n))
    spectrum /= np.maximum(np.fft.rfftfreq(n, 1 / SR), 20)
    x = np.fft.irfft(spectrum, n)
    x += 0.3 * x.std() * np.sin(2 * np.pi * 50 * np.arange(n) / SR)
    x /= np.sqrt(np.mean(x**2))  # RMS 1, then scaled to level_db dBFS
    return (x * 32768 * 10 ** (level_db / 20)).astype(np.int16)


GAPS = {
    "silence": lambda: np.zeros(30 * SR, dtype=np.int16),
    "quiet_room": lambda: room_noise(30, -45, seed=1),
    "loud_room": lambda: room_noise(30, -29, seed=2),
}


@pytest.mark.parametrize("gap", GAPS)
def test_silero_finds_the_30_s_pause(gap, tmp_path) -> None:
    first, second = lecture_speech()
    pcm = np.concatenate([first, GAPS[gap](), second])
    settings = Settings(_env_file=None)
    model = vad.load_model(settings.vad.model_path, settings.vad.model_sha256)
    chunks = []
    for offset in range(0, len(pcm), CHUNK):  # per chunk, as the worker does
        probabilities = vad.speech_probabilities(model, pcm[offset : offset + CHUNK])
        runs = speech.runs(probabilities, settings.vad.threshold)
        ms = offset * 1000 // SR
        chunks.append(
            {
                "offset_ms": ms,
                "duration_ms": 30_000,
                "status": "done",
                "speech_json": json.dumps([[a + ms, b + ms] for a, b in runs]),
            }
        )
    segments = [
        {"start_ms": 0, "end_ms": 20_000},
        {"start_ms": 50_000, "end_ms": 70_000},
    ]
    found = speech.pauses(segments, chunks, lecture_settings(tmp_path))
    assert len(found) == 1
    # Measured: Silero puts the gap at 20.0 (20.1 in loud noise) to 50.0 s.
    assert found[0]["start_ms"] == pytest.approx(20_000, abs=1_000)
    assert found[0]["end_ms"] == pytest.approx(50_000, abs=1_000)


class ScriptedSegments(Recognizer):
    """Returns `per_call[i]` for the i-th chunk: what Whisper "heard"."""

    def __init__(self, per_call: list[list[Segment]]) -> None:
        self.per_call = per_call
        self.calls = 0

    async def transcribe(self, pcm, cancel):
        raise AssertionError("lecture mode must not call transcribe()")

    async def transcribe_segments(self, pcm, cancel, pick_language):
        self.calls += 1
        return self.per_call[self.calls - 1]


def wav(pcm: np.ndarray) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return buffer.getvalue()


def run_lecture(tmp_path, pcm: np.ndarray, recognizer) -> tuple[dict, list[dict]]:
    """Upload, finish, wait for the report; (report, transcript)."""
    llm = ScriptedAnalysisLLM(["not json"])  # stage 1 fails: facts only
    app = make_app(tmp_path, recognizer=recognizer, llm=llm, min_speech_fraction=0.15)
    with TestClient(app) as client:
        lecture_id = create_lecture(client)
        url = f"/api/lectures/{lecture_id}"
        client.post(f"{url}/upload", content=wav(pcm), headers=headers())
        client.post(f"{url}/finish", headers=headers())
        deadline = time.monotonic() + 30
        while (body := client.get(url, headers=headers()).json())["status"] not in (
            "ready",
            "failed",
        ):
            assert time.monotonic() < deadline, "no report in 30 s"
            time.sleep(0.05)
        transcript = client.get(f"{url}/transcript", headers=headers()).json()
    return body["report"], transcript


@pytest.mark.parametrize("gap", ["silence", "quiet_room"])
def test_a_hallucination_over_the_gap_is_dropped_and_the_pause_counted(
    gap, tmp_path
) -> None:
    first, second = lecture_speech()
    pcm = np.concatenate([first, GAPS[gap](), second])  # 0-20 talk, 50-70 talk
    recognizer = ScriptedSegments(
        [
            # Chunk 0-30 s: one segment stretched over the silence, as Groq does.
            [Segment(0, 30_000, "real, stretched", "en")],
            # Chunk 30-60 s: words invented over 30-50 s, then real speech.
            [
                Segment(0, 20_000, "invented", "en"),
                Segment(20_000, 30_000, "real, second part", "en"),
            ],
            [Segment(0, 10_000, "real, the end", "en")],
        ]
    )
    report, transcript = run_lecture(tmp_path, pcm, recognizer)
    assert [s["text"] for s in transcript] == [
        "real, stretched",
        "real, second part",
        "real, the end",
    ]
    # Trimmed to the speech under it: it ended at 30 s, the talk at 20 s.
    assert transcript[0]["end_ms"] == pytest.approx(20_000, abs=1_000)
    pauses = report["measured"]["pauses"]
    assert pauses["count"] == 1
    assert pauses["items"][0]["start_ms"] == pytest.approx(20_000, abs=1_000)
    assert pauses["items"][0]["end_ms"] == pytest.approx(50_000, abs=1_000)
    kinds = [e["kind"] for e in report["measured"]["timeline"]]
    assert kinds == ["speech", "pause", "speech"]


def test_the_servers_case_leading_noise_is_a_late_start_not_a_pause(
    tmp_path,
) -> None:
    # 30 s of loud room noise first, with 4 invented words over all of it.
    first, second = lecture_speech()
    pcm = np.concatenate([GAPS["loud_room"](), first, second])
    recognizer = ScriptedSegments(
        [
            [Segment(0, 29_940, "invented", "hi")],
            [Segment(0, 30_000, "real", "hi")],
            [Segment(0, 10_000, "real, the end", "hi")],
        ]
    )
    report, transcript = run_lecture(tmp_path, pcm, recognizer)
    assert [s["text"] for s in transcript] == ["real", "real, the end"]
    timing = report["measured"]["timing"]
    assert timing["first_speech_ms"] == pytest.approx(30_000, abs=1_000)
    assert report["measured"]["pauses"]["count"] == 0
