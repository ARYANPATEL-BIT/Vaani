"""The interview report: built in CODE from the stored questions, the
answers and scoring.py's checked results. No model request, so every number
and every verdict in it is computed here, and the Markdown download
(report_md.py) says exactly what the JSON says.

Which questions count toward the overall score:
  answered      scored by scoring.py (unscored ones are shown, not counted)
  skipped       0 (the student pressed skip, or next with no answer)
  not_answered  asked, no answer, and the STUDENT ended the interview
                (end_reason student_ended: the end button or the end
                route): 0, as if skipped
Not counted, but listed:
  not_answered  asked, no answer, and the interview ended any other way
                (disconnect, server_restart, asr_cap): the student did not
                choose to stop, so the question is not held against them
  not_asked     the interview ended before it was asked

VERDICT per question, from the key point score BEFORE the hint cap (a hint
lowers the score, not how right the answer was) and the wrong statements:
  correct         score at or above [interview].strong_at, nothing wrong
  incorrect       score below [interview].revise_below
  partly correct  anything in between (a high score with a wrong statement too)
  not answered    no answer (skipped, not answered, not asked)
An answered question the scorer said nothing usable about has no verdict.

PER CONCEPT: the mean score of the counted questions drawing on it (a
cross-lecture question draws on one concept in each lecture). Strong: at or
above strong_at. Weak: below revise_below. "Focus next": the weak concepts
and every concept with a key point to study (missed by an answer, or in a
question skipped or not answered), lowest score first, each with those key
points and the lecture lines (and their times) where it was taught.
"""

import json
from collections import Counter

from vaani.config import InterviewSettings
from vaani.interviews.scoring import question_score

REPORT_VERSION = 2
COUNTED = ("answered", "skipped", "not_answered")
# The only end_reason under which an asked, unanswered question scores 0.
STUDENT_ENDED = "student_ended"


def build(
    interview: dict,
    lectures: list[dict],
    questions: list[dict],
    answers: dict[int, dict],
    results: dict[int, dict],
    corrections: Counter,
    llm_calls: int,
    lines: dict[str, dict[int, dict]],
    cfg: InterviewSettings,
) -> tuple[dict, dict[int, tuple[str, float]]]:
    """The report, and per scored answer row (results JSON, score) for the
    DB. `lines`: lecture id -> its lines (scoring.lines_for), for times."""
    titles = {lec["lecture_id"]: lec["title"] for lec in lectures}
    student_ended = interview["end_reason"] == STUDENT_ENDED
    entries = [
        _entry(q, answers, results, titles, lines, cfg, student_ended)
        for q in questions
    ]
    counted = [e for e in entries if e["counted"]]
    concepts = _concepts(counted, lines)
    for c in concepts:
        c["score_pct"] = _pct(sum(c.pop("scores")) / c.pop("count"))
    short = ("concept", "lecture_id", "title", "topic", "score_pct")
    focus = [
        c for c in concepts if c["score_pct"] < _pct(cfg.revise_below) or c["study"]
    ]
    statuses = Counter(e["status"] for e in entries)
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
            **{s: statuses[s] for s in ("answered", "skipped", "not_answered")},
            "not_asked": statuses["not_asked"],
            "unscored": sum(
                e["status"] == "answered" and not e["counted"] for e in entries
            ),
            "hints_used": sum(e["hint_used"] for e in entries),
            "per_lecture": _per_lecture(lectures, counted),
            "strong": sorted(
                (
                    {k: c[k] for k in short}
                    for c in concepts
                    if c["score_pct"] >= _pct(cfg.strong_at)
                ),
                key=lambda c: -c["score_pct"],
            ),  # fmt: skip
            "weak": sorted(
                (
                    {k: c[k] for k in short}
                    for c in concepts
                    if c["score_pct"] < _pct(cfg.revise_below)
                ),
                key=lambda c: c["score_pct"],
            ),  # fmt: skip
            "missing": [
                {**{k: c[k] for k in short}, "key_points": c["missed"]}
                for c in concepts
                if c["missed"]
            ],
            "wrong": [
                {"question": e["index"], **w} for e in entries for w in e["wrong"]
            ],
            "focus_next": sorted(
                (
                    {
                        **{k: c[k] for k in short},
                        "key_points": c["study"],
                        "lines": c["lines"],
                    }
                    for c in focus
                ),  # fmt: skip
                key=lambda c: c["score_pct"],
            ),
        },
        "questions": entries,
        "scoring": {"llm_calls": llm_calls, "corrections": dict(corrections)},
        "plan": json.loads(interview["plan_json"] or "{}"),
    }
    scores = {
        e["index"]: (
            json.dumps(
                {k: e[k] for k in ("key_points", "wrong", "improve", "verdict")}
            ),
            e["score"],
        )
        for e in counted
    }
    return report, scores


def verdict(status: str, raw: float | None, wrong: list, cfg) -> str | None:
    """correct / partly correct / incorrect / not answered (module doc)."""
    if status != "answered":
        return "not answered"
    if raw is None:
        return None  # unscored: no verdict
    if raw >= cfg.strong_at and not wrong:
        return "correct"
    if raw < cfg.revise_below:
        return "incorrect"
    return "partly correct"


def _entry(
    q: dict, answers: dict, results: dict, titles: dict, lines: dict, cfg,
    student_ended: bool,
) -> dict:  # fmt: skip
    row = answers.get(q["index"])
    status = "not_asked" if row is None else row["status"]
    if status == "asked":
        status = "not_answered"
    if status == "dont_know":  # rows from before the button flow: as skipped
        status = "skipped"
    hint_used = bool(row and row["hint_used"])
    marks = results.get(q["index"])
    points = []
    for i, p in enumerate(q["key_points"]):
        points.append(
            {
                "text": p["text"],
                "result": marks["points"][i]["result"] if marks else None,
                "quotes": marks["points"][i]["quotes"] if marks else [],
                "cites": [
                    {**c, "title": titles.get(c["lecture_id"], "")} for c in p["cites"]
                ],
            }
        )
    wrong = [
        {
            **w,
            "cites": [
                {
                    "lecture_id": c["lecture_id"],
                    "title": titles.get(c["lecture_id"], ""),
                    **_line(c["lecture_id"], c["segment_id"], lines),
                }
                for c in w["cites"]
            ],
        }
        for w in (marks["wrong"] if marks else [])
    ]
    raw = question_score(marks["points"], False, cfg.hint_cap) if marks else None
    score = None
    if status == "skipped" or (status == "not_answered" and student_ended):
        score = 0.0
    elif status == "answered" and marks:
        score = round(question_score(marks["points"], hint_used, cfg.hint_cap), 4)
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
        # The one follow-up the interviewer asked (flow.py), and the answer
        # to it; None when none was asked. Scored with the answer.
        "follow_up": row["follow_up_text"] if row else None,
        "follow_up_answer": row["follow_up_answer"] if row else None,
        "hint_used": hint_used,
        "repeats": row["repeats"] if row else 0,
        "verdict": verdict(status, raw, wrong, cfg),
        # The key points ARE the model answer outline: what the lecture taught.
        "key_points": points,
        "wrong": wrong,
        "improve": marks["improve"] if marks else [],
        "score": score,
        "score_pct": None if score is None else _pct(score),
        "capped_by_hint": bool(
            status == "answered"
            and hint_used
            and raw is not None
            and raw > cfg.hint_cap
        ),
        "counted": score is not None and status in COUNTED,
    }


def _concepts(counted: list[dict], lines: dict) -> list[dict]:
    """One entry per concept the counted questions draw on, with every
    score, the lines where it was taught, and two lists of key points:
      missed  the ones an ANSWER missed ("what was missing");
      study   missed ones plus every key point of a question the student
              did not answer (skipped, "I don't know" in older rows, or
              left unanswered when they ended it): "focus next"."""
    found: dict[tuple, dict] = {}
    for e in counted:
        for s in e["sources"]:
            key = (s["lecture_id"], s["topic_idx"], s["concept_idx"])
            c = found.setdefault(
                key,
                {"concept": s["concept"], "lecture_id": s["lecture_id"],
                 "title": s["title"], "topic": s["topic"], "scores": [],
                 "count": 0, "missed": [], "study": [], "lines": []},
            )  # fmt: skip
            c["scores"].append(e["score"])
            c["count"] += 1
            for p in e["key_points"]:
                mine = [x for x in p["cites"] if x["lecture_id"] == s["lecture_id"]]
                if not mine:
                    continue  # a cross question's point taught in the other lecture
                if p["result"] == "missed" and p["text"] not in c["missed"]:
                    c["missed"].append(p["text"])
                # Unanswered (skipped...): no result, every point is to study.
                to_study = p["result"] == "missed" or e["status"] != "answered"
                if to_study and p["text"] not in c["study"]:
                    c["study"].append(p["text"])
                for x in mine:
                    for sid in x["segment_ids"]:
                        line = _line(s["lecture_id"], sid, lines)
                        if line not in c["lines"]:
                            c["lines"].append(line)
    for c in found.values():
        c["lines"].sort(key=lambda x: (x["start_ms"] is None, x["start_ms"] or 0))
    return list(found.values())


def _per_lecture(lectures: list[dict], counted: list[dict]) -> list[dict]:
    """The mean of the counted questions drawing on each lecture."""
    out = []
    for lec in lectures:
        mine = [
            e["score"]
            for e in counted
            if any(s["lecture_id"] == lec["lecture_id"] for s in e["sources"])
        ]
        out.append(
            {
                "lecture_id": lec["lecture_id"],
                "title": lec["title"],
                "questions": len(mine),
                "score_pct": _pct(sum(mine) / len(mine)) if mine else None,
            }
        )
    return out


def _line(lecture_id: str, segment_id: int, lines: dict) -> dict:
    """{segment_id, start_ms}: where in the recording a line was said.
    start_ms is None when the line is no longer stored (a deleted lecture)."""
    stored = lines.get(lecture_id, {}).get(segment_id)
    return {
        "segment_id": segment_id,
        "start_ms": stored["start_ms"] if stored else None,
    }


def _pct(value: float) -> float:
    return round(100 * value, 1)
