# 34 - Observe quality pass: delivery numbers, report language, no repeated tips, PDF text; sign input removed

Branch `feat/observe-trust` (uncommitted). LECTURE API v0.5 -> v0.6, schema v6 -> v7
(`docs/contracts.md` section 5). SHARED PROTOCOL unchanged (v0.13). Builds on doc 32.

## 1. What

Five changes. **Sign input removed**: the Sign panel, its camera hand tracking (MediaPipe) and
taught signs are gone from `/talk`; the typed Write in box stays and is now always shown.
**No repeated tips**: stage 3's "top improvements" are cross-topic only, and code drops one that
repeats a stage 2 tip. **PDF text**: the print view now uses fonts a PDF stores as real text.
**Delivery (measured)**: pace, loudness and pitch numbers per segment, summed up in the report.
**Report language**: the lecture form asks English or Hindi, and the AI text is written in it.

## 2. Why

A real report printed to PDF read "SYSTEMDESIGN" and "IPaddresses" when its text was copied out.
Stage 3 repeated stage 2's tips word for word. The report said what was taught but nothing about
how it was said. Teachers asked for Hindi. Sign input recognised only a user's own taught signs.
Removing it took the JavaScript bundle from 657.9 kB (504.3 index + 153.5 MediaPipe) to 483.7 kB,
and `dist/` from 39.4 MB to 2.1 MB (37 MB of MediaPipe models were in `public/`; `vite build`).
The synthetic eval passes 20 of 20 (`docs/findings/lecture-mode/eval_synthetic_trust_20261206.txt`).

## 3. How

**Pitch and YIN.** Pitch is how high a voice sounds; physically it is f0, how many times a second
the vocal folds open (about 85 to 255 Hz in speech). `lectures/pitch.py` finds it with YIN: take
a short frame, compare it with itself shifted by every lag `tau`; when the shift equals one period
the two copies line up and their difference dips. YIN divides each difference by the average of
the ones before it, so only a real period dips under 0.15, then takes the FIRST such dip (taking
the deepest would often report half the pitch) and finds its bottom between samples with a
parabola. One frame every 10 ms. All lags are computed at once with an FFT, so it is numpy, not a
Python loop. **Semitones** are the musical scale's steps, 12 to an octave: a low and a high voice
that move equally get the same number, which is why pitch spread is in semitones, not Hz.
**dBFS** is loudness relative to the loudest a file can hold: 0 is the maximum, speech sits near
-20 to -30.

**Per segment, during transcription** (`lectures/transcribe.py` calls `delivery.segment_features`
on a worker thread): the chunk's audio is deleted right after, so the numbers are taken now and
stored in three new `lecture_segments` columns (`schema_v7.sql`, a **migration**: a script that
adds columns once, to an existing file, keeping its rows): `wpm` (words over the segment's length),
`loudness_sd_db` (spread of loudness over 50 ms frames) and `pitch_sd_st` (spread of pitch).

**In the report** (`delivery.summary`, called by `analyze.py`): pace is all words over all speech
time; a topic with a minute of speech or more is "faster" or "slower than this session's average"
only past 25%. A **monotone stretch** is segments in a row each under 1.0 semitones of spread for
3 minutes or more; a **low-energy stretch** is segments in a row 10 dB or more under the median for
a minute or more. `lines` turns these into sentences ("Pace 190 wpm on topic 2 (...), session
average 130: faster than this session's average."). Every threshold is in `config.toml` `[lecture]`.
`summary.py`, `ReportTopics.jsx` (`ReportDelivery`) and the print view show the same lines.

**Report language.** `POST /api/lectures` takes `report_language` (`en`, `hi`), stored in
`lectures.report_language`. `prompts.language_rule` adds one sentence to the expectations,
stage 2, study-notes and stage 3 prompts. Stage 1 writes no prose, so it is not told.

**Dedupe.** `notes.py` asks for cross-topic improvements; then `drop_repeats` **normalises** each
text (lower case, punctuation and symbols removed by their Unicode category, so Devanagari vowel
signs survive, spaces collapsed) and drops an improvement equal to a tip, or holding one, or held
in one, as whole words.

**PDF.** Archivo, the app's font, is a **variable font**: one file holding every width and weight.
Chrome's PDF writer cannot embed it as a font, so it stores each letter as a small drawing (a
**Type 3** font). The spaces are still there, and `pdftotext` finds them in its default mode, but
in `-raw` mode (word breaks found from where letters sit, like many copy and search tools) the
real report read "SYSTEMDESIGN". `lecturePrint.css` now prints in Arial (Chrome picks Arial Narrow
Bold for the condensed headings). `frontend/scripts/pdf-check.mjs` (`npm run check:pdf`) prints the
real print view with headless Chrome and checks "System Design", "IP addresses" and "Delivery
(measured)" come out with their spaces: it fails before the CSS change, passes after.

**Sign removal.** `frontend/src/sign/`, `talk/signSession.js` and their tests, the
`@mediapipe/tasks-vision` dependency and its config are deleted; untracked sign work was moved to
`Desktop/vaani-sign-archive/`. A typed Send with no session opens one without the mic
(`StudioPage.jsx` `openTextSession`). `talk/talkPage.test.js` renders `/talk` in Node (Vite compiles
the JSX; React renders HTML) and checks the box is there and the Sign button is not.

## 4. When

Features: per chunk, after transcription, before its audio is deleted. Delivery summary, language
and dedupe: once per lecture, in the analysis. Migration: at server start, on a v6 file. PDF: when
the owner presses "Download (PDF)".

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Our numpy YIN (about 100 lines) | librosa's pYIN | A large new dependency (scipy, numba) for one number per segment; ours meets the pass rules (below) |
| Numbers per segment at transcription | Keep the audio until the analysis | Raw audio would stay on disk longer, against the privacy rule (LLD section 12) |
| Relative loudness gate (30 dB under the segment's loudest) | A fixed -50 dBFS gate | Real clips peak at -43 dBFS; the fixed gate kept 15% of one clip's frames, the relative one 41% |
| Normalised match, whole words | Embedding similarity | A model call or library per tip, and a threshold nobody can explain in a viva |
| Static system font in print | Ship a static Archivo file | A new font asset for the print view only; Arial is on every machine |
| Server writes the delivery sentences | Each view words them | Page, Markdown and PDF could drift apart |

## 6. Known issues

- Pitch tracker on tones and synthetic vowels: median error at most 0.67%, no gross errors on tones,
  0% voiced on noise and silence, octave slips 0.05% on the synthetic lecture
  (`docs/findings/lecture-mode/pitch_validation_20261206.txt`). Never checked against a reference tracker.
- `monotone_max_st` (1.0) is a guess: real speech clips measure 1.02 to 2.00 semitones per segment
  (same file). Not calibrated on a real classroom; may flag a calm teacher, or miss one.
- Hindi output is tested with a scripted model only; the real model has not written a Hindi report.
- Pace counts space-separated words: Hindi and English words differ in length, so compare a
  teacher with themselves, not across languages.
- The synthetic run's delivery: pace 175 wpm, pitch spread 2.38, no stretch
  (`report_v3_trust_20261206.json`); its stage 2 gave no tips, so the dedupe is proven by tests only.
