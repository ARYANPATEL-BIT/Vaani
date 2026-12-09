"""Rebuild the synthetic lecture's transcript lines, the ones its report cites.

    uv run python scripts/make_synthetic_lines.py          # print the table
    uv run python scripts/make_synthetic_lines.py --write  # also write the fixture

WHY. scripts/interview_run.py and the interview browser check plan and score
interviews on the synthetic lecture's stored report
(docs/findings/lecture-mode/report_v3_completion_20261208.json). Its study
notes and questions cite transcript lines by segment id (1002, 3005...), and
scoring shows the model those lines and turns them into times. The
transcription run that made the report was never saved, so no database has
the lines. This rebuilds them, with no model request.

HOW. The words come from the lecture's own ground-truth script
(tests/fixtures/synthetic_lecture.json: 20 lines, each with its start and end
in the audio). Which words each id held comes from the report itself: its
timeline lists all 18 segment ids of that run, in blocks with their times
(0: 2.1 to 16.0 s; 1, 2: 16.0 to 33.8 s; 1000, 1001: 35.3 to 50.9 s; 1002:
50.9 to 67.8 s; 2000 on: from 68.7 s ...), and its study notes and questions
quote what each id said ("force is measured in newtons" for 3004). SEGMENTS
below writes that down: each id, the script lines (and, for part of a line,
which sentences) it holds. A part of a line gets its share of the line's time
by character position. Every sentence of the script is used exactly once.

Output: tests/fixtures/synthetic_lecture_lines.json, {"note", "lines": [{id,
start_ms, end_ms, text}]}, in time order. tests/test_synthetic_lines.py checks
that it is what this script builds, and that every id the report cites is in it.
"""

import argparse
import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
SCRIPT = BACKEND / "tests/fixtures/synthetic_lecture.json"
OUT = BACKEND / "tests/fixtures/synthetic_lecture_lines.json"
REPORT = (
    BACKEND.parent / "docs/findings/lecture-mode/report_v3_completion_20261208.json"
)

# id -> the script lines it holds: a line index, or (line index, sentence
# index) for one sentence of a line. Evidence: the module doc.
SEGMENTS: dict[int, list] = {
    0: [0, 1, 2],  # good morning, attendance, "today Newton's laws"
    1: [3],  # first law, "also called the law of inertia"
    2: [4],  # an object at rest stays at rest...
    1000: [5],  # the book on the table
    1001: [6],  # the ball on a smooth floor
    1002: [7, (8, 0)],  # inertia defined, heavier = more; the bus stops
    2000: [(8, 1), 9, 10],  # seat belts; the friction question and answer
    2001: [11],  # "Now let us move to Newton's second law"
    3000: [12],  # force equals mass times acceleration
    3001: [13],  # the empty and the full shopping cart
    3002: [(14, 0)],  # double the force, the acceleration doubles
    3003: [(14, 1)],  # double the mass, the acceleration halves
    3004: [(15, 0)],  # force is measured in newtons
    3005: [(15, 1)],  # one newton, defined
    4000: [16],  # the worked example, 6 newtons
    4001: [17],  # the rockets question
    4002: [18],  # "it needs the third law"
    4003: [19],  # homework, see you tomorrow
}


def sentences(text: str) -> list[str]:
    return re.split(r"(?<=[.?!])\s+", text.strip())


def piece(line: dict, which: int | None) -> tuple[str, int, int]:
    """(text, start_ms, end_ms) of a whole line, or of its sentence `which`,
    timed by its share of the line's characters."""
    if which is None:
        return line["text"], line["start_ms"], line["end_ms"]
    parts = sentences(line["text"])
    before = sum(len(p) + 1 for p in parts[:which])
    span, length = line["end_ms"] - line["start_ms"], len(line["text"])
    start = line["start_ms"] + round(span * before / length)
    end = line["start_ms"] + round(span * (before + len(parts[which])) / length)
    return parts[which], start, end


def build() -> list[dict]:
    script = json.loads(SCRIPT.read_text(encoding="utf-8"))
    used: set[tuple[int, int]] = set()
    lines = []
    for seg_id, spec in SEGMENTS.items():
        texts, starts, ends = [], [], []
        for item in spec:
            index, which = item if isinstance(item, tuple) else (item, None)
            text, start, end = piece(script[index], which)
            count = len(sentences(script[index]["text"]))
            parts = range(count) if which is None else [which]
            used.update((index, p) for p in parts)
            texts.append(text)
            starts.append(start)
            ends.append(end)
        lines.append(
            {
                "id": seg_id,
                "start_ms": min(starts),
                "end_ms": max(ends),
                "text": " ".join(texts),
            }  # fmt: skip
        )
    every = {
        (i, p)
        for i, line in enumerate(script)
        for p in range(len(sentences(line["text"])))
    }
    assert used == every, f"sentences not used exactly once: {sorted(every ^ used)}"
    return sorted(lines, key=lambda line: line["start_ms"])


def evidence() -> dict[int, list[str]]:
    """What the report's study notes, questions and Q&A say each id taught."""
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    said: dict[int, list[str]] = {}
    for topic in report["notes"]["detailed"]:
        for section in topic["sections"]:
            for i in section["segment_ids"]:
                said.setdefault(i, []).extend(section["points"])
        for q in topic.get("questions", []):
            for i in q.get("segment_ids") or []:
                said.setdefault(i, []).extend(q["key_points"])
    for qa in report["class_summary"]["qa"]:
        for i in qa["question_segment_ids"]:
            said.setdefault(i, []).append(qa["question"])
        for i in qa.get("answer_segment_ids") or []:
            said.setdefault(i, []).append(qa.get("answer") or "")
    return said


def table(lines: list[dict]) -> list[str]:
    """id, time, the rebuilt text, and the report's own words for that id
    (ASCII only), so a reader can check each match."""
    said = evidence()
    out = []
    for line in lines:
        start, end = line["start_ms"] / 1000, line["end_ms"] / 1000
        out.append(f"{line['id']:>5}  {start:6.1f}-{end:6.1f} s  {line['text']}")
        for words in dict.fromkeys(said.get(line["id"], [])):
            out.append(f"{'':>24}report: {words}")
    return [row.encode("ascii", "replace").decode() for row in out]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--write", action="store_true", help="write the fixture")
    args = parser.parse_args()
    lines = build()
    print("\n".join(table(lines)))
    if args.write:
        body = {
            "note": "Rebuilt by scripts/make_synthetic_lines.py from the ground-truth "
            "script and the report's timeline and quotes; see that script.",
            "lines": lines,
        }
        OUT.write_text(
            json.dumps(body, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        print(f"written: {OUT.relative_to(BACKEND.parent).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
