-- Schema v9: which planned topics the teacher completed (feat/topic-completion).
--
-- Applied by vaani/db.py once, to a database at user_version 8. One
-- transaction, like v2 to v8: a crash halfway leaves the file at v8, and the
-- next start applies it again.
--
-- lectures.completion: how the "which topics did you complete?" answer
-- stands. NULL for every lecture finished before v9 (and while recording):
-- such a lecture is analysed exactly as before. Otherwise one of
--   'waiting'  finished, no answer yet: the analysis does not start
--   'teacher'  the teacher answered (on the upload form or after recording)
--   'skipped'  the teacher pressed Skip: every topic not completed
--   'timeout'  no answer within [lecture].completion_wait_s of finishing:
--              every topic not completed
-- lectures.finished_at: when `finish` was called (ISO 8601), so the wait's
-- deadline survives a server restart.
-- lecture_topics.completed: 1 completed, 0 continues next class, NULL not
-- answered (yet, or before v9).

BEGIN;

ALTER TABLE lectures ADD COLUMN completion TEXT;
ALTER TABLE lectures ADD COLUMN finished_at TEXT;
ALTER TABLE lecture_topics ADD COLUMN completed INTEGER;

PRAGMA user_version = 9;

COMMIT;
