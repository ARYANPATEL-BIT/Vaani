"""The numbers in a lecture report, computed in code, never by the model.

Pure functions: lists and dicts in, lists and dicts out, no database, no
network. That makes each one testable with a handful of made-up segments.
A language model is good at "which topic is this sentence about"; it is bad
at adding up 140 durations, so it is never asked to.

A `segment` here is a dict with id, start_ms, end_ms, text, loudness_db, as
lecture_segments stores it (times absolute from the start of the lecture).
"""

import statistics
from datetime import datetime, timedelta

from vaani.config import LectureSettings
from vaani.lectures.prompts import Question

MS_PER_MINUTE = 60_000


def minutes(ms: float) -> float:
    return round(ms / MS_PER_MINUTE, 1)


def windows(
    segments: list[dict], window_minutes: int, overlap_minutes: int
) -> list[list[dict]]:
    """Segments grouped into window_minutes slices by their start time, each
    slice also carrying the segments of the last overlap_minutes before it.

    The overlap is there for questions: one asked at 9:50 and answered at
    10:20 would otherwise fall into two windows, and neither request would
    see both. A segment in an overlap is therefore sent twice; analyze.py
    keeps one finding for it. Slices with no segment of their own (a long
    silence) are skipped: no request is sent for them.
    """
    size = window_minutes * MS_PER_MINUTE
    overlap = overlap_minutes * MS_PER_MINUTE
    slices = sorted({s["start_ms"] // size for s in segments})
    return [
        [s for s in segments if k * size - overlap <= s["start_ms"] < (k + 1) * size]
        for k in slices
    ]


def timing(lecture: dict, segments: list[dict], cfg: LectureSettings) -> dict:
    """Scheduled vs actual start and length, and the dead time."""
    start = datetime.fromisoformat(lecture["scheduled_start"])
    end = datetime.fromisoformat(lecture["scheduled_end"])
    out: dict = {
        "scheduled_start": lecture["scheduled_start"],
        "scheduled_end": lecture["scheduled_end"],
        "scheduled_minutes": minutes((end - start).total_seconds() * 1000),
        "first_speech_ms": segments[0]["start_ms"] if segments else None,
        "actual_start": None,
        "late_minutes": None,
        "actual_minutes": (
            minutes(segments[-1]["end_ms"] - segments[0]["start_ms"])
            if segments
            else 0.0
        ),
        "dead_time": dead_time(segments, cfg.dead_time_s),
    }
    # The wall clock is known only if the recorder said when offset 0 was.
    if segments and lecture["recording_started_at"]:
        recorded = datetime.fromisoformat(lecture["recording_started_at"])
        actual = recorded + timedelta(milliseconds=segments[0]["start_ms"])
        out["actual_start"] = actual.isoformat()
        out["late_minutes"] = minutes((actual - start).total_seconds() * 1000)
    return out


def dead_time(segments: list[dict], dead_time_s: float) -> list[dict]:
    """Every gap between two consecutive segments longer than dead_time_s."""
    limit = dead_time_s * 1000
    return [
        {"start_ms": a["end_ms"], "end_ms": b["start_ms"]}
        for a, b in zip(segments, segments[1:], strict=False)
        if b["start_ms"] - a["end_ms"] > limit
    ]


def topic_minutes(
    topics: list[dict],
    labels: dict[int, int],
    segments: list[dict],
    cfg: LectureSettings,
) -> tuple[list[dict], dict, float]:
    """Minutes per planned topic, coverage, and off-topic minutes.

    `labels` maps segment id -> topic idx (-1 off-topic). A segment the
    model left unlabelled counts as off-topic. A topic's minutes are the sum
    of its segments' durations (speech time, not wall-clock time between
    them).
    """
    spent = {t["idx"]: 0 for t in topics}
    ids: dict[int, list[int]] = {t["idx"]: [] for t in topics}
    off_topic_ms = 0
    for segment in segments:
        duration = segment["end_ms"] - segment["start_ms"]
        idx = labels.get(segment["id"], -1)
        if idx in spent:
            spent[idx] += duration
            ids[idx].append(segment["id"])
        else:
            off_topic_ms += duration
    rows = []
    for t in topics:
        actual = minutes(spent[t["idx"]])
        planned = t["planned_minutes"]
        # Worded as what the recording shows, never as a verdict on the
        # teacher: a topic taught where the microphone heard nothing clearly
        # is "not found in the recording", not "missed".
        if actual >= cfg.coverage_ratio * planned:
            status = "found"
        elif actual < cfg.missed_ratio * planned:
            status = "not_found_in_recording"
        else:
            status = "partly_found"
        rows.append(
            {
                "idx": t["idx"],
                "name": t["name"],
                "planned_minutes": planned,
                "actual_minutes": actual,
                "status": status,
                "segment_ids": ids[t["idx"]],
            }
        )
    coverage = {
        "found": sum(r["status"] == "found" for r in rows),
        "total": len(rows),
        "not_found": [
            r["name"] for r in rows if r["status"] == "not_found_in_recording"
        ],
    }
    return rows, coverage, minutes(off_topic_ms)


def raised_voice(segments: list[dict], db_over_median: float) -> list[dict]:
    """Segments at least db_over_median dB louder than the lecture's median.

    The median, not the mean: a few shouts barely move it, so it stays "the
    teacher's normal voice". A loudness signal only, never an emotion.
    """
    if not segments:
        return []
    median = statistics.median(s["loudness_db"] for s in segments)
    return [
        {
            "segment_id": s["id"],
            "at_ms": s["start_ms"],
            "db_over_median": round(s["loudness_db"] - median, 1),
        }
        for s in segments
        if s["loudness_db"] - median >= db_over_median
    ]


def gaps(chunks: list[dict], chunk_seconds: int) -> list[dict]:
    """The stretches no transcript exists for: every failed chunk.

    A chunk that failed before it was decoded has duration 0 on record; it
    is then assumed to be a full chunk_seconds long.
    """
    return [
        {
            "start_ms": c["offset_ms"],
            "end_ms": c["offset_ms"] + (c["duration_ms"] or chunk_seconds * 1000),
        }
        for c in chunks
        if c["status"] == "failed"
    ]


def check_labels(
    raw: list[tuple[int, int]], window_ids: set[int], topic_count: int
) -> tuple[dict[int, int], int]:
    """Evidence check for topic labels: keep (segment_id, topic_idx) pairs
    whose id is in this window and whose idx is a topic or -1. Returns the
    kept labels and how many were dropped."""
    kept = {
        sid: idx for sid, idx in raw if sid in window_ids and -1 <= idx < topic_count
    }
    return kept, len(raw) - len(kept)


def check_question(q: Question, window_ids: set[int]) -> bool:
    """Evidence check for one question: it must point at segments of this
    window, and an answered or deferred one must point at its answer."""
    if not q.question_segment_ids:
        return False
    if q.outcome != "not_answered" and not q.answer_segment_ids:
        return False
    cited = q.question_segment_ids + q.answer_segment_ids
    return all(sid in window_ids for sid in cited)


def merge_question(questions: list[dict], new: dict) -> list[dict]:
    """Add `new`, dropping any earlier finding of the same question.

    With overlapping windows a question near a boundary is found twice. Two
    findings are the same question when they share a question segment id.
    The later window's finding wins: it saw the question together with
    everything said after it, so its outcome is the better informed (the
    earlier window may have ended before the answer came).
    """
    ids = set(new["question_segment_ids"])
    kept = [q for q in questions if not ids & set(q["question_segment_ids"])]
    return [*kept, new]


def open_items(
    lecture_id: str,
    questions: list[dict],
    carried: list[dict],
    addressed: set[int],
    segments: list[dict],
) -> list[dict]:
    """Carried items (closed if this lecture addressed them), then this
    lecture's own deferred questions, open until a later lecture closes them.

    Each item keeps its question's words, copied from OUR transcript (never
    the model's text): a later lecture's prompt shows them to the model.
    """
    text = {s["id"]: s["text"] for s in segments}
    items = [
        {**item, "status": "closed", "closed_in": lecture_id}
        if i in addressed
        else item
        for i, item in enumerate(carried)
    ]
    items += [
        {
            "from_lecture_id": lecture_id,
            "question_segment_ids": q["question_segment_ids"],
            "text": " ".join(text[i] for i in q["question_segment_ids"]),
            "status": "open",
        }
        for q in questions
        if q["outcome"] == "deferred"
    ]
    return items
