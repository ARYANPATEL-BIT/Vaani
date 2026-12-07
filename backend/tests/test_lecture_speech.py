"""Speech runs, the hallucination check and pauses (vaani/lectures/speech.py):
pure code on made-up runs and rows, no audio. The same rules on real audio
through Silero: tests/test_lecture_speech_audio.py."""

import json

import numpy as np
import pytest

from tests.lecture_fakes import lecture_settings
from vaani.lectures import speech


def frames(pattern: str) -> np.ndarray:
    """One Silero probability per character: S speech (0.9), . silence."""
    return np.array([0.9 if c == "S" else 0.1 for c in pattern], dtype=np.float32)


def seg(start_s: float, end_s: float) -> dict:
    return {"start_ms": int(start_s * 1000), "end_ms": int(end_s * 1000)}


def chunk(offset_s: float, runs_s, status="done", duration_s=30.0) -> dict:
    """A lecture_chunks row whose speech runs are given in seconds."""
    runs = (
        None if runs_s is None else [[int(a * 1000), int(b * 1000)] for a, b in runs_s]
    )
    return {
        "offset_ms": int(offset_s * 1000),
        "duration_ms": int(duration_s * 1000),
        "status": status,
        "speech_json": None if runs is None else json.dumps(runs),
    }


@pytest.fixture
def cfg(tmp_path):
    return lecture_settings(tmp_path)  # pause_s 20, pause_min_speech_ms 250


# --- runs -------------------------------------------------------------------


def test_runs_are_the_stretches_of_frames_over_the_threshold() -> None:
    # 32 ms frames: speech at frames 1-2 and from 5 to the end.
    assert speech.runs(frames(".SS..SS"), 0.5) == [[32, 96], [160, 224]]
    assert speech.runs(frames("...."), 0.5) == []


# --- keep: the hallucination check ------------------------------------------


def test_a_segment_with_no_speech_under_it_is_dropped() -> None:
    # The server's case: 4 words over 30 s of room noise, Silero hears none.
    assert speech.keep(0, 29_940, [], 0.15) is None
    assert speech.keep(0, 29_940, [[40_000, 41_000]], 0.15) is None  # elsewhere


def test_a_kept_segment_is_trimmed_to_the_speech_inside_it() -> None:
    # Groq's segment runs from 0 to 30 s; the teacher spoke from 1 to 20 s.
    runs = [[1_000, 8_000], [9_000, 20_000]]
    assert speech.keep(0, 30_000, runs, 0.15) == (1_000, 20_000)
    # A run crossing the segment's edge is cut at the edge.
    assert speech.keep(5_000, 15_000, runs, 0.15) == (5_000, 15_000)


def test_the_threshold_is_a_share_of_the_segment() -> None:
    # 1.5 s of speech under a 10 s segment is exactly 0.15: kept.
    assert speech.keep(0, 10_000, [[0, 1_500]], 0.15) == (0, 1_500)
    assert speech.keep(0, 10_000, [[0, 1_400]], 0.15) is None  # 0.14
    # 0 keeps everything, and a segment with nothing to trim to stays as is.
    assert speech.keep(0, 10_000, [], 0.0) == (0, 10_000)


# --- pauses -------------------------------------------------------------------


def test_a_pause_of_20_s_counts_and_19_s_does_not(cfg) -> None:
    segments = [seg(0, 5), seg(25, 30), seg(49, 55)]
    chunks = [chunk(0, [(0, 5), (25, 30)]), chunk(30, [(49, 55)])]
    # 5 -> 25 is exactly 20 s: a pause. 30 -> 49 is 19 s: not.
    assert speech.pauses(segments, chunks, cfg) == [
        {"start_ms": 5_000, "end_ms": 25_000}
    ]


def test_silence_before_the_first_and_after_the_last_segment_is_no_pause(
    cfg,
) -> None:
    # 30 s of nothing, speech, then 40 s of nothing to the end.
    segments = [seg(30, 40)]
    chunks = [chunk(0, []), chunk(30, [(30, 40)]), chunk(60, [], duration_s=20)]
    assert speech.pauses(segments, chunks, cfg) == []
    # Speech Silero heard outside the segments does not stretch the range.
    chunks[0] = chunk(0, [(1, 3)])
    assert speech.pauses(segments, chunks, cfg) == []


def test_a_pause_across_a_chunk_boundary_and_one_inside_a_segment(cfg) -> None:
    # Chunk 0 speaks until 15 s; chunk 1 starts speaking at 45 s.
    segments = [seg(1, 15), seg(45, 60)]
    chunks = [chunk(0, [(1, 15)]), chunk(30, [(45, 60)])]
    assert speech.pauses(segments, chunks, cfg) == [
        {"start_ms": 15_000, "end_ms": 45_000}
    ]
    # One Groq segment over 0-30 s with speech at both ends only.
    segments = [seg(0, 30)]
    chunks = [chunk(0, [(0, 2), (27, 30)])]
    assert speech.pauses(segments, chunks, cfg) == [
        {"start_ms": 2_000, "end_ms": 27_000}
    ]


def test_a_short_burst_does_not_split_a_pause(cfg) -> None:
    # A 96 ms click at 20 s inside 30 s of silence; 250 ms of speech would.
    segments = [seg(0, 5), seg(35, 40)]
    click = [(0, 5), (20, 20.096), (35, 40)]
    assert speech.pauses(segments, [chunk(0, click, duration_s=40)], cfg) == [
        {"start_ms": 5_000, "end_ms": 35_000}
    ]
    cough = [(0, 5), (20, 20.25), (35, 40)]
    assert speech.pauses(segments, [chunk(0, cough, duration_s=40)], cfg) == []


def test_no_pause_where_nothing_was_measured(cfg) -> None:
    # Chunk 1 failed (no length on record), chunk 2 predates schema v8.
    segments = [seg(0, 5), seg(65, 70), seg(95, 100)]
    chunks = [
        chunk(0, [(0, 5)]),
        chunk(30, None, status="failed", duration_s=0),
        chunk(60, [(65, 70)]),
        chunk(90, None),
    ]
    assert speech.pauses(segments, chunks, cfg) == []
    assert speech.pauses([], chunks, cfg) == []
