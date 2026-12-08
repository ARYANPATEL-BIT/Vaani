"""The interview-question lines of the lecture eval's scorecard.

Kept apart from lecture_eval.py, which is already long. Checks the report's
notes.detailed[*].questions against the rules questions.py enforces, so a
real run shows they held end to end:

  grounded   every taught question cites segments of its own topic only;
             every beyond question cites none
  not taught concepts not_covered or planned_for_later have only beyond
             questions
  caps       per concept and per topic, from [lecture] in config.toml
  present    every topic that was judged and has notes has questions
And one information line: counts by scope and by level.
"""

from vaani.config import LectureSettings
from vaani.lectures.questions import LEVELS, NOT_TAUGHT


def question_checks(report: dict, cfg: LectureSettings) -> list[tuple]:
    notes = report.get("notes")
    if notes is None:
        return [(False, "questions      no notes, so no questions")]
    own = {t["idx"]: set(t["segment_ids"]) for t in report["measured"]["topics"]}
    judged = {t["idx"]: t for t in (report["class_summary"] or {}).get("topics", [])}
    asked = [(t, q) for t in notes["detailed"] for q in t.get("questions", [])]
    ungrounded = sum(
        (q["scope"] == "taught")
        != bool(q["segment_ids"] and set(q["segment_ids"]) <= own[t["topic_idx"]])
        for t, q in asked
    )
    wrong_scope = 0
    over_cap = 0
    without = []
    for t in notes["detailed"]:
        topic = judged.get(t["topic_idx"])
        mine = t.get("questions", [])
        if topic is None:
            continue  # stage 2 failed for it: no concept list, no questions
        status = {c["concept"]: c["status"] for c in topic["concepts"]}
        wrong_scope += sum(
            status.get(q["concept"]) in NOT_TAUGHT and q["scope"] == "taught"
            for q in mine
        )
        per_concept = [
            sum(q["concept"] == c for q in mine) for c in {q["concept"] for q in mine}
        ]
        over_cap += len(mine) > cfg.questions_per_topic_max or any(
            n > cfg.questions_per_concept_max for n in per_concept
        )
        # A topic not completed gets taught questions only (completion.py):
        # one that was barely taught can fairly have none.
        if not mine and t.get("completed") is not False:
            without.append(t["topic_idx"])
    taught = sum(q["scope"] == "taught" for _, q in asked)
    levels = ", ".join(
        f"{lv} {sum(q['level'] == lv for _, q in asked)}" for lv in LEVELS
    )
    return [
        (
            None,
            f"questions      {len(asked)} over {len(notes['detailed'])} topics: "
            f"{taught} taught, {len(asked) - taught} beyond; {levels}",
        ),
        (
            not ungrounded,
            f"q grounded     {ungrounded} questions break the taught / beyond "
            "evidence rule",
        ),
        (
            not wrong_scope,
            f"q not taught   {wrong_scope} taught questions on concepts not taught",
        ),
        (not over_cap, f"q caps         {over_cap} topics over a cap"),
        (
            not without,
            f"q present      judged topics with notes but no questions: "
            f"{without or 'none'}",
        ),
    ]


def completion_checks(report: dict, truth: dict) -> list[tuple]:
    """Topic completion (LECTURE API v0.9): the answer was recorded as sent,
    and each topic's notes and questions follow it.

      recorded   report completion lists exactly the truth's completed topics
      not done   a topic not completed has no beyond question and no
                 "important for interviews" entry
      done       a completed topic has no planned_for_later concept, and an
                 "important for interviews" list (count shown)
    """
    c = report.get("completion")
    if c is None:
        return [(False, "completion     missing from the report")]
    said = [t["name"] for t in c["topics"] if t["completed"]]
    out = [
        (
            sorted(said) == sorted(truth["completed"]) and c["source"] == "teacher",
            f"completion     source {c['source']}; completed: "
            f"{', '.join(said) or 'none'}",
        )
    ]
    judged = {t["idx"]: t for t in (report["class_summary"] or {}).get("topics", [])}
    for t in (report.get("notes") or {}).get("detailed", []):
        beyond = sum(q["scope"] == "beyond" for q in t.get("questions", []))
        extra = len(t.get("important_for_interviews", []))
        if not t.get("completed"):
            out.append(
                (
                    not beyond and not extra,
                    f"not completed  {t['topic']}: {beyond} beyond questions, "
                    f"{extra} interview entries (want 0 and 0)",
                )
            )
            continue
        statuses = [
            c["status"] for c in judged.get(t["topic_idx"], {}).get("concepts", [])
        ]
        out.append(
            (
                "planned_for_later" not in statuses and extra > 0,
                f"completed      {t['topic']}: {beyond} beyond questions, {extra} "
                f"interview entries, {statuses.count('planned_for_later')} for later",
            )
        )
    return out
