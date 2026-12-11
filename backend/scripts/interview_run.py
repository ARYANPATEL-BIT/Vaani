"""One real typed mock interview, end to end, on a throwaway server.

    uv run python scripts/interview_run.py [--port 8765]

1. A NEW database in a temporary folder with only the synthetic lecture and
   its rebuilt transcript lines (interview_fixture.py); the id -> sentence
   table is printed first, to check. Nothing is read from backend/data/.
2. A server on --port (never 8000) with sign-in off, speech synthesis off
   (typed mode needs no voice), the Groq recogniser with a cap of 0 (typed
   answers send no audio), and a hard cap of --cap model requests.
3. A 6-question interview (answer_language hinglish, typed): wait for the
   plan, then play it over the socket one question at a time. Each answer
   is typed in pieces (user.text, added to the answer), then "next"
   (interview.command). Follow-up questions are ON: each "next" on an
   answer is judged first (one Groq request), and is timed from the press
   to the follow-up or the next question. Each question gets a ROLE (`roles`):
     wrong     its first key point, then a CONFIDENT WRONG statement (heavier
               objects have less inertia and accelerate more for the same
               force); the report must catch it. The first question after
               question 1 whose key points speak of inertia, mass or
               acceleration, so its cited lines can correct it.
     partly    the FIRST key point, word for word, of a question with 2 or
               more key points: true, but incomplete. Meant to get a
               follow-up, answered with the remaining key points, so the
               two answers are scored together. A follow-up on any other
               role is left unanswered (next).
     good      every key point, in two pieces
     skip      the skip button
     hint      the hint button, then a good answer
     hinglish  the first key point in Hinglish, Roman script
   wrong and partly first, then good, skip, hint, hinglish in order.
4. Wait for scoring; print the report (ASCII), the checks (was the wrong
   statement caught, the corrections, the partly and Hinglish answers), and
   the requests per caller, the judge's failures and the wait after each
   judged next (median and worst). Also written, UTF-8, to
   docs/findings/interview/run_<yyyymmdd-hhmmss>.txt.

BUDGET: Gemini 1 plan + 1 scoring, Groq one judge per answered question
(5 of 6: the skip is not judged), so 7; at most --cap (14) in all, the cap
checked before every request: planner and scoring retries, overload waits
and a judge's failover to Gemini included.
"""

import argparse
import json
import shutil
import sqlite3
import statistics
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

import httpx
from interview_fixture import ROOT, build_db, lines_table, model_requests, start_server
from websockets.sync.client import connect

OUT = ROOT / "docs/findings/interview"
START = {"type": "session.start", "persona": "default", "mode": "ptt",
         "audio": {"sample_rate": 16000, "channels": 1, "frame_ms": 20}}  # fmt: skip
WRONG = (
    "I am sure about this: heavier objects have less inertia, and for the "
    "same force a heavier object accelerates more."
)
LINES: list[str] = []
WAITS: list[tuple[int, float, str]] = []  # (question, ms, outcome) per judged next
FOLLOW_UPS: dict[int, str] = {}  # question index -> the follow-up asked


def out(text: str = "") -> None:
    line = text.encode("ascii", "replace").decode()
    LINES.append(line)
    print(line, flush=True)


def wait_for(http: httpx.Client, iid: str, states: tuple[str, ...]) -> dict:
    deadline = time.monotonic() + 600  # overload waits can add 40 s a request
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
        msgs[-1]["at"] = time.monotonic()  # arrival, for the waits; not shown
        if msgs[-1]["type"] == "turn.state" and msgs[-1]["state"] == "idle":
            return msgs


def show(msgs: list[dict]) -> None:
    said = "".join(m["delta"] for m in msgs if m["type"] == "agent.text").strip()
    if said:
        out(f"  interviewer: {said}")
    for m in msgs:
        if m["type"].startswith("interview.") or m["type"] == "error":
            shown = {k: v for k, v in m.items() if k != "at"}
            out(f"    [{m['type']}] {json.dumps(shown, ensure_ascii=True)}")


def piece(ws, text: str) -> None:
    """One typed piece of the answer: added to it, never answered."""
    out(f"  student types: {text}")
    ws.send(json.dumps({"type": "user.text", "text": text}))
    show(until_idle(ws))
    time.sleep(1.1)  # [gateway] min_text_interval_ms between typed messages


def button(ws, command: str) -> list[dict]:
    out(f"  student presses: {command}")
    ws.send(json.dumps({"type": "interview.command", "command": command}))
    msgs = until_idle(ws)
    show(msgs)
    return msgs


def judged_next(ws, index: int) -> str | None:
    """next on an answer, timed from the press to what the judge led to:
    the follow-up, or the next question (or the end). The follow-up's text,
    or None."""
    started = time.monotonic()
    msgs = button(ws, "next")
    if not any(m["type"] == "interview.judging" for m in msgs):
        return None
    after = ("interview.follow_up", "interview.question", "interview.ended")
    done = next(m for m in msgs if m["type"] in after)
    asked = done["type"] == "interview.follow_up"
    outcome = "follow-up" if asked else "moved on"
    ms = (done["at"] - started) * 1000
    WAITS.append((index, ms, outcome))
    out(f"  wait after next: {ms:.0f} ms ({outcome})")
    return done["text"] if asked else None


def roles(questions: list[dict]) -> list[str]:
    """One role per question (module doc)."""
    about = ("inertia", "mass", "accelerat")
    role: dict[int, str] = {}
    hits = [i for i, q in enumerate(questions) if i > 0 and any(
        w in p["text"].lower() for p in q["key_points"] for w in about)]  # fmt: skip
    role[hits[0] if hits else min(2, len(questions) - 1)] = "wrong"
    two = [
        i
        for i, q in enumerate(questions)
        if len(q["key_points"]) >= 2 and i not in role
    ]
    if two:
        role[two[0]] = "partly"
    rest = iter(["good", "skip", "hint", "hinglish"])
    return [role.get(i) or next(rest, "good") for i in range(len(questions))]


def play(ws, questions: list[dict], plan: list[str]) -> None:
    for i, (q, role) in enumerate(zip(questions, plan, strict=True)):
        points = [p["text"] for p in q["key_points"]]
        out(f"Q{i + 1} ({q['difficulty']}, {q['type']}, {role}, "
            f"{len(points)} key points): {q['text']}")  # fmt: skip
        if role == "good":
            piece(ws, points[0])
            if len(points) > 1:
                piece(ws, " ".join(points[1:]))
        elif role == "partly":
            piece(ws, points[0])  # true, word for word, and incomplete
        elif role == "wrong":
            piece(ws, f"{points[0]} {WRONG}")
        elif role == "skip":
            button(ws, "skip")
            continue
        elif role == "hint":
            button(ws, "hint")
            piece(ws, " ".join(points))
        else:
            piece(ws, f"Mujhe lagta hai ki {points[0].lower()}, matlab yahi hota hai")
        asked = judged_next(ws, i)
        if asked is None:
            continue
        FOLLOW_UPS[i] = asked
        if role == "partly" and len(points) > 1:
            piece(ws, " ".join(points[1:]))  # the rest, after the follow-up
        button(ws, "next")  # a follow-up's next always moves on


def print_report(report: dict, plan: list[str]) -> None:
    s = report["summary"]
    out()
    out(f"REPORT v{report['version']}: overall {s['overall_pct']}%, {s['counted']} "
        f"of {s['total']} counted; answered {s['answered']}, skipped {s['skipped']}, "
        f"not answered {s['not_answered']}, not asked {s['not_asked']}, unscored "
        f"{s['unscored']}, hints {s['hints_used']}")  # fmt: skip
    for q in report["questions"]:
        capped = " (capped: hint)" if q["capped_by_hint"] else ""
        out(f"- Q{q['index'] + 1} [{plan[q['index']]}] {q['status']}, verdict "
            f"{q['verdict']}, score {q['score_pct']}{capped}")  # fmt: skip
        out(f"    {q['text']}")
        if q["answer"]:
            out(f"    answer: {q['answer']}")
        if q.get("follow_up"):
            out(f"    follow-up: {q['follow_up']}")
            out(f"    follow-up answer: {q['follow_up_answer']}")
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
    out("focus next: " + str([(c["concept"], c["score_pct"],
        [x["segment_id"] for x in c["lines"]]) for c in s["focus_next"]]))  # fmt: skip
    out(f"scoring: {report['scoring']}")
    out(f"plan: {report['plan']}")
    # The checks this run is for.
    by_role = {plan[q["index"]]: q for q in report["questions"]}
    wrong = by_role.get("wrong")
    said = [w["quote"].lower() for w in wrong["wrong"]] if wrong else []
    caught = any("inertia" in quote or "heavier" in quote for quote in said)
    out()
    out("CHECKS")
    where = f" (Q{wrong['index'] + 1}, verdict {wrong['verdict']})" if wrong else ""
    out(f"  wrong statement caught: {'YES' if caught else 'NO'}{where}")
    for role in ("partly", "hinglish", "hint", "good"):
        q = by_role.get(role)
        if q:
            results = [p["result"] for p in q["key_points"]]
            n_wrong = len(q["wrong"])
            out(f"  {role}: Q{q['index'] + 1} verdict {q['verdict']}, score "
                f"{q['score_pct']}, key points {results}, wrong {n_wrong}, "
                f"follow-up {'yes' if q.get('follow_up') else 'no'}")  # fmt: skip
    out(f"  corrections: {report['scoring']['corrections'] or 'none'}")


def judge_lines(log: Path) -> list[str]:
    """The live judge's outcome lines from the server log: exactly one per
    judge request (follow_up.py logs the verdict and time, or why it moved
    on). The line replacing a follow-up is not an outcome."""
    text = log.read_text(encoding="utf-8", errors="replace")
    return [line.strip() for line in text.splitlines()
            if ("judge: " in line or "judge failed" in line)
            and "generic line" not in line]  # fmt: skip


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--cap", type=int, default=14, help="model request cap")
    args = parser.parse_args()
    work = Path(tempfile.mkdtemp(prefix="interview_run_"))
    now = f"{datetime.now():%Y-%m-%d %H:%M}"
    out(f"interview run, {now}, port {args.port}, cap {args.cap}")
    db, lecture_id = build_db(work)
    out("synthetic lecture lines (id, start, sentence):")
    for row in lines_table():
        out(row)
    log = work / "server.log"
    server = start_server(db, args.port, log, {
        "VAANI_TTS__ENABLED": "false",
        "VAANI_ASR__ENGINE": "groq",  # built, never called: typed answers
        "VAANI_ASR__PARTIAL_INTERVAL_MS": "0",
        "VAANI_ASR__GROQ__MAX_REQUESTS_PER_PROCESS": "0",
        "VAANI_LECTURE__GROQ_MAX_REQUESTS_PER_PROCESS": "0",
        "VAANI_LLM__MAX_REQUESTS_PER_PROCESS": str(args.cap),
    })  # fmt: skip
    scored = {"state": "not started"}
    planning_calls = scoring_calls = None
    try:
        http = httpx.Client(base_url=f"http://127.0.0.1:{args.port}", timeout=30)
        body = {"lecture_ids": [lecture_id], "question_count": 6, "difficulty": "mixed",
                "answer_language": "hinglish", "input": "text",
                "follow_ups": True}  # fmt: skip
        created = http.post("/api/interviews", json=body)
        out(f"create: {created.status_code} {created.text}")
        iid = created.json()["id"]
        planned = wait_for(http, iid, ("planned", "plan_failed"))
        out(f"plan: {planned['state']}, {len(planned['questions'])} questions, "
            f"notice {planned['notice']}, error {planned['error']}")  # fmt: skip
        conn = sqlite3.connect(db)
        (plan_json,) = conn.execute(
            "SELECT plan_json FROM interviews WHERE id = ?", (iid,)
        ).fetchone()
        planning_calls = json.loads(plan_json or "{}").get("llm_calls")
        if planned["state"] != "planned":
            conn.close()
            return 1
        # Key points stay hidden from the page until the end: read them from
        # the temporary database, as only this script (the student) may.
        rows = conn.execute(
            "SELECT text, type, difficulty, key_points_json FROM interview_questions "
            "WHERE interview_id = ? ORDER BY idx", (iid,)
        ).fetchall()  # fmt: skip
        conn.close()
        questions = [
            {"text": t, "type": k, "difficulty": d, "key_points": json.loads(kp)}
            for t, k, d, kp in rows
        ]
        plan = roles(questions)
        with connect(f"ws://127.0.0.1:{args.port}/ws/session") as ws:
            ws.send(json.dumps({**START, "interview_id": iid}))
            out(f"interviewer: {''.join(m.get('delta', '') for m in until_idle(ws))}")
            play(ws, questions, plan)
        scored = wait_for(http, iid, ("scored", "score_failed"))
        out(f"scoring: {scored['state']} {scored['error'] or ''}")
        if scored["state"] == "scored":
            report = http.get(f"/api/interviews/{iid}/report").json()
            scoring_calls = report["scoring"]["llm_calls"]
            print_report(report, plan)
    finally:
        server.terminate()
        server.wait(timeout=30)
        out()
        judged = judge_lines(log)
        failed = [line for line in judged if "moving on" in line]
        gemini = model_requests(log)
        out(f"REQUESTS: planning {planning_calls}, scoring {scoring_calls}, judges "
            f"{len(judged)} (Groq first; Gemini only on failover), gemini total "
            f"{gemini}, all {gemini + len(judged)} (cap {args.cap}); speech-to-text 0 "
            "(typed answers, Groq caps 0)")  # fmt: skip
        out(f"JUDGE: {len(judged)} judged, {len(failed)} failed or timed out")
        for line in judged:
            out(f"  {line}")
        if WAITS:
            ms = [w for _, w, _ in WAITS]
            out(f"WAIT after next (press -> follow-up or next question, typed, no "
                f"speech): median {statistics.median(ms):.0f} ms, worst {max(ms):.0f} "
                f"ms over {len(ms)}: " + ", ".join(
                    f"Q{i + 1} {w:.0f} ms {o}" for i, w, o in WAITS))  # fmt: skip
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"run_{datetime.now():%Y%m%d-%H%M%S}.txt"
    path.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
    print(f"written: {path.relative_to(ROOT).as_posix()}")
    if scored["state"] != "scored":
        print(f"kept for a retry: {work}")  # the database (POST .../score) and the log
        return 1
    shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
