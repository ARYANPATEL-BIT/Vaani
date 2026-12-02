-- Schema v2: lecture mode (vaani/lectures/, docs/design/lecture-mode-lld.md).
--
-- Applied by vaani/db.py once, to a database at user_version 1 (a new file
-- first gets schema.sql, which makes it 1). The whole script is one
-- transaction: a crash halfway leaves the file at v1, and the next start
-- applies it again from the top. PRAGMA user_version lives in the file's
-- header page, so it commits or rolls back with the tables.
--
-- Text and numbers only. Lecture AUDIO is never stored here: chunk audio
-- waits in [lecture].audio_dir as files and is deleted once transcribed.

BEGIN;

CREATE TABLE lectures (
    id                   TEXT PRIMARY KEY,   -- uuid4 hex
    owner_email          TEXT NOT NULL,      -- the signed-in user who created it
    title                TEXT NOT NULL,
    subject              TEXT NOT NULL,
    audience             TEXT NOT NULL,      -- e.g. "BSc 2nd year, section A"
    scheduled_start      TEXT NOT NULL,      -- ISO 8601 with offset ([llm].timezone)
    scheduled_end        TEXT NOT NULL,
    recording_started_at TEXT,               -- wall clock of offset 0; NULL if unknown
    status               TEXT NOT NULL
                         CHECK (status IN ('recording', 'processing', 'ready', 'failed')),
    error                TEXT,               -- why status is failed
    report_json          TEXT,               -- the finished report (analyze.py)
    created_at           TEXT NOT NULL       -- ISO 8601 UTC
) STRICT;

CREATE INDEX lectures_by_owner ON lectures(owner_email);

CREATE TABLE lecture_topics (
    lecture_id      TEXT NOT NULL,
    idx             INTEGER NOT NULL,        -- 0, 1, 2 ... in the plan's order
    name            TEXT NOT NULL,
    planned_minutes INTEGER NOT NULL,
    PRIMARY KEY (lecture_id, idx)
) STRICT;

CREATE TABLE lecture_chunks (
    lecture_id  TEXT NOT NULL,
    seq         INTEGER NOT NULL,            -- 0, 1, 2 ...; one row per seq
    offset_ms   INTEGER NOT NULL,            -- where the chunk starts in the lecture
    duration_ms INTEGER NOT NULL,            -- 0 until the chunk is decoded
    status      TEXT NOT NULL CHECK (status IN ('queued', 'done', 'failed')),
    error       TEXT,
    PRIMARY KEY (lecture_id, seq)
) STRICT;

CREATE TABLE lecture_segments (
    lecture_id  TEXT NOT NULL,
    id          INTEGER NOT NULL,            -- seq * 1000 + index: the evidence reference
    start_ms    INTEGER NOT NULL,            -- absolute, from offset 0
    end_ms      INTEGER NOT NULL,
    text        TEXT NOT NULL,
    language    TEXT NOT NULL,               -- "hi" | "en"
    loudness_db REAL NOT NULL,               -- RMS in dBFS (0 = full scale)
    PRIMARY KEY (lecture_id, id)
) STRICT;

PRAGMA user_version = 2;

COMMIT;
