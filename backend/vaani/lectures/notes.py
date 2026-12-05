"""The report's notes: stage 3 (one model request) plus a Q&A list built
in code.

Its input is the STRUCTURED results only: the facts code measured (stage
4: minutes, shares, statuses, late start, pauses), the Q&A pairs stage 1
found (segment ids and outcomes) and stage 2's judgements. Never the raw
transcript: stage 3 writes from what has already been checked, so it cannot
pick up a new claim about what was said, and the request stays small
whatever the lecture's length.

The model writes only: key points taught per topic (each citing segment
ids, which it can only have from stage 2's checked covered points), 2-3
overall strengths and the top 3 improvements. A key point citing an id that
does not exist is dropped and counted.

The Q&A list is NOT the model's (`qa_list`): each question's words and the
teacher's answer are copied from OUR transcript (the answer cut to
[lecture].answer_excerpt_chars), and the verdict is stage 2's. So it needs
no request, and it is there even when stage 3 fails; then only the key
points and the overall section are missing.
"""

import asyncio
import json

from pydantic import Field

from vaani.lectures import prompts
from vaani.lectures.model import ModelCaller
from vaani.lectures.prompts import Strict
from vaani.providers.base import Message


class KeyPoint(Strict):
    topic_idx: int
    point: str
    segment_ids: list[int]


class Notes(Strict):
    key_points: list[KeyPoint]
    strengths: list[str] = Field(min_length=2, max_length=3)
    improvements: list[str] = Field(min_length=1, max_length=3)


def results(lecture: dict, measured: dict, assessment: dict) -> dict:
    """What stage 3 is shown: numbers, ids, outcomes and stage 2's words.
    No transcript text; topic rows lose their (long) segment id lists."""
    return {
        "session": {
            "purpose": lecture["purpose"],
            "audience": lecture["audience"],
            "expectations": lecture["expectations"],
        },
        "facts": {
            "late_minutes": measured["timing"]["late_minutes"],
            "scheduled_minutes": measured["timing"]["scheduled_minutes"],
            "actual_minutes": measured["timing"]["actual_minutes"],
            "off_topic_minutes": measured["off_topic_minutes"],
            "pauses": measured["pauses"],
            "topics": [
                {k: v for k, v in row.items() if k != "segment_ids"}
                for row in measured["topics"]
            ],
        },
        "qa_pairs": [
            {k: q[k] for k in ("question_segment_ids", "topic_idx", "outcome")}
            for q in measured["questions"]
        ],
        "assessment": assessment,
    }


def messages(shown: dict) -> list[Message]:
    system = (
        "You write the closing notes of a recorded session for the person "
        "who taught it. The user message is a JSON summary: measured facts, "
        "the questions found (by segment id) and a per-topic assessment. "
        "You do not see the transcript: use only what the summary says, and "
        "never invent what was said.\n\n"
        "- key_points: the main points taught, per topic (topic_idx), each "
        "with the segment_ids of the covered point(s) it comes from in the "
        "assessment.\n"
        "- strengths: 2 or 3 things done well, specific to this session.\n"
        "- improvements: the top 3 improvements for this audience and these "
        "expectations, most important first, each specific and actionable.\n\n"
        "Reply with JSON only, no prose and no code fences, matching this "
        f"JSON Schema:\n{prompts.schema(Notes)}"
    )
    return [
        Message("system", system),
        Message("user", json.dumps(shown, ensure_ascii=False)),
    ]


async def write_notes(
    caller: ModelCaller,
    lecture: dict,
    measured: dict,
    assessment: dict,
    segments: list[dict],
    cancel: asyncio.Event,
) -> tuple[list[dict], dict, int]:
    """Stage 3. Returns (key points, overall, dropped). Raises StepFailed."""
    answer = await caller.ask(
        messages(results(lecture, measured, assessment)), Notes, cancel
    )
    known = {s["id"] for s in segments}
    names = {row["idx"]: row["name"] for row in measured["topics"]}
    points = [
        {
            "topic_idx": p.topic_idx,
            "topic": names[p.topic_idx],
            "point": p.point,
            "segment_ids": p.segment_ids,
            "ai_generated": True,
        }
        for p in answer.key_points
        if p.topic_idx in names and p.segment_ids and set(p.segment_ids) <= known
    ]
    overall = {
        "strengths": answer.strengths,
        "improvements": answer.improvements,
        "ai_generated": True,
    }
    return points, overall, len(answer.key_points) - len(points)


def qa_list(
    questions: list[dict], verdicts: list[dict], segments: list[dict], limit: int
) -> list[dict]:
    """Every question stage 1 found, in time order, with the teacher's
    answer as said: our transcript and stage 2's verdict, no new model text."""
    text = {s["id"]: s["text"] for s in segments}
    verdict = {tuple(v["question_segment_ids"]): v["verdict"] for v in verdicts}
    return [
        {
            "question_segment_ids": q["question_segment_ids"],
            "question": " ".join(text[i] for i in q["question_segment_ids"]),
            "answer_segment_ids": q["answer_segment_ids"],
            "answer": (
                excerpt(" ".join(text[i] for i in q["answer_segment_ids"]), limit)
                if q["answer_segment_ids"]
                else None
            ),
            # Stage 2's verdict (an AI opinion, from ai_assessment.qa_verdicts),
            # matched by question ids; None if that topic was not judged.
            "verdict": verdict.get(tuple(q["question_segment_ids"])),
            "ai_generated": False,
        }
        for q in questions
    ]


def excerpt(text: str, limit: int) -> str:
    """`text` if it fits in `limit` characters, else cut at the last space
    before the limit (no word is split) with "..." after it."""
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip() + "..."
