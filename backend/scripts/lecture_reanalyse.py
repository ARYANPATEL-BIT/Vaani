"""Re-run the ANALYSIS of one stored lecture (no transcription, no audio).

    uv run python scripts/lecture_reanalyse.py --list
    uv run python scripts/lecture_reanalyse.py <lecture id> [--report <file.json>]
                                               [--language en|hi] [--write]

Why: a report is written once, when the lecture is analysed. A change to
the analysis (a new field such as the interview questions) shows only on
lectures analysed after it. This script analyses a stored transcript again
with the current code, config.toml and backend/.env, spending the usual
3 + 2 x topics model requests (one less when expectations were typed).

SAFE BY DEFAULT. Without --write the real database ([db].path) is only read:
SQLite's backup API copies it (a consistent snapshot, even while the server
writes in WAL mode) into a temporary folder, and the analysis runs on the
copy, which is deleted at the end. --report writes the new report there as
JSON (UTF-8); --language re-runs it in another report language (copy only).

--write replaces the lecture's report in the REAL database. It first backs
the database up, with the same backup API, to
data/vaani_backup_before_reanalyse_<yyyymmdd_hhmmss>.db next to it.
CAUTION: a lecture transcribed before schema v8 has no speech runs on its
chunks (learning doc 37), so a new analysis finds NO pauses for it, and
--write would replace its old pause list with none. The script prints how
many of the lecture's chunks have no runs before it writes.

Prints ASCII only: counts, never transcript or report text. Per request it
also prints the characters sent and received (the prompt and the reply),
measured on a wrapper around the provider in this script: our Gemini
provider does not read the token counts Gemini returns.
"""

import argparse
import asyncio
import json
import sqlite3
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from vaani.config import Settings
from vaani.db import DbWriter, open_db, resolve
from vaani.lectures.analyze import Analyzer, build_analysis_llm
from vaani.lectures.store import LectureStore
from vaani.providers.base import LLMProvider
from vaani.spend import RequestCap


class Metered(LLMProvider):
    """The real provider, unchanged, with the size of every request and
    reply written down (characters, in the order the requests went)."""

    def __init__(self, inner: LLMProvider) -> None:
        self._inner = inner
        self.sizes: list[tuple[str, int, int]] = []  # (kind, sent, received)

    async def stream(self, messages, cancel, json_schema=None):
        sent = sum(len(m.content) for m in messages)
        received = 0
        # The kind of request, from the first words of its system prompt.
        kind = " ".join(messages[0].content.split()[:4])
        async for chunk in self._inner.stream(messages, cancel, json_schema):
            received += len(chunk.text)
            yield chunk
        self.sizes.append((kind, sent, received))

    async def aclose(self) -> None:
        await self._inner.aclose()


def snapshot(source: Path, target: Path) -> None:
    """Copy a live SQLite file with its own backup API (never a file copy,
    which can catch the WAL half-written)."""
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def chunks_without_runs(db_file: Path, lecture_id: str) -> str:
    """ "<n> of <total>": the lecture's chunks with no stored speech runs."""
    conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
    total, missing = conn.execute(
        "SELECT COUNT(*), SUM(speech_json IS NULL) FROM lecture_chunks "
        "WHERE lecture_id = ?",
        (lecture_id,),
    ).fetchone()
    conn.close()
    return f"{missing or 0} of {total}"


def list_lectures(db_file: Path) -> None:
    conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
    rows = conn.execute(
        "SELECT id, status, report_language, created_at FROM lectures "
        "ORDER BY created_at"
    ).fetchall()
    conn.close()
    for row in rows:
        print(" ".join(str(v) for v in row))


async def reanalyse(settings: Settings, db_file: Path, lecture_id: str) -> tuple:
    """Analyse `lecture_id` in `db_file`; return (report, Metered)."""
    writer = DbWriter(open_db(str(db_file)), settings.db.close_timeout_s)
    cap = RequestCap(settings.llm.max_requests_per_process)
    llm = Metered(build_analysis_llm(settings, cap))
    try:
        store = LectureStore(writer, db_file)
        await Analyzer(store, settings.lecture, llm, chains=settings.chains).run(
            lecture_id, asyncio.Event()
        )
        row = await store.lecture(lecture_id)
    finally:
        await llm.aclose()
        writer.close()
    if row is None or row["status"] != "ready":
        raise SystemExit(f"analysis did not finish: {row and row['error']}")
    return json.loads(row["report_json"]), llm


def print_counts(report: dict, llm: Metered) -> None:
    print(f"llm_calls {report['llm_calls']}, dropped {report['dropped_findings']}")
    print(f"errors {sorted(report['errors']) or 'none'}")
    notes = report.get("notes") or {"detailed": []}
    for topic in notes["detailed"]:
        asked = topic.get("questions", [])
        taught = [q for q in asked if q["scope"] == "taught"]
        levels = {
            lv: sum(q["level"] == lv for q in asked)
            for lv in ("basic", "intermediate", "advanced", "scenario")
        }
        print(
            f"topic {topic['topic_idx']}: {len(topic['sections'])} sections, "
            f"{len(asked)} questions ({len(taught)} taught, "
            f"{len(asked) - len(taught)} beyond), levels {levels}, "
            f"concepts {len({q['concept'] for q in asked})}"
        )
    for kind, sent, received in llm.sizes:
        print(f"request '{kind[:40]}': sent {sent} chars, received {received}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("lecture_id", nargs="?")
    parser.add_argument("--list", action="store_true", help="list stored lectures")
    parser.add_argument("--report", help="write the new report here (JSON, UTF-8)")
    parser.add_argument("--language", choices=("en", "hi"), help="copy only")
    parser.add_argument(
        "--write", action="store_true", help="replace the report in the REAL db"
    )
    args = parser.parse_args()
    settings = Settings()
    real_db = resolve(settings.db.path)
    if args.list:
        list_lectures(real_db)
        return 0
    if not args.lecture_id:
        parser.error("a lecture id is needed (see --list)")
    if args.write and args.language:
        parser.error("--language changes the lecture row: copy only, not --write")

    with tempfile.TemporaryDirectory() as work:
        if args.write:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup = real_db.with_name(f"vaani_backup_before_reanalyse_{stamp}.db")
            snapshot(real_db, backup)
            print(f"backed up the database to {backup.name}")
            print(
                f"chunks without speech runs (no pauses found there): "
                f"{chunks_without_runs(real_db, args.lecture_id)}"
            )
            db_file = real_db
        else:
            db_file = Path(work) / "copy.db"
            snapshot(real_db, db_file)
            if args.language:
                # Closed explicitly: `with sqlite3.connect()` only commits,
                # and Windows cannot delete the copy while it is still open.
                conn = sqlite3.connect(db_file)
                conn.execute(
                    "UPDATE lectures SET report_language = ? WHERE id = ?",
                    (args.language, args.lecture_id),
                )
                conn.commit()
                conn.close()
            print("working on a temporary copy; the real database is not written")
        report, llm = asyncio.run(reanalyse(settings, db_file, args.lecture_id))

    print_counts(report, llm)
    if args.report:
        Path(args.report).write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        print(f"wrote {args.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
