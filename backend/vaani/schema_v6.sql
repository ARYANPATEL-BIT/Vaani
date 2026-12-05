-- Schema v6: whose conversation a session is (feat/notes-history, history).
--
-- Applied by vaani/db.py once, to a database at user_version 5. One
-- transaction, like v2 to v5: a crash halfway leaves the file at v5, and the
-- next start applies it again.
--
-- sessions.owner_email: the signed-in account that held the conversation
-- (auth.py's cookie, read once at session start), or 'local' when sign-in is
-- off. NULL for every session recorded before v6: nobody can be shown as its
-- owner, so the history page never lists it.
--
-- No new turns column: turns already keep user_text (what the user said or
-- typed) and reply_generated (the model's whole reply, up to any cut), which
-- is what the history page shows.

BEGIN;

ALTER TABLE sessions ADD COLUMN owner_email TEXT;
CREATE INDEX sessions_by_owner ON sessions(owner_email, started_at);

PRAGMA user_version = 6;

COMMIT;
