"""Lecture mode evaluation: one recording, its hand-written truth, a scorecard.

    uv run python scripts/lecture_eval.py <truth file> [<report.json>]

The truth file is plain text (example and format:
docs/findings/lecture-mode/truth_example.txt):

    lecture: <audio file, relative to the truth file>
    audience: <who the session is for>          (optional)
    expectations: <what they should be able to do>   (optional: left out,
                                                the report must infer them)
    scheduled: <minutes from 10:00>             (optional, 60)
    pauses: <how many silences of 20 s or more>  (optional)
    plan:
      <topic>
      <topic> | scope: <today's scope note>
    truth:
      <topic>: about <n> min
      <topic>: not taught
    not covered:                                (optional)
      <topic>: <a concept this audience needed that was not taught>
    completed: <topic>, <topic>                 (optional: the topics the
                                                teacher completed; the rest,
                                                and a file without it,
                                                continue next class)
    questions:
      <mm:ss> <short text> -> answered | deferred | not answered

The recording goes through the REAL pipeline (upload, pause split,
recogniser, analysis model, from config.toml + backend/.env) on a throwaway
database in a temporary folder (scripts/lecture_real_run.py). The report is
then scored against the truth:

  topic minutes    within 20% or 2 min of the truth, whichever is looser
  not found        no taught topic listed as not found in the recording
  more time        every judged topic: needs_more_time is true exactly when
                   the truth lists a concept not covered for it
  later            every judged topic with a scope note has at least one
                   concept planned_for_later
  questions        80% or more found: a report question within 30 s
  deferrals        every deferred question found, with outcome "deferred"
  evidence         every finding cites segments that exist in the transcript
  ai evidence      every AI claim that cites segment ids cites ids that exist
  deferred verdict every deferred question's stage 2 verdict is "deferred"
  expectations     typed ones are reported as "user"; none in the truth file:
                   reported as "ai_inferred", with a text (shown on the card)
  notes grounded   every study-notes section cites only segments of its own
                   topic (and every topic with lines has notes)
  questions        interview questions: taught ones cite only their own
                   topic's lines, beyond ones none; concepts not taught get
                   only beyond ones; caps held; every judged topic with
                   notes has some (scripts/lecture_eval_questions.py)
  pauses           every listed pause is at least [lecture].pause_s long, the
                   count and total add up, and (if the truth gives it) the
                   count matches
  budget           model calls within 3 + 2 x (topics with lines), plus the
                   retries and windows the card shows

Prints the scorecard (ASCII only) and writes it, UTF-8, to
docs/findings/lecture-mode/eval_<name>_<yyyymmdd>.txt, where <name> is the
truth file's name without "truth_". With a second argument, the full
report is also written there (JSON, UTF-8), and the summary.md download
next to it (<report>.md). Spends real requests: one
recogniser request per chunk (Groq), and at most 3 + 2 x topics analysis
requests (more when the transcript needs stage 1's windows).
"""

import json
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

from lecture_eval_questions import completion_checks, question_checks
from lecture_real_run import run_pipeline  # sets the env before vaani.app loads

from vaani.config import Settings

FINDINGS = Path(__file__).resolve().parents[2] / "docs/findings/lecture-mode"
MATCH_MS = 30_000  # a report question within 30 s of the truth's is "found"
QUESTIONS_NEEDED = 0.8
OUTCOMES = {"answered", "deferred", "not answered"}


def parse_truth(path: Path) -> dict:
    """The truth file as {lecture, plan, truth, questions}; ValueError, naming
    the line, on anything it cannot read. Blank lines and # comments skip."""
    out: dict = {
        "lecture": None,
        "audience": path.stem,  # its own class: no open items carried in
        "expectations": "",  # left empty: the analysis infers them
        "scheduled": 60,
        "pauses": None,  # not given: the count is not checked
        "plan": [],  # (name, scope note)
        "truth": {},
        "not_covered": {},  # topic -> [concepts]
        "completed": [],  # topic names the teacher completed (LECTURE API v0.9)
        "questions": [],
    }
    section = None
    for number, raw in enumerate(path.read_text("utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            if line.startswith("lecture:"):
                out["lecture"] = (path.parent / line[8:].strip()).resolve()
            elif line.startswith(("audience:", "expectations:")):
                key, value = line.split(":", 1)
                out[key] = value.strip()
            elif line.startswith("scheduled:"):
                out["scheduled"] = int(line.split(":", 1)[1])
            elif line.startswith("completed:"):
                names = line.split(":", 1)[1].split(",")
                out["completed"] = [n.strip() for n in names if n.strip()]
            elif line.startswith("pauses:"):
                out["pauses"] = int(line.split(":", 1)[1])
            elif line in ("plan:", "truth:", "not covered:", "questions:"):
                section = line[:-1]
            elif section == "plan":
                name, _, scope = line.partition("| scope:")
                out["plan"].append((name.strip(), scope.strip()))
            elif section == "not covered":
                name, concept = (x.strip() for x in line.split(":", 1))
                out["not_covered"].setdefault(name, []).append(concept)
            elif section == "truth":
                name, value = (x.strip() for x in line.rsplit(":", 1))
                if value == "not taught":
                    out["truth"][name] = 0.0
                else:  # "about <n> min"
                    out["truth"][name] = float(value.split()[1])
            elif section == "questions":
                head, outcome = (x.strip() for x in line.rsplit("->", 1))
                stamp, _, text = head.partition(" ")
                mm, ss = stamp.split(":")
                if outcome not in OUTCOMES:
                    raise ValueError(f"outcome must be one of {sorted(OUTCOMES)}")
                at_ms = (int(mm) * 60 + int(ss)) * 1000
                out["questions"].append((at_ms, text.strip(), outcome))
            else:
                raise ValueError("not under plan:, truth: or questions:")
        except (ValueError, IndexError) as exc:
            raise ValueError(f"{path.name} line {number}: {raw!r}: {exc}") from exc
    planned = {name for name, _ in out["plan"]}
    if out["lecture"] is None or set(out["truth"]) != planned:
        raise ValueError("needs lecture:, and one truth: line per plan: topic")
    if not set(out["not_covered"]) <= planned:
        raise ValueError("not covered: names a topic that is not in plan:")
    if not set(out["completed"]) <= planned:
        raise ValueError("completed: names a topic that is not in plan:")
    return out


def score(truth: dict, report: dict, transcript: list[dict]) -> list[tuple]:
    """Scorecard lines: (passed, text). passed None = information only."""
    lines: list[tuple] = []
    lines += expectation_checks(truth, report)
    measured = report["measured"]
    summary = report["class_summary"] or {}
    topics = {t["name"]: t for t in measured["topics"] or []}
    judged = {t["name"]: t for t in summary.get("topics", [])}
    not_found = summary.get("topics_not_found") or []
    for name, minutes in truth["truth"].items():
        row = topics.get(name)
        if row is None:
            errors = report["errors"].get("structure", "no row")
            lines.append((False, f"topic {name}: missing from report ({errors})"))
            continue
        allowed = max(2.0, 0.2 * minutes)
        got = row["actual_minutes"]
        said = f"about {minutes:g} min" if minutes else "not taught"
        lines.append(
            (
                abs(got - minutes) <= allowed,
                f"topic minutes  {name}: report {got:g}, truth {said} "
                f"(allowed +-{allowed:g})",
            )
        )
        if minutes:
            lines.append(
                (
                    name not in not_found,
                    f"not found      {name}: taught, report "
                    f"{'lists it as not found' if name in not_found else 'found it'}",
                )
            )
        lines += topic_checks(name, judged.get(name), truth)
    for t in summary.get("topics", []):
        if t["discovered"]:
            lines.append(
                (None, f"discovered     {t['name']}: {t['actual_minutes']:g} min")
            )
    found = 0
    unused = list(measured["questions"] or [])
    verdicts = summary.get("qa") or []
    for at_ms, text, outcome in truth["questions"]:
        near = [q for q in unused if abs(q["at_ms"] - at_ms) <= MATCH_MS]
        match = min(near, key=lambda q: abs(q["at_ms"] - at_ms), default=None)
        where = f"{clock(at_ms)} {text!r} ({outcome})"
        if match is None:
            lines.append((False, f"question       {where}: not found"))
        else:
            unused.remove(match)
            found += 1
            got = f"found at {clock(match['at_ms'])}, report {match['outcome']}"
            lines.append((True, f"question       {where}: {got}"))
        if outcome == "deferred":
            ok = match is not None and match["outcome"] == "deferred"
            lines.append((ok, f"deferral       {where}: {'found' if ok else 'MISSED'}"))
            said = verdict_of(match, verdicts) if match else None
            lines.append(
                (said == "deferred", f"verdict        {where}: stage 2 says {said}")
            )
    asked = len(truth["questions"])
    if asked:
        lines.append(
            (
                found >= QUESTIONS_NEEDED * asked,
                f"questions      {found} of {asked} found (target 80%)",
            )
        )
    for q in unused:
        extra = f"{clock(q['at_ms'])} ({q['outcome']})"
        lines.append((None, f"extra          report question {extra}: not in truth"))
    ids = {s["id"] for s in transcript}
    bad = unevidenced(measured, ids)
    lines.append((not bad, f"evidence       {bad} findings without valid evidence"))
    claims, bad = ai_claims(report, ids)
    lines.append(
        (not bad, f"ai evidence    {bad} of {claims} AI claims cite unknown segments")
    )
    dropped = report["dropped_findings"]
    lines.append((None, f"dropped        {dropped} model findings the check removed"))
    lines.append(
        (None, f"unverified     {report['unverified_concepts']} covered concepts")
    )
    lines += notes_checks(report)
    lines += question_checks(report, Settings().lecture)
    lines += completion_checks(report, truth)
    lines += pause_checks(truth, report)
    with_lines = sum(1 for t in measured["topics"] or [] if t["segment_ids"])
    budget = 3 + 2 * with_lines
    lines.append(
        (
            report["llm_calls"] <= budget,
            f"budget         {report['llm_calls']} model calls; budget 3 + 2 x "
            f"{with_lines} topics = {budget} (retries and windows add to it)",
        )
    )
    for section, why in report["errors"].items():
        lines.append((False, f"section        {section} failed: {why}"))
    return lines


def expectation_checks(truth: dict, report: dict) -> list[tuple]:
    """Typed expectations come back as "user"; none typed: "ai_inferred", with
    a text. The text is shown, so a reader can judge the bar itself."""
    got = report["expectations"]
    want = "user" if truth["expectations"] else "ai_inferred"
    return [
        (
            got["source"] == want and bool(got["text"]),
            f"expectations   source {got['source']} (want {want}), "
            f"{len(got['text'] or '')} characters",
        ),
        (None, f"expectations   text: {got['text']}"),
    ]


def topic_checks(name: str, topic: dict | None, truth: dict) -> list[tuple]:
    """The needs_more_time and planned_for_later checks for one topic."""
    if topic is None:
        return [(None, f"more time      {name}: not judged")]

    def status(wanted: str) -> list[str]:
        return [c["concept"] for c in topic["concepts"] if c["status"] == wanted]

    missing = bool(truth["not_covered"].get(name))
    out = [
        (
            topic["needs_more_time"] == missing,
            f"more time      {name}: report {topic['needs_more_time']}, truth "
            f"{missing}; model's not covered: "
            f"{', '.join(status('not_covered')) or 'none'}",
        )
    ]
    # A scope note means some of it is for later, unless the teacher marked
    # the topic completed: then nothing is "for later" (judge.py).
    if dict(truth["plan"])[name] and name not in truth["completed"]:
        later = status("planned_for_later")
        out.append(
            (
                bool(later),
                f"later          {name}: planned for later: "
                f"{', '.join(later) or 'none'}",
            )
        )
    return out


def verdict_of(question: dict, verdicts: list[dict]) -> str | None:
    """Stage 2's verdict on a report question: the Q&A entry sharing its ids."""
    ids = set(question["question_segment_ids"])
    found = [v for v in verdicts if ids & set(v["question_segment_ids"])]
    return found[0]["verdict"] if found else None


def notes_checks(report: dict) -> list[tuple]:
    """Each study-notes section cites segments of its own topic only."""
    notes = report.get("notes")
    if notes is None:
        return [(False, "notes          missing from the report")]
    own = {t["idx"]: set(t["segment_ids"]) for t in report["measured"]["topics"]}
    sections = [(t, s) for t in notes["detailed"] for s in t["sections"]]
    stray = sum(not set(s["segment_ids"]) <= own[t["topic_idx"]] for t, s in sections)
    written = {t["topic_idx"] for t in notes["detailed"]}
    missing = [i for i, ids in own.items() if ids and i not in written]
    return [
        (
            not stray and not missing,
            f"notes grounded {len(sections)} sections over {len(written)} topics; "
            f"{stray} cite another topic's lines; topics without notes: "
            f"{missing or 'none'}",
        ),
        (
            None,
            f"not taught     {len(notes['not_taught']['not_covered'])} not covered, "
            f"{len(notes['not_taught']['planned_for_later'])} planned for later",
        ),
    ]


def pause_checks(truth: dict, report: dict) -> list[tuple]:
    """One pause rule: each listed pause at least min_s, the sums agree."""
    p = report["measured"]["pauses"]
    lengths = [i["duration_s"] for i in p["items"]]
    ok = (
        all(i["end_ms"] - i["start_ms"] >= p["min_s"] * 1000 for i in p["items"])
        and p["count"] == len(lengths)
        and abs(p["total_s"] - sum(lengths)) <= len(lengths)  # whole-second rounding
    )
    if truth["pauses"] is not None:
        ok = ok and p["count"] == truth["pauses"]
    want = "" if truth["pauses"] is None else f", truth {truth['pauses']}"
    return [
        (
            ok,
            f"pauses         {p['count']} of {p['min_s']:g} s or more{want}, "
            f"{p['total_s']} s in all",
        )
    ]


def ai_claims(report: dict, ids: set[int]) -> tuple[int, int]:
    """(AI claims citing segment ids, how many cite none or an unknown one):
    covered concepts, study-notes sections and taught interview questions.
    Verdicts cite stage 1's question ids,
    checked in "evidence"; the Q&A list is copied from the transcript."""
    summary = report["class_summary"] or {}
    cited = [
        c["segment_ids"]
        for t in summary.get("topics", [])
        for c in t["concepts"]
        if c["status"] == "covered"
    ]
    notes = report.get("notes") or {}
    cited += [
        s["segment_ids"] for t in notes.get("detailed", []) for s in t["sections"]
    ]
    cited += [  # taught interview questions cite lines too; beyond ones none
        q["segment_ids"]
        for t in notes.get("detailed", [])
        for q in t.get("questions", [])
        if q["scope"] == "taught"
    ]
    return len(cited), sum(not c or not set(c) <= ids for c in cited)


def unevidenced(report: dict, ids: set[int]) -> int:
    """Measured findings whose cited segments are missing or unknown."""
    bad = 0
    for t in report.get("topics") or []:
        bad += t["actual_minutes"] > 0 and not set(t["segment_ids"]) <= ids
    for q in report.get("questions") or []:
        cited = set(q["question_segment_ids"]) | set(q["answer_segment_ids"])
        needs_answer = q["outcome"] != "no_answer_found"
        bad += (
            not q["question_segment_ids"]
            or (needs_answer and not q["answer_segment_ids"])
            or not cited <= ids
        )
    for item in report.get("open_items") or []:
        # This eval's lecture is alone in its class: every item is its own.
        bad += (
            not item["question_segment_ids"]
            or not set(item["question_segment_ids"]) <= ids
        )
    return bad


def clock(ms: int) -> str:
    return f"{ms // 60_000:02d}:{ms // 1000 % 60:02d}"


def main(truth_file: str, report_file: str | None = None) -> int:
    path = Path(truth_file).resolve()
    truth = parse_truth(path)
    start = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0)
    plan = {
        "title": f"eval {path.stem}",
        "subject": "eval",
        "purpose": "classroom",
        "audience": truth["audience"],
        "expectations": truth["expectations"],
        "scheduled_start": start.isoformat(),
        "scheduled_end": (start + timedelta(minutes=truth["scheduled"])).isoformat(),
        "topics": [{"name": n, "scope_note": note} for n, note in truth["plan"]],
    }
    with tempfile.TemporaryDirectory() as work:
        names = [name for name, _ in truth["plan"]]
        completed = [names.index(n) for n in truth["completed"]]
        body, transcript, elapsed, summary = run_pipeline(
            truth["lecture"], Path(work), plan, start.isoformat(), completed
        )
    if body["status"] != "ready":
        print(f"FAILED: lecture status {body['status']}: {body['error']}")
        return 1
    if report_file:
        Path(report_file).write_text(
            json.dumps(body["report"], indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        Path(report_file).with_suffix(".md").write_text(
            summary or "", encoding="utf-8", newline="\n"
        )
        print(f"wrote {report_file} and its .md")
    lines = score(truth, body["report"], transcript)
    gated = [ok for ok, _ in lines if ok is not None]
    name = path.stem.removeprefix("truth_")
    audio_ms = transcript[-1]["end_ms"] if transcript else 0
    card = [
        f"lecture eval: {name}, {date.today().isoformat()}",
        f"recording {truth['lecture'].name}, speech up to {clock(audio_ms)}, "
        f"chunks {body['chunks']}, upload to report {elapsed:.1f} s",
        "",
        *(
            f"{'PASS' if ok else 'FAIL' if ok is False else 'info'}  {text}"
            for ok, text in lines
        ),
        "",
        f"total: {sum(gated)} of {len(gated)} checks pass: "
        f"{'PASS' if all(gated) else 'FAIL'}",
    ]
    text = "\n".join(card) + "\n"
    out = FINDINGS / f"eval_{name}_{date.today():%Y%m%d}.txt"
    out.write_text(text, encoding="utf-8", newline="\n")
    print(text.encode("ascii", "replace").decode("ascii"), end="")
    print(f"wrote {out}")
    return 0 if all(gated) else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
