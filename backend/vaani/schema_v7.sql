-- Schema v7: delivery numbers per segment, and the report's language
-- (feat/observe-trust).
--
-- Applied by vaani/db.py once, to a database at user_version 6. One
-- transaction, like v2 to v6: a crash halfway leaves the file at v6, and the
-- next start applies it again.
--
-- lecture_segments gains three numbers, measured from the audio while the
-- chunk is transcribed (lectures/delivery.py), because the audio is deleted
-- right after:
--   wpm             words a minute in this segment
--   loudness_sd_db  how much the loudness moves inside it, in dB
--   pitch_sd_st     how much the pitch moves inside it, in semitones
--                   (NULL when it has too little voice to say)
-- NULL in every segment transcribed before v7: the report then has no
-- delivery section for that lecture.
--
-- lectures.report_language: 'en' or 'hi', the language the model writes the
-- report's text in (tips, study notes, stage 3, inferred expectations).
-- Every lecture created before v7 gets 'en', what it was written in.

BEGIN;

ALTER TABLE lecture_segments ADD COLUMN wpm REAL;
ALTER TABLE lecture_segments ADD COLUMN loudness_sd_db REAL;
ALTER TABLE lecture_segments ADD COLUMN pitch_sd_st REAL;
ALTER TABLE lectures ADD COLUMN report_language TEXT NOT NULL DEFAULT 'en';

PRAGMA user_version = 7;

COMMIT;
