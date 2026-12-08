-- Schema v10: mock interviews (feat/mock-interview).
--
-- Applied by vaani/db.py once, to a database at user_version 9. One
-- transaction, like v2 to v9: a crash halfway leaves the file at v9, and the
-- next start applies it again. Only NEW tables: no v9 row is read or changed.
--
-- interviews: one per mock interview. state:
--   'planning'      the planner request is running (interviews/jobs.py)
--   'plan_failed'   it failed, or no question could be grounded (error says)
--   'planned'       questions stored, waiting for the student
--   'live'          the interviewer session is running (talk pipeline)
--   'scoring'       ended (end_reason says how); answers being scored
--   'scored'        report_json and score_pct are the report
--   'score_failed'  the scoring request failed; POST .../score retries it
-- mode: 'single' (one lecture) or 'multi'. input: 'voice' or 'text'.
-- settings_json: question_count, difficulty, answer_language.
-- plan_json: the planner's drop counts per reason, and its notice.
--
-- interview_lectures: the lectures it draws on, with their title COPIED, so
-- a lecture deleted later still has a name in the report.
-- interview_questions: the planned questions in the order they are asked.
-- sources_json: the lecture, topic and concept each one is about (two for a
-- cross-lecture question); key_points_json: each key point with the segment
-- ids that teach it (the "taught only" evidence).
-- interview_answers: one row per question asked, written as it happens.
-- status 'asked' (no answer yet), 'answered', 'skipped', 'dont_know'.
-- results_json / score: filled in by scoring (code computes the score).

BEGIN;

CREATE TABLE interviews (
    id            TEXT PRIMARY KEY,
    owner_email   TEXT NOT NULL,
    mode          TEXT NOT NULL CHECK (mode IN ('single', 'multi')),
    input         TEXT NOT NULL CHECK (input IN ('voice', 'text')),
    settings_json TEXT NOT NULL,
    state         TEXT NOT NULL CHECK (state IN ('planning', 'plan_failed',
                  'planned', 'live', 'scoring', 'scored', 'score_failed')),
    end_reason    TEXT,
    plan_json     TEXT,
    report_json   TEXT,
    score_pct     REAL,
    error         TEXT,
    created_at    TEXT NOT NULL,
    started_at    TEXT,
    ended_at      TEXT,
    scored_at     TEXT
) STRICT;
CREATE INDEX interviews_by_owner ON interviews(owner_email, created_at);

CREATE TABLE interview_lectures (
    interview_id TEXT NOT NULL REFERENCES interviews(id),
    lecture_id   TEXT NOT NULL,
    position     INTEGER NOT NULL,
    title        TEXT NOT NULL,
    quota        INTEGER,
    PRIMARY KEY (interview_id, lecture_id)
) STRICT;

CREATE TABLE interview_questions (
    interview_id    TEXT NOT NULL REFERENCES interviews(id),
    idx             INTEGER NOT NULL,
    sources_json    TEXT NOT NULL,
    type            TEXT NOT NULL,
    difficulty      TEXT NOT NULL,
    text            TEXT NOT NULL,
    hint            TEXT,
    key_points_json TEXT NOT NULL,
    PRIMARY KEY (interview_id, idx)
) STRICT;

CREATE TABLE interview_answers (
    interview_id     TEXT NOT NULL REFERENCES interviews(id),
    question_idx     INTEGER NOT NULL,
    status           TEXT NOT NULL
                     CHECK (status IN ('asked', 'answered', 'skipped', 'dont_know')),
    answer_text      TEXT,
    follow_up_text   TEXT,
    follow_up_answer TEXT,
    hint_used        INTEGER NOT NULL DEFAULT 0,
    repeats          INTEGER NOT NULL DEFAULT 0,
    results_json     TEXT,
    score            REAL,
    updated_at       TEXT NOT NULL,
    PRIMARY KEY (interview_id, question_idx)
) STRICT;

PRAGMA user_version = 10;

COMMIT;
