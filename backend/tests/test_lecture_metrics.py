"""The report's numbers (vaani/lectures/metrics.py): pure code, no model.

Minutes and shares, topics not found, the evidence check, the raised-voice
threshold, the timeline and its pause summary, windows, and untranscribed
gaps. Which stretches are pauses: tests/test_lecture_speech.py.
"""

import pytest

from tests.lecture_fakes import lecture_settings
from vaani.lectures import metrics
from vaani.lectures.prompts import QaPair


def seg(sid: int, start_s: float, end_s: float, db: float = -25.0) -> dict:
    return {
        "id": sid,
        "start_ms": int(start_s * 1000),
        "end_ms": int(end_s * 1000),
        "text": f"s{sid}",
        "loudness_db": db,
    }


TOPICS = [
    {"idx": 0, "name": "Integration by parts", "scope_note": "", "discovered": False},
    {"idx": 1, "name": "Substitution", "scope_note": "", "discovered": False},
    {"idx": 2, "name": "Partial fractions", "scope_note": "", "discovered": False},
    {"idx": 3, "name": "Limits", "scope_note": "", "discovered": True},
]


def test_minutes_share_and_off_topic_are_summed_in_code() -> None:
    segments = [
        seg(1, 0, 360),  # 6 min on topic 0
        seg(2, 360, 660),  # 5 min on topic 1
        seg(3, 660, 700),  # 40 s on topic 1 -> 5.7 min in total
        seg(4, 700, 790),  # 1.5 min on topic 3, discovered by stage 1
        seg(5, 790, 850),  # 1 min off topic
        seg(6, 850, 880),  # 30 s the model did not label: off topic
    ]
    labels = {1: 0, 2: 1, 3: 1, 4: 3, 5: -1}
    rows, off_topic = metrics.topic_minutes(TOPICS, labels, segments)
    assert [r["actual_minutes"] for r in rows] == [6.0, 5.7, 0.0, 1.5]
    assert rows[1]["segment_ids"] == [2, 3]
    assert [r["discovered"] for r in rows] == [False, False, False, True]
    # Talk time as a share of the session (0 to 880 s), in code.
    assert [r["share_of_session_pct"] for r in rows] == [40.9, 38.6, 0.0, 10.2]
    assert off_topic == 1.5
    # No planned minutes and no status words: a plan names topics only.
    assert not {"planned_minutes", "status"} & set(rows[0])
    # Not found: a planned topic with no segment and no question.
    assert metrics.not_found(rows, []) == ["Partial fractions"]
    asked = [{"topic_idx": 2}]
    assert metrics.not_found(rows, asked) == []  # a question about it counts


def test_evidence_check_drops_a_question_with_a_bad_segment_id() -> None:
    window = {10, 11, 12}
    good = QaPair(
        question_segment_ids=[10],
        answer_segment_ids=[11],
        outcome="deferred",
        topic_idx=1,
    )
    bad_id = good.model_copy(update={"answer_segment_ids": [999]})
    no_answer = good.model_copy(update={"answer_segment_ids": []})
    no_question = good.model_copy(update={"question_segment_ids": []})
    unanswered = no_answer.model_copy(update={"outcome": "no_answer"})
    off_plan = good.model_copy(update={"topic_idx": 3})
    assert metrics.check_question(good, window, topic_count=3)
    assert not metrics.check_question(bad_id, window, 3)
    assert not metrics.check_question(no_answer, window, 3)  # deferred needs evidence
    assert not metrics.check_question(no_question, window, 3)
    assert metrics.check_question(unanswered, window, 3)
    assert not metrics.check_question(off_plan, window, 3)  # no topic 3


def test_evidence_check_drops_labels_outside_the_window_or_plan() -> None:
    kept, dropped = metrics.check_labels(
        [(10, 0), (11, -1), (12, 3), (99, 0)], {10, 11, 12}, topic_count=3
    )
    assert kept == {10: 0, 11: -1}
    assert dropped == 2


def test_raised_voice_fires_at_the_threshold_not_below() -> None:
    segments = [seg(i, i, i + 1, db=-30.0) for i in range(5)]
    segments.append(seg(5, 5, 6, db=-18.0))  # exactly 12 dB over the median
    segments.append(seg(6, 6, 7, db=-18.1))  # 11.9 dB over
    flagged = metrics.raised_voice(segments, db_over_median=12)
    assert [f["segment_id"] for f in flagged] == [5]
    assert flagged[0] == {"segment_id": 5, "at_ms": 5000, "db_over_median": 12.0}


def test_the_pause_summary_counts_and_totals_the_timeline_pauses() -> None:
    # Which stretches are pauses is speech.pauses' job (tests/
    # test_lecture_speech.py); this is the summary of the ones it found.
    segments = [seg(1, 0, 10), seg(2, 50, 60), seg(3, 81, 90), seg(4, 175, 180)]
    quiet = [
        # Starts 20 s after segment 1 ends: Silero heard 20 s more of
        # speech than Whisper transcribed. The summary just reports it.
        {"start_ms": 30_000, "end_ms": 50_000},
        {"start_ms": 60_000, "end_ms": 81_000},
        {"start_ms": 90_000, "end_ms": 175_000},
    ]
    out = metrics.pauses(metrics.timeline(segments, None, quiet), 20)
    assert out == {
        "min_s": 20,
        "count": 3,
        "total_s": 126,
        "items": [
            {"start_ms": 30_000, "end_ms": 50_000, "duration_s": 20},
            {"start_ms": 60_000, "end_ms": 81_000, "duration_s": 21},
            {"start_ms": 90_000, "end_ms": 175_000, "duration_s": 85},
        ],
    }
    # One rule: the timing has no separate "dead time" any more.
    assert "dead_time_s" not in lecture_settings_fields()


def lecture_settings_fields() -> set[str]:
    from vaani.config import LectureSettings

    return set(LectureSettings.model_fields)


def test_windows_group_by_start_and_skip_empty_ones() -> None:
    segments = [seg(1, 10, 20), seg(2, 590, 610), seg(3, 1300, 1310)]
    groups = metrics.windows(segments, window_minutes=10, overlap_minutes=0)
    assert [[s["id"] for s in g] for g in groups] == [[1, 2], [3]]


def test_each_window_repeats_the_last_minutes_of_the_one_before() -> None:
    segments = [
        seg(1, 60, 70),  # 1:00, window 0 only
        seg(2, 490, 500),  # 8:10, in window 0's last 2 minutes
        seg(3, 610, 620),  # 10:10, window 1
        seg(4, 1300, 1310),  # 21:40, window 2 (8:00 after 1200 s: no overlap)
    ]
    groups = metrics.windows(segments, window_minutes=10, overlap_minutes=2)
    assert [[s["id"] for s in g] for g in groups] == [[1, 2], [2, 3], [4]]


def test_a_question_found_in_two_windows_is_kept_once_the_later_one() -> None:
    first = {"question_segment_ids": [7], "outcome": "no_answer_found", "at_ms": 1}
    other = {"question_segment_ids": [3], "outcome": "answer_found", "at_ms": 0}
    later = {"question_segment_ids": [7, 8], "outcome": "answer_found", "at_ms": 1}
    merged = metrics.merge_question([other, first], later)
    assert merged == [other, later]  # shares segment 7 with `first`


def test_timing_uses_the_recording_clock_when_known(tmp_path) -> None:
    lecture = {
        "scheduled_start": "2026-12-03T10:00:00+05:30",
        "scheduled_end": "2026-12-03T11:00:00+05:30",
        "recording_started_at": "2026-12-03T10:05:00+05:30",
    }
    segments = [seg(1, 420, 430), seg(2, 1000, 3000)]
    out = metrics.timing(lecture, segments, lecture_settings(tmp_path))
    assert out["scheduled_minutes"] == 60.0
    assert out["actual_start"] == "2026-12-03T10:12:00+05:30"
    assert out["late_minutes"] == 12.0
    assert out["actual_minutes"] == pytest.approx(43.0)
    assert "dead_time" not in out
    out = metrics.timing(
        {**lecture, "recording_started_at": None}, segments, lecture_settings(tmp_path)
    )
    assert out["actual_start"] is None and out["late_minutes"] is None


def test_gaps_are_the_failed_chunks() -> None:
    chunks = [
        {"offset_ms": 0, "duration_ms": 30_000, "status": "done"},
        {"offset_ms": 30_000, "duration_ms": 0, "status": "failed"},
    ]
    assert metrics.gaps(chunks, chunk_seconds=30) == [
        {"start_ms": 30_000, "end_ms": 60_000}
    ]


def test_timeline_splits_at_pauses_and_topic_changes() -> None:
    segments = [seg(1, 0, 10), seg(2, 12, 20), seg(3, 40, 50), seg(4, 50, 55)]
    quiet = [{"start_ms": 20_000, "end_ms": 40_000}]  # measured: speech.pauses
    line = metrics.timeline(segments, {1: 0, 2: 0, 3: 0, 4: -1}, quiet)
    assert [(e["kind"], e.get("topic_idx"), e.get("segment_ids")) for e in line] == [
        ("speech", 0, [1, 2]),
        ("pause", None, None),
        ("speech", 0, [3]),
        ("speech", -1, [4]),  # same speech run, new topic: a new block
    ]
    assert line[1] == {"kind": "pause", "start_ms": 20_000, "end_ms": 40_000}
    assert metrics.pauses(line, 20)["items"] == [
        {"start_ms": 20_000, "end_ms": 40_000, "duration_s": 20}
    ]
    # Before stage 1 (no labels), blocks split at pauses only.
    assert [e.get("topic_idx") for e in metrics.timeline(segments, None, quiet)] == [
        None,
        None,
        None,
    ]


def test_a_pause_inside_one_segment_follows_its_block() -> None:
    # A Groq segment with speech at both ends and 25 s of silence between.
    segments = [seg(1, 0, 30), seg(2, 31, 40)]
    quiet = [{"start_ms": 2_000, "end_ms": 27_000}]
    line = metrics.timeline(segments, None, quiet)
    assert [(e["kind"], e.get("segment_ids")) for e in line] == [
        ("speech", [1]),
        ("pause", None),
        ("speech", [2]),
    ]
    # The same inside the LAST segment: placed after the final block.
    line = metrics.timeline(segments[:1], None, quiet)
    assert [e["kind"] for e in line] == ["speech", "pause"]
