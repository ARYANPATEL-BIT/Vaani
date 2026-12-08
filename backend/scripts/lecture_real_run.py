"""Lecture mode, one real run: upload a recording through the real API.

Builds the app in this process with the REAL recogniser and analysis model
from config.toml + backend/.env, but a throwaway database and audio folder
(under <work>), so the real backend/data/vaani.db is never written. A test
cookie is minted in-process with the configured session secret; neither the
secret nor the cookie is printed.

    uv run python scripts/lecture_real_run.py <audio file> <work dir> <report.json>

Prints ASCII only: status, timings, counts. The full report is written to
<report.json>, the transcript next to it (<report>_transcript.json).
"""

import json
import os
import sys
import time
from pathlib import Path

# The module-level app in vaani.app is built on import: keep it from opening
# the real database or loading models twice. Our own app overrides these.
for name in ("DB", "TTS", "ASR", "LLM"):
    os.environ[f"VAANI_{name}__ENABLED"] = "false"

from fastapi.testclient import TestClient  # noqa: E402

from vaani.app import create_app  # noqa: E402
from vaani.auth import COOKIE_NAME, sign_cookie  # noqa: E402
from vaani.config import DbSettings, Settings  # noqa: E402

PLAN = {
    "title": "Newton's laws (synthetic test lecture)",
    "subject": "Physics",
    "purpose": "classroom",
    "audience": "class 9 physics",
    "expectations": "students can explain and apply all three of newton's laws",
    "scheduled_start": "2026-12-03T10:00:00",
    "scheduled_end": "2026-12-03T10:03:00",
    "topics": [
        {"name": "Newton's first law"},
        {"name": "Newton's second law"},
        {
            "name": "Newton's third law",
            "scope_note": "only mention today, full topic next class",
        },
    ],
}
RECORDING_STARTED_AT = "2026-12-03T10:01:00"


def run_pipeline(
    audio: Path, work_dir: Path, plan: dict, started_at: str, completed=()
) -> tuple[dict, list[dict], float, str | None]:
    """Create the lecture, upload `audio`, finish, and wait for the report.

    Returns (the GET /api/lectures/{id} body, the transcript, seconds from
    upload to ready or failed, the summary.md download or None if the
    lecture failed). The database and audio live in `work_dir`. Also used
    by scripts/lecture_eval.py.
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    base = Settings()
    settings = base.model_copy(
        update={
            "asr": base.asr.model_copy(update={"enabled": True}),
            "llm": base.llm.model_copy(update={"enabled": True}),
            "db": DbSettings(enabled=True, path=str(work_dir / "lecture_run.db")),
            "lecture": base.lecture.model_copy(
                update={"audio_dir": str(work_dir / "audio")}
            ),
        }
    )
    headers = _headers(settings)
    print(
        f"asr {settings.asr.engine} {settings.asr.whisper.model} "
        f"{settings.asr.whisper.device}; analysis {settings.lecture.analysis_provider}"
    )
    with TestClient(create_app(settings)) as client:
        lecture_id = client.post("/api/lectures", json=plan, headers=headers).json()[
            "id"
        ]
        began = time.monotonic()
        response = client.post(
            f"/api/lectures/{lecture_id}/upload",
            content=audio.read_bytes(),
            params={"recording_started_at": started_at},
            headers=headers,
        )
        print("upload", response.status_code, response.json())
        # The completion answer goes with finish, as the upload form sends
        # it: `completed` are the plan indexes the teacher completed. A run
        # never sits through the [lecture].completion_wait_s wait.
        client.post(
            f"/api/lectures/{lecture_id}/finish",
            headers=headers,
            json={"completed_topics": list(completed)},
        )
        while True:
            body = client.get(f"/api/lectures/{lecture_id}", headers=headers).json()
            if body["status"] in ("ready", "failed") or time.monotonic() - began > 3600:
                break
            time.sleep(1)
        elapsed = time.monotonic() - began
        transcript = client.get(
            f"/api/lectures/{lecture_id}/transcript", headers=headers
        ).json()
        summary = client.get(f"/api/lectures/{lecture_id}/summary.md", headers=headers)
    print(f"status {body['status']} after {elapsed:.1f} s")
    print("chunks", body["chunks"], "error", body["error"])
    return body, transcript, elapsed, summary.text if summary.is_success else None


def _headers(settings: Settings) -> dict:
    """Origin and a test cookie, minted with the configured session secret
    (neither is printed). With sign-in off, no headers are needed."""
    auth = settings.auth
    if not auth.enabled:
        return {}
    email = "real-run@example.com" if auth.allow_all_emails else auth.allowed_emails[0]
    cookie = sign_cookie(
        "real-run",
        email,
        "Real run",
        time.time() + 3600,
        auth.session_secret.get_secret_value(),
    )
    return {"origin": auth.allowed_origins[0], "cookie": f"{COOKIE_NAME}={cookie}"}


def main(audio: str, work: str, report_path: str) -> int:
    body, transcript, _, _ = run_pipeline(
        Path(audio), Path(work).resolve(), PLAN, RECORDING_STARTED_AT
    )
    Path(report_path).write_text(
        json.dumps(body["report"], indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",  # LF on Windows too
    )
    transcript_path = Path(report_path).with_name(
        Path(report_path).stem + "_transcript.json"
    )
    transcript_path.write_text(
        json.dumps(transcript, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"wrote {report_path} and {transcript_path}")
    return 0 if body["status"] == "ready" else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
