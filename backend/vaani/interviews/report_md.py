"""The interview report as Markdown (GET /api/interviews/{id}/report.md):
the same report JSON report.py builds, written out for reading. No number
or verdict is computed here; every one comes from the JSON.

Order: the summary, strong and weak concepts, what was missing, what was
wrong, focus next, then every question.
"""

import re
from datetime import datetime

FOOTER = (
    "Key point results and wrong statements are an AI assessment of meaning, "
    "checked against your own words and the lecture's lines; every score "
    "and verdict is computed in code."
)
RESULT_MARK = {"covered": "[x]", "partly": "[~]", "missed": "[ ]", None: "[?]"}
STATUS_WORDS = {
    "answered": "answered",
    "skipped": "skipped",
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
        f"- Answered {s['answered']}, skipped {s['skipped']}, "
        f"hints used {s['hints_used']}",
        "",
    ]
    if len(s["per_lecture"]) > 1:
        out += ["## Per lecture", ""]
        for x in s["per_lecture"]:
            pct = "-" if x["score_pct"] is None else f"{x['score_pct']:g}%"
            out.append(f"- {x['title']}: {pct} ({x['questions']} questions)")
        out.append("")
    if s["strong"]:
        out += ["## Strong topics", ""]
        out += [f"- {_concept(c)}" for c in s["strong"]] + [""]
    if s["weak"]:
        out += ["## Weak topics", ""]
        out += [f"- {_concept(c)}" for c in s["weak"]] + [""]
    if s["missing"]:
        out += ["## What was missing", ""]
        for c in s["missing"]:
            out.append(f"- {c['concept']} ({c['title']}):")
            out += [f"  - {text}" for text in c["key_points"]]
        out.append("")
    if s["wrong"]:
        out += ["## What was wrong", ""]
        for w in s["wrong"]:
            out += _wrong(w, f"Question {w['question'] + 1}: ")
        out.append("")
    if s["focus_next"]:
        out += ["## Focus next", ""]
        for c in s["focus_next"]:
            out.append(f"- {_concept(c)}, {c['topic']}: {_times(c['lines'])}")
            out += [f"  - {text}" for text in c["key_points"]]
        out.append("")
    out += ["## Questions", ""]
    for q in report["questions"]:
        out += _question(q)
    return "\n".join(out + ["---", "", FOOTER, ""])


def _question(q: dict) -> list[str]:
    pct = "" if q["score_pct"] is None else f", {q['score_pct']:g}%"
    cap = " (capped: hint used)" if q["capped_by_hint"] else ""
    verdict = q["verdict"] or "not scored"
    out = [
        f"### {q['index'] + 1}. {q['text']}",
        "",
        f"{q['difficulty']}, {q['type']}: {STATUS_WORDS[q['status']]}{pct}{cap}",
        f"Verdict: {verdict}",
        "",
    ]
    if q["answer"]:
        out += [f"Your answer: {q['answer']}", ""]
    if q.get("follow_up"):  # .get: a report stored before follow-ups has none
        reply = q["follow_up_answer"] or "(no answer)"
        out += [f"Follow-up: {q['follow_up']}", "", f"Your answer: {reply}", ""]
    out += ["Model answer outline (as taught):", ""]
    for p in q["key_points"]:
        out.append(f"- {RESULT_MARK[p['result']]} {p['text']}")
        out += [f'  - you said: "{quote}"' for quote in p["quotes"]]
        where = "; ".join(f"{c['title']} lines {c['segment_ids']}" for c in p["cites"])
        out.append(f"  - taught in: {where}")
    if q["wrong"]:
        out += ["", "Wrong:", ""]
        for w in q["wrong"]:
            out += _wrong(w)
    if q["improve"]:
        out += ["", "How to improve:", ""]
        out += [f"- {line}" for line in q["improve"]]
    return out + [""]


def _wrong(w: dict, prefix: str = "") -> list[str]:
    out = [
        f'- {prefix}you said "{w["quote"]}". {w["why"]}',
        f"  - Correct: {w['correct']}",
    ]
    if w["cites"]:
        where = ", ".join(f"{c['title']} {_at(c)}" for c in w["cites"])
        out.append(f"  - Taught in: {where}")
    return out


def _concept(c: dict) -> str:
    return f"{c['concept']} ({c['title']}, {c['score_pct']:g}%)"


def _times(lines: list[dict]) -> str:
    """'line 4012 at 12:05, line 4013 at 12:20'."""
    return ", ".join(_at(x) for x in lines)


def _at(line: dict) -> str:
    """'line 4012 at 12:05', or 'line 4012' when the line is gone (its
    lecture was deleted, so its time is unknown)."""
    if line["start_ms"] is None:
        return f"line {line['segment_id']}"
    return f"line {line['segment_id']} at {_clock(line['start_ms'])}"


def _clock(ms: int) -> str:
    """12:05, or 1:02:05 past an hour."""
    m, s = divmod(ms // 1000, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
