"""The report as one Markdown file: GET /api/lectures/{id}/summary.md.

Built in code from the stored report v3 and the lecture row: no model
request, so the download says exactly what the report says, and costs
nothing. Markdown is plain text with a few marks ("#" for a heading, "-"
for a list item, "|" for a table) that any editor shows as text and any
Markdown viewer shows formatted.

Order: title and session, timing (measured), minutes per topic (measured),
delivery (measured), the class summary, the questions with the teacher's
actual answers, the feedback for the educator, and a closing line saying
the AI parts are an assessment to check against the transcript.
Transcript text is copied as it is, without escaping: a "*" said in class
could show as a Markdown mark.
"""

import re
from datetime import datetime

REPORT_VERSION = 3  # the only report shape this file can write
FOOTER = "AI assessment, check against the transcript."
CONCEPT_MARK = {
    "covered": "[x]",
    "not_covered": "[ ] not covered:",
    "planned_for_later": "[ ] planned for later:",
    "unverified": "[?] unverified (no transcript line cited):",
}
WORDS = {
    "correct": "correct",
    "partly_correct": "partly correct",
    "incorrect": "incorrect",
    "deferred": "deferred",
    "not_answered": "not answered",
    "answer_found": "answer found",
    "no_answer_found": "no answer found",
}


def filename(lecture: dict) -> str:
    """ASCII only, safe in a header: `newtons-laws-2026-12-05.md`."""
    slug = re.sub(r"[^a-z0-9]+", "-", lecture["title"].lower()).strip("-")[:60]
    return f"{slug or 'lecture'}-{lecture['scheduled_start'][:10]}.md"


def clock(ms: int) -> str:
    return f"{ms // 60_000:02d}:{ms // 1000 % 60:02d}"


def duration(seconds: int) -> str:
    """25 -> "25 s", 85 -> "1 min 25 s", 120 -> "2 min"."""
    minutes, rest = divmod(round(seconds), 60)
    if not minutes:
        return f"{rest} s"
    return f"{minutes} min {rest} s" if rest else f"{minutes} min"


def _total_s(pauses: dict) -> int:
    """total_s; a report before v0.5 had total_minutes instead."""
    if "total_s" in pauses:
        return pauses["total_s"]
    return round(pauses["total_minutes"] * 60)


def markdown(lecture: dict, report: dict) -> str:
    out = [f"# {lecture['title']}", ""]
    out += _session(lecture, report)
    out += _measured(report["measured"])
    out += _delivery(report["measured"])
    summary, feedback = report["class_summary"], report["educator_feedback"]
    if summary is None:
        out += ["## Class summary", "", "Not available: " + _why(report), ""]
    else:
        out += _class_summary(summary)
        out += _study_notes(report.get("notes"))  # reports before v0.5: none
        out += _questions(summary["qa"])
        out += _feedback(feedback)
    out += ["---", "", FOOTER, ""]
    return "\n".join(out)


def _session(lecture: dict, report: dict) -> list[str]:
    when = datetime.fromisoformat(lecture["scheduled_start"])
    return [
        f"- Date: {when:%d %b %Y}",
        f"- Subject: {lecture['subject']}",
        f"- Audience: {lecture['audience']}",
        _expectations(report["expectations"]),
        f"- Note: {report['note']}.",
        "",
    ]


def _expectations(e: dict) -> str:
    """The bar the topics were judged against, and where it came from."""
    if e["source"] == "user":
        return f"- Expectations: {e['text']}"
    return f"- Expectations (AI-inferred): {e['text'] or 'unavailable'}"


def _measured(m: dict) -> list[str]:
    timing = m["timing"]
    start = datetime.fromisoformat(timing["scheduled_start"])
    end = datetime.fromisoformat(timing["scheduled_end"])
    late = timing["late_minutes"]
    if late is None:
        started = "not known (the recording's start time was not given)"
    else:
        started = "on time" if round(late) <= 0 else f"late by {round(late)} min"
    pauses = m["pauses"]
    out = [
        "## Timing (measured)",
        "",
        f"- Scheduled: {start:%H:%M} to {end:%H:%M} "
        f"({timing['scheduled_minutes']:g} min)",
        f"- Start: {started}",
        f"- Length: {timing['actual_minutes']:g} min, first speech to last",
        f"- Pauses of {pauses['min_s']:g} s or more: {pauses['count']}, "
        f"{duration(_total_s(pauses))} in all",
    ]
    # Each pause, as "12:40 to 13:05 (25 s)". Reports before v0.5 list none.
    out += [
        f"  - {clock(p['start_ms'])} to {clock(p['end_ms'])} "
        f"({duration(p['duration_s'])})"
        for p in pauses.get("items", [])
    ]
    if m["off_topic_minutes"] is not None:
        out.append(f"- Off topic: {m['off_topic_minutes']:g} min")
    out.append("")
    if m["topics"]:
        out += ["## Minutes per topic (measured)", "", "| Topic | Minutes | Share |"]
        out.append("|---|---|---|")
        for t in m["topics"]:
            out.append(
                f"| {_name(t)} | {t['actual_minutes']:g} | "
                f"{t['share_of_session_pct']:g}% |"
            )
        out.append("")
    return out


def _delivery(m: dict) -> list[str]:
    """Delivery (measured): the lines delivery.py wrote, as they are. A
    report from before feat/observe-trust has no key; a lecture transcribed
    before schema v7 has None."""
    if "delivery" not in m:
        return []
    if m["delivery"] is None:
        return ["## Delivery (measured)", "", "Not measured for this recording.", ""]
    return (
        ["## Delivery (measured)", ""]
        + [f"- {line}" for line in m["delivery"]["lines"]]
        + [""]
    )


def _class_summary(s: dict) -> list[str]:
    out = ["## Class summary (AI assessment)", ""]
    for t in s["topics"]:
        out += [f"### {_name(t)}: {t['actual_minutes']:g} min", ""]
        if t["scope_note"]:
            out += [f"Today's scope: {t['scope_note']}", ""]
        out += [f"- {CONCEPT_MARK[c['status']]} {c['concept']}" for c in t["concepts"]]
        out.append("")
    if s["topics_not_found"]:
        out += ["### Not found in the recording", ""]
        out += [f"- {name}" for name in s["topics_not_found"]] + [""]
    if s["assessment_unavailable"]:
        out += ["### Assessment unavailable (the model request failed)", ""]
        out += [f"- {name}" for name in s["assessment_unavailable"]] + [""]
    return out


def _study_notes(notes: dict | None) -> list[str]:
    """The detailed notes per topic, then "Not taught in this lecture"."""
    if notes is None:
        return []
    out = ["## Study notes (AI, from the transcript)", ""]
    out += ["Written from what the teacher said, topic by topic.", ""]
    for topic in notes["detailed"]:
        name = topic["topic"] + (
            " (taught, not in the plan)" if topic["discovered"] else ""
        )
        out += [f"### {name}", ""]
        for section in topic["sections"]:
            out += [f"#### {section['heading']}", ""]
            out += [f"- {point}" for point in section["points"]] + [""]
    if notes["unavailable"]:
        out += [
            "Notes unavailable (the model request failed): "
            + ", ".join(notes["unavailable"]),
            "",
        ]
    taught = notes["not_taught"]
    out += ["## Not taught in this lecture", ""]
    if not taught["not_covered"] and not taught["planned_for_later"]:
        return out + ["Nothing the assessment expected was left out.", ""]
    if taught["not_covered"]:
        out += ["### Not covered (AI: what to study)", ""]
        out += [
            f"- {c['topic']}: {c['concept']}. {c['what_it_is']}"
            for c in taught["not_covered"]
        ] + [""]
    if taught["planned_for_later"]:
        out += ["### Planned for a later class", ""]
        out += [
            f"- {c['topic']}: {c['concept']}" for c in taught["planned_for_later"]
        ] + [""]
    return out


def _questions(qa: list[dict]) -> list[str]:
    out = ["## Questions and the teacher's answers", ""]
    if not qa:
        return out + ["No questions found.", ""]
    for i, q in enumerate(qa, 1):
        out.append(f'{i}. {clock(q["at_ms"])} "{q["question"]}"')
        answer = f'"{q["answer"]}"' if q["answer"] else "(no answer found)"
        out.append(f"   - Teacher's answer: {answer}")
        verdict = WORDS.get(q["verdict"], "not judged")
        out.append(f"   - Found: {WORDS[q['outcome']]}. Verdict (AI): {verdict}")
    return out + [""]


def _feedback(f: dict) -> list[str]:
    out = ["## Feedback for the educator (AI assessment)", ""]
    if f["needs_more_time"]:
        out += ["### Needed more time", ""]
        for t in f["needs_more_time"]:
            out.append(f"- {t['name']}: not covered: {', '.join(t['not_covered'])}")
        out.append("")
    if f["answers_to_improve"]:
        out += ["### Answers to improve", ""]
        for a in f["answers_to_improve"]:
            out += [
                f'- {clock(a["at_ms"])} "{a["question"]}" ({WORDS[a["verdict"]]})',
                f"  - Why: {a['explanation']}",
                f"  - A complete answer includes: "
                f"{a['complete_answer_should_include']}",
            ]
        out.append("")
    if f["deferred_questions"]:
        out += ["### Deferred questions", ""]
        out += [
            f'- {clock(q["at_ms"])} "{q["question"]}"' for q in f["deferred_questions"]
        ] + [""]
    if f["improvement_tips"]:
        out += ["### Tips", ""]
        out += [f"- {t['topic']}: {t['tip']}" for t in f["improvement_tips"]] + [""]
    overall = f["overall"]
    if overall:
        out += ["### Strengths", ""] + [f"- {s}" for s in overall["strengths"]]
        out.append("")
        if overall["top_improvements"]:
            out += ["### Top improvements", ""]
            out += [f"- {s}" for s in overall["top_improvements"]] + [""]
    return out


def _name(t: dict) -> str:
    return f"{t['name']} (taught, not in the plan)" if t["discovered"] else t["name"]


def _why(report: dict) -> str:
    return "; ".join(f"{k}: {v}" for k, v in report["errors"].items()) or "unknown"
