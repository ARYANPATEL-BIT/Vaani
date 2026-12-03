-- Schema v3: text input (protocol v0.13, user.text).
--
-- Applied by vaani/db.py once, to a database at user_version 2. One
-- transaction, like v2: a crash halfway leaves the file at v2, and the next
-- start applies it again.
--
-- turns.input says how the user's side of the turn arrived: 'voice' (speech,
-- through VAD, endpointing and ASR) or 'text' (a user.text message). Every
-- row written before v3 was spoken, so the default fills them with 'voice'.
-- For a text turn, end_to_first_audio_ms is measured from the moment the
-- text arrived, and end_to_asr_ms and asr_ms are NULL (no ASR ran).

BEGIN;

ALTER TABLE turns ADD COLUMN input TEXT NOT NULL DEFAULT 'voice'
    CHECK (input IN ('voice', 'text'));

PRAGMA user_version = 3;

COMMIT;
