# 27 - Lecture mode, step 1: the backend core with file upload

Branch `feat/lecture-mode-core` (from `dev`, uncommitted). New HTTP API, LECTURE API v0.1
(`docs/contracts.md` section 5); the socket protocol is unchanged. Design:
`docs/design/lecture-mode-lld.md`.

## 1. What

A third mode, **listen**: the agent never speaks. You create a lecture with its plan (topics and
planned minutes), upload the recording, and call finish. The server transcribes the recording with
timestamps and writes a report. The report gives scheduled vs actual start, minutes per topic,
which topics were covered, partly covered or missed, the questions asked and whether each was
answered, deferred or not answered, open items, dead time, and raised-voice moments. Every finding
cites transcript segment ids as evidence. Only the backend is built; the browser pages are build
step 2.

## 2. Why

A teacher, or whoever plans a course, wants to know what a class actually covered against what was
planned. The first real run used a 169 s synthetic English lecture: the first two of three planned
topics were taught, with one student question answered and one deferred ("I'll tell you
tomorrow"). The report found both covered topics, the missed third, both questions with the right
outcomes, and the deferral as an open item
(`docs/findings/lecture-mode/first_report_20261203.json`; what the audio holds is in
`first_run_ground_truth_20261203.json`). Minutes per topic against the audio: first law 1.2 in the
report against 1.13 of speech (0.87 teaching plus 0.26 for the friction question and its answer);
second law 0.8 against 0.82; third law 0.2 (the rocket question and the deferral, labelled third
law), so still "missed"; off topic 0.4 against 0.37. The report took 15.3 s from upload to ready:
6 chunks at 1.4 to 2.6 s each on large-v3 on the GPU, plus 2 analysis requests of 2.1 and 1.0 s.

## 3. How

Three ideas first. A **queue** is a waiting line in memory: one side puts jobs in, a fixed number
of workers take them out one by one. Because the upload only queues work, it answers at once, and
a 2-hour file never runs more than one transcription at a time. A **cancellation token** here is
an `asyncio.Event`: a flag that slow work checks, so "stop" reaches the work wherever it is. A
**schema migration** brings an existing database file up to the new table layout without losing
its rows. SQLite stores a version number in the file (`PRAGMA user_version`), and each migration
script runs once, only on files below its version.

1. **Database v2.** `backend/vaani/db.py` now keeps a `MIGRATIONS` list. A new file gets
   `schema.sql` (v1, sessions and turns), then `schema_v2.sql` (four lecture tables), which runs
   as one transaction: a crash halfway leaves v1, and the next start runs it again. Writes still
   go through the one writer thread; the new `DbWriter.submit` queues a group of statements as one
   transaction and returns a Future, an object that later holds the result. That way a route can
   wait until its row is really committed.
2. **Routes.** `backend/vaani/lectures/api.py`. A router dependency, a function FastAPI runs
   before every route, checks the sign-in cookie, and the Origin for anything that changes data.
   It runs before the body is read. Every route then loads the lecture and compares its owner.
   Someone else's lecture gets the same `LECTURE_NOT_FOUND` as one that does not exist, so ids
   cannot be probed. `lectures/store.py` holds every SQL statement. Reads open their own read-only
   connection on a worker thread.
3. **Audio.** `lectures/audio.py` uses PyAV, Python's binding to FFmpeg, which faster-whisper
   already installs. It decodes webm/opus, wav, mp3 or m4a and resamples to 16 kHz mono, one frame
   at a time, so a long file never sits in memory whole. It writes 30 s WAV chunks and gives each
   segment a loudness: RMS (the average energy) in dBFS (decibels below the loudest a sample can
   be).
4. **Transcription.** `lectures/transcribe.py` takes chunks off the queue. Each chunk is decoded
   on a worker thread, then transcribed with the recogniser's new `transcribe_segments`
   (`asr/whisper.py` on asyncio's default threads, not the live ASR pool; `asr/groq.py` as one
   forced `verbose_json` request). Segment times are clamped to the chunk and shifted by its
   offset. The segments and the "done" mark are stored in one transaction, and the audio file is
   deleted. A failure is retried once; a second failure marks the chunk failed, and the report
   shows that stretch as a gap.
5. **Analysis.** `lectures/analyze.py` runs once every chunk has settled. Code
   (`lectures/metrics.py`) computes the timing and dead time. For each 10-minute window, the model
   labels every segment with a topic, and code adds up the minutes and coverage. For each window,
   the model also lists the questions and which carried-over open questions were addressed, and
   code builds the open items. Then the **evidence check** drops any label or question that cites
   a segment outside its window, and counts what it dropped. Raised voice is code: 12 dB or more
   above the lecture's median loudness. `lectures/prompts.py` defines each reply's shape once as a
   pydantic model. That model becomes the JSON Schema in the prompt and also checks the reply. An
   invalid reply gets one retry; a second failure leaves that section `null`, with the reason in
   `errors`.

## 4. When

At server start the migration runs once, and the worker re-queues every chunk still marked
`queued`, so a restart loses nothing. On upload, the body is split straight away (seconds of CPU
on a worker thread) and the chunks are queued. Transcription runs in the background, one chunk at
a time. Analysis starts after `finish`, as soon as no chunk is waiting. It runs once per lecture.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Gemini `gemini-3.5-flash-lite` for analysis | Groq `openai/gpt-oss-20b`, the conversation's first choice | Groq's free tier allows 8,000 tokens a minute on this key (read from its `x-ratelimit-limit-tokens` header on 2026-12-03, 1 request). A 10-minute Hindi window plus the model's reasoning can pass that in one request. Gemini's free tier is reported at 250,000 input tokens a minute, 10 to 15 requests a minute and 500 a day: third-party figures, because Google shows them only in signed-in AI Studio. A 60-minute lecture is 6 windows × 2 requests = 12 requests |
| The raw recording as the request body | Multipart form upload, as the design says | FastAPI needs the `python-multipart` package for that, a new dependency; a browser sends a file as a raw body just as easily |
| Code does every sum; the model only labels | Ask the model for minutes and coverage | A model can get a sum of 140 durations wrong and nothing would show it; code cannot |
| Evidence by segment id, quotes copied from our transcript | Ask the model to quote the transcript | A quote can be invented or reworded; an id either exists in this lecture or the finding is dropped |
| PyAV to decode | Run the `ffmpeg` program in a subprocess | Needs a separate FFmpeg install on every machine; PyAV is already installed |
| `asyncio.Queue` in memory, `queued` rows in SQLite | A job queue server (Redis with a worker library) | A second server and a dependency for one process; the rows already survive a restart |

## 6. Known issues

- Tested on one synthetic English lecture (2.8 minutes, Windows voices, one analysis window).
  Never run on a real classroom, on Hindi or Hinglish, or on a lecture long enough for a second
  window. (Questions across a window boundary, 30 s cuts mid-sentence and the language pick were
  fixed in `feat/lecture-quality`, doc 28.)
- **Groq, how much lecture a day** (limits read 2026-12-03 from console.groq.com/docs/rate-limits,
  the Developer plan's base limits; `docs/findings/lecture-mode/quality_measurements_20261203.txt`).
  Groq counts per organisation, so live turns and lectures share: 7,200 audio seconds an hour,
  28,800 a day, 2,000 requests a day, 20 a minute, each request billed as at least 10 s. The
  daily audio limit binds first: 28,800 s is **at most 8 lecture-hours a day**, less whatever live
  turns use (each at least 10 s, 20 s with the language pick's two requests). 8 hours in 30 to 45 s
  chunks is about 640 to 960 requests, under the 2,000. The hourly limit is 2 lecture-hours of audio
  an hour: at the lecture pacing (one request every 6 s) a 2-hour upload (about 212 chunks of 34 s) is sent in about 21 minutes
  and fits; a longer one would pass 7,200 s inside the hour, and its last chunks would fail after
  their one retry. Not tried against the real API.
- `/chunks` needs every chunk to be a complete audio file: MediaRecorder's timeslice blobs after
  the first are not, so the build step 3 recorder must restart it for each chunk
  (`docs/contracts.md` section 5).
- `lectures/api.py` is 312 lines, slightly over the limit, and `config.py` grew to 585. PyAV is
  imported directly but comes in only through faster-whisper.
