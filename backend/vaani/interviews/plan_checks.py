"""Code's checks on the planner's questions (planner.py), and the pick.

THE "TAUGHT ONLY" GUARANTEE. A question is kept only if code can trace it
to the class: every concept it names is a stage 2 "covered" concept of a
selected lecture (sources.py), and every key point cites segment ids from
the allowed lines of that concept's own topic. A question that fails any
check is DROPPED, and the reason counted (the log and the plan's
`dropped`). Each question is checked on its own: one bad question never
costs the others.

Drop reasons, in the order they are checked:
  malformed                      not the shape asked for, or empty text
  unknown type or difficulty     a label outside TYPES / DIFFICULTIES below
  bad sources                    not 1 source, or 2 from different lectures
  unknown lecture, topic or concept   an id code never gave, or ids that do
                                 not belong together
  concept not taught             a concept listed as NOT TAUGHT
  difficulty not asked for       the student chose one difficulty
  key point count                fewer or more key points than allowed:
                                 [interview] min_outline_points (2) to
                                 max_outline_points (5); an easy question
                                 may have min_outline_points_easy (1)
  key point with no segment ids  a point that cites no line at all
  segment outside its topic      a line outside the allowed lines of the
                                 question's own topic (or another lecture)
  cross question not grounded in both lectures
Then, while picking:
  duplicate concept              a concept an earlier question already took
  over the cross-lecture cap     more cross-lecture questions than allowed
A valid question left over once every slot is full is an unused spare: not
a defect, counted apart. A hint that repeats a key point is removed (the
question stays): `hints_removed`.

THE PICK: single-lecture questions fill each lecture's quota in the model's
order; then the cross-lecture ones; then any slot still empty takes a spare.
Never padding: there is no slot a question that failed a check can fill.
Last, easy -> medium -> hard (a stable sort keeps the model's order within
each difficulty).
"""

import logging
import re
from collections import Counter
from dataclasses import dataclass, field

from pydantic import ValidationError

from vaani.config import InterviewSettings
from vaani.lectures.prompts import Strict

log = logging.getLogger("vaani.interviews.plan_checks")

TYPES = ("conceptual", "mechanism", "trade-off", "scenario", "debugging")
DIFFICULTIES = ("easy", "medium", "hard")  # also the order questions are asked in

MALFORMED = "malformed"
UNKNOWN_LABEL = "unknown type or difficulty"
BAD_SOURCES = "bad sources"
UNKNOWN = "unknown lecture, topic or concept"
NOT_TAUGHT = "concept not taught"
DIFFICULTY = "difficulty not asked for"
KEY_POINT_COUNT = "key point count"
NO_CITE = "key point with no segment ids"
OUTSIDE = "segment outside its topic"
ONE_SIDED = "cross question not grounded in both lectures"
DUPLICATE = "duplicate concept"
OVER_CROSS = "over the cross-lecture cap"


class Cite(Strict):
    lecture: str  # "L1"
    segment_ids: list[int]


class KeyPoint(Strict):
    text: str
    cites: list[Cite]


class Source(Strict):
    lecture: str  # "L1"
    topic: int  # the topic's index in that lecture
    concept: str  # "C4"


class PlannedQuestion(Strict):
    """One question as the model writes it. `type` and `difficulty` are
    plain strings, checked in code: an enum the model got wrong would make
    the question fail validation with a less useful reason."""

    sources: list[Source]
    type: str
    difficulty: str
    question: str
    hint: str
    key_points: list[KeyPoint]


@dataclass
class Picked:
    questions: list[dict]
    dropped: Counter = field(default_factory=Counter)  # reason -> count
    unused_spares: int = 0
    hints_removed: int = 0
    notice: str | None = None


def pick(
    raw: object, cat: dict, goal: dict, settings: dict, cfg: InterviewSettings
) -> Picked:
    out = Picked([])
    valid: list[dict] = []
    for item in raw if isinstance(raw, list) else [raw]:
        try:
            q = PlannedQuestion.model_validate(item)
        except ValidationError:
            out.dropped[MALFORMED] += 1
            continue
        checked = _one(q, cat, settings, cfg)
        if isinstance(checked, str):
            out.dropped[checked] += 1
        else:
            valid.append(checked)
    quota = dict(
        zip((lec["alias"] for lec in cat["lectures"]), goal["quota"], strict=True)
    )
    chosen: list[dict] = []
    used: set[str] = set()  # concept ids already asked about
    filled: Counter = Counter()
    spares: list[dict] = []

    def take(q: dict) -> None:
        chosen.append(q)
        used.update(q["_concepts"])

    for q in (q for q in valid if len(q["_concepts"]) == 1):
        alias = q["_lectures"][0]
        if used & set(q["_concepts"]):
            out.dropped[DUPLICATE] += 1
        elif filled[alias] >= quota[alias]:
            spares.append(q)
        else:
            filled[alias] += 1
            take(q)
    crosses = 0
    for q in (q for q in valid if len(q["_concepts"]) == 2):
        if crosses >= goal["cross"]:
            out.dropped[OVER_CROSS] += 1
        elif used & set(q["_concepts"]):
            out.dropped[DUPLICATE] += 1
        else:
            crosses += 1
            take(q)
    for q in spares:
        if len(chosen) >= goal["total"]:
            out.unused_spares += 1
        elif used & set(q["_concepts"]):
            out.dropped[DUPLICATE] += 1
        else:
            take(q)
    chosen.sort(key=lambda q: DIFFICULTIES.index(q["difficulty"]))
    out.hints_removed = sum(q["hint"] is None for q in chosen)
    out.questions = [
        {k: v for k, v in q.items() if not k.startswith("_")} for q in chosen
    ]
    if len(out.questions) < settings["question_count"]:
        out.notice = f"only {len(out.questions)} questions could be grounded"
    if out.dropped:
        log.warning("planner questions dropped: %s", dict(out.dropped))
    return out


def _one(q, cat: dict, settings: dict, cfg: InterviewSettings) -> dict | str:
    """One question as stored, or the reason it is dropped."""
    if q.type not in TYPES or q.difficulty not in DIFFICULTIES:
        return UNKNOWN_LABEL
    if not q.question.strip():
        return MALFORMED
    lectures = [s.lecture for s in q.sources]
    if len(q.sources) not in (1, 2) or len(set(lectures)) != len(lectures):
        return BAD_SOURCES
    named: list[dict] = []
    for s in q.sources:
        concept = cat["concepts"].get(s.concept)
        if concept is None or (concept["lecture"], concept["topic_idx"]) != (
            s.lecture,
            s.topic,
        ):
            return UNKNOWN
        if not concept["eligible"]:
            return NOT_TAUGHT
        named.append(concept)
    if settings["difficulty"] != "mixed" and q.difficulty != settings["difficulty"]:
        return DIFFICULTY
    points = [p for p in q.key_points if p.text.strip()]
    # An easy question may rest on one taught point (a concept the class
    # taught in one line); medium and hard need at least two.
    low = (
        cfg.min_outline_points_easy
        if q.difficulty == "easy"
        else cfg.min_outline_points
    )
    if not low <= len(points) <= cfg.max_outline_points:
        return KEY_POINT_COUNT
    # alias -> the allowed lines of the question's topic in that lecture
    allowed = {c["lecture"]: _allowed(cat, c) for c in named}
    cited: set[str] = set()
    for p in points:
        if not any(c.segment_ids for c in p.cites):
            return NO_CITE
        for c in p.cites:
            if c.lecture not in allowed or not set(c.segment_ids) <= allowed[c.lecture]:
                return OUTSIDE
            if c.segment_ids:
                cited.add(c.lecture)
    if len(named) == 2 and cited != set(allowed):
        return ONE_SIDED
    ids = {lec["alias"]: lec["lecture_id"] for lec in cat["lectures"]}
    texts = [p.text.strip() for p in points]
    hint = q.hint.strip()
    if not hint or _repeats(hint, texts, cfg.hint_overlap_words):
        hint = None  # the question stays; the interviewer has no hint for it
    return {
        "sources": [
            {
                "lecture_id": c["lecture_id"],
                "topic_idx": c["topic_idx"],
                "topic": c["topic"],
                "concept_idx": c["concept_idx"],
                "concept": c["concept"],
            }
            for c in named
        ],
        "type": q.type,
        "difficulty": q.difficulty,
        "text": q.question.strip(),
        "hint": hint,
        "key_points": [
            {
                "text": text,
                "cites": [
                    {"lecture_id": ids[c.lecture], "segment_ids": sorted(c.segment_ids)}
                    for c in p.cites
                    if c.segment_ids
                ],
            }
            for text, p in zip(texts, points, strict=True)
        ],
        "_concepts": [s.concept for s in q.sources],  # for the pick only
        "_lectures": lectures,
    }


def _allowed(cat: dict, concept: dict) -> set[int]:
    lec = next(x for x in cat["lectures"] if x["alias"] == concept["lecture"])
    topic = next(t for t in lec["topics"] if t["idx"] == concept["topic_idx"])
    return topic["allowed"]


def _repeats(hint: str, points: list[str], n: int) -> bool:
    """True if `hint` has `n` words in a row that one key point also has."""

    def runs(text: str) -> set[tuple[str, ...]]:
        words = re.findall(r"\w+", text.lower())
        return {tuple(words[i : i + n]) for i in range(len(words) - n + 1)}

    said = runs(hint)
    return any(said & runs(p) for p in points)
