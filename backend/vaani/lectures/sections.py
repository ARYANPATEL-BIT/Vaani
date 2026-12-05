"""Report v3's two reader sections, assembled in code from checked results.

No model request here. analyze.py hands over what the stages produced, all
of it already through the evidence check, and this file arranges it for
the two questions a reader has:

  class_summary      what the class got: per topic its minutes and its
                     concepts (covered / not covered / planned for later /
                     unverified), "taught, not in the plan" for discovered
                     topics, the topics not found, the key points, and every
                     question with the teacher's answer as said.
  educator_feedback  what the teacher could do next: topics that needed
                     more time and exactly which concepts were missing,
                     answers to improve (partly correct or incorrect) with
                     what a complete answer includes, deferred questions,
                     tips, strengths and top improvements.

The Q&A list (`qa_list`) is our transcript's words, never a model summary:
each question and the teacher's answer copied from the segments, the answer
cut at [lecture].answer_excerpt_chars. Its entries say "ai_generated":
false; the verdict on each is stage 2's opinion, shown as one.
"""

FIX_VERDICTS = ("partly_correct", "incorrect")


def qa_list(
    questions: list[dict], verdicts: list[dict], segments: list[dict], limit: int
) -> list[dict]:
    """Every question stage 1 found, in time order, with the teacher's
    answer as said: our transcript and stage 2's verdict, no new model text."""
    text = {s["id"]: s["text"] for s in segments}
    verdict = {tuple(v["question_segment_ids"]): v["verdict"] for v in verdicts}
    return [
        {
            "question_segment_ids": q["question_segment_ids"],
            "at_ms": q["at_ms"],
            "topic_idx": q["topic_idx"],
            "outcome": q["outcome"],  # stage 1's: answer_found, deferred, ...
            "question": " ".join(text[i] for i in q["question_segment_ids"]),
            "answer_segment_ids": q["answer_segment_ids"],
            "answer": (
                excerpt(" ".join(text[i] for i in q["answer_segment_ids"]), limit)
                if q["answer_segment_ids"]
                else None
            ),
            # Stage 2's verdict, matched by question ids; None if that
            # question's topic was not judged (off topic, or its request failed).
            "verdict": verdict.get(tuple(q["question_segment_ids"])),
            "ai_generated": False,
        }
        for q in questions
    ]


def excerpt(text: str, limit: int) -> str:
    """`text` if it fits in `limit` characters, else cut at the last space
    before the limit (no word is split) with "..." after it."""
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip() + "..."


def class_summary(
    assessment: dict, not_found: list[str], points: list[dict] | None, qa: list[dict]
) -> dict:
    topics = [
        {k: v for k, v in t.items() if k not in ("not_covered", "improvement_tips")}
        for t in assessment["topics"]
    ]
    return {
        "topics": sorted(topics, key=lambda t: t["idx"]),
        "topics_not_found": not_found,
        "assessment_unavailable": assessment["assessment_unavailable"],
        "key_points": points,  # None when stage 3 failed
        "qa": qa,
    }


def educator_feedback(assessment: dict, qa: list[dict], overall: dict | None) -> dict:
    by_ids = {tuple(q["question_segment_ids"]): q for q in qa}
    topics = sorted(assessment["topics"], key=lambda t: t["idx"])
    return {
        # Only topics with a not_covered concept: no time comment otherwise.
        "needs_more_time": [
            {
                "idx": t["idx"],
                "name": t["name"],
                "not_covered": t["not_covered"],
                "ai_generated": True,
            }
            for t in topics
            if t["needs_more_time"]
        ],
        "answers_to_improve": [
            {
                **_said(by_ids[tuple(v["question_segment_ids"])]),
                "verdict": v["verdict"],
                "explanation": v["explanation"],
                "complete_answer_should_include": v["complete_answer_should_include"],
                "ai_generated": True,
            }
            for v in assessment["qa_verdicts"]
            if v["verdict"] in FIX_VERDICTS
        ],
        # Stage 1 found the deferral; the words are the transcript's.
        "deferred_questions": [
            {**_said(q), "ai_generated": False}
            for q in qa
            if q["outcome"] == "deferred"
        ],
        "improvement_tips": [
            {
                "topic_idx": t["idx"],
                "topic": t["name"],
                "tip": tip,
                "ai_generated": True,
            }
            for t in topics
            for tip in t["improvement_tips"]
        ],
        "overall": overall,  # strengths and top improvements; None if stage 3 failed
    }


def _said(q: dict) -> dict:
    """A Q&A entry's question and answer as the transcript has them."""
    keys = ("question_segment_ids", "at_ms", "question", "answer_segment_ids", "answer")
    return {k: q[k] for k in keys}
