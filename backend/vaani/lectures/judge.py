"""Stage 2, judge each topic: one model request per topic that has segments.

Input per request: the session's purpose, audience and expectations, the
topic's name, planned and actual minutes, ONLY that topic's segments (those
stage 1 labelled with it, plus the segments of its Q&A pairs), and those
Q&A pairs. Output: prompts' shape TopicJudgement below.

Why per topic: a request about one topic is short, so the model's attention
is on that topic's lines and this audience, and the requests are
independent. If one fails twice (model.ModelCaller.ask), only that topic is
"assessment unavailable"; every other topic is still judged.

What stays in code: the time-vs-difficulty mismatch (`mismatch`, actual
minutes against the model's suggested minutes), and the evidence check: a
covered point must cite segments of this topic's request, and a verdict
must name a question of this topic's pairs. Anything else is dropped and
counted. Topics with no segments get no request at all.
"""

import asyncio
from typing import Literal

from pydantic import Field

from vaani.config import LectureSettings
from vaani.lectures import prompts
from vaani.lectures.model import ModelCaller, StepFailed
from vaani.lectures.prompts import Strict
from vaani.providers.base import Message


class Point(Strict):
    point: str
    segment_ids: list[int]


class Depth(Strict):
    score: int = Field(ge=1, le=5)
    reason: str


class QaVerdict(Strict):
    question_segment_ids: list[int]
    verdict: Literal[
        "correct", "partly_correct", "incorrect", "deferred", "not_answered"
    ]
    explanation: str
    complete_answer_should_include: str


class TopicJudgement(Strict):
    difficulty_for_audience: Literal["easy", "medium", "hard"]
    suggested_minutes: float = Field(gt=0)
    depth: Depth
    covered_points: list[Point]
    missing_points: list[str]
    qa_verdicts: list[QaVerdict]
    improvement_tips: list[str] = Field(min_length=2, max_length=3)


def mismatch(actual: float, suggested: float, ratio: float) -> str | None:
    """'too_short' or 'too_long' when actual minutes are off the suggestion
    by more than `ratio` of it; None when they are close enough."""
    if actual < suggested * (1 - ratio):
        return "too_short"
    if actual > suggested * (1 + ratio):
        return "too_long"
    return None


def topic_segments(row: dict, pairs: list[dict], segments: list[dict]) -> list[dict]:
    """The topic's own segments plus every segment its Q&A pairs cite."""
    ids = set(row["segment_ids"])
    for q in pairs:
        ids |= set(q["question_segment_ids"]) | set(q["answer_segment_ids"])
    return [s for s in segments if s["id"] in ids]


def messages(
    lecture: dict, row: dict, segments: list[dict], pairs: list[dict]
) -> list[Message]:
    listed = "\n".join(
        f"- question {q['question_segment_ids']}, answer "
        f"{q['answer_segment_ids']}, outcome {q['outcome']}"
        for q in pairs
    )
    system = (
        "You review ONE topic of a recorded session for the person who "
        f"taught it. Purpose: {lecture['purpose']}. Audience: "
        f"{lecture['audience']}. Expectations (what the audience should be "
        f"able to do afterwards): {lecture['expectations']}\n\n"
        f"Topic: {row['name']}. Planned: {row['planned_minutes']} min. "
        f"Actually spoken about it: {row['actual_minutes']} min.\n\n"
        "The user message holds this topic's transcript lines only, each "
        "`[segment_id] text`, in Hindi, English or both, without speaker "
        "labels. Judge for THIS audience and THESE expectations, and be "
        "specific to this topic: no generic teaching advice.\n\n"
        "- difficulty_for_audience: how hard this topic is for this audience.\n"
        "- suggested_minutes: how many minutes of teaching this audience "
        "needs on this topic to meet the expectations: your own estimate, "
        "not the planned or the actual minutes.\n"
        "- depth: score 1 (only named) to 5 (thorough: explained, with "
        "examples, checked for understanding), and a one-line reason.\n"
        "- covered_points: each point the teacher actually taught, with the "
        "segment_ids of the lines that teach it.\n"
        "- missing_points: what this audience still needs for the "
        "expectations that was not taught. Suggestions, no segment ids.\n"
        "- qa_verdicts: one per question listed below, question_segment_ids "
        "copied from it. verdict: correct, partly_correct or incorrect when "
        "an answer was given (judge its correctness and completeness for "
        "this audience); deferred when the teacher postponed it; "
        "not_answered otherwise. explanation: one or two sentences on why. "
        "complete_answer_should_include: what a complete answer for this "
        "audience contains.\n"
        "- improvement_tips: 2 or 3 specific, actionable tips for teaching "
        "this topic to this audience.\n\n"
        f"Questions on this topic:\n{listed or '(none: qa_verdicts is empty)'}\n\n"
        "Never quote the transcript and never invent what was said: refer "
        "to it only by segment ids from the lines given. Reply with JSON "
        "only, no prose and no code fences, matching this JSON Schema:\n"
        f"{prompts.schema(TopicJudgement)}"
    )
    return [Message("system", system), Message("user", prompts.lines(segments))]


async def judge_all(
    caller: ModelCaller,
    lecture: dict,
    rows: list[dict],
    questions: list[dict],
    segments: list[dict],
    cfg: LectureSettings,
    cancel: asyncio.Event,
) -> tuple[dict, int, dict[str, str]]:
    """Stage 2 for every topic, one at a time. Returns the ai_assessment
    section (without `overall`, which stage 3 writes), how many findings the
    evidence check dropped, and an error per topic that failed."""
    out: dict = {
        "topics": [],
        "not_found_in_recording": [],
        "assessment_unavailable": [],
        "qa_verdicts": [],
    }
    dropped = 0
    errors: dict[str, str] = {}
    for row in rows:
        pairs = [q for q in questions if q["topic_idx"] == row["idx"]]
        own = topic_segments(row, pairs, segments)
        if not own:
            out["not_found_in_recording"].append(row["name"])
            continue  # no request: nothing to judge
        try:
            answer = await caller.ask(
                messages(lecture, row, own, pairs), TopicJudgement, cancel
            )
        except StepFailed as exc:
            out["assessment_unavailable"].append(row["name"])
            errors[f"assessment.{row['idx']}"] = str(exc)
            continue
        topic, verdicts, lost = _checked(answer, row, own, pairs, cfg)
        out["topics"].append(topic)
        out["qa_verdicts"] += verdicts
        dropped += lost
    out["qa_verdicts"].sort(key=lambda v: v["at_ms"])
    return out, dropped, errors


def _checked(
    answer: TopicJudgement,
    row: dict,
    own: list[dict],
    pairs: list[dict],
    cfg: LectureSettings,
) -> tuple[dict, list[dict], int]:
    """The evidence check, and the report's rows for one topic."""
    ids = {s["id"] for s in own}
    points = [
        {"point": p.point, "segment_ids": p.segment_ids, "ai_generated": True}
        for p in answer.covered_points
        if p.segment_ids and set(p.segment_ids) <= ids
    ]
    dropped = len(answer.covered_points) - len(points)
    verdicts: list[dict] = []
    seen: set[tuple[int, ...]] = set()
    for v in answer.qa_verdicts:
        # The pair this verdict is about: it shares a question segment. One
        # verdict per pair; the ids reported are the pair's, from stage 1.
        asked = set(v.question_segment_ids)
        pair = next((q for q in pairs if asked & set(q["question_segment_ids"])), None)
        key = tuple(pair["question_segment_ids"]) if pair else None
        if key is None or key in seen:
            dropped += 1
            continue
        seen.add(key)
        verdicts.append(
            {
                "question_segment_ids": pair["question_segment_ids"],
                "at_ms": pair["at_ms"],
                "topic_idx": row["idx"],
                "verdict": v.verdict,
                "explanation": v.explanation,
                "complete_answer_should_include": v.complete_answer_should_include,
                "ai_generated": True,
            }
        )
    topic = {
        "idx": row["idx"],
        "name": row["name"],
        "difficulty_for_audience": answer.difficulty_for_audience,
        "suggested_minutes": answer.suggested_minutes,
        "actual_minutes": row["actual_minutes"],
        # Computed here, in code, never asked of the model.
        "time_mismatch": mismatch(
            row["actual_minutes"], answer.suggested_minutes, cfg.mismatch_ratio
        ),
        "depth_score": answer.depth.score,
        "depth_reason": answer.depth.reason,
        "covered_points": points,
        "missing_points": answer.missing_points,
        "improvement_tips": answer.improvement_tips,
        "ai_generated": True,
    }
    return topic, verdicts, dropped
