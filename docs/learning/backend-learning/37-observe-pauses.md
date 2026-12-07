# 37 - Observe pauses from the audio: VAD per chunk, hallucinated segments dropped

Branch `fix/observe-pauses` (uncommitted). LECTURE API v0.6 -> v0.7, schema v7 -> v8
(`docs/contracts.md` section 5). Report still version 3, same shape. SHARED PROTOCOL
unchanged. Builds on doc 32 (the one pause rule) and doc 34 (delivery numbers).

## 1. What

A pause in the Observe report is now "20 s or more in which the audio holds no speech",
measured with Silero VAD on each chunk's audio, instead of "a gap of 20 s between two
transcript segments". A segment that Whisper wrote over silence or room noise (a
**hallucination**) is now dropped from the transcript and the report. Every kept segment is
trimmed to the speech inside it.

## 2. Why

A real 13-minute lecture on the Vultr server (Groq speech to text) began with about 30 s of
silence, yet the report said 0 pauses and no late start. Its first segment ran from 0 to
29.9 s and held 4 words. It was 11 dB quieter than the speech after it, and the pitch tracker
found no voice in it. The next segment started 62 ms later. Groq's segments run on to the end
of their chunk: in the whole lecture, 73 of the 81 gaps between segments are 62 ms or less.
So the old rule (count the gaps) almost never fired on Groq. On synthetic audio, Groq wrote
a 22.4 s, 9-word segment over 30 s of quiet room noise, and the pause count went to 0. Whisper's
own "no speech" score (`no_speech_prob`) was 0.00 to 0.06 on 6 of the 8 invented segments, so
it could not catch them. All numbers: `docs/findings/lecture-mode/pause_vad_20261207.md`.

## 3. How

**VAD.** Voice activity detection answers one question per short slice of audio: is someone
speaking? Silero VAD is a small neural network (already used for live turns and for cutting
uploads, `vaani/vad.py`). It gives a probability from 0 to 1 for every 32 ms frame. A frame at
or over `[vad].threshold` (0.5) counts as speech. Unlike Whisper, it never writes words, so it
cannot invent speech in the same way. Whisper is built to always produce text, and over
silence it sometimes produces a likely-sounding phrase.

**Why at transcription time.** The audio of a chunk is deleted once it is transcribed
(`keep_audio = false`). Anything measured from the audio must be measured then, as the delivery
numbers of doc 34 are.

1. `lectures/transcribe.py`, `_attempt`, for each chunk: decode, transcribe (unchanged), then
   run Silero over the whole chunk on a worker thread (`vad.speech_probabilities`).
2. `lectures/speech.py`, `runs`: turns the per-frame probabilities into **runs**, the stretches
   of consecutive speech frames, each a start and end in milliseconds.
3. `speech.keep`, the hallucination check, per segment. The **speech fraction** is how much of
   the segment's length is covered by runs. Under `[lecture] min_speech_fraction` (0.15) the
   segment is dropped. Otherwise it is **trimmed**: its start moves to the first speech inside
   it and its end to the last. A Groq segment stretched from 0 to 30 s over 20 s of talk now
   ends at 20 s, so its words-a-minute counts speech time only.
4. `lectures/store.py`, `finish_chunk`: stores the kept segments, the chunk's runs (as JSON in
   the new column `lecture_chunks.speech_json`, `vaani/schema_v8.sql`) and "done", in one
   transaction. The log line per chunk now says how many segments were dropped and how long
   the VAD took.
5. `lectures/analyze.py` calls `speech.pauses` with the segments and the chunks. It walks the
   runs of the whole lecture in time order and reports every stretch of 20 s or more between
   two runs. Only between the first segment's start and the last one's end: silence before is
   the late start (`metrics.timing`), silence after is ignored (decided for this fix). A run shorter
   than `pause_min_speech_ms` (250 ms: a cough, a click) does not end a pause. A failed chunk, or
   one transcribed before v8, has no runs, so no pause is ever counted there.
6. `metrics.timeline` now takes those pauses and places them between the speech blocks.
   `metrics.pauses` sums them as before, so the report's shape is unchanged.

**Migration.** `schema_v8.sql` adds one column, applied once at startup by `db.py`, like v2 to
v7. Old chunks get NULL. Their lectures keep their old reports, which are not rewritten.

**Where to look if it fails.** Silero missing would stop the server at startup (it is loaded
already for uploads). A chunk whose VAD step raises is retried once and then marked failed,
like any other chunk error. The report then shows it in `gaps_not_transcribed`.

## 4. When

The VAD step runs once per chunk, in the background lecture worker, right after
transcription: about 160 ms per 30 s chunk on the Vultr CPU server, and 815 to 871 ms on the
dev laptop (findings file, section 3). It never runs on the conversation path. The pauses are
found once, when the report is built.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Silero VAD per chunk decides speech | Whisper's `no_speech_prob` / `avg_logprob` to drop segments | They overlap between real and invented segments (`no_speech_prob` 0.00 to 0.35 invented, 0.00 to 0.04 real); Silero's fraction did not (0.00 to 0.05 against 0.26 to 0.91) |
| Speech fraction under a segment (0.15) | A minimum amount of speech in ms (for example 300 ms) | A 22 s invented segment had about 1.1 s of speech frames under it at its edge: a ms rule would keep it, the fraction (0.05) drops it |
| Pauses from VAD runs, anywhere | Gaps between segments, after dropping hallucinations | A pause inside one long Groq segment, or one hidden by Whisper's stretched end times, would still be missed |
| Runs stored as JSON on `lecture_chunks` | A new `lecture_speech` table, one row per run | One more table and a join for no gain: the runs are only ever read whole, per lecture, with their chunk |
| Trim kept segments to their speech | Keep Whisper's times | A stretched segment would overlap the pause in the timeline, and its words-a-minute would count the silence inside its time as speaking time |
| Short runs (under 250 ms) do not end a pause | Every speech frame ends a pause | One wrong 32 ms frame in 30 s of noise would split a pause into two under 20 s |

## 6. Known issues

- 0.15 was chosen from synthetic speech only (35 real Groq segments, none under 0.26). It has not
  been tested on a real lecture yet. That gate (a real 10-minute recording) is still open.
- Student talk counts as speech, so a class discussion is never a pause, even if the teacher is
  silent.
- Silero starts each chunk from an empty memory. Its first frames can misread speech, which
  can move a trimmed start by a few frames. The size of that effect was not measured.
- Lectures recorded before v8 keep their old pause counts. Re-running their analysis finds no
  pauses, because their chunks have no runs and their audio is gone.
- On the server, Groq's 20 requests a minute are unchanged: VAD is local, with no new request.
