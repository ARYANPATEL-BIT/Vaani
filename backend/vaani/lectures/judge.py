"""Stage 2, judge each topic: one model request per topic that has segments.

Input per request: the session's purpose, audience and expectations, the
topic's name and its "today's scope" note, ONLY that topic's segments (those
stage 1 labelled with it, plus the segments of its Q&A pairs), and those
Q&A pairs. Output: TopicJudgement below.

Why per topic: a request about one topic is short, so the model's attention
is on that topic's lines and this audience, and the requests are
independent. If one fails twice (model.ModelCaller.ask), only that topic is
"assessment unavailable"; every other topic is still judged.

CONCEPTS. The model lists the concepts this topic should include for THIS
audience and expectations, each one covered (with the segment ids that
teach it), not_covered, or planned_for_later (the scope note says it comes
in a later session). Code then checks each one (`_concepts`):
  * a "covered" concept citing no segment, or one outside this topic's
    request, keeps its name but loses the claim: status "unverified", no
    ids, counted. The reader still sees what the model thought was taught,
    marked as not backed by the transcript.
  * "planned_for_later" needs a scope note: with none, nothing said the
    concept was meant for later, so it is not_covered.
  * THE TEACHER'S ANSWER WINS (completion.py). For a topic the teacher
    marked completed, nothing is "for later". A planned_for_later concept
    becomes not_covered (and can turn on needs_more_time) only when the
    teacher typed the expectations, the bar it is judged by. When the
    expectations were AI-inferred, that bar is a guess, so the concept is
    taken out of the checklist and handed to the study notes as "not
    taught but important for interviews" (`for_interviews`) instead: it
    does not affect the time verdict. A topic not completed, or a lecture
    from before schema v9, keeps planned_for_later as before.

IMPROVEMENT TIPS are checked one by one (`_tips`), not by the shape: a tip
that is not a non-empty string (the model sometimes writes an object), or a
4th tip, is dropped and counted with the other dropped findings. Checked by
the shape, one bad tip made the whole reply invalid, and after the retry the
topic lost its concept list for the sake of a tip.

What stays in code: `needs_more_time` is true ONLY when at least one concept
is not_covered (planned_for_later and unverified do not count), and the
report then names exactly those concepts. The model is never asked "was the
time enough?": its answer could not be checked, a list of concepts can.
A verdict must name a question of this topic's pairs, or it is dropped and
counted. Topics with no segments get no request at all.
"""

import asyncio
from typing import Any, Literal

from pydantic import Field

from vaani.lectures import json_schemas, prompts
from vaani.lectures.model import ModelCaller, StepFailed
from vaani.lectures.prompts import Strict
from vaani.providers.base import Message


class Concept(Strict):
    concept: str
    status: Literal["covered", "not_covered", "planned_for_later"]
    segment_ids: list[int]
    # One short line on what the concept is. The report shows it only for a
    # not_covered concept, under "Not taught in this lecture", so students
    # know what to study (the study notes themselves never add facts).
    what_it_is: str


class QaVerdict(Strict):
    question_segment_ids: list[int]
    verdict: Literal[
        "correct", "partly_correct", "incorrect", "deferred", "not_answered"
    ]
    explanation: str
    complete_answer_should_include: str


# At most this many improvement tips per topic (the prompt asks for 0 to 3).
MAX_TIPS = 3


class TopicJudgement(Strict):
    concepts: list[Concept] = Field(min_length=1)
    qa_verdicts: list[QaVerdict]
    # Untyped on purpose (Any), like study_notes' questions: one bad tip must
    # not make the whole reply invalid (module doc). The prompt's schema
    # still says "up to 3 strings"; _tips checks each one.
    improvement_tips: Any = Field(
        json_schema_extra={
            "type": "array",
            "items": {"type": "string"},
            "maxItems": MAX_TIPS,
        }
    )


def topic_segments(row: dict, pairs: list[dict], segments: list[dict]) -> list[dict]:
    """The topic's own segments plus every segment its Q&A pairs cite."""
    ids = set(row["segment_ids"])
    for q in pairs:
        ids |= set(q["question_segment_ids"]) | set(q["answer_segment_ids"])
    return [s for s in segments if s["id"] in ids]


def messages(
    lecture: dict,
    row: dict,
    segments: list[dict],
    pairs: list[dict],
    others: list[str],
) -> list[Message]:
    """`others`: the session's other topics. Named so the model leaves them
    out: without them, expectations such as "explain all three laws" made
    the first law's judge list the second and third laws as missing
    (docs/findings/lecture-mode/eval_synthetic_v3_20261205_before_fix.txt)."""
    listed = "\n".join(
        f"- question {q['question_segment_ids']}, answer "
        f"{q['answer_segment_ids']}, outcome {q['outcome']}"
        for q in pairs
    )
    if row["discovered"]:
        scope = "This topic was taught but was not in the plan. No scope note."
    elif row["scope_note"]:
        scope = f"Today's scope, as the teacher planned it: {row['scope_note']}"
    else:
        scope = "No scope note: the whole topic was meant for this session."
    system = (
        "You review ONE topic of a recorded session for the person who "
        f"taught it. Purpose: {lecture['purpose']}. Audience: "
        f"{lecture['audience']}. Expectations (what the audience should be "
        f"able to do afterwards): {lecture['expectations']}\n\n"
        f"Topic: {row['name']}. {scope}\n"
        f"Other topics of this session, judged separately: "
        f"{'; '.join(others) or '(none)'}. The expectations may span the "
        "whole session: take from them only what concerns this topic, and "
        "never list another topic, or a concept that belongs to one, as a "
        "concept of this topic.\n\n"
        "The user message holds this topic's transcript lines only, each "
        "`[segment_id] text`, in Hindi, English or both, without speaker "
        "labels. Judge for THIS audience and THESE expectations, and be "
        "specific to this topic: no generic teaching advice.\n\n"
        "- concepts: the concepts this topic should include for this "
        "audience to meet the expectations (usually 3 to 8, most important "
        "first), each with a status: covered (the lines teach it; "
        "segment_ids: the lines that teach it), not_covered (needed, and "
        "the lines do not teach it; segment_ids empty) or planned_for_later "
        "(ONLY when today's scope says this part comes in a later session; "
        "segment_ids empty). what_it_is: one short line saying what the "
        "concept is, for a student who has not met it.\n"
        "- qa_verdicts: one per question listed below, question_segment_ids "
        "copied from it. verdict: correct, partly_correct or incorrect when "
        "an answer was given (judge its correctness and completeness for "
        "this audience); deferred when the teacher postponed it; "
        "not_answered otherwise. explanation: one or two sentences on why. "
        "complete_answer_should_include: what a complete answer for this "
        "audience contains.\n"
        "- improvement_tips: 0 to 3 specific, actionable tips about what "
        "happened in these lines; an empty list if there is nothing useful "
        "to add.\n\n"
        f"Questions on this topic:\n{listed or '(none: qa_verdicts is empty)'}\n\n"
        "Never quote the transcript and never invent what was said: refer "
        "to it only by segment ids from the lines given. "
        f"{prompts.language_rule(lecture)} Reply with JSON "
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
    inferred: bool,
    cancel: asyncio.Event,
) -> tuple[dict, int, int, dict[str, str]]:
    """Stage 2 for every topic (planned and discovered), one at a time.

    Returns the judged topics, the topics whose request failed and every
    verdict, as {topics, assessment_unavailable, qa_verdicts}; how many
    findings the evidence check dropped; how many covered concepts it marked
    unverified; and an error per topic that failed."""
    out: dict = {"topics": [], "assessment_unavailable": [], "qa_verdicts": []}
    dropped = unverified = 0
    errors: dict[str, str] = {}
    for row in rows:
        pairs = [q for q in questions if q["topic_idx"] == row["idx"]]
        own = topic_segments(row, pairs, segments)
        if not own:
            continue  # no request: metrics.not_found lists it
        try:
            others = [r["name"] for r in rows if r["idx"] != row["idx"]]
            answer = await caller.ask(
                messages(lecture, row, own, pairs, others),
                TopicJudgement,
                cancel,
                json_schemas.TOPIC_JUDGEMENT,
            )
        except StepFailed as exc:
            out["assessment_unavailable"].append(row["name"])
            errors[f"assessment.{row['idx']}"] = str(exc)
            continue
        concepts, marked, moved = _concepts(
            answer, row, {s["id"] for s in own}, inferred
        )
        verdicts, lost = _verdicts(answer, row, pairs)
        tips, bad_tips = _tips(answer.improvement_tips)
        lost += bad_tips
        missing = [c["concept"] for c in concepts if c["status"] == "not_covered"]
        out["topics"].append(
            {
                "idx": row["idx"],
                "name": row["name"],
                "discovered": row["discovered"],
                "scope_note": row["scope_note"],
                "actual_minutes": row["actual_minutes"],
                "concepts": concepts,
                # Code's rule, never the model's: see the module docstring.
                "needs_more_time": bool(missing),
                "not_covered": missing,
                "improvement_tips": tips,
                # Completed topic, inferred expectations: the "for later"
                # concepts, for the study notes' interview list (not shown
                # in the class summary).
                "for_interviews": moved,
                "ai_generated": True,
            }
        )
        out["qa_verdicts"] += verdicts
        dropped += lost
        unverified += marked
    out["qa_verdicts"].sort(key=lambda v: v["at_ms"])
    return out, dropped, unverified, errors


def _tips(raw: object) -> tuple[list[str], int]:
    """The usable tips, and how many were dropped: anything but a non-empty
    string, and any after the first MAX_TIPS good ones. Not a list at all
    counts as one dropped finding."""
    if not isinstance(raw, list):
        return [], 1
    good = [t.strip() for t in raw if isinstance(t, str) and t.strip()]
    return good[:MAX_TIPS], len(raw) - len(good[:MAX_TIPS])


def _concepts(
    answer: TopicJudgement, row: dict, ids: set[int], inferred: bool
) -> tuple[list[dict], int, list[dict]]:
    """The evidence check on concepts and the teacher's completion answer;
    returns the concepts, how many were marked unverified, and the ones
    moved to the interview list."""
    out: list[dict] = []
    moved: list[dict] = []
    marked = 0
    for c in answer.concepts:
        status, cited = c.status, c.segment_ids
        if status == "covered" and not (cited and set(cited) <= ids):
            status, marked = "unverified", marked + 1
        if status == "planned_for_later" and not row["scope_note"]:
            status = "not_covered"  # nothing said it was meant for later
        if status == "planned_for_later" and row.get("completed"):
            if inferred:  # a guessed bar: no time verdict, an interview topic
                moved.append({"concept": c.concept, "what_it_is": c.what_it_is})
                continue
            status = "not_covered"  # the teacher's own bar: it was needed
        out.append(
            {
                "concept": c.concept,
                "status": status,
                "segment_ids": cited if status == "covered" else [],
                "what_it_is": c.what_it_is,
                "ai_generated": True,
            }
        )
    return out, marked, moved


def _verdicts(
    answer: TopicJudgement, row: dict, pairs: list[dict]
) -> tuple[list[dict], int]:
    """Verdicts on this topic's questions, one per pair; the rest dropped."""
    verdicts: list[dict] = []
    seen: set[tuple[int, ...]] = set()
    dropped = 0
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
    return verdicts, dropped
