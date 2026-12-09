"""Mock-interview planner eval on the synthetic truth lectures.

    uv run python scripts/interview_eval.py

Plans three interviews with the REAL analysis model ([lecture]
analysis_provider, keys from backend/.env) from the two stored reports of
the synthetic lecture:
  truth     docs/findings/lecture-mode/report_v3_completion_20261208.json
            (truth_synthetic.txt: first law completed, typed expectations)
  inferred  docs/findings/lecture-mode/report_v3_completion_inferred_20261208.json
            (truth_synthetic_inferred.txt: first and third law completed,
            inferred expectations)
  1. single mode on truth, 2. single mode on inferred, 3. multi mode on both.
Nothing is transcribed or re-analysed: the reports are read as stored.

BUDGET: one planner request per interview, 3 in all, through the one Pacer
([lecture].analysis_min_interval_s apart). Worst case 3 per interview (a
failed request retried, then an invalid reply retried): 9.

Scored independently of the planner's own checks, from the reports:
  untaught     no question on a concept whose stage 2 status is not
               "covered" (Newton's third law is never taught)
  grounded     every key point cites lines, and only lines of its own
               topic (the topic's labelled lines or its covered concepts')
  balance      per lecture, single-lecture questions == its quota, unless
               the planner dropped some (then the drop counts say why)
  order        difficulty never goes down (easy -> medium -> hard)
Also printed: drop counts per reason, unused spares, hints removed, and the
model requests each plan cost.

Prints the scorecard (ASCII only) and writes it, UTF-8, to
docs/findings/interview/eval_synthetic_<yyyymmdd-hhmmss>.txt.
"""

import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

from vaani.config import Settings
from vaani.interviews import planner, sources
from vaani.lectures.analyze import build_analysis_llm
from vaani.lectures.model import ModelCaller, Pacer
from vaani.spend import RequestCap

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "docs/findings/lecture-mode"
OUT = ROOT / "docs/findings/interview"
LECTURES = {
    "truth": REPORTS / "report_v3_completion_20261208.json",
    "inferred": REPORTS / "report_v3_completion_inferred_20261208.json",
}
RUNS = [
    ("single truth", ["truth"]),
    ("single inferred", ["inferred"]),
    ("multi both", ["truth", "inferred"]),
]
SETTINGS = {"question_count": 8, "difficulty": "mixed", "answer_language": "en"}
ORDER = ("easy", "medium", "hard")


def ascii_only(text: str) -> str:
    return text.encode("ascii", "replace").decode("ascii")


def scorecard(name: str, reports: dict, cat: dict, goal: dict, picked, calls: int):
    lines = [
        f"== {name}: {len(picked.questions)} kept of {goal['total']} "
        f"(requested {SETTINGS['question_count']}, cross target "
        f"{goal['cross']}), {calls} model requests"
    ]
    untaught = ungrounded = 0
    for q in picked.questions:
        for s in q["sources"]:
            report = reports[s["lecture_id"]]
            topic = next(
                t
                for t in report["class_summary"]["topics"]
                if t["idx"] == s["topic_idx"]
            )
            status = topic["concepts"][s["concept_idx"]]["status"]
            untaught += status != "covered"
        topics = {s["lecture_id"]: s["topic_idx"] for s in q["sources"]}
        for p in q["key_points"]:
            if not p["cites"]:
                ungrounded += 1
            for c in p["cites"]:
                allowed = _allowed(
                    reports[c["lecture_id"]], topics.get(c["lecture_id"])
                )
                ungrounded += not set(c["segment_ids"]) <= allowed
    lines.append(
        f"  untaught   {untaught} questions on a concept not covered "
        f"({'PASS' if not untaught else 'FAIL'})"
    )
    lines.append(
        f"  grounded   {ungrounded} key points or cites outside their "
        f"topic ({'PASS' if not ungrounded else 'FAIL'})"
    )
    for lec, quota in zip(cat["lectures"], goal["quota"], strict=True):
        n = sum(
            len(q["sources"]) == 1
            and q["sources"][0]["lecture_id"] == lec["lecture_id"]
            for q in picked.questions
        )
        ok = n == quota or bool(picked.dropped)
        lines.append(
            f"  balance    {lec['alias']} {lec['title']}: {n} single "
            f"questions, quota {quota} ({'PASS' if ok else 'FAIL'})"
        )
    cross = sum(len(q["sources"]) == 2 for q in picked.questions)
    lines.append(f"  cross      {cross} cross-lecture questions")
    levels = [ORDER.index(q["difficulty"]) for q in picked.questions]
    ordered = levels == sorted(levels)
    lines.append(
        f"  order      {[q['difficulty'] for q in picked.questions]} "
        f"({'PASS' if ordered else 'FAIL'})"
    )
    lines.append(f"  dropped    {dict(picked.dropped) or 'none'}")
    lines.append(
        f"  spares     {picked.unused_spares} unused; hints removed "
        f"{picked.hints_removed}; notice: {picked.notice}"
    )
    for q in picked.questions:
        lines.append(f"  - ({q['difficulty']}, {q['type']}) {q['text']}")
        lines += [
            f"      * {p['text']} {[c['segment_ids'] for c in p['cites']]}"
            for p in q["key_points"]
        ]
    return lines, not (untaught or ungrounded) and ordered


def _allowed(report: dict, topic_idx: int | None) -> set[int]:
    topic = next((t for t in sources.material(report) if t["idx"] == topic_idx), None)
    return topic["allowed"] if topic else set()


async def main() -> int:
    settings = Settings()
    llm = build_analysis_llm(
        settings, RequestCap(settings.llm.max_requests_per_process)
    )
    pacer = Pacer(settings.lecture.analysis_min_interval_s)
    reports = {
        k: json.loads(p.read_text(encoding="utf-8")) for k, p in LECTURES.items()
    }
    out: list[str] = [
        f"interview planner eval, {datetime.now():%Y-%m-%d %H:%M}",
        f"settings {SETTINGS}",
        "",
    ]
    passed = total_calls = 0
    try:
        for name, keys in RUNS:
            cat = planner.catalog(
                [
                    {
                        "lecture_id": k,
                        "title": k,
                        "subject": "Physics",
                        "report": reports[k],
                    }
                    for k in keys
                ]
            )
            goal = planner.targets(cat, SETTINGS, settings.interview)
            caller = ModelCaller(llm, pacer, settings.lecture.analysis_overload_waits_s)
            picked = await planner.plan(
                caller, cat, goal, SETTINGS, settings.interview, asyncio.Event()
            )
            lines, ok = scorecard(name, reports, cat, goal, picked, caller.calls)
            out += lines + [""]
            passed += ok
            total_calls += caller.calls
    finally:
        await llm.aclose()
    out.append(f"{passed} of {len(RUNS)} plans pass; {total_calls} model requests")
    text = "\n".join(ascii_only(line) for line in out)
    print(text)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"eval_synthetic_{datetime.now():%Y%m%d-%H%M%S}.txt"
    path.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(f"written: {path.relative_to(ROOT).as_posix()}")
    return 0 if passed == len(RUNS) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
