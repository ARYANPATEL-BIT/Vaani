"""summary.md's study-notes part: the teacher's completion answer, the notes
per topic, each topic's "not taught but important for interviews" list and
interview questions, then "Not taught in this lecture".

Split out of summary.py, which builds the rest of the download. Code only,
no model request: it writes exactly what the stored report says. Every
optional part is skipped when the report does not have it: a report from
before LECTURE API v0.5 has no notes, v0.8 no questions, v0.9 no completion
and no interview list.
"""

# The two question lists, in order; never mixed (questions.py).
SCOPE_TITLES = (
    ("taught", "Taught in class"),
    ("beyond", "Beyond this class (general knowledge, not from the lecture)"),
)
# How the "which topics did you complete?" answer came (completion.py).
SOURCE = {
    "teacher": "the teacher's answer",
    "skipped": "the teacher skipped the question: every topic continues next class",
    "timeout": "no answer in time: every topic continues next class",
}


def study_notes(report: dict) -> list[str]:
    notes = report.get("notes")
    if notes is None:
        return []
    out = _completion(report.get("completion"))
    out += ["## Study notes (AI, from the transcript)", ""]
    out += ["Written from what the teacher said, topic by topic.", ""]
    for topic in notes["detailed"]:
        out += [f"### {_heading(topic)}", ""]
        for section in topic["sections"]:
            out += [f"#### {section['heading']}", ""]
            out += [f"- {point}" for point in section["points"]] + [""]
        out += _important(topic.get("important_for_interviews") or [])
        out += _interview(topic.get("questions") or [])
    if notes["unavailable"]:
        out += [
            "Notes unavailable (the model request failed): "
            + ", ".join(notes["unavailable"]),
            "",
        ]
    return out + _not_taught(notes["not_taught"])


def _completion(c: dict | None) -> list[str]:
    """Per topic, completed or continuing; nothing before v0.9."""
    if c is None:
        return []
    out = ["## Topics completed", "", f"From {SOURCE[c['source']]}.", ""]
    for t in c["topics"]:
        state = "completed" if t["completed"] else "continues next class"
        plan = " (taught, not in the plan)" if t["discovered"] else ""
        out.append(f"- {t['name']}{plan}: {state}")
    return out + [""]


def _heading(topic: dict) -> str:
    name = topic["topic"] + (
        " (taught, not in the plan)" if topic["discovered"] else ""
    )
    if "completed" not in topic:
        return name  # before v0.9
    return name + (" (completed)" if topic["completed"] else " (continues next class)")


def _important(items: list[dict]) -> list[str]:
    """A completed topic's interview list, marked as not from this class."""
    if not items:
        return []
    out = ["#### Not taught in this class, important for interviews (AI)", ""]
    out += ["General knowledge, not from this lecture.", ""]
    return out + [f"- {i['concept']}: {i['summary']}" for i in items] + [""]


def _interview(questions: list[dict]) -> list[str]:
    """One topic's interview questions: taught ones, then beyond ones, each
    list grouped by concept, every question with its level and its answer
    outline (the key points). Nothing when the topic has none."""
    if not questions:
        return []
    out = ["#### Interview questions (AI)", ""]
    for scope, title in SCOPE_TITLES:
        chosen = [q for q in questions if q["scope"] == scope]
        if not chosen:
            continue
        out += [f"**{title}**", ""]
        for concept in dict.fromkeys(q["concept"] for q in chosen):
            out += [f"- {concept}"]
            for q in chosen:
                if q["concept"] == concept:
                    out.append(f"  - ({q['level']}) {q['question']}")
                    out += [f"    - {point}" for point in q["key_points"]]
        out.append("")
    return out


def _not_taught(taught: dict) -> list[str]:
    out = ["## Not taught in this lecture", ""]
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
