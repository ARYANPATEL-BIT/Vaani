"""The interview report: built in CODE from the stored questions, the
answers and scoring.py's checked results. No model request, so every number
in it is computed here, and the Markdown download says exactly what the
JSON says.

Which questions count toward the overall score:
  answered      scored by scoring.py (unscored ones are shown, not counted)
  skipped       0 (the student said skip)
  dont_know     0 (the student said they did not know)
  not_answered  asked, no answer, and the STUDENT ended the interview
                (end_reason student_ended: the end command or the end
                route): 0, as if skipped
Not counted, but listed:
  not_answered  asked, no answer, and the interview ended any other way
                (disconnect, server_restart, asr_cap): the student did not
                choose to stop, so the question is not held against them
  not_asked     the interview ended before it was asked

Per lecture: the mean of the counted questions drawing on that lecture (a
cross-lecture question counts for both). Strongest: concepts scored at or
above [interview].strong_at. Weakest and "revise these next": below
revise_below, worst first; "revise" adds where each was taught (lecture and
segment ids, from the question's key points).
"""

import json
import re
from collections import Counter
from datetime import datetime

from vaani.config import InterviewSettings
from vaani.interviews.scoring import question_score

REPORT_VERSION = 1
COUNTED = ("answered", "skipped", "dont_know", "not_answered")
# The only end_reason under which an asked, unanswered question scores 0.
STUDENT_ENDED = "student_ended"
FOOTER = (
    "Key point results are an AI assessment of meaning, checked against your "
    "own words; every score is computed in code."
)


def build(
    interview: dict,
    lectures: list[dict],
    questions: list[dict],
    answers: dict[int, dict],
    results: dict[int, list[dict]],
    corrections: Counter,
    llm_calls: int,
    cfg: InterviewSettings,
) -> tuple[dict, dict[int, tuple[str, float]]]:
    """The report, and per answer row (results JSON, score) for the DB."""
    titles = {lec["lecture_id"]: lec["title"] for lec in lectures}
    student_ended = interview["end_reason"] == STUDENT_ENDED
    entries = [
        _entry(q, answers, results, titles, cfg, student_ended) for q in questions
    ]
    counted = [e for e in entries if e["counted"]]
    per_lecture = []
    for lec in lectures:
        mine = [
            e["score"]
            for e in counted
            if any(s["lecture_id"] == lec["lecture_id"] for s in e["sources"])
        ]
        per_lecture.append(
            {
                "lecture_id": lec["lecture_id"],
                "title": lec["title"],
                "questions": len(mine),
                "score_pct": _pct(sum(mine) / len(mine)) if mine else None,
            }
        )
    concepts = [
        {
            "concept": s["concept"],
            "lecture_id": s["lecture_id"],
            "title": s["title"],
            "topic": s["topic"],
            "score_pct": _pct(e["score"]),
            "segment_ids": e["taught_at"].get(s["lecture_id"], []),
        }
        for e in counted
        for s in e["sources"]
    ]
    weakest = sorted(
        (c for c in concepts if c["score_pct"] < _pct(cfg.revise_below)),
        key=lambda c: c["score_pct"],
    )
    statuses = Counter(e["status"] for e in entries)
    plan = json.loads(interview["plan_json"] or "{}")
    report = {
        "version": REPORT_VERSION,
        "interview_id": interview["id"],
        "mode": interview["mode"],
        "input": interview["input"],
        "settings": json.loads(interview["settings_json"]),
        "end_reason": interview["end_reason"],
        "lectures": [
            {"lecture_id": x["lecture_id"], "title": x["title"]} for x in lectures
        ],
        "summary": {
            "overall_pct": (
                _pct(sum(e["score"] for e in counted) / len(counted))
                if counted
                else None
            ),
            "counted": len(counted),
            "total": len(entries),
            **{s: statuses[s] for s in ("answered", "skipped", "dont_know")},
            "not_answered": statuses["not_answered"],
            "not_asked": statuses["not_asked"],
            "unscored": sum(
                e["status"] == "answered" and not e["counted"] for e in entries
            ),
            "hints_used": sum(e["hint_used"] for e in entries),
            "per_lecture": per_lecture,
            "strongest": sorted(
                (
                    {k: c[k] for k in ("concept", "title", "topic", "score_pct")}
                    for c in concepts
                    if c["score_pct"] >= _pct(cfg.strong_at)
                ),
                key=lambda c: -c["score_pct"],
            ),
            "weakest": [
                {k: c[k] for k in ("concept", "title", "topic", "score_pct")}
                for c in weakest
            ],
            "revise_next": weakest,
        },
        "questions": [
            {k: v for k, v in e.items() if k != "taught_at"} for e in entries
        ],
        "scoring": {"llm_calls": llm_calls, "corrections": dict(corrections)},
        "plan": plan,
    }
    scores = {e["index"]: (json.dumps(e["key_points"]), e["score"]) for e in counted}
    return report, scores


def _entry(
    q: dict, answers: dict, results: dict, titles: dict, cfg, student_ended: bool
) -> dict:
    row = answers.get(q["index"])
    status = "not_asked" if row is None else row["status"]
    if status == "asked":
        status = "not_answered"
    hint_used = bool(row and row["hint_used"])
    marks = results.get(q["index"])
    points = []
    taught_at: dict[str, list[int]] = {}
    for i, p in enumerate(q["key_points"]):
        for c in p["cites"]:
            ids = set(taught_at.get(c["lecture_id"], [])) | set(c["segment_ids"])
            taught_at[c["lecture_id"]] = sorted(ids)
        points.append(
            {
                "text": p["text"],
                "result": marks[i]["result"] if marks else None,
                "quotes": marks[i]["quotes"] if marks else [],
                "cites": [
                    {**c, "title": titles.get(c["lecture_id"], "")} for c in p["cites"]
                ],
            }
        )
    score = None
    if status in ("skipped", "dont_know") or (
        status == "not_answered" and student_ended
    ):
        score = 0.0
    elif status == "answered" and marks:
        score = round(question_score(marks, hint_used, cfg.hint_cap), 4)
    follow_up = None
    if row and row["follow_up_text"]:
        follow_up = {
            "question": row["follow_up_text"],
            "answer": row["follow_up_answer"],
        }
    return {
        "index": q["index"],
        "text": q["text"],
        "type": q["type"],
        "difficulty": q["difficulty"],
        "sources": [
            {**s, "title": titles.get(s["lecture_id"], "")} for s in q["sources"]
        ],
        "status": status,
        "answer": row["answer_text"] if row else None,
        "follow_up": follow_up,
        "hint_used": hint_used,
        "repeats": row["repeats"] if row else 0,
        # The key points ARE the model answer outline: what the lecture taught.
        "key_points": points,
        "score": score,
        "score_pct": None if score is None else _pct(score),
        "capped_by_hint": bool(
            hint_used
            and marks
            and score is not None
            and question_score(marks, False, cfg.hint_cap) > score
        ),
        "counted": score is not None and status in COUNTED,
        "taught_at": taught_at,
    }


def _pct(value: float) -> float:
    return round(100 * value, 1)


# --- Markdown ---------------------------------------------------------------------

RESULT_MARK = {"covered": "[x]", "partly": "[~]", "missed": "[ ]", None: "[?]"}
STATUS_WORDS = {
    "answered": "answered",
    "skipped": "skipped",
    "dont_know": "said they did not know",
    "not_answered": "not answered (the interview ended)",
    "not_asked": "not asked (the interview ended)",
}


def filename(interview: dict) -> str:
    """ASCII only, safe in a header: `interview-2026-12-08-1a2b3c4d.md`."""
    day = re.sub(r"[^0-9-]", "", interview["created_at"][:10])
    return f"interview-{day}-{interview['id'][:8]}.md"


def markdown(report: dict, created_at: str) -> str:
    s = report["summary"]
    when = datetime.fromisoformat(created_at)
    titles = ", ".join(x["title"] for x in report["lectures"])
    overall = "not scored" if s["overall_pct"] is None else f"{s['overall_pct']:g}%"
    out = [
        "# Mock interview",
        "",
        f"- Date: {when:%d %b %Y}",
        f"- Lectures: {titles}",
        f"- Overall: {overall} ({s['counted']} of {s['total']} questions counted)",
        f"- Answered {s['answered']}, skipped {s['skipped']}, did not know "
        f"{s['dont_know']}, hints used {s['hints_used']}",
        "",
    ]
    if len(s["per_lecture"]) > 1:
        out += ["## Per lecture", ""]
        for x in s["per_lecture"]:
            pct = "-" if x["score_pct"] is None else f"{x['score_pct']:g}%"
            out.append(f"- {x['title']}: {pct} ({x['questions']} questions)")
        out.append("")
    if s["strongest"]:
        out += ["## Strongest", ""]
        out += [f"- {c['concept']} ({c['score_pct']:g}%)" for c in s["strongest"]] + [
            ""
        ]
    if s["revise_next"]:
        out += ["## Revise these next", ""]
        out += [
            f"- {c['concept']} ({c['score_pct']:g}%): {c['title']}, {c['topic']}, "
            f"lines {c['segment_ids']}"
            for c in s["revise_next"]
        ] + [""]
    out += ["## Questions", ""]
    for q in report["questions"]:
        out += _question(q)
    return "\n".join(out + ["---", "", FOOTER, ""])


def _question(q: dict) -> list[str]:
    pct = "" if q["score_pct"] is None else f", {q['score_pct']:g}%"
    cap = " (capped: hint used)" if q["capped_by_hint"] else ""
    out = [
        f"### {q['index'] + 1}. {q['text']}",
        "",
        f"{q['difficulty']}, {q['type']}: {STATUS_WORDS[q['status']]}{pct}{cap}",
        "",
    ]
    if q["answer"]:
        out += [f"Your answer: {q['answer']}", ""]
    if q["follow_up"]:
        out += [
            f"Follow-up: {q['follow_up']['question']}",
            f"Your answer: {q['follow_up']['answer'] or '(none)'}",
            "",
        ]
    out += ["Model answer outline (as taught):", ""]
    for p in q["key_points"]:
        out.append(f"- {RESULT_MARK[p['result']]} {p['text']}")
        out += [f'  - you said: "{quote}"' for quote in p["quotes"]]
        where = "; ".join(f"{c['title']} lines {c['segment_ids']}" for c in p["cites"])
        out.append(f"  - taught in: {where}")
    return out + [""]
