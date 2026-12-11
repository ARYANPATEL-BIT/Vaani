"""The session and turn database: open it, and write to it off the event loop.

SQLite keeps the whole database in ONE FILE (backend/data/vaani.db by
default) and runs inside our own process: there is no database server. The
standard library's sqlite3 module talks to it with plain SQL.

Two jobs here:

1. `open_db`, once at startup (app.py): creates the file if needed, switches
   it to WAL mode, and brings the schema up to SCHEMA_VERSION: schema.sql
   makes a new file v1, schema_v2.sql (lecture mode) takes v1 to v2. Each
   runs only when the file is below its version. Any problem raises
   DbOpenError and the server refuses to start.

   WAL ("write-ahead log"): a write is appended to a side file (vaani.db-wal)
   instead of rewriting the main file in place, so a reader such as
   scripts/turn_stats.py can read while the server writes, and a crash
   mid-write leaves the database as it was before that write.

2. `DbWriter`: the process's ONE writer. A thread that owns the connection
   and runs queued statements one at a time, in the order they were queued.
   The event loop only puts a statement on the queue (`queue.Queue.put_nowait`
   never waits), so a slow disk can never delay a frame, a transcript or a
   reply. One writer also means rows land in order (a session's row before
   its turns') and never compete for SQLite's single write lock.

A failed write logs a warning naming the statement and the error, never the
row's values (they hold what the user said), and the writer moves on.

`submit` (lecture mode) queues a GROUP of statements that run as one
transaction, and returns a Future: the caller can wait for the group to be
committed, so a lecture route never answers before its row is really there.
"""

import logging
import queue
import sqlite3
import threading
from concurrent.futures import Future
from pathlib import Path

log = logging.getLogger("vaani.db")

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
# Version -> the script that brings a file at the version below up to it.
# Each script ends by setting PRAGMA user_version to its own number.
MIGRATIONS = {
    1: SCHEMA_PATH,
    2: Path(__file__).resolve().parent / "schema_v2.sql",
    3: Path(__file__).resolve().parent / "schema_v3.sql",  # turns.input
    4: Path(__file__).resolve().parent / "schema_v4.sql",  # lecture purpose
    5: Path(__file__).resolve().parent / "schema_v5.sql",  # topic scope notes
    6: Path(__file__).resolve().parent / "schema_v6.sql",  # session owner (history)
    7: Path(__file__).resolve().parent / "schema_v7.sql",  # delivery, report language
    8: Path(__file__).resolve().parent / "schema_v8.sql",  # chunk speech runs (pauses)
    9: Path(__file__).resolve().parent / "schema_v9.sql",  # topic completion
    10: Path(__file__).resolve().parent / "schema_v10.sql",  # mock interviews
    11: Path(__file__).resolve().parent / "schema_v11.sql",  # provider budgets
}
# The newest version: what every opened file is brought up to.
SCHEMA_VERSION = max(MIGRATIONS)
# Relative [db].path values are resolved against backend/, like model paths.
_BACKEND = Path(__file__).resolve().parent.parent

INSERT_SESSION = (
    "INSERT INTO sessions (id, started_at, persona, mode, owner_email) "
    "VALUES (:id, :started_at, :persona, :mode, :owner_email)"
)
END_SESSION = (
    "UPDATE sessions SET ended_at = :ended_at, end_reason = :end_reason WHERE id = :id"
)
TURN_COLUMNS = (
    "id, session_id, turn_index, outcome, user_text, user_script, reply_script, "
    "reply_generated, reply_heard, llm_provider, llm_model, error_code, "
    "end_to_asr_ms, asr_ms, llm_first_token_ms, tts_first_chunk_ms, "
    "end_to_first_audio_ms, input"
)
# ":id, :session_id, ..." built from the column list, so the two cannot drift.
INSERT_TURN = (
    f"INSERT INTO turns ({TURN_COLUMNS}) VALUES "
    f"({', '.join(':' + c.strip() for c in TURN_COLUMNS.split(','))})"
)

# One SQL statement and its named parameters.
Statement = tuple[str, dict]
# One queued write: (name for the log, its statements, a Future to complete
# when it is committed, or None when nobody waits). Several statements run
# as one transaction: all of them land, or none.
Item = tuple[str, list[Statement], Future | None]


class DbOpenError(Exception):
    """The database could not be opened at startup."""


def resolve(path: str) -> Path:
    """[db].path as a file path: relative paths are under backend/."""
    return _BACKEND / path  # an absolute `path` replaces _BACKEND entirely


def open_db(path: str) -> sqlite3.Connection:
    """Open (or create) the database, in WAL mode, with the schema applied."""
    file = resolve(path)
    conn = None
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        # isolation_level=None: autocommit, every statement is its own
        # transaction, committed when it returns. check_same_thread=False:
        # opened here, at startup, so a failure stops the server, but used
        # only by the writer thread from then on.
        conn = sqlite3.connect(file, isolation_level=None, check_same_thread=False)
        mode = conn.execute("PRAGMA journal_mode = WAL").fetchone()[0]
        if mode != "wal":  # e.g. a filesystem without the shared memory WAL needs
            raise DbOpenError(f"WAL mode refused (journal_mode is {mode!r})")
        # Off by default in SQLite, and set per connection: makes the
        # turns.session_id REFERENCES clause actually checked.
        conn.execute("PRAGMA foreign_keys = ON")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if not 0 <= version <= SCHEMA_VERSION:
            raise DbOpenError(
                f"schema version {version}, this code knows 0 to {SCHEMA_VERSION}"
            )
        # A migration: run, in order, every script above the file's version.
        # A file already at SCHEMA_VERSION runs none.
        for target in range(version + 1, SCHEMA_VERSION + 1):
            script = MIGRATIONS[target]
            conn.executescript(script.read_text(encoding="utf-8"))
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version != target:
                raise DbOpenError(
                    f"{script.name} set version {version}, db.py expects {target}"
                )
    except (sqlite3.Error, OSError, DbOpenError) as exc:
        if conn is not None:
            conn.close()
        raise DbOpenError(
            f"cannot open the database {file}: {exc}. To run without it, set "
            "[db].enabled = false in config.toml (or VAANI_DB__ENABLED=false)"
        ) from exc
    log.info("database %s open (WAL, schema v%d)", file, SCHEMA_VERSION)
    return conn


class DbWriter:
    """Runs every database write, in order, on one thread of its own."""

    def __init__(self, conn: sqlite3.Connection, close_timeout_s: float) -> None:
        self._conn = conn
        self._close_timeout_s = close_timeout_s
        # Thread-safe and unbounded: put_nowait never waits and never fails.
        self._queue: queue.Queue[Item | None] = queue.Queue()
        # daemon=True: if close() gives up on a stuck disk, this thread does
        # not keep the process alive. WAL keeps the file consistent anyway.
        self._thread = threading.Thread(
            target=self._run, name="vaani-db-writer", daemon=True
        )
        self._thread.start()

    def insert_session(self, row: dict) -> None:
        self._queue.put_nowait(("insert_session", [(INSERT_SESSION, row)], None))

    def end_session(self, row: dict) -> None:
        self._queue.put_nowait(("end_session", [(END_SESSION, row)], None))

    def insert_turn(self, row: dict) -> None:
        self._queue.put_nowait(("insert_turn", [(INSERT_TURN, row)], None))

    def submit(self, name: str, statements: list[Statement]) -> Future:
        """Queue `statements` as one transaction; return a Future that holds
        the number of rows they changed, or the error, once they have run.

        A concurrent.futures.Future, because the writer THREAD completes it:
        an asyncio caller waits on it with asyncio.wrap_future.
        """
        done: Future = Future()
        self._queue.put_nowait((name, statements, done))
        return done

    def close(self) -> None:
        """Finish the queue, waiting at most close_timeout_s; never hang."""
        self._queue.put_nowait(None)  # the stop marker, behind every row
        self._thread.join(self._close_timeout_s)
        if self._thread.is_alive():
            # Still inside a write: leave the connection to it, do not wait.
            # The stop marker is still queued too; it is not a row.
            left = self._queue.qsize() - 1
            log.warning(
                "database writer did not finish within %.1f s: %d items still "
                "queued, not written",
                self._close_timeout_s,
                left,
            )
            return
        self._conn.close()
        log.info("database writer stopped: 0 items still queued")

    def _run(self) -> None:
        """The writer thread: one statement at a time until the stop marker."""
        while (item := self._queue.get()) is not None:
            name, statements, done = item
            # A waiter that was cancelled (its asyncio task stopped) cancels
            # this Future too (asyncio.wrap_future), and setting a result on
            # a cancelled Future raises, which would end this thread and every
            # write after it. set_running_or_notify_cancel() is False for a
            # Future already cancelled; once it returns True, cancel() can no
            # longer succeed, so the result below can always be set. The
            # write itself still runs either way: only the answer is skipped.
            answer = done is not None and done.set_running_or_notify_cancel()
            try:
                changed = self._execute(statements)
            except Exception as exc:
                # The error only, never the parameters: they hold what users
                # said. SQLite's messages name columns, not values.
                log.warning("database %s failed: %s: %s", name, type(exc).__name__, exc)
                if answer:
                    done.set_exception(exc)
                continue
            if answer:
                done.set_result(changed)

    def _execute(self, statements: list[Statement]) -> int:
        """Run one queued write; return how many rows it changed.

        sqlite3 releases the GIL while SQLite works, so this does not hold up
        the event loop's thread. One statement runs on its own, as it always
        has (autocommit); several are wrapped in BEGIN ... COMMIT, and any
        failure rolls them all back.
        """
        if len(statements) == 1:
            sql, params = statements[0]
            cursor = self._conn.execute(sql, params)
            # None only from a test's stand-in connection (tests/test_db.py).
            return cursor.rowcount if cursor is not None else 0
        changed = 0
        self._conn.execute("BEGIN")
        try:
            for sql, params in statements:
                changed += self._conn.execute(sql, params).rowcount
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        return changed
