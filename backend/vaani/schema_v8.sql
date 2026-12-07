-- Schema v8: where each lecture chunk really holds speech (fix/observe-pauses).
--
-- Applied by vaani/db.py once, to a database at user_version 7. One
-- transaction, like v2 to v7: a crash halfway leaves the file at v7, and the
-- next start applies it again.
--
-- lecture_chunks.speech_json: the stretches Silero VAD heard speech in, as a
-- JSON list of [start_ms, end_ms] pairs, times absolute from the start of
-- the lecture (lectures/speech.py). Measured while the chunk is transcribed,
-- because its audio is deleted right after; the report's pauses are found
-- from these, never from the gaps between transcript segments.
-- NULL for every chunk transcribed before v8, and for a failed chunk: the
-- report never counts a pause in a stretch with no measurement.

BEGIN;

ALTER TABLE lecture_chunks ADD COLUMN speech_json TEXT;

PRAGMA user_version = 8;

COMMIT;
