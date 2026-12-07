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
from vaani.lectures.prompts import QaPair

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
    """Scheduled vs actual start and length. Silence before the first kept
    segment is the late start, never a pause (speech.pauses)."""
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
    }
    # The wall clock is known only if the recorder said when offset 0 was.
    if segments and lecture["recording_started_at"]:
        recorded = datetime.fromisoformat(lecture["recording_started_at"])
        actual = recorded + timedelta(milliseconds=segments[0]["start_ms"])
        out["actual_start"] = actual.isoformat()
        out["late_minutes"] = minutes((actual - start).total_seconds() * 1000)
    return out


def topic_minutes(
    topics: list[dict], labels: dict[int, int], segments: list[dict]
) -> tuple[list[dict], float]:
    """Minutes and share of the session per topic, and off-topic minutes.

    `topics`: the planned ones, then the ones stage 1 discovered, each
    {idx, name, scope_note, discovered}. `labels` maps segment id -> topic idx (-1 off
    topic). A segment the model left unlabelled counts as off topic. A
    topic's minutes are the sum of its segments' durations (speech time, not
    wall-clock time between them). Its share of the session is those
    minutes over the session's length, first speech to last (timing's
    actual_minutes), as a percentage. There is no "planned" to compare with:
    a plan says which topics, not how long each should take.
    """
    session_ms = segments[-1]["end_ms"] - segments[0]["start_ms"] if segments else 0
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
    rows = [
        {
            "idx": t["idx"],
            "name": t["name"],
            "discovered": t["discovered"],
            "scope_note": t["scope_note"],  # the plan's, carried for the reader
            "actual_minutes": minutes(spent[t["idx"]]),
            "share_of_session_pct": (
                round(100 * spent[t["idx"]] / session_ms, 1) if session_ms else 0.0
            ),
            "segment_ids": ids[t["idx"]],
        }
        for t in topics
    ]
    return rows, minutes(off_topic_ms)


def not_found(rows: list[dict], questions: list[dict]) -> list[str]:
    """Planned topics the recording shows nothing of: no segment labelled
    with them and no question about them. Worded as what the recording
    shows, never as a verdict on the teacher: a topic taught where the
    microphone heard nothing clearly is "not found in the recording"."""
    asked = {q["topic_idx"] for q in questions}
    return [
        r["name"]
        for r in rows
        if not r["discovered"] and not r["segment_ids"] and r["idx"] not in asked
    ]


def timeline(
    segments: list[dict], labels: dict[int, int] | None, pauses: list[dict]
) -> list[dict]:
    """The whole session in order: speech blocks and the pauses.

    `pauses` are measured from the audio (speech.pauses), in time order. A
    speech block is a run of segments with no pause before any of them and,
    once stage 1 has labelled them (`labels` not None), the same topic: a
    change of topic starts a new block. Without labels every block's
    topic_idx is None. A pause inside one segment (speech at both its ends,
    silence between) is placed right after that segment's block.
    """
    out: list[dict] = []
    block: dict | None = None
    waiting = list(pauses)  # not yet placed, earliest first
    for s in segments:
        topic = None if labels is None else labels.get(s["id"], -1)
        if waiting and waiting[0]["start_ms"] < s["start_ms"]:
            # One or more pauses began before this segment: they close the
            # block so far and go into the timeline ahead of this segment.
            if block is not None:
                out.append(block)
                block = None
            while waiting and waiting[0]["start_ms"] < s["start_ms"]:
                out.append({"kind": "pause", **waiting.pop(0)})
        elif block is not None and block["topic_idx"] != topic:
            out.append(block)
            block = None
        if block is None:
            block = {
                "kind": "speech",
                "start_ms": s["start_ms"],
                "end_ms": s["end_ms"],
                "topic_idx": topic,
                "segment_ids": [],
            }
        block["end_ms"] = max(block["end_ms"], s["end_ms"])
        block["segment_ids"].append(s["id"])
    if block is not None:
        out.append(block)
    out += [{"kind": "pause", **p} for p in waiting]  # inside the last segment
    return out


def pauses(line: list[dict], pause_s: float) -> dict:
    """Every pause the timeline holds, with its length, the count and the
    total. ONE rule for silence in the report: at least pause_s with no
    speech Silero can hear, between the first and the last speech
    (speech.pauses; feat/notes-history folded the old, longer "dead time"
    threshold into it). Seconds are rounded to whole seconds."""
    found = [e for e in line if e["kind"] == "pause"]
    total = sum(e["end_ms"] - e["start_ms"] for e in found)
    return {
        "min_s": pause_s,
        "count": len(found),
        "total_s": round(total / 1000),
        "items": [
            {
                "start_ms": e["start_ms"],
                "end_ms": e["end_ms"],
                "duration_s": round((e["end_ms"] - e["start_ms"]) / 1000),
            }
            for e in found
        ],
    }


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
    kept labels and how many were dropped. topic_count: planned topics plus
    the ones discovered so far."""
    kept = {
        sid: idx for sid, idx in raw if sid in window_ids and -1 <= idx < topic_count
    }
    return kept, len(raw) - len(kept)


def check_question(q: QaPair, window_ids: set[int], topic_count: int) -> bool:
    """Evidence check for one Q&A pair: it must point at segments of this
    window, an answered or deferred one must point at its answer, and its
    topic must be a topic of this lecture (planned or discovered) or -1."""
    if not q.question_segment_ids or not -1 <= q.topic_idx < topic_count:
        return False
    if q.outcome != "no_answer" and not q.answer_segment_ids:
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
