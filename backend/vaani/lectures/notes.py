"""Stage 3, notes: one model request on the checked results, never the
transcript.

Its input is the STRUCTURED results only: the facts code measured (minutes
and share per topic, off-topic minutes, late start, pauses), the Q&A pairs
stage 1 found (segment ids and outcomes) and stage 2's judgements (concepts
and their status, verdicts, tips). Never the raw transcript: stage 3 writes
from what has already been checked, so it cannot pick up a new claim about
what was said, and the request stays small whatever the lecture's length.

The model writes only: 2-3 strengths and at most 3 top improvements. (It
also wrote key points per topic until feat/notes-history; the detailed study
notes, study_notes.py, replaced them.)

Everything else in the report's class summary and educator feedback is
assembled in code (sections.py), so it is there even when this request
fails; then only the strengths and top improvements are missing.
"""

import asyncio
import json

from pydantic import Field

from vaani.lectures import prompts
from vaani.lectures.model import ModelCaller
from vaani.lectures.prompts import Strict
from vaani.providers.base import Message


class Notes(Strict):
    strengths: list[str] = Field(min_length=2, max_length=3)
    top_improvements: list[str] = Field(max_length=3)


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
        "the questions found (by segment id) and a per-topic assessment "
        "(concepts covered, not covered or planned for later; answer "
        "verdicts; tips). You do not see the transcript: use only what the "
        "summary says, and never invent what was said.\n\n"
        "- strengths: 2 or 3 things done well, specific to this session.\n"
        "- top_improvements: at most 3, the most important first, each "
        "specific and actionable for this audience and these expectations; "
        "empty if there is nothing worth changing.\n\n"
        "The expectations can span several sessions. A topic or concept "
        "whose scope note leaves it for a later session (status "
        "planned_for_later) is the plan, not a gap: never suggest teaching "
        "it in this session.\n\n"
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
    cancel: asyncio.Event,
) -> dict:
    """Stage 3: the overall strengths and improvements. Raises StepFailed."""
    answer = await caller.ask(
        messages(results(lecture, measured, assessment)), Notes, cancel
    )
    return {
        "strengths": answer.strengths,
        "top_improvements": answer.top_improvements,
        "ai_generated": True,
    }
