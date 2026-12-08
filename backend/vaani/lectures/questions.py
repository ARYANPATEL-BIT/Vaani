"""Interview questions: the shape the model writes, and the checks code runs.

They come back in the SAME reply as a topic's study notes (study_notes.py):
no request of their own. Each question belongs to one concept of the topic's
stage 2 checklist (judge.py), has a level, 2 to 5 key points a good answer
must contain, and a scope:
  * "taught": the lecture's lines cover everything the question needs. Its
    segment_ids must name lines of this topic (the evidence check).
  * "beyond": deeper than the class, or about a concept the class did not
    teach. General knowledge is allowed; it cites no line.

THE ONE RULE: a bad question never costs the topic its notes. So `level`
and `scope` are plain strings in the schema (an enum the model gets wrong
would make the WHOLE reply invalid, and two invalid replies lose the notes
too), and the list itself is untyped in the reply (study_notes.StudyNotes).
`check` validates each question on its own: one that is malformed, names an
unknown level, scope or concept, or fails the evidence check is dropped and
counted; the others and the notes stay.
"""

import logging
from collections import Counter

from pydantic import ValidationError, field_validator

from vaani.config import LectureSettings
from vaani.lectures.prompts import Strict

log = logging.getLogger("vaani.lectures.questions")

# The order a student practises in: simple recall first, design last.
LEVELS = ("basic", "intermediate", "advanced", "scenario")
SCOPES = ("taught", "beyond")
# Concepts NOT taught here: only "beyond" questions for them. for_interviews:
# a completed topic's "not taught but important for interviews" entries.
NOT_TAUGHT = ("not_covered", "planned_for_later", "for_interviews")


class Question(Strict):
    # An index into the topic's concept list, as given in the prompt. The
    # model names the concept by number, never by retyping it: code copies
    # the concept's own name into the report.
    concept_idx: int
    level: str  # one of LEVELS, checked in code (see the docstring)
    scope: str  # one of SCOPES, checked in code
    question: str
    key_points: list[str]
    segment_ids: list[int]  # the lines a taught question rests on; beyond: []

    @field_validator("segment_ids", mode="before")
    @classmethod
    def _null_is_empty(cls, value: object) -> object:
        # Models often send null for "no lines" on a beyond question; it
        # means the same as [], so it must not drop the question.
        return [] if value is None else value


class QuestionV9(Question):
    """A question of a lecture finished with schema v9 (completion.py): the
    same fields, read more leniently, because the shape slips seen in real
    replies dropped whole questions (feat/topic-completion evals):
      * segment_ids left out means no lines (beyond questions often omit it);
      * a key point that is not a string (null, an object) is skipped, and
        the question still needs enough real points to stay.
    A lecture from before v9 keeps Question, so it is checked as before."""

    segment_ids: list[int] = []

    @field_validator("key_points", mode="before")
    @classmethod
    def _strings_only(cls, value: object) -> object:
        if isinstance(value, list):
            return [p for p in value if isinstance(p, str)]
        return value


class InterviewConcept(Strict):
    """One "not taught but important for interviews" entry, as the model
    writes it (general knowledge: it cites no line)."""

    concept: str
    summary: str


def interview_concepts(
    raw: object, moved: list[dict], completed: bool | None, cfg: LectureSettings
) -> tuple[list[dict | None], int]:
    """A topic's "not taught but important for interviews" list, by POSITION:
    first `moved` (stage 2's "for later" concepts of a completed topic whose
    expectations were inferred, judge.py), then the model's entries. A
    dropped or capped entry stays as None, so the questions' concept
    indexes that count past the checklist still point at the right one.
    Only a COMPLETED topic has the list; anything the model wrote for
    another topic is dropped and counted. Returns (list, dropped)."""
    items = raw if isinstance(raw, list) else []
    dropped = 0 if isinstance(raw, list) else 1
    if not completed:
        return [], dropped + len(items)
    out: list[dict | None] = [
        {"concept": m["concept"], "summary": m["what_it_is"], "from": "assessment"}
        for m in moved
    ]
    room = cfg.interview_concepts_max - len(out)
    for item in items:
        try:
            entry = InterviewConcept.model_validate(item)
        except ValidationError:
            out.append(None)
            dropped += 1
            continue
        if not entry.concept.strip() or not entry.summary.strip():
            out.append(None)
            dropped += 1
        elif room <= 0:
            out.append(None)  # over the cap: not a dropped finding
        else:
            out.append(
                {"concept": entry.concept, "summary": entry.summary, "from": "model"}
            )
            room -= 1
    return out, dropped


def check(
    raw: object,
    concepts: list[dict | None],
    ids: set[int],
    cfg: LectureSettings,
    completed: bool | None = None,
) -> tuple[list[dict], int]:
    """The questions of one topic's reply, checked, ordered and capped.

    `raw`: the reply's "questions" value, as the model sent it. `concepts`:
    this topic's stage 2 concepts, then (a completed topic only) its
    interview concepts, None where one was dropped. `ids`: this topic's
    segment ids. `completed`: the teacher's answer (completion.py); None for
    a lecture from before schema v9, which keeps the rules above. False:
    taught questions only, every beyond one dropped and counted. True:
    taught and beyond, with questions_beyond_reserved slots kept for beyond.
    Returns the questions kept, and how many were dropped as malformed or
    ungrounded (they count in the report's dropped_findings)."""
    if not isinstance(raw, list):
        log.warning("questions is not a list: none kept, the notes stay")
        return [], 1
    kept: list[dict] = []
    why: Counter[str] = Counter()  # why each dropped question was dropped
    for item in raw:
        question = _one(item, concepts, ids, cfg, completed)
        if completed is False and isinstance(question, dict):
            if question["scope"] == "beyond":
                question = "beyond, topic not completed"
        if isinstance(question, str):
            why[question] += 1
        else:
            kept.append(question)
    if why:
        # Reasons only, never the question's text: the log stays ASCII.
        log.warning("questions dropped: %s", dict(why))
    return _capped(_ordered(kept), cfg, completed), sum(why.values())


def _one(
    item: object,
    concepts: list[dict | None],
    ids: set[int],
    cfg: LectureSettings,
    completed: bool | None,
) -> dict | str:
    """One question as the report stores it, or why it is dropped (a short
    reason, for the log)."""
    try:
        shape = Question if completed is None else QuestionV9
        q = shape.model_validate(item)
    except ValidationError as exc:
        # A missing field, a wrong type, an extra key: name the field only.
        where = exc.errors(include_input=False)[0]["loc"]
        return "malformed " + ".".join(str(part) for part in where)
    if q.level not in LEVELS:
        return "unknown level"
    if q.scope not in SCOPES:
        return "unknown scope"
    if not 0 <= q.concept_idx < len(concepts) or concepts[q.concept_idx] is None:
        return "unknown concept"
    if not q.question.strip():
        return "empty question"
    points = [p for p in q.key_points if p.strip()]
    # A basic question (a fact) may have one point; every other level, and
    # every question of a lecture from before schema v9, needs more.
    basic = q.level == "basic" and completed is not None
    least = (
        cfg.question_outline_min_points_basic
        if basic
        else cfg.question_outline_min_points
    )
    if len(points) < least:
        return "too few key points"  # too thin to score an answer against
    concept = concepts[q.concept_idx]
    scope = q.scope
    if concept["status"] in NOT_TAUGHT:
        # The class did not teach this concept, so nothing about it can be
        # "taught". Relabelled, not dropped: as a beyond question it is fine.
        scope = "beyond"
    cited = q.segment_ids if scope == "taught" else []
    if scope == "taught" and not cited:
        return "taught, no lines cited"
    if scope == "taught" and not set(cited) <= ids:
        # The evidence check, as for a study-notes section: a taught
        # question must rest on this topic's own lines.
        return "taught, cites lines outside its topic"
    return {
        "concept": concept["concept"],
        "level": q.level,
        "question": q.question.strip(),
        "key_points": points[: cfg.question_outline_max_points],
        "scope": scope,
        "segment_ids": cited,
        "ai_generated": True,
    }


def _ordered(questions: list[dict]) -> list[dict]:
    """Taught first, then beyond; inside each, basic to scenario. Python's
    sort is stable: questions of the same scope and level keep the model's
    order."""
    return sorted(
        questions, key=lambda q: (SCOPES.index(q["scope"]), LEVELS.index(q["level"]))
    )


def _capped(
    questions: list[dict], cfg: LectureSettings, completed: bool | None
) -> list[dict]:
    """At most questions_per_concept_max per concept and questions_per_topic_max
    in all. Applied AFTER ordering, so taught questions are kept first. On a
    completed topic, taught ones may fill only questions_per_topic_max minus
    the slots kept for beyond (as many of questions_beyond_reserved as the
    model wrote beyond questions)."""
    beyond = sum(q["scope"] == "beyond" for q in questions)
    reserved = min(beyond, cfg.questions_beyond_reserved) if completed else 0
    taught_max = cfg.questions_per_topic_max - reserved
    out: list[dict] = []
    per_concept: dict[str, int] = {}
    taught = 0
    for q in questions:
        if per_concept.get(q["concept"], 0) >= cfg.questions_per_concept_max:
            continue
        if len(out) >= cfg.questions_per_topic_max:
            break
        if q["scope"] == "taught":
            if taught >= taught_max:
                continue
            taught += 1
        per_concept[q["concept"]] = per_concept.get(q["concept"], 0) + 1
        out.append(q)
    if len(out) < len(questions):
        log.info("questions capped: %d of %d kept", len(out), len(questions))
    return out
