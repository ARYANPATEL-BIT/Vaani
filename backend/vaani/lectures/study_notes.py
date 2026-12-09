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

INTERVIEW QUESTIONS ride in the same reply (no request of their own): the
prompt lists the topic's stage 2 concepts, and the model writes questions
for them, "taught" (from these lines) or "beyond" (general knowledge).
questions.py checks them one by one, so a bad question never costs the
notes. A topic stage 2 could not judge has no concept list: its notes are
written, with no questions.
"""

import asyncio
import logging
from typing import Any

from pydantic import Field

from vaani.config import LectureSettings
from vaani.lectures import interview_prompt, json_schemas, prompts, questions
from vaani.lectures.model import ModelCaller, StepFailed
from vaani.lectures.prompts import Strict
from vaani.providers.base import Message

UNCLEAR = "[unclear in recording]"
log = logging.getLogger("vaani.lectures.study_notes")


class Section(Strict):
    heading: str
    points: list[str] = Field(min_length=1)
    segment_ids: list[int]


class StudyNotes(Strict):
    sections: list[Section] = Field(min_length=1)
    # Untyped on purpose (Any): if it were list[Question], one bad question
    # would make the whole reply invalid and could cost the topic its notes.
    # The schema the PROMPT shows still describes each question exactly;
    # questions.check validates them one by one. Missing: no questions.
    questions: Any = Field(
        default=[],
        json_schema_extra={
            "type": "array",
            "items": questions.Question.model_json_schema(),
        },
    )


class StudyNotesCompletion(StudyNotes):
    """The reply for a lecture finished with schema v9 (completion.py): the
    same, plus a completed topic's "not taught but important for interviews"
    list. Untyped for the same reason as `questions`; questions.
    interview_concepts checks it entry by entry. A lecture from before v9
    keeps StudyNotes, so its prompt is word for word what it was."""

    important_for_interviews: Any = Field(
        default=[],
        json_schema_extra={
            "type": "array",
            "items": questions.InterviewConcept.model_json_schema(),
        },
    )


def messages(
    lecture: dict,
    row: dict,
    segments: list[dict],
    concepts: list[dict],
    cfg: LectureSettings,
) -> list[Message]:
    """`concepts`: the topic's stage 2 concepts (plus, on a completed topic,
    the ones judge.py moved to the interview list); empty when stage 2
    failed for it, and then the model is told to write no questions.
    row["completed"]: the teacher's answer, None before schema v9."""
    completed = row.get("completed")
    shape = StudyNotes if completed is None else StudyNotesCompletion
    scope = f" Today's scope: {row['scope_note']}." if row["scope_note"] else ""
    system = (
        "You write study notes for ONE topic of a recorded class, for the "
        f"students who were there. Topic: {row['name']}.{scope} Audience: "
        f"{lecture['audience']}.\n\n"
        "The user message holds this topic's transcript lines only, each "
        "`[segment_id] text`, in Hindi, English or both, without speaker "
        "labels.\n\n"
        'HARD RULE, for the sections and for every "taught" question: '
        "write ONLY what the teacher said in these lines. Do not "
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
        f"{interview_prompt.rule(concepts, completed, cfg)}\n\n"
        "Use only segment ids from the lines given. "
        f"{prompts.language_rule(lecture)} Reply with JSON only, no "
        "prose and no code fences, matching this JSON Schema:\n"
        f"{prompts.schema(shape)}"
    )
    return [Message("system", system), Message("user", prompts.lines(segments))]


async def write_all(
    caller: ModelCaller,
    lecture: dict,
    rows: list[dict],
    segments: list[dict],
    assessment: dict,
    cfg: LectureSettings,
    cancel: asyncio.Event,
) -> tuple[list[dict], list[str], int, dict[str, str]]:
    """One request per topic with segments, one at a time. Returns the notes
    (and interview questions) per topic, the topics whose request failed,
    how many sections and questions the checks dropped, and an error per
    failed topic. `assessment`: stage 2's result, for each topic's concepts."""
    judged = {t["idx"]: t for t in assessment["topics"]}
    detailed: list[dict] = []
    unavailable: list[str] = []
    dropped = 0
    errors: dict[str, str] = {}
    for row in rows:
        ids = set(row["segment_ids"])
        own = [s for s in segments if s["id"] in ids]  # ONLY this topic's lines
        if not own:
            continue
        completed = row.get("completed")  # None: before schema v9
        topic = judged.get(row["idx"])  # None: stage 2 failed for it
        concepts = topic["concepts"] if topic else []
        moved = topic["for_interviews"] if topic else []
        # On a completed topic, the concepts judge.py moved off the
        # checklist are listed too (numbered after it), as interview ones.
        listed = concepts + [
            {"concept": m["concept"], "status": "for_interviews"} for m in moved
        ]
        shape = StudyNotes if completed is None else StudyNotesCompletion
        schema = (
            json_schemas.STUDY_NOTES
            if completed is None
            else json_schemas.STUDY_NOTES_COMPLETION
        )
        try:
            answer = await caller.ask(
                messages(lecture, row, own, listed, cfg), shape, cancel, schema
            )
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
        extra, lost = questions.interview_concepts(
            getattr(answer, "important_for_interviews", []), moved, completed, cfg
        )
        dropped += lost
        # The questions may name an interview entry by its index after the
        # checklist; a dropped entry is None there, so naming it drops too.
        named = concepts + [
            None if e is None else {**e, "status": "for_interviews"} for e in extra
        ]
        asked, lost = questions.check(answer.questions, named, ids, cfg, completed)
        dropped += lost
        log.info(
            "study notes topic %d: %d questions kept, %d dropped",
            row["idx"],
            len(asked),
            lost,
        )
        if sections:
            entry = {
                "topic_idx": row["idx"],
                "topic": row["name"],
                "discovered": row["discovered"],
                "sections": sections,
                # Optional in report v3: absent in reports before
                # LECTURE API v0.8; [] when none survived the checks.
                "questions": asked,
                "ai_generated": True,
            }
            if completed is not None:  # LECTURE API v0.9: absent before v9
                entry["completed"] = completed
                entry["important_for_interviews"] = [
                    {
                        "concept": e["concept"],
                        "summary": e["summary"],
                        "from_class": False,
                        "ai_generated": True,
                    }
                    for e in extra
                    if e is not None
                ]
            detailed.append(entry)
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
