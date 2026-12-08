"""What a mock interview may ask about: the selectable lectures, each one's
eligible concepts, and how many questions each lecture gets.

Everything here is CODE reading stored Vaani Observe reports (report v3,
lectures/analyze.py); no model request.

SELECTABLE. A lecture can be picked only when its analysis finished with
interview questions stored (LECTURE API v0.8 and later): status 'ready',
report version 3, study notes present, and every notes topic carrying a
"questions" key. Any other lecture is listed with selectable = false and the
reason the student sees.

ELIGIBLE CONCEPTS. Only a stage 2 concept with status "covered" (judge.py)
can be asked about. "covered" survived stage 2's evidence check: it cites
segment ids of its own topic. not_covered, planned_for_later and
unverified concepts are listed to the planner as NOT taught, so it can be
told never to ask about them. The same rule holds in every topic, so a topic
the teacher did not complete gets questions on its covered concepts only.

A topic's ALLOWED LINES, the only segment ids a key point may cite: the
lines stage 1 labelled with the topic, plus the ids its covered concepts
cite (stage 2 also accepted the topic's Q&A lines as evidence).

QUOTAS. A lecture's share of the questions is proportional to its number of
eligible concepts: questions are deduplicated by concept, so that number is
also the most different questions it can give. Rounded by largest
remainder, never above the lecture's own concept count.
"""

import json

# The report shape this module reads (lectures/analyze.py REPORT_VERSION).
REPORT_VERSION = 3

NEEDS_REANALYSIS = "needs re-analysis"
ANALYSIS_FAILED = "analysis failed"
NOT_ANALYSED = "not analysed yet"
NOTHING_TAUGHT = "nothing taught to ask about"


def selectable(row: dict) -> tuple[str | None, dict | None]:
    """(reason it cannot be picked, or None; its report when it has one).
    `row`: a lectures row with status and report_json."""
    if row["status"] == "failed":
        return ANALYSIS_FAILED, None
    if row["status"] != "ready":
        return NOT_ANALYSED, None
    report = json.loads(row["report_json"] or "null")
    if report is None or report.get("version") != REPORT_VERSION:
        return NEEDS_REANALYSIS, None
    if report.get("class_summary") is None or report.get("notes") is None:
        return ANALYSIS_FAILED, None  # stage 1 failed: nothing was judged
    detailed = report["notes"]["detailed"]
    if not detailed or any("questions" not in t for t in detailed):
        return NEEDS_REANALYSIS, None  # analysed before LECTURE API v0.8
    if not any(t["eligible"] for t in material(report)):
        return NOTHING_TAUGHT, report
    return None, report


def material(report: dict) -> list[dict]:
    """Per judged topic: its concepts (each marked eligible or not), its
    allowed lines, its stored TAUGHT questions and its study-notes sections.
    Topics stage 2 could not judge have no checklist and are left out."""
    own = {t["idx"]: set(t["segment_ids"]) for t in report["measured"]["topics"]}
    notes = {t["topic_idx"]: t for t in report["notes"]["detailed"]}
    out = []
    for topic in report["class_summary"]["topics"]:
        concepts = [
            {
                "idx": i,
                "name": c["concept"],
                "status": c["status"],
                "segment_ids": c["segment_ids"],
                "eligible": c["status"] == "covered" and bool(c["segment_ids"]),
            }
            for i, c in enumerate(topic["concepts"])
        ]
        allowed = set(own.get(topic["idx"], set()))
        for c in concepts:
            if c["eligible"]:
                allowed |= set(c["segment_ids"])
        written = notes.get(topic["idx"], {})
        out.append(
            {
                "idx": topic["idx"],
                "name": topic["name"],
                "completed": written.get("completed"),  # None before v0.9
                "allowed": allowed,
                "concepts": concepts,
                "eligible": sum(c["eligible"] for c in concepts),
                # Beyond questions are general knowledge, not this class.
                "questions": [
                    q for q in written.get("questions", []) if q["scope"] == "taught"
                ],
                "sections": written.get("sections", []),
            }
        )
    return out


def quotas(counts: list[int], total: int) -> list[int]:
    """`total` questions shared out in proportion to `counts` (eligible
    concepts per lecture), each share at most its count.

    Largest remainder: every lecture gets the whole part of its exact share,
    then the slots left go one each to the largest fractions (ties: more
    concepts first, then the earlier lecture). Repeated while a capped
    lecture leaves slots over, so they go to the others."""
    out = [0] * len(counts)
    left = min(total, sum(counts))
    while left > 0:
        room = [c - q for c, q in zip(counts, out, strict=True)]
        weight = sum(r for r in room if r > 0)
        exact = [left * r / weight if r > 0 else 0.0 for r in room]
        whole = [min(int(e), r) for e, r in zip(exact, room, strict=True)]
        order = sorted(
            (i for i in range(len(counts)) if room[i] > whole[i]),
            key=lambda i: (-(exact[i] - int(exact[i])), -counts[i], i),
        )
        spare = left - sum(whole)
        for i in order[:spare]:
            whole[i] += 1
        out = [q + w for q, w in zip(out, whole, strict=True)]
        left -= sum(whole)
    return out
