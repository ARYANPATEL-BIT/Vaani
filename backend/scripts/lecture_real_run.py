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
    "audience": "Class 9 A",
    "scheduled_start": "2026-12-03T10:00:00",
    "scheduled_end": "2026-12-03T10:03:00",
    "topics": [
        {"name": "Newton's first law", "planned_minutes": 1},
        {"name": "Newton's second law", "planned_minutes": 1},
        {"name": "Newton's third law", "planned_minutes": 1},
    ],
}
RECORDING_STARTED_AT = "2026-12-03T10:01:00"


def main(audio: str, work: str, report_path: str) -> int:
    work_dir = Path(work).resolve()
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
    auth = settings.auth
    email = "real-run@example.com" if auth.allow_all_emails else auth.allowed_emails[0]
    cookie = sign_cookie(
        "real-run",
        email,
        "Real run",
        time.time() + 3600,
        auth.session_secret.get_secret_value(),
    )
    headers = {"origin": auth.allowed_origins[0], "cookie": f"{COOKIE_NAME}={cookie}"}
    print(
        f"asr {settings.asr.engine} {settings.asr.whisper.model} "
        f"{settings.asr.whisper.device}; analysis {settings.lecture.analysis_provider}"
    )

    with TestClient(create_app(settings)) as client:
        lecture_id = client.post("/api/lectures", json=PLAN, headers=headers).json()[
            "id"
        ]
        began = time.monotonic()
        response = client.post(
            f"/api/lectures/{lecture_id}/upload",
            content=Path(audio).read_bytes(),
            params={"recording_started_at": RECORDING_STARTED_AT},
            headers=headers,
        )
        print("upload", response.status_code, response.json())
        client.post(f"/api/lectures/{lecture_id}/finish", headers=headers)
        while True:
            body = client.get(f"/api/lectures/{lecture_id}", headers=headers).json()
            if body["status"] in ("ready", "failed") or time.monotonic() - began > 900:
                break
            time.sleep(1)
        transcript = client.get(
            f"/api/lectures/{lecture_id}/transcript", headers=headers
        ).json()

    print(f"status {body['status']} after {time.monotonic() - began:.1f} s")
    print("chunks", body["chunks"], "error", body["error"])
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
