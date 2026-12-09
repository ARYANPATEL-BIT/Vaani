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

Top improvements are CROSS-TOPIC only (feat/observe-trust). Stage 2 already
gave each topic its own tips, and the report shows them; stage 3 repeating
one word for word said the same thing twice. So the prompt asks for
patterns across topics, and code (`drop_repeats`) still removes any
improvement whose normalised text is the same as a tip's.

Everything else in the report's class summary and educator feedback is
assembled in code (sections.py), so it is there even when this request
fails; then only the strengths and top improvements are missing.
"""

import asyncio
import json
import logging
import unicodedata

from pydantic import Field

from vaani.lectures import json_schemas, prompts
from vaani.lectures.model import ModelCaller
from vaani.lectures.prompts import Strict
from vaani.providers.base import Message

log = logging.getLogger("vaani.lectures.notes")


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
            "report_language": lecture["report_language"],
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
        "empty if there is nothing worth changing. These are ACROSS topics: "
        "a pattern seen in more than one topic, or about the session as a "
        "whole (its timing, pauses, questions). The per-topic tips "
        "(improvement_tips in the summary) are already shown to the "
        "teacher: never repeat or reword one of them here.\n\n"
        "The expectations can span several sessions. A topic or concept "
        "whose scope note leaves it for a later session (status "
        "planned_for_later) is the plan, not a gap: never suggest teaching "
        "it in this session.\n\n"
        f"{prompts.language_rule(shown['session'])} Reply with JSON only, "
        "no prose and no code fences, matching this "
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
        messages(results(lecture, measured, assessment)),
        Notes,
        cancel,
        json_schemas.NOTES,
    )
    tips = [tip for t in assessment["topics"] for tip in t["improvement_tips"]]
    kept = drop_repeats(answer.top_improvements, tips)
    if len(kept) < len(answer.top_improvements):
        log.info(
            "stage 3: dropped %d top improvements that repeat a tip",
            len(answer.top_improvements) - len(kept),
        )
    return {
        "strengths": answer.strengths,
        "top_improvements": kept,
        "ai_generated": True,
    }


def normalised(text: str) -> str:
    """The text with case, punctuation and spacing ironed out, so "Pause
    after each law." and "pause after each law" compare equal. Works on
    Devanagari too: it removes punctuation and symbol characters by their
    Unicode category (P..., S...), never letters or vowel signs."""
    kept = "".join(
        " " if unicodedata.category(ch)[0] in "PSZ" else ch for ch in text.casefold()
    )
    return " ".join(kept.split())


def drop_repeats(improvements: list[str], tips: list[str]) -> list[str]:
    """The improvements that are not a stage 2 tip again: an improvement
    whose normalised text equals a tip's, or holds it or sits in it as
    whole words (the model adding "Overall, " in front), is dropped."""
    # Spaces around each text, so "use" never matches inside "pause".
    seen = [f" {normalised(t)} " for t in tips if normalised(t)]
    out = []
    for item in improvements:
        own = f" {normalised(item)} "
        if any(own in t or t in own for t in seen):
            continue
        out.append(item)
    return out
