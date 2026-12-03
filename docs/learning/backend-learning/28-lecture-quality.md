# 28 - Lecture quality: pause cuts, overlapping windows, factual wording, an eval

Branch `feat/lecture-quality` (from `dev`, uncommitted). LECTURE API v0.1 -> v0.2
(`docs/contracts.md` section 5); the socket protocol is unchanged. Builds on doc 27.

## 1. What

Six changes to lecture mode's backend. Uploads are cut into chunks **at pauses**, not every 30 s.
The model reads the transcript in **overlapping windows**, so a question and its answer either
side of a window boundary are seen together, and the question is reported once. Lecture chunks
choose **English or Hindi** each, whatever the live setting. With Groq, lectures get their **own
request cap and pacing**. The report's status words now say only **what the recording shows**,
plus a `note`. A new script, `backend/scripts/lecture_eval.py`, **scores a report** against a
hand-written truth file.

## 2. Why

- **Cuts in the middle of a sentence.** The first real run split "slows / down" and "I'll tell
  / you tomorrow" across chunks (doc 27). Whisper hears half a word twice and gets both halves wrong.
- **Questions lost at a window boundary.** A question at 9:50 answered at 10:20 fell into two
  windows. Neither request saw both, so it was reported "not answered".
- **English written in Devanagari.** Forced Hindi writes some English speech in Hindi letters
  (doc 26). On CPU `small`, the pick costs about 1.5 s per 34.5 s chunk (4.6 s to 6.1 s) and chose
  English on the synthetic lecture (`docs/findings/lecture-mode/quality_measurements_20261203.txt`).
- **Groq on Render.** Render has no GPU, so lectures there go to Groq. Before this branch, a long
  upload would have used up the live calls' 200-request cap and Groq's 20 requests a minute.
- **Wording.** "missed" and "not answered" judge the teacher. The app only knows what the
  microphone heard clearly, so it now says "not found in the recording" and "no answer found".
- **No way to measure.** Until now, "the report looks right" was checked by eye.

## 3. How

**VAD offline.** VAD (voice activity detection) answers "is this 32 ms of audio speech?" with a
probability. Live turns already use Silero for it (doc 08). `vad.speech_probabilities` (new, in
`backend/vaani/vad.py`) runs the same model over a stretch of a recording in one loop.
`lectures/audio.py` `split_file` decodes the upload. Once 45 s are waiting, `find_cut` looks
between 30 s and 45 s for the first **pause**: at least 500 ms in a row under the `[vad]`
threshold. It cuts in the middle of that pause, or hard at 45 s if there is none. Silero has
memory (a recurrent state), so each search first hears the second before it, and those
answers are thrown away: from an empty memory it can mistake speech for silence. Browser chunks
(`/chunks`) are kept as sent. Why 500 ms: the synthetic voices pause 352 to 384 ms at a comma
and 800 to 1,000 ms between sentences. At 300 ms, one cut landed on a comma (measurements file).

**Overlapping windows.** `metrics.windows` still makes one group per 10-minute slice. Each group
now also takes the segments that start in the last `window_overlap_minutes` (2) of the slice
before. So a segment near a boundary is sent to the model twice. For topic labels, the later
window's label replaces the earlier one. For questions, `metrics.merge_question` treats two
findings as the same question when they share a question segment id, and keeps the later one.
The later window saw the question **and everything said after it**, so its outcome is better
informed. Questions are then sorted by time.

**Wording.** `metrics.topic_minutes` writes `found`, `partly_found` or `not_found_in_recording`.
The thresholds are the same as before. `coverage` becomes `{found, total, not_found}`. The model
still answers `answered / deferred / not_answered`, the words its prompt uses, and
`analyze.py` (`OUTCOME_WORDS`) maps them to `answer_found / deferred / no_answer_found`.
Every report carries `note`. `_replace_seen` and `_open_items` moved to `metrics.py`, beside the
other pure functions, as `merge_question` and `open_items`. That keeps `analyze.py` under 300
lines.

**Language and Groq.** `transcribe_segments` takes a `pick_language` argument, set from
`[lecture].pick_language`. faster-whisper (`asr/whisper.py`) uses it in place of the live
setting. Groq declines it: its pick is two requests, and a lecture sends one forced request per
chunk. `asr/__init__.py` `build_lecture_recognizer` gives lecture mode the live Whisper model
itself, because a second copy would double the RAM. For Groq it builds a second
`GroqRecognizer`, which is only an HTTP client, with its own `RequestCap` (2,000) and
`min_interval_s` (6 s). **Pacing** means requests start at least that far apart. Each call
reserves the next free start time before it waits, with no `await` in between, so two chunks
can never get the same start time. A deleted lecture wakes the wait at once (the cancellation
token), and nothing is sent. `app.py` passes the Silero model and this recogniser to lecture mode.

**Evaluation.** A truth file says what a recording holds: the plan, the minutes really spent per
topic, and each question's time and outcome (format and an example:
`docs/findings/lecture-mode/truth_example.txt`). `scripts/lecture_eval.py` runs the real pipeline
on a throwaway database in a temporary folder. It reuses `lecture_real_run.py`'s new
`run_pipeline`. Then it prints PASS or FAIL per target: minutes within 20% or 2 min, no taught
topic marked not found, 80% of questions found within 30 s, every deferral found, every finding's
segments present in the transcript. It writes the scorecard to `docs/findings/lecture-mode/`.

## 4. When

The split runs inside the upload request, on a worker thread: 8.4 s for 59 minutes of WAV
against 1.7 s for fixed cuts. The pick runs once per chunk, in the background. Overlap and merging
run once per lecture, during analysis. The eval runs only when you start it, and it spends real
requests.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Silero over 30 to 45 s, first pause of 500 ms | Cut at the quietest 32 ms by loudness (RMS) | A loud classroom has no quiet frame, and a quiet consonant looks like a pause; Silero is trained on speech and already loaded |
| Overlap 2 minutes, later finding wins | Send one request with the whole transcript | Over the free tier's tokens a minute (doc 27); the overlap costs about 20% more tokens |
| Same question = shares a question segment id | Same question = identical id lists, as asked | The model cites [100] in one window and [100, 101] in the next; identical lists would keep both |
| Map the model's words in code | Put the new words in the prompt's schema | "answer_found" asks the model what the recording shows, which it cannot know; the old words are what it was tested with |
| Fixed pacing, 6 s between lecture requests | Wait for Groq's `retry-after` after each 429 | Every lecture request would go out at full speed and use up the 20 a minute that live turns share |
| Eval reuses `run_pipeline` | A second copy of the app-building code in the eval | Two copies would drift; one fix would land in one only |

## 6. Known issues

- The eval passed 10 of 10 only on the 2.8-minute synthetic lecture (`eval_synthetic_20261203.txt`).
  The 2-minute tolerance makes its minutes check meaningless at that length, and it has one window.
  No real classroom, no Hindi.
- Lectures were never sent to the real Groq API. A lecture over 2 hours passes Groq's 7,200
  audio seconds an hour within the hour; its last chunks would fail (doc 27).
- A question more than 2 minutes before a boundary, answered after it, is still missed.
- The split adds about 7 s per hour of audio to the upload request on this laptop. Not measured at
  Render's 0.1 CPU, where it will be many times slower.
- `config.py` is now 605 lines (585 before): the new `[lecture]` keys. It should be split.
