-- Schema v5: topics without planned minutes (feat/observe-ui).
--
-- Applied by vaani/db.py once, to a database at user_version 4. One
-- transaction, like v2 to v4: a crash halfway leaves the file at v4, and
-- the next start applies it again.
--
-- lecture_topics.scope_note: what part of the topic this session covers, in
-- the owner's words ("only the introduction today, the rest next class").
-- '' when none was given, and for every topic created before v5.
--
-- lecture_topics.planned_minutes is dropped: a plan no longer says how long
-- each topic should take, and the report no longer compares against it.
-- ALTER TABLE ... DROP COLUMN needs SQLite 3.35 (2021); it rewrites the
-- table's rows without the column. Reports already stored as JSON are not
-- touched: an old report keeps the planned minutes it was written with.

BEGIN;

ALTER TABLE lecture_topics ADD COLUMN scope_note TEXT NOT NULL DEFAULT '';
ALTER TABLE lecture_topics DROP COLUMN planned_minutes;

PRAGMA user_version = 5;

COMMIT;
