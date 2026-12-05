"""Lecture mode evaluation: one recording, its hand-written truth, a scorecard.

    uv run python scripts/lecture_eval.py <truth file> [<report.json>]

The truth file is plain text (example and format:
docs/findings/lecture-mode/truth_example.txt):

    lecture: <audio file, relative to the truth file>
    audience: <who the session is for>          (optional)
    expectations: <what they should be able to do>   (optional)
    plan:
      <topic> | <planned minutes>
    truth:
      <topic>: about <n> min
      <topic>: not taught
    questions:
      <mm:ss> <short text> -> answered | deferred | not answered

The recording goes through the REAL pipeline (upload, pause split,
recogniser, analysis model, from config.toml + backend/.env) on a throwaway
database in a temporary folder (scripts/lecture_real_run.py). The report is
then scored against the truth:

  topic minutes    within 20% or 2 min of the truth, whichever is looser
  not found        no taught topic marked not_found_in_recording
  questions        80% or more found: a report question within 30 s
  deferrals        every deferred question found, with outcome "deferred"
  evidence         every finding cites segments that exist in the transcript
  ai evidence      every AI claim that cites segment ids cites ids that exist
  deferred verdict every deferred question's stage 2 verdict is "deferred"

Prints the scorecard (ASCII only) and writes it, UTF-8, to
docs/findings/lecture-mode/eval_<name>_<yyyymmdd>.txt, where <name> is the
truth file's name without "truth_". With a second argument, the full
report is also written there (JSON, UTF-8). Spends real requests: one
recogniser request per chunk (Groq), and at most 2 + one per topic analysis
requests (more when the transcript needs stage 1's windows).
"""

import json
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

from lecture_real_run import run_pipeline  # sets the env before vaani loads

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
        "expectations": "(not given)",
        "plan": [],
        "truth": {},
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
            elif line in ("plan:", "truth:", "questions:"):
                section = line[:-1]
            elif section == "plan":
                name, minutes = line.rsplit("|", 1)
                out["plan"].append((name.strip(), int(minutes)))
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
    return out


def score(truth: dict, report: dict, transcript: list[dict]) -> list[tuple]:
    """Scorecard lines: (passed, text). passed None = information only."""
    lines: list[tuple] = []
    measured = report["measured"]
    topics = {t["name"]: t for t in measured["topics"] or []}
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
                f"(allowed +-{allowed:g}); status {row['status']}",
            )
        )
        if minutes:
            lines.append(
                (
                    row["status"] != "not_found_in_recording",
                    f"not found      {name}: taught, report says {row['status']}",
                )
            )
    found = 0
    unused = list(measured["questions"] or [])
    verdicts = (report["ai_assessment"] or {}).get("qa_verdicts") or []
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
    lines.append((None, f"model calls    {report['llm_calls']} for this report"))
    for section, why in report["errors"].items():
        lines.append((False, f"section        {section} failed: {why}"))
    return lines


def verdict_of(question: dict, verdicts: list[dict]) -> str | None:
    """Stage 2's verdict on a report question: the one sharing its ids."""
    ids = set(question["question_segment_ids"])
    found = [v for v in verdicts if ids & set(v["question_segment_ids"])]
    return found[0]["verdict"] if found else None


def ai_claims(report: dict, ids: set[int]) -> tuple[int, int]:
    """(AI claims citing segment ids, how many cite none or an unknown one):
    covered points, Q&A verdicts and notes' key points. The notes' Q&A list
    is copied from the transcript in code, so it is not counted."""
    ai = report["ai_assessment"] or {}
    cited = [
        p["segment_ids"] for t in ai.get("topics", []) for p in t["covered_points"]
    ]
    cited += [v["question_segment_ids"] for v in ai.get("qa_verdicts", [])]
    notes = report["notes"] or {}
    cited += [p["segment_ids"] for p in notes.get("key_points") or []]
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
    total = sum(m for _, m in truth["plan"])
    plan = {
        "title": f"eval {path.stem}",
        "subject": "eval",
        "purpose": "classroom",
        "audience": truth["audience"],
        "expectations": truth["expectations"],
        "scheduled_start": start.isoformat(),
        "scheduled_end": (start + timedelta(minutes=total)).isoformat(),
        "topics": [{"name": n, "planned_minutes": m} for n, m in truth["plan"]],
    }
    with tempfile.TemporaryDirectory() as work:
        body, transcript, elapsed = run_pipeline(
            truth["lecture"], Path(work), plan, start.isoformat()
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
        print(f"wrote {report_file}")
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
