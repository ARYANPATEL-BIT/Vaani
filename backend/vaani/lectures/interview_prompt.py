"""The interview part of each topic's study-notes prompt (study_notes.py).

Three versions, by the teacher's answer to "which topics did you complete?"
(completion.py), passed in as `completed`:

  None   a lecture finished before schema v9: the text it always had,
         taught and beyond questions, no interview list.
  False  the topic continues next class: taught questions ONLY, from these
         lines; no beyond questions and no interview list. The class has
         not finished the topic, so questions past it would test what was
         never taught.
  True   the teacher completed the topic: taught questions from these
         lines, beyond questions covering what an interviewer could ask on
         the whole topic, and `important_for_interviews`: the topic's key
         concepts an interviewer expects that these lines did not teach.

The prompt only asks. Code enforces every rule (questions.py): a beyond
question on a topic not completed, or an interview entry for one, is
dropped and counted, whatever the model writes.

Concepts are listed by index. On a completed topic the model's own
interview entries continue the numbering (the first gets the next free
index), so a beyond question can name one: the same trick stage 1 uses to
number the new topics it finds after the planned ones.
"""

from vaani.config import LectureSettings


def rule(concepts: list[dict], completed: bool | None, cfg: LectureSettings) -> str:
    """The block for this topic. `concepts`: its stage 2 concepts (and, on a
    completed topic, the "for later" ones judge.py moved, status
    for_interviews)."""
    if not concepts:
        if completed:
            # No checklist (stage 2 failed for it), but the teacher completed
            # it: whole-topic questions on its own interview entries.
            return (
                "- questions: there is no concept list for this topic, so write "
                f"only beyond questions, at least {cfg.questions_beyond_reserved}, "
                "on the important_for_interviews entries below (concept_idx: "
                "the entry's number). " + _shape(cfg) + BEYOND + _interview_list(0, cfg)
            )
        return "- questions: an empty list (no concept list for this topic)."
    listed = "\n".join(
        f"{i}: {c['concept']} ({c['status']})" for i, c in enumerate(concepts)
    )
    head = (
        "- questions: interview questions a student can practise from, for "
        f"the concepts below (index: concept (status)):\n{listed}\n"
    )
    if completed is None:
        return head + _legacy(cfg)
    if completed is False:
        return head + _not_completed(cfg)
    return head + _completed(len(concepts), cfg)


def _shape(cfg: LectureSettings) -> str:
    """What every question has (schema v9): one key point allowed for basic,
    and one short example of a good outline."""
    low, high = cfg.question_outline_min_points, cfg.question_outline_max_points
    one = cfg.question_outline_min_points_basic
    return (
        "Each: concept_idx (the concept's index above); level: basic, "
        'intermediate, advanced or scenario (a design or "what would you do '
        'if" question); question: one clear interview-style question; '
        "key_points: the points a good answer must contain, at most "
        f"{high}. A basic question (a fact, a name, a number) may have {one}; "
        f"an intermediate, advanced or scenario question needs {low} to "
        f"{high} (if these lines give only one point for it, ask it as a "
        "basic question or widen it). Count the key points before you choose "
        'the level: one point means basic. A good outline, for "What does a DNS '
        'resolver do?": ["It takes the domain name the browser asks for", '
        '"It asks DNS servers in turn until one returns the IP address", '
        '"It caches the answer for later requests"]. scope and segment_ids:\n'
    )


def _shape_legacy(cfg: LectureSettings) -> str:
    """Before schema v9: unchanged, word for word."""
    low, high = cfg.question_outline_min_points, cfg.question_outline_max_points
    return (
        "Each: concept_idx (the concept's index above); level: basic, "
        'intermediate, advanced or scenario (a design or "what would you do '
        'if" question); question: one clear interview-style question; '
        f"key_points: {low} to {high} short points a good answer must "
        f"contain (never fewer than {low}: if these lines give only one "
        "point for a question, widen the question or leave it out); scope "
        "and segment_ids:\n"
    )


TAUGHT = (
    '  * "taught" ONLY if these lines teach everything the question and '
    "its key points need; segment_ids: the lines that teach it. The "
    "HARD RULE applies: key points only from these lines.\n"
)


BEYOND = (
    '  * "beyond" for everything else: general knowledge is allowed, its '
    "key points state the answer itself; segment_ids empty.\n"
)


def _legacy(cfg: LectureSettings) -> str:
    """Before schema v9: unchanged, word for word."""
    per_concept, per_topic = cfg.questions_per_concept_max, cfg.questions_per_topic_max
    return (
        f"At least 2 and at most {per_concept} per concept, at most "
        f"{per_topic} in all. Mix the levels: every topic gets at least one "
        "advanced or scenario question (a beyond one when these lines do not "
        "support it), so a student can practise past recall. "
        + _shape_legacy(cfg)
        + TAUGHT
        + '  * "beyond" otherwise (deeper than this class, or a concept that '
        "is not_covered or planned_for_later, which get ONLY beyond "
        "questions); general knowledge is allowed here, and its key points "
        "state the answer itself, never that it comes later; segment_ids "
        "empty.\n"
        "Taught questions first, from basic to scenario, then the beyond ones."
    )


def _not_completed(cfg: LectureSettings) -> str:
    per_concept, per_topic = cfg.questions_per_concept_max, cfg.questions_per_topic_max
    return (
        "The teacher marked this topic NOT COMPLETED: it continues in the next "
        "class. Write ONLY taught questions, only for concepts these lines "
        "teach (never for a not_covered or planned_for_later one), at most "
        f"{per_concept} per concept and {per_topic} in all, from basic to "
        f"scenario; at least {cfg.questions_target_not_completed} when these "
        "lines teach enough. " + _shape(cfg) + TAUGHT + "No beyond questions at all.\n"
        "- important_for_interviews: an empty list."
    )


def _completed(count: int, cfg: LectureSettings) -> str:
    per_concept, per_topic = cfg.questions_per_concept_max, cfg.questions_per_topic_max
    return (
        "The teacher marked this topic COMPLETED. First the taught questions "
        "from these lines, then beyond questions covering what an interviewer "
        "could ask on the WHOLE topic, including the important_for_interviews "
        f"entries below: at least {cfg.questions_beyond_reserved} beyond "
        "questions, even when these lines teach little, and at least "
        f"{cfg.questions_target_completed} questions in all. At most "
        f"{per_concept} per concept and {per_topic} in "
        "all; mix the levels, with at least one advanced or scenario question. "
        + _shape(cfg)
        + TAUGHT
        + BEYOND
        + "Taught questions first, from basic to scenario, then the beyond ones.\n"
        + _interview_list(count, cfg)
    )


def _interview_list(first: int, cfg: LectureSettings) -> str:
    return (
        "- important_for_interviews: the key concepts of this topic an "
        "interviewer would expect that these lines did NOT teach, at most "
        f"{cfg.interview_concepts_max}, each with concept (a short name) and "
        "summary (one or two sentences, general knowledge, clearly not from "
        "this class). They are numbered after the concepts above: the first "
        f"is {first}, the next {first + 1}, so a beyond question can name one "
        "by concept_idx. Never repeat a concept listed above."
    )
