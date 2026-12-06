"""Delivery (measured), feat/observe-trust: the pitch tracker on synthetic
tones, the per-segment numbers taken at transcription, pace maths, the
monotone and low-energy thresholds, and the wording (numbers, never
emotions). End to end: the numbers are stored with the segments and the
report and summary.md carry the section.
"""

import math
import re

import numpy as np
from fastapi.testclient import TestClient

from tests.lecture_fakes import (
    ScriptedAnalysisLLM,
    create_lecture,
    headers,
    judgement,
    lecture_settings,
    make_app,
    notes,
)
from tests.test_lecture_api import upload, wait_for
from tests.test_lecture_observe import STRUCTURE
from vaani.lectures import delivery, pitch

RATE = 16000
MIN = 60_000


def cfg(tmp_path, **overrides):
    return lecture_settings(tmp_path, **overrides)


def track(samples, c):
    return pitch.track(
        samples,
        RATE,
        c.pitch_min_hz,
        c.pitch_max_hz,
        c.pitch_threshold,
        c.pitch_hop_ms,
        c.pitch_min_db,
        c.pitch_gate_db,
    )


def harmonic(f0: np.ndarray) -> np.ndarray:
    phase = 2 * np.pi * np.cumsum(f0) / RATE
    x = sum(np.sin(k * phase) / k for k in range(1, 11))
    return 0.1 * x / np.max(np.abs(x))


# --- the pitch tracker ----------------------------------------------------------


def test_pitch_of_pure_and_harmonic_tones_within_one_percent(tmp_path) -> None:
    c = cfg(tmp_path)
    t = np.arange(RATE) / RATE
    for hz in (80, 120, 220, 350):
        for name, x in (
            ("sine", 0.1 * np.sin(2 * np.pi * hz * t)),
            ("harmonic", harmonic(np.full(t.size, float(hz)))),
        ):
            f0 = track(x, c)
            assert np.isnan(f0).mean() < 0.05, (name, hz)
            assert abs(np.nanmedian(f0) - hz) / hz < 0.01, (name, hz)


def test_noise_and_silence_have_no_pitch(tmp_path) -> None:
    c = cfg(tmp_path)
    noise = 0.1 * np.random.default_rng(1).standard_normal(RATE)
    assert np.isnan(track(noise, c)).mean() > 0.95
    assert np.isnan(track(np.zeros(RATE), c)).all()


def test_semitone_spread_of_a_glide_and_a_steady_tone(tmp_path) -> None:
    c = cfg(tmp_path)
    t = np.arange(2 * RATE) / RATE
    glide = track(harmonic(100 * 2 ** (t / t[-1])), c)  # one octave, even in semitones
    exact = 12 / math.sqrt(12)  # a uniform spread over 12 semitones
    assert abs(pitch.variability_st(glide, c.pitch_min_voiced_frames) - exact) < 0.25
    steady = track(harmonic(np.full(t.size, 150.0)), c)
    assert pitch.variability_st(steady, c.pitch_min_voiced_frames) < 0.1


def test_too_little_voice_has_no_variability() -> None:
    f0 = np.full(30, np.nan)
    f0[:19] = 120.0
    assert pitch.variability_st(f0, 20) is None
    f0[19] = 120.0
    assert pitch.variability_st(f0, 20) == 0.0


# --- per segment, at transcription ----------------------------------------------


def pcm_of(x: np.ndarray) -> bytes:
    return (x * 32767).astype("<i2").tobytes()


def test_segment_features_pace_and_loudness_spread(tmp_path) -> None:
    c = cfg(tmp_path)
    t = np.arange(4 * RATE) / RATE
    steady = harmonic(np.full(t.size, 150.0))
    stepped = steady.copy()
    stepped[2 * RATE :] *= 10 ** (-10 / 20)  # the second half 10 dB quieter
    pcm = pcm_of(np.concatenate([steady, stepped]))
    rows = delivery.segment_features(
        pcm,
        [
            (0, 4000, "one two three four five six seven eight"),  # 8 words, 4 s
            (4000, 8000, "nine ten"),
            (5000, 5000, "a zero-length segment"),
        ],
        c,
    )
    assert rows[0]["wpm"] == 120.0  # 8 words in 4 s = 120 a minute
    assert rows[1]["wpm"] == 30.0
    assert rows[2]["wpm"] is None  # no length, no pace
    assert rows[0]["loudness_sd_db"] < 0.5  # steady
    assert 4.5 < rows[1]["loudness_sd_db"] < 5.5  # two halves 10 dB apart: sd 5
    assert rows[0]["pitch_sd_st"] < 0.1


# --- the report section ---------------------------------------------------------


def seg(sid, start_min, end_min, words=None, db=-20.0, st=2.0, sd=3.0):
    """A stored segment: `words` over its length gives its wpm."""
    minutes = end_min - start_min
    return {
        "id": sid,
        "start_ms": round(start_min * MIN),
        "end_ms": round(end_min * MIN),
        "text": "",
        "loudness_db": db,
        "wpm": (words if words is not None else 135 * minutes) / minutes,
        "loudness_sd_db": sd,
        "pitch_sd_st": st,
    }


def topic(idx, name, ids):
    return {"idx": idx, "name": name, "segment_ids": ids}


def test_pace_is_all_words_over_all_speech_time(tmp_path) -> None:
    segs = [seg(0, 0, 1, words=100), seg(1, 1, 4, words=500)]
    d = delivery.summary(segs, None, cfg(tmp_path))
    assert d["pace_wpm"] == 150  # 600 words in 4 min, not the mean of 100 and 167
    assert d["topics"] == []  # no stage 1: no per-topic pace


def test_topic_pace_compared_only_past_25_percent(tmp_path) -> None:
    c = cfg(tmp_path)
    # Session: 3 topics of 2 minutes each.
    segs = [
        seg(0, 0, 2, words=2 * 100),
        seg(1, 2, 4, words=2 * 100),
        seg(2, 4, 6, words=2 * 190),
        seg(3, 6, 6.5, words=200),  # topic 4: only 0.5 min of speech
    ]
    topics = [
        topic(0, "A", [0]),
        topic(1, "B", [1]),
        topic(2, "C", [2]),
        topic(3, "D", [3]),
    ]
    d = delivery.summary(segs, topics, c)
    session = d["pace_wpm"]
    assert session == round((200 + 200 + 380 + 200) / 6.5)
    by = {t["idx"]: t for t in d["topics"]}
    assert 3 not in by  # under pace_min_minutes: no pace of its own
    assert by[2]["pace_wpm"] == 190 and by[2]["compared"] == "faster"  # +26%
    assert by[0]["pace_wpm"] == 100 and by[0]["compared"] == "slower"  # -34%


def test_pace_exactly_25_percent_off_is_not_called_out(tmp_path) -> None:
    c = cfg(tmp_path)
    topics = [topic(1, "B", [1]), topic(2, "C", [2])]
    # Session 600 words in 6 min = 100 wpm; B 75 (-25%), C 125 (+25%).
    segs = [seg(0, 0, 2, words=200), seg(1, 2, 4, words=150), seg(2, 4, 6, words=250)]
    rows = delivery.summary(segs, topics, c)["topics"]
    assert [(r["pace_wpm"], r["compared"]) for r in rows] == [(75, None), (125, None)]
    # B at 74 (-26%): past it.
    segs = [seg(0, 0, 2, words=202), seg(1, 2, 4, words=148), seg(2, 4, 6, words=250)]
    rows = delivery.summary(segs, topics, c)["topics"]
    assert [(r["pace_wpm"], r["compared"]) for r in rows] == [
        (74, "slower"),
        (125, None),
    ]


def test_monotone_needs_three_minutes_in_a_row(tmp_path) -> None:
    c = cfg(tmp_path)  # monotone_max_st 1.0, monotone_min_minutes 3
    flat = [seg(i, i * 0.5, i * 0.5 + 0.5, st=0.5) for i in range(6)]  # 0 to 3 min
    d = delivery.summary(flat, None, c)
    assert len(d["monotone"]) == 1
    m = d["monotone"][0]
    assert (m["start_ms"], m["end_ms"], m["minutes"]) == (0, 3 * MIN, 3.0)
    assert m["segment_ids"] == [0, 1, 2, 3, 4, 5]
    # 2.5 minutes: not a stretch.
    assert delivery.summary(flat[:5], None, c)["monotone"] == []
    # At the threshold is not under it: no stretch.
    at = [seg(i, i * 0.5, i * 0.5 + 0.5, st=1.0) for i in range(6)]
    assert delivery.summary(at, None, c)["monotone"] == []
    # A lively segment in the middle breaks the run.
    broken = flat[:3] + [seg(3, 1.5, 2, st=3.0)] + flat[4:]
    assert delivery.summary(broken, None, c)["monotone"] == []
    # A segment with no pitch value (too little voice) neither breaks nor extends.
    gap = flat[:3] + [seg(3, 1.5, 2, st=None)] + flat[4:]
    assert len(delivery.summary(gap, None, c)["monotone"]) == 1


def test_low_energy_is_10_db_under_the_median_for_a_minute(tmp_path) -> None:
    c = cfg(tmp_path)  # 10 dB under the median, 1 minute
    normal = [seg(i, i, i + 1, db=-20.0) for i in range(5)]
    quiet = [seg(10 + i, 5 + i * 0.25, 5.25 + i * 0.25, db=-30.0) for i in range(4)]
    d = delivery.summary(normal + quiet, None, c)
    assert len(d["low_energy"]) == 1
    low = d["low_energy"][0]
    assert (low["start_ms"], low["end_ms"]) == (5 * MIN, 6 * MIN)
    assert low["db_under_median"] == 10.0
    # 9.9 dB under: not low energy.
    near = [seg(10 + i, 5 + i * 0.25, 5.25 + i * 0.25, db=-29.9) for i in range(4)]
    assert delivery.summary(normal + near, None, c)["low_energy"] == []
    # 45 seconds: too short.
    assert delivery.summary(normal + quiet[:3], None, c)["low_energy"] == []


def test_no_numbers_no_section(tmp_path) -> None:
    old = [{**seg(0, 0, 1), "wpm": None, "loudness_sd_db": None, "pitch_sd_st": None}]
    assert delivery.summary(old, None, cfg(tmp_path)) is None


EMOTION_WORDS = re.compile(
    r"\b(nervous|anxious|bored|boring|angry|anger|calm|confident|excited|"
    r"enthusias\w*|passion\w*|stress\w*|tired|happy|sad|frustrat\w*|energetic|"
    r"lazy|dull|emotion\w*|feel\w*|mood|tense|relaxed)\b",
    re.IGNORECASE,
)


def test_the_wording_is_factual(tmp_path) -> None:
    c = cfg(tmp_path)
    segs = (
        [seg(i, i * 0.5, i * 0.5 + 0.5, st=0.5, words=50) for i in range(8)]
        + [seg(20 + i, 4 + i * 0.5, 4.5 + i * 0.5, words=95) for i in range(4)]
        + [
            seg(40 + i, 6 + i * 0.5, 6.5 + i * 0.5, db=-35.0, words=65)
            for i in range(4)
        ]
    )
    topics = [
        topic(0, "Inertia", [s["id"] for s in segs[:8]]),
        topic(1, "System Design", [s["id"] for s in segs[8:12]]),
        topic(2, "Third law", [s["id"] for s in segs[12:]]),
    ]
    d = delivery.summary(segs, topics, c)
    text = " ".join(d["lines"])
    assert not EMOTION_WORDS.search(text), text
    assert d["monotone"] and d["low_energy"]
    assert (
        "Pace 190 wpm on topic 2 (System Design), session average 130: "
        "faster than this session's average."
    ) in d["lines"]
    assert d["lines"][0] == "Pace 130 wpm over the session."
    assert (
        "Pitch variability under 1 semitones from 00:00 to 04:00 (4 min)." in d["lines"]
    )
    assert d["ai_generated"] is False


# --- end to end -------------------------------------------------------------------


def test_numbers_are_stored_and_reported(tmp_path) -> None:
    llm = ScriptedAnalysisLLM([STRUCTURE, judgement(), judgement(), notes()])
    with TestClient(make_app(tmp_path, llm=llm)) as client:
        lecture_id = create_lecture(client)
        upload(client, lecture_id, seconds=35)
        client.post(f"/api/lectures/{lecture_id}/finish", headers=headers())
        body = wait_for(client, lecture_id, "ready", "failed")
        segments = client.get(
            f"/api/lectures/{lecture_id}/transcript", headers=headers()
        ).json()
        md = client.get(
            f"/api/lectures/{lecture_id}/summary.md", headers=headers()
        ).text
    assert body["status"] == "ready", body["error"]
    # Every segment carries its numbers: "call 1 part one" is 4 words in 3 s.
    assert segments[0]["wpm"] == 80.0
    # The 35 s upload's second chunk is 5 s: its 5-9 s segment is clamped to
    # no length, and has no numbers (no words a minute in no time).
    timed = [s for s in segments if s["end_ms"] > s["start_ms"]]
    assert all(s["loudness_sd_db"] is not None for s in timed)
    assert all(s["wpm"] is None for s in segments if s not in timed)
    d = body["report"]["measured"]["delivery"]
    assert d["pace_wpm"] > 0
    assert "## Delivery (measured)" in md
    assert f"- {d['lines'][0]}" in md
