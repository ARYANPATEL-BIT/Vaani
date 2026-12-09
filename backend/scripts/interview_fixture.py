"""A throwaway mock-interview server on the synthetic lecture, for
scripts/interview_run.py (one scripted typed interview) and
scripts/interview_server.py (the browser check's backend).

`build_db` makes a NEW database in a temporary folder, from the schema
(db.open_db applies every migration to an empty file), and puts in it only:
  * the synthetic lecture, owner "local" (sign-in is off on these servers),
    with its stored analysed report
    (docs/findings/lecture-mode/report_v3_completion_20261208.json);
  * that lecture's transcript lines, rebuilt from its ground-truth script
    (tests/fixtures/synthetic_lecture_lines.json, made by
    scripts/make_synthetic_lines.py). Scoring shows the model the lines a
    question's key points cite, and the report turns them into times.
Nothing is ever read from backend/data/.

`start_server` runs uvicorn on another port (never 8000) with VAANI_DB__PATH
on that file and sign-in off, plus the caller's own settings (request caps,
recogniser, voices), and waits for /health. Keys come from backend/.env as
usual and are never printed.
"""

import json
import os
import sqlite3
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx

from vaani.db import open_db

BACKEND = Path(__file__).resolve().parent.parent
ROOT = BACKEND.parent
REPORT = ROOT / "docs/findings/lecture-mode/report_v3_completion_20261208.json"
LINES = BACKEND / "tests/fixtures/synthetic_lecture_lines.json"
TITLE = "Newton (synthetic)"


def lines() -> list[dict]:
    return json.loads(LINES.read_text(encoding="utf-8"))["lines"]


def lines_table() -> list[str]:
    """id -> time and sentence, ASCII, for the reader to check."""
    return [
        f"  {x['id']:>5} {x['start_ms'] / 1000:6.1f} s  {x['text']}".encode(
            "ascii", "replace"
        ).decode()
        for x in lines()
    ]


def build_db(work: Path) -> tuple[Path, str]:
    """A new database with only the synthetic lecture. Returns (file, id)."""
    path = work / "interview.db"
    open_db(str(path)).close()  # creates the file and every table
    lecture_id = uuid.uuid4().hex
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            "INSERT INTO lectures (id, owner_email, title, subject, audience, "
            "scheduled_start, scheduled_end, status, created_at, report_json) "
            "VALUES (?, 'local', ?, 'Physics', 'class 9', "
            "'2026-12-03T10:00:00+05:30', '2026-12-03T10:03:00+05:30', 'ready', "
            "'2026-12-03T04:30:00+00:00', ?)",
            (lecture_id, TITLE, REPORT.read_text(encoding="utf-8")),
        )
        conn.executemany(
            "INSERT INTO lecture_segments (lecture_id, id, start_ms, end_ms, text, "
            "language, loudness_db) VALUES (?, ?, ?, ?, ?, 'en', -20.0)",
            [
                (lecture_id, x["id"], x["start_ms"], x["end_ms"], x["text"])
                for x in lines()
            ],
        )
        conn.commit()
    finally:
        conn.close()
    return path, lecture_id


def start_server(
    db: Path, port: int, log: Path, env: dict[str, str]
) -> subprocess.Popen:
    """uvicorn on `port` with this database, sign-in off and `env`; waits up
    to 5 minutes for /health (loading Whisper and the voices takes a while)."""
    if port in (8000, 5173):
        raise SystemExit("pick another port: 8000 and 5173 are the developer's")
    full_env = {
        **os.environ,
        "VAANI_DB__PATH": str(db),
        "VAANI_AUTH__ENABLED": "false",
        **env,
    }
    command = [sys.executable, "-m", "uvicorn", "vaani.app:create_app", "--factory",
               "--host", "127.0.0.1", "--port", str(port)]  # fmt: skip
    with open(log, "wb") as sink:
        server = subprocess.Popen(
            command, cwd=BACKEND, env=full_env, stdout=sink, stderr=sink
        )
    deadline = time.monotonic() + 300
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


def model_requests(log: Path) -> int:
    """Analysis-model requests the server sent: one "gemini call" line each
    (providers/gemini.py logs one per request, never its text)."""
    return log.read_text(encoding="utf-8", errors="replace").count("gemini call:")
