"""The mock interview's browser-check backend (frontend/scripts/interview-check.mjs).

    uv run python scripts/interview_server.py [--port 8766] [--cap 4]

Builds a NEW temporary database with only the synthetic lecture
(interview_fixture.py) and serves it on --port (never 8000) with:
  * sign-in off (every request is "local", the lecture's owner);
  * local faster-whisper for push-to-talk (config.toml's CPU default), and
    the Groq caps at 0, so no audio ever leaves the machine;
  * Piper voices on: the interviewer speaks every question;
  * the browser origins of the check's Vite server (5174) allowed;
  * a hard cap of --cap analysis-model requests (planning and scoring).
--reuse <folder>: serve a database an earlier run of this script kept (its
printed folder) instead of building a new one, e.g. to score again an
interview that ran out of requests. It still holds only the synthetic lecture.
Prints "READY <port> <lecture id>" once /health answers, then waits for a
line on stdin (the check writes "stop"), stops the server, and prints the
requests it made: "REQUESTS gemini=<n> json_mode=<n> cap=<cap>". The
database and the server log stay in the printed temporary folder.
"""

import argparse
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

from interview_fixture import build_db, model_requests, start_server


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--cap", type=int, default=4, help="hard cap on model requests")
    parser.add_argument("--reuse", type=Path, help="a folder an earlier run kept")
    args = parser.parse_args()
    if args.reuse:
        work, db = args.reuse, args.reuse / "interview.db"
        conn = sqlite3.connect(db)
        (lecture_id,) = conn.execute("SELECT id FROM lectures").fetchone()
        conn.close()
    else:
        work = Path(tempfile.mkdtemp(prefix="interview_check_"))
        db, lecture_id = build_db(work)
    log = work / "server-reuse.log" if args.reuse else work / "server.log"
    origins = ["http://localhost:5174", "http://127.0.0.1:5174"]
    server = start_server(db, args.port, log, {
        "VAANI_ASR__ENGINE": "faster-whisper",
        "VAANI_ASR__GROQ__MAX_REQUESTS_PER_PROCESS": "0",
        "VAANI_LECTURE__GROQ_MAX_REQUESTS_PER_PROCESS": "0",
        "VAANI_LLM__MAX_REQUESTS_PER_PROCESS": str(args.cap),
        "VAANI_AUTH__ALLOWED_ORIGINS": json.dumps(origins),
    })  # fmt: skip
    print(f"READY {args.port} {lecture_id} {work}", flush=True)
    try:
        sys.stdin.readline()  # "stop", or the end of stdin when the check exits
    finally:
        server.terminate()
        server.wait(timeout=30)
        text = log.read_text(encoding="utf-8", errors="replace")
        json_mode = text.count("json mode on")
        print(f"REQUESTS gemini={model_requests(log)} json_mode={json_mode} "
              f"cap={args.cap}", flush=True)  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
