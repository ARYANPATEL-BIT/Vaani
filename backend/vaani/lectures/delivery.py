"""Delivery (measured): how the lecture was spoken, from the audio, in code.

Never the language model, and never a guess at feelings. Only things a
microphone can measure, worded as numbers ("pace 190 wpm on topic 2,
session average 135"), never as emotions.

Two halves, because the audio does not live long:

  segment_features   runs WHILE a chunk is transcribed (transcribe.py), on
                     its decoded samples, because the chunk's audio file is
                     deleted right after. Per segment it stores three numbers
                     in lecture_segments (schema v7):
                       wpm             words a minute: the segment's words
                                       over its length
                       loudness_sd_db  how much the loudness moves inside
                                       the segment (spread of 50 ms frames)
                       pitch_sd_st     how much the pitch moves inside the
                                       segment, in semitones (pitch.py)
                     (Its mean loudness was already stored: loudness_db.)
  summary            runs in the analysis (analyze.py), from those stored
                     numbers alone: overall and per-topic pace, the session's
                     loudness and pitch, monotone and low-energy stretches,
                     and the factual lines every view prints.

Every threshold is in config.toml [lecture] (pace_off_ratio, monotone_*,
low_energy_*, pitch_*).
"""

import statistics

import numpy as np

from vaani.config import LectureSettings
from vaani.lectures import pitch
from vaani.lectures.audio import SAMPLE_RATE
from vaani.lectures.summary import clock

MS_PER_MINUTE = 60_000


# --- during transcription ------------------------------------------------------


def segment_features(
    pcm: bytes, spans: list[tuple[int, int, str]], cfg: LectureSettings
) -> list[dict]:
    """wpm, loudness_sd_db and pitch_sd_st for each (start_ms, end_ms, text)
    of one chunk's 16-bit PCM. Blocking numpy work: run it in a thread."""
    samples = np.frombuffer(pcm, dtype="<i2").astype(np.float64) / 32768
    out = []
    for start_ms, end_ms, text in spans:
        part = samples[start_ms * SAMPLE_RATE // 1000 : end_ms * SAMPLE_RATE // 1000]
        minutes = (end_ms - start_ms) / MS_PER_MINUTE
        f0 = pitch.track(
            part,
            SAMPLE_RATE,
            cfg.pitch_min_hz,
            cfg.pitch_max_hz,
            cfg.pitch_threshold,
            cfg.pitch_hop_ms,
            cfg.pitch_min_db,
            cfg.pitch_gate_db,
        )
        out.append(
            {
                # A zero-length segment (Whisper does make them) has no pace.
                "wpm": round(len(text.split()) / minutes, 1) if minutes > 0 else None,
                "loudness_sd_db": _loudness_spread(part, cfg),
                "pitch_sd_st": _rounded(
                    pitch.variability_st(f0, cfg.pitch_min_voiced_frames)
                ),
            }
        )
    return out


def _loudness_spread(part: np.ndarray, cfg: LectureSettings) -> float | None:
    """The standard deviation, in dB, of the loudness of the segment's
    frames, counting only frames the pitch tracker would count as sound (the
    same two gates), so the silences between words do not swamp it."""
    size = int(SAMPLE_RATE * cfg.loudness_frame_ms / 1000)
    count = part.size // size
    if count < 2:
        return None
    frames = part[: count * size].reshape(count, size)
    level = 20 * np.log10(np.maximum(np.sqrt(np.mean(frames**2, axis=1)), 1e-12))
    kept = level[
        (level >= cfg.pitch_min_db) & (level >= level.max() - cfg.pitch_gate_db)
    ]
    return round(float(np.std(kept)), 2) if kept.size >= 2 else None


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


# --- in the analysis -----------------------------------------------------------


def summary(
    segments: list[dict], topics: list[dict] | None, cfg: LectureSettings
) -> dict | None:
    """Report v3's measured.delivery. None when no segment has the numbers
    (a lecture transcribed before schema v7). `topics`: metrics.topic_minutes
    rows, or None when stage 1 failed (then no per-topic pace)."""
    measured = [s for s in segments if s.get("wpm") is not None]
    if not measured:
        return None
    pace = _pace(measured)
    by_id = {s["id"]: s for s in measured}
    rows = []
    for t in topics or []:
        own = [by_id[i] for i in t["segment_ids"] if i in by_id]
        speech = sum(_length(s) for s in own) / MS_PER_MINUTE
        if speech < cfg.pace_min_minutes:
            continue  # too little speech for a fair pace
        rate = _pace(own)
        off = (rate - pace) / pace if pace else 0.0
        rows.append(
            {
                "idx": t["idx"],
                "name": t["name"],
                "pace_wpm": round(rate),
                "speech_minutes": round(speech, 1),
                # Only when off by more than pace_off_ratio (25%).
                "compared": (
                    "faster"
                    if off > cfg.pace_off_ratio
                    else "slower"
                    if off < -cfg.pace_off_ratio
                    else None
                ),
            }
        )
    median_db = statistics.median(s["loudness_db"] for s in measured)
    spreads = [s["pitch_sd_st"] for s in measured if s.get("pitch_sd_st") is not None]
    loud_sd = [
        s["loudness_sd_db"] for s in measured if s.get("loudness_sd_db") is not None
    ]
    monotone = [
        {
            **_stretch(run),
            "pitch_variability_st": round(max(s["pitch_sd_st"] for s in run), 2),
        }
        for run in _runs(
            [s for s in measured if s.get("pitch_sd_st") is not None],
            lambda s: s["pitch_sd_st"] < cfg.monotone_max_st,
            cfg.monotone_min_minutes,
        )
    ]
    low = [
        {
            **_stretch(run),
            "db_under_median": round(median_db - max(s["loudness_db"] for s in run), 1),
        }
        for run in _runs(
            measured,
            lambda s: median_db - s["loudness_db"] >= cfg.low_energy_db_under_median,
            cfg.low_energy_min_minutes,
        )
    ]
    out = {
        "pace_wpm": round(pace),
        "topics": rows,
        "loudness_median_db": round(median_db, 1),
        "loudness_variability_db": round(statistics.median(loud_sd), 1)
        if loud_sd
        else None,
        "pitch_variability_st": round(statistics.median(spreads), 2)
        if spreads
        else None,
        "monotone": monotone,
        "low_energy": low,
        "thresholds": {
            "pace_off_pct": round(cfg.pace_off_ratio * 100),
            "monotone_max_st": cfg.monotone_max_st,
            "monotone_min_minutes": cfg.monotone_min_minutes,
            "low_energy_db_under_median": cfg.low_energy_db_under_median,
            "low_energy_min_minutes": cfg.low_energy_min_minutes,
        },
        "ai_generated": False,
    }
    out["lines"] = lines(out)
    return out


def lines(d: dict) -> list[str]:
    """The delivery facts as sentences, the same on the report page,
    summary.md and the PDF. Numbers and comparisons only."""
    th = d["thresholds"]
    out = [f"Pace {d['pace_wpm']} wpm over the session."]
    for t in d["topics"]:
        if t["compared"]:
            out.append(
                f"Pace {t['pace_wpm']} wpm on topic {t['idx'] + 1} ({t['name']}), "
                f"session average {d['pace_wpm']}: {t['compared']} than this "
                "session's average."
            )
    loud = f"Loudness median {d['loudness_median_db']:g} dBFS"
    if d["loudness_variability_db"] is not None:
        loud += f", varying by {d['loudness_variability_db']:g} dB within a segment"
    out.append(loud + ".")
    if d["pitch_variability_st"] is not None:
        out.append(
            f"Pitch variability {d['pitch_variability_st']:g} semitones within a "
            "segment (median)."
        )
    for m in d["monotone"]:
        out.append(
            f"Pitch variability under {th['monotone_max_st']:g} semitones from "
            f"{clock(m['start_ms'])} to {clock(m['end_ms'])} ({m['minutes']:g} min)."
        )
    if not d["monotone"]:
        out.append(
            f"No stretch of {th['monotone_min_minutes']:g} min or more with pitch "
            f"variability under {th['monotone_max_st']:g} semitones."
        )
    for low in d["low_energy"]:
        out.append(
            f"Loudness {low['db_under_median']:g} dB or more under the session "
            f"median from {clock(low['start_ms'])} to {clock(low['end_ms'])} "
            f"({low['minutes']:g} min)."
        )
    if not d["low_energy"]:
        out.append(
            f"No stretch of {th['low_energy_min_minutes']:g} min or more at "
            f"{th['low_energy_db_under_median']:g} dB or more under the session median."
        )
    return out


def _pace(segments: list[dict]) -> float:
    """Words a minute over these segments: all their words over all their
    speech time (wpm x length gives each segment's words back)."""
    total_ms = sum(_length(s) for s in segments)
    words = sum(s["wpm"] * _length(s) for s in segments) / MS_PER_MINUTE
    return words / (total_ms / MS_PER_MINUTE) if total_ms else 0.0


def _length(s: dict) -> int:
    return s["end_ms"] - s["start_ms"]


def _runs(segments: list[dict], flagged, min_minutes: float) -> list[list[dict]]:
    """Runs of consecutive segments (in time order) that are all `flagged`,
    lasting at least `min_minutes` from the first's start to the last's end.
    Segments left out of `segments` (no value) neither extend nor break a run."""
    runs, current = [], []
    for s in sorted(segments, key=lambda s: s["start_ms"]):
        if flagged(s):
            current.append(s)
            continue
        runs.append(current)
        current = []
    runs.append(current)
    return [
        r
        for r in runs
        if r and r[-1]["end_ms"] - r[0]["start_ms"] >= min_minutes * MS_PER_MINUTE
    ]


def _stretch(run: list[dict]) -> dict:
    start, end = run[0]["start_ms"], run[-1]["end_ms"]
    return {
        "start_ms": start,
        "end_ms": end,
        "minutes": round((end - start) / MS_PER_MINUTE, 1),
        "segment_ids": [s["id"] for s in run],
    }
