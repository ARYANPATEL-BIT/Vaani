"""The interview planner: ONE model request writes every question of an
interview; code decides how many, and checks each one (plan_checks.py).

1. `catalog` numbers what the model may name: lectures L1..L8, each one's
   judged topics by their own index (T0, T1, ...), and every concept C1..Cn,
   eligible or not (sources.py). The model answers with these short ids
   only; code maps them back to lecture ids, topics and concept names.
2. `targets` (code): how many questions, how many cross-lecture ones, and
   each lecture's quota (sources.quotas). Each lecture is asked for its
   quota plus [interview].spare_per_lecture, so a question code drops can be
   replaced by another grounded one.
3. `messages`: the material per lecture: concepts (TAUGHT and NOT TAUGHT),
   each topic's allowed lines, the class's own taught questions with their
   key points and lines, and the study-notes sections, only for topics with
   at least one taught concept. Everything is in segment ids, so every key
   point the model writes can name the lines it comes from.
4. `plan`: the request, through lectures/model.ModelCaller: the process's
   one Pacer, one retry on a failed request and one on an invalid reply.

The model writes text (questions, hints, key points). Code checks every id,
count and citation, picks the questions and orders them (plan_checks.py).
"""

import asyncio
from typing import Any

from vaani.config import InterviewSettings
from vaani.interviews import plan_checks, sources
from vaani.interviews.plan_checks import TYPES, PlannedQuestion
from vaani.lectures.model import ModelCaller
from vaani.lectures.prompts import Strict, list_schema
from vaani.providers.base import Message


class PlanReply(Strict):
    # Untyped on purpose: one bad entry must not make the whole reply
    # invalid. The schema the PROMPT shows (list_schema) still describes each
    # entry exactly; code checks them one by one.
    questions: Any


def catalog(lectures: list[dict]) -> dict:
    """`lectures`: [{lecture_id, title, subject, report}] in the student's
    order. Returns {"lectures": [...], "concepts": {"C1": {...}}}."""
    out: dict = {"lectures": [], "concepts": {}}
    for n, lecture in enumerate(lectures, 1):
        alias = f"L{n}"
        topics = sources.material(lecture["report"])
        for topic in topics:
            for c in topic["concepts"]:
                cid = f"C{len(out['concepts']) + 1}"
                c["id"] = cid
                out["concepts"][cid] = {
                    "lecture": alias,
                    "lecture_id": lecture["lecture_id"],
                    "topic_idx": topic["idx"],
                    "topic": topic["name"],
                    "concept_idx": c["idx"],
                    "concept": c["name"],
                    "eligible": c["eligible"],
                }
        out["lectures"].append(
            {
                "alias": alias,
                "lecture_id": lecture["lecture_id"],
                "title": lecture["title"],
                "subject": lecture["subject"],
                "topics": topics,
                "eligible": sum(t["eligible"] for t in topics),
            }
        )
    return out


def targets(cat: dict, settings: dict, cfg: InterviewSettings) -> dict:
    """How many questions in all (never more than there are taught
    concepts), how many cross-lecture (multi mode only), each lecture's
    quota of single-lecture questions, and how many to ask it for."""
    counts = [lec["eligible"] for lec in cat["lectures"]]
    total = min(settings["question_count"], sum(counts))
    cross = 0
    if len(counts) >= 2:
        cross = min(cfg.max_cross_questions, max(0, total - len(counts)))
    quota = sources.quotas(counts, total - cross)
    ask = [
        min(q + cfg.spare_per_lecture, c) for q, c in zip(quota, counts, strict=True)
    ]
    return {"total": total, "cross": cross, "quota": quota, "ask": ask}


def messages(
    cat: dict, goal: dict, settings: dict, cfg: InterviewSettings
) -> list[Message]:
    per_lecture = "; ".join(
        f"{lec['alias']}: exactly {n}"
        for lec, n in zip(cat["lectures"], goal["ask"], strict=True)
    )
    if goal["cross"]:
        cross = (
            f"- Up to {goal['cross']} cross-lecture questions, each joining one "
            "TAUGHT concept of one lecture with one TAUGHT concept of a "
            "different lecture (compare them, or use both together). Use "
            "concepts no other question uses.\n"
        )
    else:
        cross = "- No cross-lecture questions.\n"
    level = (
        "Mix them, roughly a third each."
        if settings["difficulty"] == "mixed"
        else f"Every question: {settings['difficulty']}."
    )
    low, high = cfg.min_outline_points, cfg.max_outline_points
    system = (
        "You plan a mock technical interview for a student, at the level of a "
        "real internship or job interview (for example at Google): questions "
        "that make the student apply an idea, explain how something works, "
        "compare trade-offs, design something small or find what is wrong in "
        "a situation, not only recall a definition.\n\n"
        "HARD RULE: ask ONLY about concepts listed as TAUGHT in the material, "
        "and build every key point ONLY from what the material shows was "
        "taught (the concepts, the class's own questions and key points, the "
        "study notes). Never ask about a concept listed as NOT TAUGHT, and "
        "never add facts the material does not contain.\n\n"
        "The user message is the material: each lecture (L1, L2, ...), its "
        "topics (T0, T1, ...), each topic's concepts by id (C1, C2, ...) and "
        "the lines each topic may cite, as segment ids.\n\n"
        "Write:\n"
        f"- Single-lecture questions, per lecture: {per_lecture}.\n"
        f"{cross}"
        "- Never two questions on the same concept.\n"
        "Each question:\n"
        "- sources: [{lecture, topic, concept}]: one entry; a cross-lecture "
        "question has two, from two different lectures.\n"
        f"- type: one of {', '.join(TYPES)}. Mix the types.\n"
        f"- difficulty: easy, medium or hard. {level}\n"
        "- question: one clear question in English, as an interviewer would "
        "say it aloud: no lists, no code, at most about 40 words, and it "
        "does not give the answer away.\n"
        "- hint: one short English sentence that nudges the student toward "
        "the answer without stating any key point.\n"
        f"- key_points: {low} to {high} points a good answer contains, in "
        "English, each with cites: [{lecture, segment_ids}]: the lines that "
        "teach that point, ONLY from the allowed lines of the question's own "
        "topic. Every key point cites at least one line. The key points of a "
        "cross-lecture question cite lines of both its lectures.\n"
        "Order the questions from easy to hard.\n\n"
        "Reply with JSON only, no prose and no code fences, matching this "
        f"JSON Schema:\n{list_schema('questions', PlannedQuestion)}"
    )
    return [Message("system", system), Message("user", _material(cat))]


def estimate_tokens(request: list[Message]) -> int:
    """Characters / 4, the estimate stage 1 uses (lectures/structure.py)."""
    return sum(len(m.content) for m in request) // 4


async def plan(
    caller: ModelCaller,
    cat: dict,
    goal: dict,
    settings: dict,
    cfg: InterviewSettings,
    cancel: asyncio.Event,
) -> plan_checks.Picked:
    """One request (plus ModelCaller's retries), then code's checks.
    Raises lectures.model.StepFailed when no valid reply came."""
    reply = await caller.ask(messages(cat, goal, settings, cfg), PlanReply, cancel)
    return plan_checks.pick(reply.questions, cat, goal, settings, cfg)


def _material(cat: dict) -> str:
    out: list[str] = []
    for lec in cat["lectures"]:
        out.append(f"{lec['alias']}: {lec['title']} (subject: {lec['subject']})")
        for topic in lec["topics"]:
            out += _topic(topic)
        out.append("")
    return "\n".join(out)


def _topic(topic: dict) -> list[str]:
    state = {True: "completed", False: "continues next class", None: ""}
    note = state[topic["completed"]]
    out = [f"  T{topic['idx']}: {topic['name']}" + (f" ({note})" if note else "")]
    taught = [c for c in topic["concepts"] if c["eligible"]]
    other = [c for c in topic["concepts"] if not c["eligible"]]
    if other:
        out.append(
            "    NOT TAUGHT (never ask): "
            + "; ".join(f"{c['id']}: {c['name']} ({c['status']})" for c in other)
        )
    if not taught:
        out.append("    No taught concepts: no question on this topic.")
        return out
    out.append(f"    allowed lines: {sorted(topic['allowed'])}")
    out.append("    TAUGHT concepts:")
    out += [f"      {c['id']}: {c['name']} [lines {c['segment_ids']}]" for c in taught]
    ids = {c["name"]: c["id"] for c in topic["concepts"]}
    if topic["questions"]:
        out.append("    The class's own questions (key points | lines):")
        for q in topic["questions"]:
            cid = ids.get(q["concept"], "?")
            points = "; ".join(q["key_points"])
            out.append(
                f"      - ({cid}) {q['question']} | {points} | {q['segment_ids']}"
            )
    if topic["sections"]:
        out.append("    Study notes (what the teacher said):")
        for s in topic["sections"]:
            out.append(f"      {s['heading']} [lines {s['segment_ids']}]")
            out += [f"        - {p}" for p in s["points"]]
    return out
