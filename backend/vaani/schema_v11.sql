-- Schema v11: daily provider budgets and the local transcription flag
-- (feat/provider-chain).
--
-- Applied by vaani/db.py once, to a database at user_version 10. One
-- transaction, like v2 to v10: a crash halfway leaves the file at v10, and
-- the next start applies it again. No v10 row is changed.
--
-- provider_usage: requests sent per day, provider and model
-- (providers/budget.py). `day` is the date in that provider's reset zone
-- ([budget].reset_zones: Pacific for Gemini, UTC for the rest), so one
-- row never spans two of the provider's days. +1 per request, through the
-- one DbWriter. Read at startup and by `python -m vaani.usage`.
--
-- lectures.transcribed_locally: 1 once any chunk of the lecture was
-- transcribed by this machine's faster-whisper (asr/fallback.py), else 0.
-- Every existing lecture gets 0.

BEGIN;

CREATE TABLE provider_usage (
    day      TEXT NOT NULL,
    provider TEXT NOT NULL,
    model    TEXT NOT NULL,
    requests INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, provider, model)
) STRICT;

ALTER TABLE lectures ADD COLUMN transcribed_locally INTEGER NOT NULL DEFAULT 0;

PRAGMA user_version = 11;

COMMIT;
