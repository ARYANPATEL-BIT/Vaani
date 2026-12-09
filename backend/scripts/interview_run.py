"""One real typed mock interview, end to end, on a throwaway server.

    uv run python scripts/interview_run.py [--port 8765]

1. Copies backend/data/vaani.db (read-only SQLite backup) into a temporary
   folder, and adds the synthetic analysed lecture
   (docs/findings/lecture-mode/report_v3_completion_20261208.json) to the
   COPY, owned by "local". The real database is only ever read, once.
2. Starts uvicorn on --port (default 8765; never 8000) with sign-in off,
   VAANI_DB__PATH on the copy, speech synthesis off (typed mode needs no
   voice) and the Groq recogniser (built, never called: typed answers send
   no audio). Keys come from backend/.env as usual and are never printed.
3. Creates a 6-question interview (answer_language hinglish, typed), waits
   for the plan, then plays it over the socket one question at a time: each
   answer is typed in pieces (user.text, added to the answer), then the
   "next" button (interview.command). Each answer has a ROLE (`roles`,
   adapted to the questions actually planned):
     good      its key points, in two pieces when it has two or more
     partly    its first key point only (half of it, when it has just one)
     wrong     its first key point, then a CONFIDENT WRONG statement
               (heavier objects have less inertia, and accelerate more for
               the same force): the report must catch it. Given to the
               first question after the first whose key points speak of
               inertia, mass or acceleration, so its lines can correct it
     skip      the skip button
     hint      the hint button, then a good answer
     hinglish  its first key point in Hinglish, in Roman script
   The other questions take good, partly, skip, hint, hinglish, in order.
   "next" after the last question ends it: completed.
4. Waits for scoring and prints the report (ASCII only): per question the
   answer, the verdict, each key point's result and quotes, the wrong
   statements with their corrections and cited lines, how to improve, the
   score; the summary (strong, weak, missing, wrong, focus next);
   scoring.corrections; and the plan's drop counts. Also written, UTF-8, to
   docs/findings/interview/run_<yyyymmdd-hhmmss>.txt.

BUDGET (real requests): Gemini 1 plan + 1 scoring (at most 3 each with
retries). Set VAANI_LLM__MAX_REQUESTS_PER_PROCESS to hold the server to a
hard total (the spend cap is checked before every request). Groq 0: the
interviewer calls no model, and typed answers send no audio.
"""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path

import httpx
from websockets.sync.client import connect

BACKEND = Path(__file__).resolve().parent.parent
ROOT = BACKEND.parent
REAL_DB = BACKEND / "data/vaani.db"
REPORT = ROOT / "docs/findings/lecture-mode/report_v3_completion_20261208.json"
OUT = ROOT / "docs/findings/interview"
START = {
    "type": "session.start",
    "persona": "default",
    "mode": "vad",
    "audio": {"sample_rate": 16000, "channels": 1, "frame_ms": 20},
}
LINES: list[str] = []


def out(text: str = "") -> None:
    line = text.encode("ascii", "replace").decode("ascii")
    LINES.append(line)
    print(line, flush=True)


def copy_db(work: Path) -> Path:
    """A consistent copy of the real database (WAL included), read-only."""
    target = work / "vaani.db"
    source = sqlite3.connect(f"{REAL_DB.resolve().as_uri()}?mode=ro", uri=True)
    dest = sqlite3.connect(target)
    try:
        source.backup(dest)
    finally:
        source.close()
        dest.close()
    return target


def add_lecture(db: Path) -> str:
    lecture_id = uuid.uuid4().hex
    conn = sqlite3.connect(db)
    try:
        conn.execute(
            "INSERT INTO lectures (id, owner_email, title, subject, audience, "
            "scheduled_start, scheduled_end, status, created_at, report_json) "
            "VALUES (?, 'local', 'Newton (synthetic)', 'Physics', 'class 9', "
            "'2026-12-03T10:00:00+05:30', '2026-12-03T10:03:00+05:30', 'ready', "
            "'2026-12-03T04:30:00+00:00', ?)",
            (lecture_id, REPORT.read_text(encoding="utf-8")),
        )
        conn.commit()
    finally:
        conn.close()
    return lecture_id


def start_server(db: Path, port: int, log: Path) -> subprocess.Popen:
    env = {
        **os.environ,
        "VAANI_DB__PATH": str(db),
        "VAANI_AUTH__ENABLED": "false",
        "VAANI_TTS__ENABLED": "false",
        "VAANI_ASR__ENGINE": "groq",
        "VAANI_ASR__PARTIAL_INTERVAL_MS": "0",
    }
    command = [sys.executable, "-m", "uvicorn", "vaani.app:create_app", "--factory",
               "--host", "127.0.0.1", "--port", str(port)]  # fmt: skip
    with open(log, "wb") as sink:
        server = subprocess.Popen(
            command, cwd=BACKEND, env=env, stdout=sink, stderr=sink
        )
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        try:
            if (
                httpx.get(f"http://127.0.0.1:{port}/health", timeout=2).status_code
                == 200
            ):
                return server
        except httpx.HTTPError:
            time.sleep(1)
        if server.poll() is not None:
            break
    server.terminate()
    raise SystemExit(f"the server did not start; its log: {log}")


def wait_for(http: httpx.Client, iid: str, states: tuple[str, ...]) -> dict:
    deadline = time.monotonic() + 300
    while True:
        body = http.get(f"/api/interviews/{iid}").json()
        if body["state"] in states or time.monotonic() > deadline:
            return body
        time.sleep(2)


def until_idle(ws) -> list[dict]:
    """Every JSON message up to the agent's next idle."""
    msgs = []
    while True:
        message = ws.recv(timeout=120)
        if isinstance(message, bytes):
            continue
        msgs.append(json.loads(message))
        if msgs[-1]["type"] == "turn.state" and msgs[-1]["state"] == "idle":
            return msgs


WRONG = (
    "I am sure about this: heavier objects have less inertia, and for the "
    "same force a heavier object accelerates more."
)


def show(msgs: list[dict]) -> None:
    said = "".join(m["delta"] for m in msgs if m["type"] == "agent.text").strip()
    if said:
        out(f"  interviewer: {said}")
    for m in msgs:
        if m["type"].startswith("interview.") or m["type"] == "error":
            out(f"    [{m['type']}] {json.dumps(m, ensure_ascii=True)}")


def piece(ws, text: str) -> None:
    """One typed piece of the answer: added to it, never answered."""
    out(f"  student types: {text}")
    ws.send(json.dumps({"type": "user.text", "text": text}))
    show(until_idle(ws))
    time.sleep(1.1)  # [gateway] min_text_interval_ms between typed messages


def button(ws, command: str) -> None:
    out(f"  student presses: {command}")
    ws.send(json.dumps({"type": "interview.command", "command": command}))
    show(until_idle(ws))


def roles(questions: list[dict]) -> list[str]:
    """One role per question (module doc): `wrong` where the lecture can
    correct it, the others in order."""
    about = ("inertia", "mass", "accelerat")
    hits = [
        i
        for i, q in enumerate(questions)
        if i > 0 and any(w in p["text"].lower() for p in q["key_points"] for w in about)
    ]
    wrong_at = hits[0] if hits else min(2, len(questions) - 1)
    rest = iter(["good", "partly", "skip", "hint", "hinglish"])
    return [
        "wrong" if i == wrong_at else next(rest, "good") for i in range(len(questions))
    ]


def play(ws, questions: list[dict]) -> None:
    """The scripted answers, one question at a time (module doc)."""
    for i, (q, role) in enumerate(zip(questions, roles(questions), strict=True)):
        points = [p["text"] for p in q["key_points"]]
        out(f"Q{i + 1} ({q['difficulty']}, {q['type']}, {role}): {q['text']}")
        if role == "good":
            piece(ws, points[0])
            if len(points) > 1:
                piece(ws, " ".join(points[1:]))
        elif role == "partly":
            words = points[0].split()
            piece(
                ws, points[0] if len(points) > 1 else " ".join(words[: len(words) // 2])
            )
        elif role == "wrong":
            piece(ws, f"{points[0]}. {WRONG}")
        elif role == "skip":
            button(ws, "skip")
            continue
        elif role == "hint":
            button(ws, "hint")
            piece(ws, " ".join(points))
        else:
            piece(ws, f"Mujhe lagta hai ki {points[0].lower()}, matlab yahi hota hai")
        button(ws, "next")


def print_report(report: dict) -> None:
    s = report["summary"]
    out()
    out(
        f"REPORT v{report['version']}: overall {s['overall_pct']}%, {s['counted']} "
        f"of {s['total']} counted; answered {s['answered']}, skipped "
        f"{s['skipped']}, not answered {s['not_answered']}, not asked "
        f"{s['not_asked']}, unscored {s['unscored']}, hints {s['hints_used']}"
    )
    for q in report["questions"]:
        capped = " (capped: hint)" if q["capped_by_hint"] else ""
        out(f"- Q{q['index'] + 1} {q['status']}, verdict {q['verdict']}, "
            f"score {q['score_pct']}{capped}")  # fmt: skip
        out(f"    {q['text']}")
        if q["answer"]:
            out(f"    answer: {q['answer']}")
        for p in q["key_points"]:
            cites = [c["segment_ids"] for c in p["cites"]]
            out(f"    [{p['result']}] {p['text']} (lines {cites})")
            for quote in p["quotes"]:
                out(f'        quote: "{quote}"')
        for w in q["wrong"]:
            out(f'    WRONG: "{w["quote"]}" -- {w["why"]}')
            out(f"        correct: {w['correct']}")
            cites = [(c["segment_id"], c["start_ms"]) for c in w["cites"]]
            out(f"        cites (line, ms): {cites}")
        for line in q["improve"]:
            out(f"    improve: {line}")
    out(f"strong: {[c['concept'] for c in s['strong']]}")
    out(f"weak: {[c['concept'] for c in s['weak']]}")
    out(f"missing: {[(c['concept'], c['key_points']) for c in s['missing']]}")
    out(f"wrong: {[(w['question'] + 1, w['quote']) for w in s['wrong']]}")
    out("focus next: " + str([(c["concept"], c["score_pct"],
        [x["segment_id"] for x in c["lines"]]) for c in s["focus_next"]]))  # fmt: skip
    out(f"scoring: {report['scoring']}")
    out(f"plan: {report['plan']}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.port in (8000, 5173):
        raise SystemExit("pick another port: 8000 and 5173 are the developer's")
    work = Path(tempfile.mkdtemp(prefix="interview_run_"))
    out(f"interview run, {datetime.now():%Y-%m-%d %H:%M}, port {args.port}")
    db = copy_db(work)
    lecture_id = add_lecture(db)
    server = start_server(db, args.port, work / "server.log")
    try:
        http = httpx.Client(base_url=f"http://127.0.0.1:{args.port}", timeout=30)
        body = {"lecture_ids": [lecture_id], "question_count": 6, "difficulty": "mixed",
                "answer_language": "hinglish", "input": "text"}  # fmt: skip
        created = http.post("/api/interviews", json=body)
        out(f"create: {created.status_code} {created.text}")
        iid = created.json()["id"]
        planned = wait_for(http, iid, ("planned", "plan_failed"))
        out(f"plan: {planned['state']}, {len(planned['questions'])} questions, "
            f"notice {planned['notice']}, error {planned['error']}")  # fmt: skip
        if planned["state"] != "planned":
            return 1
        # Key points stay hidden until the end: read them from the copy, as
        # only this script (playing the student) may.
        conn = sqlite3.connect(db)
        rows = conn.execute(
            "SELECT text, type, difficulty, key_points_json FROM interview_questions "
            "WHERE interview_id = ? ORDER BY idx", (iid,)
        ).fetchall()  # fmt: skip
        (plan_json,) = conn.execute(
            "SELECT plan_json FROM interviews WHERE id = ?", (iid,)
        ).fetchone()
        conn.close()
        out(f"planning cost {json.loads(plan_json)['llm_calls']} model requests")
        questions = [
            {"text": t, "type": k, "difficulty": d, "key_points": json.loads(kp)}
            for t, k, d, kp in rows
        ]
        with connect(f"ws://127.0.0.1:{args.port}/ws/session") as ws:
            ws.send(json.dumps({**START, "interview_id": iid}))
            out(f"interviewer: {''.join(m.get('delta', '') for m in until_idle(ws))}")
            play(ws, questions)
        scored = wait_for(http, iid, ("scored", "score_failed"))
        out(f"scoring: {scored['state']} {scored['error'] or ''}")
        if scored["state"] == "scored":
            print_report(http.get(f"/api/interviews/{iid}/report").json())
    finally:
        server.terminate()
        server.wait(timeout=30)
    # Every model request the server made (any job: planning, scoring, or a
    # lecture analysis it resumed from the copied database), from its log.
    log = (work / "server.log").read_text(encoding="utf-8", errors="replace")
    out(f"server: {log.count('analysis request answered')} model requests answered")
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"run_{datetime.now():%Y%m%d-%H%M%S}.txt"
    path.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
    print(f"written: {path.relative_to(ROOT).as_posix()}")
    if scored["state"] != "scored":
        # Kept: the database copy (POST .../score can retry it) and the log.
        print(f"kept for a retry: {work}")
        return 1
    shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
