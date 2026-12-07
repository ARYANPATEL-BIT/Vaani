"""Where a lecture recording really holds speech, measured from the audio.

Whisper's segment times are not evidence of speech. Groq's segments run on
to the end of their chunk, and over silence or room noise Whisper can
invent a short phrase: on the server a 4-word segment covered the first
29.9 s of a lecture, so the 30 s of silence there never showed as anything
(learning doc 37, docs/findings/lecture-mode/pause_vad_20261207.md).

So every chunk also goes through Silero VAD (vaani/vad.py, the same model
that already cuts uploads) while its audio still exists, and two things are
decided from what Silero hears, never from the text:

  keep()    a segment with too little speech under it is a hallucination
            and is dropped; a kept one is trimmed to the speech inside it.
  pauses()  every stretch of pause_s (20 s) or more with no speech, from
            the first kept segment to the last, wherever it falls: between
            two segments, across a chunk boundary, or inside one segment.

A "run" is one stretch Silero calls speech: [start_ms, end_ms]. runs()
turns Silero's per-frame probabilities into runs; everything else here is
a pure function on lists of runs and rows, testable without audio.
"""

import json

import numpy as np

from vaani import vad
from vaani.config import LectureSettings

# Silero gives one probability per 512 samples at 16 kHz: exactly 32 ms.
FRAME_MS = vad.CHUNK_SAMPLES * 1000 // vad.MODEL_SAMPLE_RATE


def runs(probabilities: np.ndarray, threshold: float) -> list[list[int]]:
    """The stretches Silero calls speech, in ms from the start of the chunk:
    one [start_ms, end_ms] per run of consecutive frames at or over
    `threshold` ([vad].threshold, the same line live turns use)."""
    out: list[list[int]] = []
    start = None  # the first frame of the run we are inside, if any
    for i, is_speech in enumerate(probabilities >= threshold):
        if is_speech and start is None:
            start = i
        elif not is_speech and start is not None:
            out.append([start * FRAME_MS, i * FRAME_MS])
            start = None
    if start is not None:  # speech up to the very end of the chunk
        out.append([start * FRAME_MS, len(probabilities) * FRAME_MS])
    return out


def keep(
    start_ms: int, end_ms: int, speech: list[list[int]], min_fraction: float
) -> tuple[int, int] | None:
    """One segment checked against the speech runs of its chunk.

    None when Silero heard speech under less than `min_fraction` of the
    segment: Whisper wrote words where nobody spoke, so the segment is
    dropped. Otherwise the segment trimmed to the speech inside it: from the
    start of the first run under it to the end of the last. Whisper's times
    often stretch over the silence next to the words; trimmed, the
    transcript's times and the words-a-minute pace use the speech only.
    """
    under = [
        (max(a, start_ms), min(b, end_ms))
        for a, b in speech
        if a < end_ms and b > start_ms  # the run overlaps the segment
    ]
    heard = sum(b - a for a, b in under)
    if heard < min_fraction * (end_ms - start_ms):
        return None
    if not under:  # only possible with min_fraction 0: nothing to trim to
        return start_ms, end_ms
    return under[0][0], under[-1][1]


def pauses(
    segments: list[dict], chunks: list[dict], cfg: LectureSettings
) -> list[dict]:
    """Every pause: at least cfg.pause_s with no speech, {start_ms, end_ms}.

    `segments`: the kept segments, in time order (absolute times).
    `chunks`: the lecture_chunks rows, each with its speech runs in
    speech_json (absolute times), stored when it was transcribed.

    Only between the start of the first segment and the end of the last:
    silence before the first is the late start (metrics.timing), silence
    after the last is ignored. Speech runs shorter than
    cfg.pause_min_speech_ms (a cough, a click, one frame Silero got wrong)
    do not end a pause. A stretch nothing was measured in (a failed chunk,
    or one transcribed before schema v8) is never a pause: no evidence.
    """
    if not segments:
        return []
    first = segments[0]["start_ms"]
    last = max(s["end_ms"] for s in segments)
    speech: list[list[int]] = []
    unknown: list[tuple[int, int]] = []
    for c in chunks:
        if c["status"] == "done" and c["speech_json"] is not None:
            speech += [
                r
                for r in json.loads(c["speech_json"])
                if r[1] - r[0] >= cfg.pause_min_speech_ms
            ]
        else:
            # A failed chunk may have no length on record (metrics.gaps).
            length = c["duration_ms"] or cfg.chunk_seconds * 1000
            unknown.append((c["offset_ms"], c["offset_ms"] + length))
    pause_ms = cfg.pause_s * 1000
    out: list[dict] = []
    quiet_from = first  # the end of the latest speech heard so far
    # A run starting at `last` closes the final stretch: the last segment's
    # end, trimmed to speech, is speech by definition.
    for start, end in [*sorted(speech), [last, last]]:
        # Clipped to [first, last]: a run outside it becomes an empty one
        # at the nearer edge, and so can never open or close a pause there.
        start = min(max(start, first), last)
        end = min(max(end, first), last)
        if start - quiet_from >= pause_ms and not any(
            a < start and b > quiet_from for a, b in unknown
        ):
            out.append({"start_ms": quiet_from, "end_ms": start})
        quiet_from = max(quiet_from, end)
    return out
