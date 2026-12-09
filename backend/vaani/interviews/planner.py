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
   each topic's allowed lines, each taught concept with the study-note
   points written on its lines, the class's own taught questions (text,
   concept and lines only) and any other study notes, only for topics with
   at least one taught concept. Everything is in segment ids, so every key
   point the model writes can name the lines it comes from.

   KEY POINTS, three choices from the synthetic lecture's runs
   (scripts/plan_debug.py, 2026-12-09; it teaches each concept in 1 to 3
   lines):
   * the class's questions come WITHOUT their key points. Each stored one
     has a single point, and a model copies an example more readily than it
     follows a rule: shown with them, all 7 planned questions had one point
     and were dropped (2 needed). The prompt shows one worked example with 3
     points instead (EXAMPLE), on a topic no lecture here is about;
   * that alone kept 1 of 7: a concept taught in one line has one taught
     point, and asking for more would push the model to pad with untaught
     content. So an EASY question may have one key point
     ([interview].min_outline_points_easy, as Observe's basic questions);
     medium and hard still need min_outline_points (2);
   * each concept is shown with its study-note points, so when the class
     taught more, the model can see it and write more points.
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

# One question of a made-up class, for the SHAPE only (module doc, step 3):
# three key points, one line cited by two of them. Its topic (heat) is in no
# lecture here, so nothing of it can be copied into a real question; its ids
# are checked like any others, so copied ones would be dropped.
EXAMPLE = (
    "Example of ONE question, from a different class (copy its shape, never "
    "its content or its ids):\n"
    '{"sources": [{"lecture": "L1", "topic": 0, "concept": "C3"}], '
    '"type": "mechanism", "difficulty": "medium", '
    '"question": "Why does a metal spoon left in hot tea feel hot sooner than '
    'a wooden one?", '
    '"hint": "Think about how easily each material passes heat along.", '
    '"key_points": ['
    '{"text": "metal conducts heat far better than wood", '
    '"cites": [{"lecture": "L1", "segment_ids": [4012]}]}, '
    '{"text": "heat travels along the metal to the handle quickly", '
    '"cites": [{"lecture": "L1", "segment_ids": [4012, 4013]}]}, '
    '{"text": "wood is an insulator, so its handle stays cool longer", '
    '"cites": [{"lecture": "L1", "segment_ids": [4013]}]}]}'
)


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
        "taught (the concepts, the class's own questions, the "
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
        "cross-lecture question cite lines of both its lectures. Several key "
        "points may cite the same line. An easy question may have "
        f"{cfg.min_outline_points_easy} key point when the class taught its "
        f"concept as a single point; medium and hard need at least {low}. "
        "Never pad a question with points the material does not teach.\n"
        "Order the questions from easy to hard.\n\n"
        f"{EXAMPLE}\n\n"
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
    # Each taught concept with the study-note points written on its lines
    # (a notes section sharing at least one line with it), so the model can
    # see when the class taught more than one point. Grounding is unchanged:
    # key points still cite allowed lines, checked in plan_checks.py.
    out.append("    TAUGHT concepts (with the study notes on their lines):")
    for c in taught:
        out.append(f"      {c['id']}: {c['name']} [lines {c['segment_ids']}]")
        for s in topic["sections"]:
            if set(s["segment_ids"]) & set(c["segment_ids"]):
                out.append(f"        notes [lines {s['segment_ids']}]:")
                out += [f"          - {p}" for p in s["points"]]
    ids = {c["name"]: c["id"] for c in topic["concepts"]}
    if topic["questions"]:
        # Text, concept and lines only: their single key points are left out
        # on purpose (module doc, step 3).
        out.append("    The class's own questions (concept | question | lines):")
        for q in topic["questions"]:
            cid = ids.get(q["concept"], "?")
            out.append(f"      - ({cid}) {q['question']} | lines {q['segment_ids']}")
    # Notes on no taught concept's lines: still taught material, shown once.
    lines = [set(c["segment_ids"]) for c in taught]
    rest = [
        s
        for s in topic["sections"]
        if not any(set(s["segment_ids"]) & x for x in lines)
    ]
    if rest:
        out.append("    Other study notes (what the teacher said):")
        for s in rest:
            out.append(f"      {s['heading']} [lines {s['segment_ids']}]")
            out += [f"        - {p}" for p in s["points"]]
    return out
