"""Detailed study notes: one model request per topic that has segments,
after stage 2. They replace stage 3's old key points.

Input per request: the topic's name, its scope note, the audience, and ONLY
that topic's transcript segments (the ones stage 1 labelled with it). Output
(StudyNotes): sections, each a heading, the points the teacher made (the
explanations, definitions, examples, analogies, formulas and worked steps,
in the teacher's order) and the segment ids they come from.

The hard rule, in the prompt: write only what the teacher said. No extra
facts, no corrections of the teacher's content; where the transcript is
unclear, "[unclear in recording]". Code cannot check every word against that
rule, but it checks what it can: a section citing no segment, or one outside
its own topic's request, is dropped and counted (evidence check). So every
section kept points at real lines of this topic.

"Not taught in this lecture" (`not_taught`) is built in code from stage 2,
with no request of its own: the not_covered concepts, each with stage 2's
one-line "what it is" (a model line, so ai_generated), and, apart from them,
the planned_for_later ones ("planned for a later class").

Each topic's request is independent and gets one retry (model.ModelCaller):
one that fails twice costs only that topic's notes ("notes.<idx>" in the
report's errors, its name in `unavailable`).
"""

import asyncio

from pydantic import Field

from vaani.lectures import prompts
from vaani.lectures.model import ModelCaller, StepFailed
from vaani.lectures.prompts import Strict
from vaani.providers.base import Message

UNCLEAR = "[unclear in recording]"


class Section(Strict):
    heading: str
    points: list[str] = Field(min_length=1)
    segment_ids: list[int]


class StudyNotes(Strict):
    sections: list[Section] = Field(min_length=1)


def messages(lecture: dict, row: dict, segments: list[dict]) -> list[Message]:
    scope = f" Today's scope: {row['scope_note']}." if row["scope_note"] else ""
    system = (
        "You write study notes for ONE topic of a recorded class, for the "
        f"students who were there. Topic: {row['name']}.{scope} Audience: "
        f"{lecture['audience']}.\n\n"
        "The user message holds this topic's transcript lines only, each "
        "`[segment_id] text`, in Hindi, English or both, without speaker "
        "labels.\n\n"
        "HARD RULE: write ONLY what the teacher said in these lines. Do not "
        "add facts, examples or steps the teacher did not give, and do not "
        "correct or improve the teacher's content, even if it is wrong or "
        f"incomplete. Where a line is unclear or garbled, write {UNCLEAR} "
        "instead of guessing.\n\n"
        "- sections: the topic as taught, in the teacher's order, split into "
        "sections with short headings. Each section's points are the "
        "explanations, definitions, examples, analogies, formulas and worked "
        "steps the teacher gave, written as clear study notes (full "
        "sentences, a formula written out as given, worked steps in order). "
        "segment_ids: the lines each section comes from.\n\n"
        "Use only segment ids from the lines given. "
        f"{prompts.language_rule(lecture)} Reply with JSON only, no "
        "prose and no code fences, matching this JSON Schema:\n"
        f"{prompts.schema(StudyNotes)}"
    )
    return [Message("system", system), Message("user", prompts.lines(segments))]


async def write_all(
    caller: ModelCaller,
    lecture: dict,
    rows: list[dict],
    segments: list[dict],
    cancel: asyncio.Event,
) -> tuple[list[dict], list[str], int, dict[str, str]]:
    """One request per topic with segments, one at a time. Returns the notes
    per topic, the topics whose request failed, how many sections the
    evidence check dropped, and an error per failed topic."""
    detailed: list[dict] = []
    unavailable: list[str] = []
    dropped = 0
    errors: dict[str, str] = {}
    for row in rows:
        ids = set(row["segment_ids"])
        own = [s for s in segments if s["id"] in ids]  # ONLY this topic's lines
        if not own:
            continue
        try:
            answer = await caller.ask(messages(lecture, row, own), StudyNotes, cancel)
        except StepFailed as exc:
            unavailable.append(row["name"])
            errors[f"notes.{row['idx']}"] = str(exc)
            continue
        sections = [
            {
                "heading": s.heading,
                "points": s.points,
                "segment_ids": s.segment_ids,
                "ai_generated": True,
            }
            for s in answer.sections
            if s.segment_ids and set(s.segment_ids) <= ids
        ]
        dropped += len(answer.sections) - len(sections)
        if sections:
            detailed.append(
                {
                    "topic_idx": row["idx"],
                    "topic": row["name"],
                    "discovered": row["discovered"],
                    "sections": sections,
                    "ai_generated": True,
                }
            )
    return detailed, unavailable, dropped, errors


def not_taught(assessment: dict) -> dict:
    """From stage 2's checked concepts: what this lecture did not teach."""
    out: dict = {"not_covered": [], "planned_for_later": []}
    for t in sorted(assessment["topics"], key=lambda t: t["idx"]):
        for c in t["concepts"]:
            if c["status"] == "not_covered":
                out["not_covered"].append(
                    {
                        "topic_idx": t["idx"],
                        "topic": t["name"],
                        "concept": c["concept"],
                        "what_it_is": c["what_it_is"],
                        "ai_generated": True,
                    }
                )
            elif c["status"] == "planned_for_later":
                out["planned_for_later"].append(
                    {
                        "topic_idx": t["idx"],
                        "topic": t["name"],
                        "concept": c["concept"],
                        "ai_generated": True,
                    }
                )
    return out
