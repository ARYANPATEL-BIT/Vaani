-- Schema v4: Vaani Observe setup fields (feat/observe-analysis).
--
-- Applied by vaani/db.py once, to a database at user_version 3. One
-- transaction, like v2 and v3: a crash halfway leaves the file at v3, and
-- the next start applies it again.
--
-- lectures.purpose: what kind of session this is. Only 'classroom' today.
-- There is deliberately no CHECK on it: adding 'caregiving' later would then
-- need a table rebuild in SQLite. The API (lectures/api.py) refuses any
-- other value instead. Every lecture created before v4 was a classroom one.
--
-- lectures.expectations: what the audience should be able to do after the
-- session, in the owner's words. The analysis model judges each topic
-- against it. '' for lectures created before v4 (nothing was asked).

BEGIN;

ALTER TABLE lectures ADD COLUMN purpose TEXT NOT NULL DEFAULT 'classroom';
ALTER TABLE lectures ADD COLUMN expectations TEXT NOT NULL DEFAULT '';

PRAGMA user_version = 4;

COMMIT;
