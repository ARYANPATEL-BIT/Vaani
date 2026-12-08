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
   for the plan, then plays it over the socket with typed answers:
     question 1  a good answer (its key points, in our own words)
     question 2  a partial answer (one key point), to draw the follow-up;
                 the follow-up is answered with the rest
     question 3  skip
     question 4  hint, then a good answer
     question 5  a Hinglish answer, in Roman script
   then "end interview".
4. Waits for scoring and prints the report (ASCII only): per question the
   answer, the follow-up, each key point's result and quotes, the score;
   the summary; scoring.corrections; and the plan's drop counts. Also
   written, UTF-8, to docs/findings/interview/run_<yyyymmdd-hhmmss>.txt.

BUDGET (real requests): Gemini 1 plan + 1 scoring (at most 3 each with
retries); Groq judge (the live chain) one per first answer: questions 1, 2,
4 and 5 = 4 (a Groq failure fails over to Gemini, at most 4 more). No
speech-to-text request.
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


def turn(ws, text: str) -> list[dict]:
    out(f"  student: {text}")
    ws.send(json.dumps({"type": "user.text", "text": text}))
    msgs = until_idle(ws)
    said = "".join(m["delta"] for m in msgs if m["type"] == "agent.text").strip()
    out(f"  interviewer: {said}")
    for m in msgs:
        if m["type"].startswith("interview.") or m["type"] == "error":
            out(f"    [{m['type']}] {json.dumps(m, ensure_ascii=True)}")
    time.sleep(1.1)  # [gateway] min_text_interval_ms between typed messages
    return msgs


def play(ws, questions: list[dict]) -> int:
    """The scripted answers; returns how many judge calls they cost."""
    calls = 0
    for i, q in enumerate(questions[:5]):
        points = [p["text"] for p in q["key_points"]]
        out(f"Q{i + 1} ({q['difficulty']}, {q['type']}): {q['text']}")
        if i == 0:
            turn(ws, " ".join(points))
            calls += 1
        elif i == 1:
            msgs = turn(ws, points[0])
            calls += 1
            if any(m["type"] == "interview.follow_up" for m in msgs):
                turn(ws, " ".join(points[1:]))
        elif i == 2:
            turn(ws, "skip")
        elif i == 3:
            turn(ws, "hint")
            turn(ws, " ".join(points))
            calls += 1
        else:
            turn(ws, f"Mujhe lagta hai ki {points[0].lower()}, matlab yahi hota hai")
            calls += 1
    turn(ws, "end interview")
    return calls


def print_report(report: dict) -> None:
    s = report["summary"]
    out()
    out(
        f"REPORT: overall {s['overall_pct']}%, {s['counted']} of {s['total']} counted; "
        f"answered {s['answered']}, skipped {s['skipped']}, did not know "
        f"{s['dont_know']}, not answered {s['not_answered']}, not asked "
        f"{s['not_asked']}, unscored {s['unscored']}, hints {s['hints_used']}"
    )
    for q in report["questions"]:
        capped = " (capped: hint)" if q["capped_by_hint"] else ""
        out(f"- Q{q['index'] + 1} {q['status']}, score {q['score_pct']}{capped}")
        out(f"    {q['text']}")
        if q["answer"]:
            out(f"    answer: {q['answer']}")
        if q["follow_up"]:
            out(f"    follow-up: {q['follow_up']['question']}")
            out(f"    follow-up answer: {q['follow_up']['answer']}")
        for p in q["key_points"]:
            cites = [c["segment_ids"] for c in p["cites"]]
            out(f"    [{p['result']}] {p['text']} (lines {cites})")
            for quote in p["quotes"]:
                out(f'        quote: "{quote}"')
    out(f"strongest: {[c['concept'] for c in s['strongest']]}")
    out(f"revise next: {[(c['concept'], c['segment_ids']) for c in s['revise_next']]}")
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
        conn.close()
        questions = [
            {"text": t, "type": k, "difficulty": d, "key_points": json.loads(kp)}
            for t, k, d, kp in rows
        ]
        with connect(f"ws://127.0.0.1:{args.port}/ws/session") as ws:
            ws.send(json.dumps({**START, "interview_id": iid}))
            out(f"interviewer: {''.join(m.get('delta', '') for m in until_idle(ws))}")
            judge_calls = play(ws, questions)
        scored = wait_for(http, iid, ("scored", "score_failed"))
        out(f"scoring: {scored['state']} {scored['error'] or ''}")
        if scored["state"] == "scored":
            print_report(http.get(f"/api/interviews/{iid}/report").json())
        out(f"judge requests sent by this script's answers: {judge_calls}")
    finally:
        server.terminate()
        server.wait(timeout=30)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"run_{datetime.now():%Y%m%d-%H%M%S}.txt"
    path.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
    print(f"written: {path.relative_to(ROOT).as_posix()}")
    shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
