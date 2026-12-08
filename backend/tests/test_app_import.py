"""Importing the app module, or the test helpers that import it, touches no
database: there is no module-level app (uvicorn runs
`vaani.app:create_app --factory`). Run in a fresh Python process, with the
database ENABLED and pointed at a temporary path, so nothing cached by this
test process can hide an import-time open."""

import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent


def test_importing_the_app_and_test_helpers_opens_no_database(tmp_path) -> None:
    db = tmp_path / "must-not-exist.db"
    env = {**os.environ, "VAANI_DB__ENABLED": "true", "VAANI_DB__PATH": str(db)}
    code = (
        "import vaani.app, tests.lecture_fakes, tests.interview_fakes\n"
        "assert not hasattr(vaani.app, 'app'), 'a module-level app exists'\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True
    )
    assert done.returncode == 0, done.stderr.decode("ascii", "replace")[-2000:]
    assert not db.exists()
    assert not Path(f"{db}-wal").exists()
