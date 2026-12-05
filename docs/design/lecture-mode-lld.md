# Lecture mode (Vaani Observe): low-level design (v2)

> Status: built. Backend: `feat/lecture-mode-core`, `feat/lecture-quality`, and the three-stage analysis `feat/observe-analysis` (backend only; the frontend still reads report v1 and must follow). Frontend: `feat/lecture-mode-ui`. This document describes what was built; where the first plan differed, the text below is the built version. The API itself is specified in `docs/contracts.md` section 5.
>
> **Names.** The product is **Vaani Observe** in docs and anything a user reads. The code keeps its names: the `vaani/lectures/` package, `/api/lectures`, the `lecture_*` tables and `[lecture]` settings.

Vaani gets a third mode next to hands-free and push-to-talk: **listen**. The agent never speaks. It records a lecture, transcribes it with timestamps, compares it against what was planned for that class, and produces an evidence-backed report.

## 1. Goals and non-goals

**v1 goals**
- Record a lecture in the browser, or upload an existing recording.
- Timestamped transcript of the whole lecture (Hindi, English, Hinglish).
- Report against the lecture plan:
  - scheduled vs actual start and end
  - minutes per planned topic, planned vs actual
  - coverage, and topics missed
  - questions asked and how each was handled: answered, deferred ("I'll tell you tomorrow"), not answered
  - open items: deferred questions, carried to the next lecture of the same class
  - dead time: long silences
  - raised-voice moments: a loudness signal only, never labelled as emotion
- **Every finding links to its timestamp and the exact transcript lines (evidence).** A finding without valid evidence is dropped, never shown.
- Raw audio is deleted after transcription by default.

**Not in v1:** speaker diarization (separating teacher and student voices), emotion or tone recognition, sharing with management or roles, live captions, multi-mic. Sign input is Feature 2 (section 15): text the user types or signs, answered by the live agent.

**Who sees the report in v1:** only the signed-in user who created the lecture (the owner). Roles come later.

## 2. Where it fits

```
browser (/lecture)                               backend (FastAPI, same origin)
  setup form ──POST /api/lectures──────────────> lectures/api.py ──> sqlite (lectures, lecture_topics)
  record ──── POST /api/lectures/{id}/chunks ──> store chunk ──> transcribe queue
     or       (30 s audio chunks, seq + offset)                    │
  upload ──── POST /api/lectures/{id}/upload ──> decode + split ───┘
                                                                   v
                                          lectures/transcribe.py: recognizer.transcribe_segments()
                                                                   │  (whisper or groq, timestamps)
                                                                   v
                                          sqlite lecture_segments (+ loudness per segment)
  end ─────── POST /api/lectures/{id}/finish ──> lectures/analyze.py (after all chunks are done)
                                                   stage 1 structure      (LLM, 1 request or 1 per window)
                                                   facts + timeline       (code)
                                                   stage 2 judge          (LLM, 1 request per topic)
                                                   stage 3 notes          (LLM, 1 request, no transcript)
                                                   evidence check         (code, every stage)
  report ──── GET /api/lectures/{id} <─────────── report_json
```

The live voice path (websocket, turns.py, barge-in, TTS) is **not touched**. Lecture mode is HTTP-based on purpose: a lecture is long, and chunked uploads survive network drops and can be retried. A websocket stream would lose the whole lecture if the tab dropped.

**Reused as-is:** config.py (new `[lecture]` section), auth.py (cookie and origin checks), db.py (the writer thread, plus schema v2), the providers chain, spend caps, and the ASR engines (plus one new method).

## 3. New files

| file | job |
|---|---|
| `backend/vaani/lectures/__init__.py` | package (the package is seven modules plus this file) |
| `backend/vaani/lectures/api.py` | FastAPI router `/api/lectures/*`, owner-only, the request models |
| `backend/vaani/lectures/store.py` | sqlite reads, and writes through the existing DbWriter |
| `backend/vaani/lectures/audio.py` | decode any upload to 16 kHz mono PCM (PyAV, already installed with faster-whisper), split into chunks, loudness per segment |
| `backend/vaani/lectures/transcribe.py` | background queue: one chunk at a time, offsets added, retry once, audio deleted after |
| `backend/vaani/lectures/analyze.py` | runs the three stages and the facts in order, builds report v2 |
| `backend/vaani/lectures/model.py` | one analysis request: one retry, process-wide pacing, the per-lecture request count (feat/observe-analysis) |
| `backend/vaani/lectures/prompts.py` | stage 1's prompt and JSON schema, and the helpers every prompt shares |
| `backend/vaani/lectures/structure.py` | stage 1: one request or the windows, by size; merging; its evidence check (feat/observe-analysis) |
| `backend/vaani/lectures/judge.py` | stage 2: one request per topic, its schema and prompt, the mismatch in code, its evidence check (feat/observe-analysis) |
| `backend/vaani/lectures/notes.py` | stage 3: one request on the structured results, its schema and prompt, its evidence check (feat/observe-analysis) |
| `backend/vaani/lectures/metrics.py` | the report's numbers, all computed in code: timing, timeline and pauses, topic minutes, share and status, coverage, dead time, raised voice |
| `frontend/src/lecture/LecturePage.jsx` | the one route; the query string picks the screen (list, `?new=1`, `?id=`) |
| `frontend/src/lecture/LectureList.jsx`, `LectureForm.jsx`, `LectureDetail.jsx` | list with delete, the plan form, one lecture by status (audio, polling, report) |
| `frontend/src/lecture/UploadPanel.jsx`, `RecorderPanel.jsx`, `useLectureRecorder.js` | upload with progress; browser recording |
| `frontend/src/lecture/ReportView.jsx`, `TranscriptView.jsx` | the report and the transcript, with click-to-highlight |
| `frontend/src/lecture/lectureApi.js`, `lectureForm.js`, `chunkQueue.js`, `reportView.js`, `timeFormat.js` | plain JS: the calls, form checks, retry queue, report-to-view mapping, time text. Tested by `lecture.test.js` and `lectureReport.test.js` (report view, tape strip) |
| `docs/learning/backend-learning/27-lecture-mode.md` | the learning doc |

**Changed:** `asr/base.py` (adds a `Segment` type and `transcribe_segments`), `asr/whisper.py`, `asr/groq.py`, `db.py` and `schema.sql` (v2 migration), `config.py` and `config.toml` (`[lecture]`), `app.py` (include the router), `docs/contracts.md`, the frontend router.

## 4. ASR change (the only touch on existing engines)

```python
@dataclass
class Segment:
    start_ms: int      # relative to the chunk
    end_ms: int
    text: str
    language: str      # "hi" | "en"

class Recognizer:
    async def transcribe(self, pcm, cancel) -> Transcript: ...           # unchanged
    async def transcribe_segments(self, pcm, cancel) -> list[Segment]: ...  # new
```

- **whisper:** faster-whisper already returns segments with start and end times. Keep the language pick (p_en >= threshold) per chunk.
- **groq:** `response_format=verbose_json`, which returns segments with timestamps. Use one request per chunk (no parallel pick) to save audio-seconds quota; the language follows the config. Built (feat/lecture-quality): lecture chunks go to a second `GroqRecognizer` with its own request cap (`[lecture].groq_max_requests_per_process`, 2,000) and at least `groq_min_interval_s` (6 s) between requests, leaving half of Groq's 20 a minute to live turns.
- The existing `transcribe()` and the live path are unchanged. New method only.

## 5. Data model (sqlite, schema v1 -> v2)

```sql
CREATE TABLE lectures (
  id TEXT PRIMARY KEY,                -- uuid
  owner_email TEXT NOT NULL,
  title TEXT NOT NULL, subject TEXT NOT NULL, audience TEXT NOT NULL,
  scheduled_start TEXT NOT NULL,      -- ISO, Asia/Kolkata
  scheduled_end TEXT NOT NULL,
  recording_started_at TEXT,          -- wall clock of offset 0
  status TEXT NOT NULL,               -- recording | processing | ready | failed
  error TEXT,
  report_json TEXT,                   -- the finished report
  created_at TEXT NOT NULL
) STRICT;

CREATE TABLE lecture_topics (
  lecture_id TEXT NOT NULL, idx INTEGER NOT NULL,
  name TEXT NOT NULL, planned_minutes INTEGER NOT NULL,
  PRIMARY KEY (lecture_id, idx)
) STRICT;

CREATE TABLE lecture_chunks (
  lecture_id TEXT NOT NULL, seq INTEGER NOT NULL,
  offset_ms INTEGER NOT NULL, duration_ms INTEGER NOT NULL,
  status TEXT NOT NULL,               -- queued | done | failed
  error TEXT,
  PRIMARY KEY (lecture_id, seq)
) STRICT;

CREATE TABLE lecture_segments (
  lecture_id TEXT NOT NULL, id INTEGER NOT NULL,   -- id = evidence reference
  start_ms INTEGER NOT NULL, end_ms INTEGER NOT NULL,  -- absolute, from offset 0
  text TEXT NOT NULL, language TEXT NOT NULL,
  loudness_db REAL NOT NULL,
  PRIMARY KEY (lecture_id, id)
) STRICT;
```

Migration: `open_db` sees user_version 1, applies the v2 statements, then sets the version to 2. There's no raw audio in the database, ever.

**v4 (feat/observe-analysis, `schema_v4.sql`):** `lectures` gains `purpose TEXT NOT NULL DEFAULT 'classroom'` and `expectations TEXT NOT NULL DEFAULT ''`. Lectures created before v4 get those defaults. `purpose` has no CHECK constraint: SQLite cannot change a CHECK without rebuilding the table, and `caregiving` is meant to come later. The API refuses any other value instead. (v3 is `turns.input`, text input.)

## 6. API (all require the session cookie; every lecture route checks owner_email)

| method | path | body / result |
|---|---|---|
| POST | `/api/lectures` | `{title, subject, purpose, audience, expectations, scheduled_start, scheduled_end, topics:[{name, planned_minutes}]}` → `{id}`. `purpose` is `"classroom"` only for now; `expectations` at most 1000 characters; at most 12 topics (both from `[lecture]`) |
| POST | `/api/lectures/{id}/chunks?seq=&offset_ms=&recording_started_at=` | one chunk as the raw request body. Each chunk must be a complete, decodable file (a WAV, or a whole webm with its header) → 202 `{seq, duplicate}` |
| POST | `/api/lectures/{id}/upload?recording_started_at=` | the whole recording as the raw request body (not multipart) → 202 `{chunks, duration_ms}`, split server-side |
| POST | `/api/lectures/{id}/finish` | → 202, analysis starts once every chunk is done or failed |
| GET | `/api/lectures` | the owner's lectures: id, title, status, date |
| GET | `/api/lectures/{id}` | status, plan, report_json, chunk progress |
| GET | `/api/lectures/{id}/transcript` | segments for the transcript view |
| DELETE | `/api/lectures/{id}` | removes rows and any leftover audio |

Errors use the existing error shape. New codes: `LECTURE_NOT_FOUND` (also used for someone else's lecture, to avoid leaking that it exists), `LECTURE_BAD_AUDIO`, `LECTURE_TOO_LONG`, `LECTURE_NOT_READY`, and two that were added while building: `LECTURE_BAD_PLAN` (the scheduled end is not after the start) and `LECTURE_CONFLICT` (the lecture is not `recording` any more, or audio was already uploaded). The sign-in codes `AUTH_REQUIRED` and `AUTH_BAD_ORIGIN` also apply. A body that fails field validation gets FastAPI's own 422 `{detail: [...]}`.

Why a raw body and not multipart: the server writes the body to disk piece by piece (64 KB at a time) and refuses it past the size limit, so a 200 MB upload never sits in memory. Why complete-file chunks: the server decodes every chunk on its own, and MediaRecorder's timeslice blobs after the first have no header, so they cannot be decoded alone.

## 7. Processing rules

**Chunks:** an upload is cut at pauses (built in feat/lecture-quality). Once 45 s of audio are waiting, Silero VAD (the live model, run offline by `vad.speech_probabilities`) searches from 30 s (`chunk_seconds`) to 45 s (`max_chunk_seconds`) for the first stretch of at least `split_min_pause_ms` (500) without speech, and cuts in its middle; with no pause, it cuts hard at 45 s. 500 ms, not 300: on the synthetic lecture a comma pause is 352 to 384 ms and a sentence end 800 to 1,000 ms. Chunks recorded in the browser (`/chunks`) are kept as sent. Each chunk is decoded to 16 kHz mono, transcribed with `transcribe_segments` (faster-whisper picks English or Hindi per chunk when `[lecture].pick_language` is on, the default, whatever the live setting; Groq always sends one forced request), its segment times shifted by `offset_ms`, given a loudness value, and stored. Then the chunk's audio file is deleted (`keep_audio = false`).

**Queue:** one worker, at most `max_concurrent_chunks = 1` (the GPU is shared with the live agent), run through `asyncio.to_thread`, so the event loop is never blocked. A failed chunk is retried once, then marked failed. The report then shows the gap explicitly ("12:30–13:00 not transcribed").

**Analysis (after finish and all chunks settled), three stages (feat/observe-analysis):**

Why three: one request that labels, judges and writes notes at once would have to do everything in one pass over the transcript, and a single bad reply would lose the whole report. Instead the model first finds the **structure** (stage 1), code measures the **facts** from it, the model **judges each topic** on its own (stage 2), and a last request writes **notes** from the checked results (stage 3). Each step's input is the previous step's checked output.

1. **Stage 1, structure (LLM).** One request over the whole transcript when its estimated size (characters / 4) is under `stage1_max_tokens` (30,000: about two hours of English; the reason is in `config.toml`). Over that, it falls back to the overlapping windows: `window_minutes` (10) windows, each repeating the previous window's last `window_overlap_minutes` (2), one request each; a later label replaces an earlier one, and a question found by two windows is kept once (the later finding). Output (JSON, `prompts.Structure`): a `topic_idx` for every segment (-1 off topic), Q&A pairs `{question_segment_ids, answer_segment_ids, outcome: answered|deferred|no_answer, topic_idx}`, and which carried-over open items were addressed. No opinions. Code maps the outcome to the report's factual words: `answer_found`, `deferred`, `no_answer_found`. If stage 1 fails twice, stages 2 and 3 are skipped (they judge the structure it finds) and only the code-only facts are reported.
2. **Facts (code, never the LLM).** Timing and late start; dead time (gaps over `dead_time_s`, 60); the **timeline**: speech blocks and pauses in order, a pause being a gap of at least `pause_s` (20), a block splitting at a pause or a change of topic; minutes per topic = the sum of its segments' durations; its share of the session; coverage status (`found` at >= `coverage_ratio` × planned, 0.6; `not_found_in_recording` below `missed_ratio` × planned, 0.25; else `partly_found`). The words say what the recording shows, never a verdict on the teacher. Off-topic minutes. Open items (deferred questions, carried to the next lecture of the same owner, subject and audience).
3. **Stage 2, judge each topic (LLM, one request per topic that has segments).** Input: purpose, audience, expectations, the topic's name, planned and actual minutes, **only that topic's segments** (its labelled segments plus the segments of its Q&A pairs), and its Q&A pairs. Output (`judge.TopicJudgement`): difficulty for this audience, suggested minutes, depth 1-5 with a reason, covered points with segment ids, missing points (suggestions, no ids), a verdict per question (`correct|partly_correct|incorrect|deferred|not_answered`, an explanation, what a complete answer includes), and 2-3 tips. The **time mismatch is computed in code** (`judge.mismatch`): `too_short` when actual < (1 - `mismatch_ratio`) × suggested, `too_long` when > (1 + ratio) × suggested, `mismatch_ratio` 0.5. A topic with no segments gets no request and is reported as not found in the recording. Each request is independent: one that fails after its retry makes only that topic "assessment unavailable".
4. **Stage 3, notes (LLM, one request).** Input: the structured results of stages 1, 2 and the facts, as JSON, **never the transcript**. Output (`notes.Notes`): key points per topic citing segment ids, 2-3 strengths and the top 3 improvements. Nothing about the answers: the notes' **Q&A list is built in code** (`notes.qa_list`), each question with its words and the teacher's answer copied from our transcript (the answer cut at a word before `answer_excerpt_chars`, 300, with "..."), and stage 2's verdict. Code also adds the topics not found (from the facts). If stage 3 fails, only the key points and the overall section are missing.
5. **Evidence check (code, in every stage).** A label or pair citing a segment outside its request, a covered point citing a segment outside its topic's request, a verdict on a question stage 1 never found, a key point citing a segment that does not exist: each is dropped and counted (`dropped_findings`). Quotes shown in the UI come from the segments, never from the LLM's text.
6. **Budget and pacing.** At most 2 + (topics with segments) requests per lecture when stage 1 is one request, plus at most one retry each (an invalid reply is retried with the error; a failed request is sent again). Requests run one at a time, and every analysis request in the process starts at least `analysis_min_interval_s` (6 s) after the previous one, like the Groq lecture pacing. The count is logged and stored in the report (`llm_calls`).

**Raised voice (code):** loudness_db is RMS in dBFS per segment. A segment is flagged when it's more than `loud_db_over_median` (default 12 dB) above the lecture's median. It's labelled "raised voice", never "angry".

**Evaluation:** `backend/scripts/lecture_eval.py` runs a recording through the real pipeline on a throwaway database and scores the report against a hand-written truth file (`docs/findings/lecture-mode/truth_example.txt`): minutes per topic within 20% or 2 min, no taught topic marked not found, 80% of questions found within 30 s, every deferral found, no finding without evidence.

**LLM provider for analysis:** configurable `[lecture].analysis_provider`, Gemini by default: its free tier allows far more tokens a minute than Groq's (learning doc 27). Every reply is JSON-schema validated (pydantic), with one retry, then the step fails with a clear error in `report.errors`.

**Evaluation (feat/observe-analysis):** the scorecard adds two checks: every AI claim that cites segment ids cites ids in the transcript, and every deferred question's stage 2 verdict is `deferred`. A truth file may give `audience:` and `expectations:`.

## 8. Config (`[lecture]`)

```toml
[lecture]
enabled = true
chunk_seconds = 30
max_chunk_seconds = 45
split_min_pause_ms = 500
pick_language = true
groq_max_requests_per_process = 2000
groq_min_interval_s = 6.0
max_lecture_minutes = 150
max_upload_mb = 200
keep_audio = false
max_concurrent_chunks = 1
retry_delay_s = 10.0           # pause before a failed chunk's one retry (Groq 429s)
dead_time_s = 60
loud_db_over_median = 12
coverage_ratio = 0.6
missed_ratio = 0.25            # below this share of the plan: not_found_in_recording; between: partly_found
window_minutes = 10
window_overlap_minutes = 2
analysis_provider = "gemini"   # its free tier allows far more tokens per minute than Groq's
analysis_timeout_s = 60.0
analysis_min_interval_s = 6.0  # analysis requests start at least this far apart, process-wide
max_topics = 12
max_expectations_chars = 1000
pause_s = 20                   # a gap this long is a pause in the timeline
stage1_max_tokens = 30000      # whole transcript in one stage 1 request below this (chars / 4)
mismatch_ratio = 0.5           # time mismatch when actual is off the suggestion by more than this share
answer_excerpt_chars = 300     # the notes' Q&A list cuts the teacher's answer here, at a word, with "..."
audio_dir = "data/lectures"    # chunk audio waiting to be transcribed (gitignored)
```

## 9. Report JSON (what the UI renders)

Report **version 2** (LECTURE API v0.3, feat/observe-analysis). `docs/contracts.md` section 5 is the source of truth for every field; the shape in short:

```json
{
  "version": 2,
  "note": "only speech the microphone picked up clearly is analysed",
  "measured": {"timing": {}, "timeline": [], "pauses": {}, "topics": [], "coverage": {},
               "off_topic_minutes": 0.4, "questions": [], "open_items": [],
               "raised_voice": [], "gaps_not_transcribed": []},
  "ai_assessment": {"topics": [], "not_found_in_recording": [], "assessment_unavailable": [],
                    "qa_verdicts": [], "overall": {}},
  "notes": {"key_points": [], "topics_not_found": [], "qa": []},
  "llm_calls": 5,
  "dropped_findings": 0,
  "errors": {}
}
```

`measured` is what code computed. `ai_assessment` and the notes' key points are the model's opinions: every object the model wrote carries `"ai_generated": true`, and the UI must show them as AI assessment, apart from the measured facts. The notes' Q&A entries carry `"ai_generated": false`: the question and the teacher's answer are the transcript's words. Question `asked_by` (a guess in report v1) is gone: stage 1 asks for no opinions, and who asked is one. The real synthetic run's full report: `docs/findings/lecture-mode/report_v2_20261205.json`.

## 10. Frontend (`/lecture`, signed-in only)

1. **List:** your lectures with title, date and a status chip (waiting for audio, processing, ready, failed). A click opens the lecture; Delete asks first.
2. **Setup:** title, subject, audience, scheduled start and end, a topics list (name plus planned minutes, rows added and removed), and a required checkbox saying the class has been told the lecture is recorded and analysed. Checked in the browser first (`lectureForm.js`); each problem shows next to its field.
3. **Audio, two ways:** **Upload a recording** (mp3, wav, m4a, webm; one request with a progress bar, then finish is called) or **Record in the browser**: a big timer, "Chunks sent x / y", "End lecture" (sends what is left, then calls finish), a retry queue kept in memory if the network drops, and a warning before the tab is closed.
4. **Processing:** the page asks `GET /api/lectures/{id}` every 3 seconds until the status is ready or failed; failed shows the error text.
5. **Report:**
   - a header: on time or late by n minutes, actual against scheduled length, coverage as "3 / 5 topics found", and the report's `note` (LECTURE API v0.2; the page has not moved to v0.3's report v2 yet)
   - per-topic bars, planned vs actual, with the v0.2 status words (found, partly found, not found in the recording)
   - topics not found in the recording
   - questions with outcome chips (answer found, deferred, no answer found)
   - open items
   - silences (dead time) and louder moments (loudness only, never an emotion)
   - notes when parts were not transcribed or findings were dropped, and the error text of any section the server could not build
   - every item clickable, scrolling the transcript to that segment and highlighting it. "Asked by" is always shown as a guess
6. **Transcript view:** segments with timestamps, highlighted when you jump to them.

Mic capture: every 30 s (`LECTURE_CHUNK_MS` in `frontend/src/config.js`) a new MediaRecorder is started on the same stream and the old one is stopped, so each chunk is a complete file and no speech falls in the gap. Each chunk is POSTed with its seq and offset_ms. A post that fails stays in the queue and is tried again every 5 s; "End lecture" tries up to 6 passes before it reports the chunks that could not be sent. The server ignores a seq it already has, so a repeat is safe. The routes are reached through the Vite proxy (`/api`, like `/auth` and `/ws`) and the backend's SPA fallback never answers `/api` paths.

## 11. Failure handling

| failure | behaviour |
|---|---|
| a chunk upload fails in the browser | stays in the in-memory queue and is sent again (every 5 s while recording, and at End lecture); the server is idempotent per (lecture, seq). A chunk the server refuses with a 4xx is dropped and counted. Closing the tab loses what is still waiting, hence the warning |
| a chunk fails to transcribe | retry once, then marked failed; the report shows the gap |
| LLM returns invalid JSON | one retry, then that step fails, and the report says which section is missing |
| the backend restarts mid-lecture | queued chunks are re-queued at startup from `lecture_chunks` where status = queued |
| over the length or size limit | `LECTURE_TOO_LONG` before any processing |
| someone else's lecture id | `LECTURE_NOT_FOUND` (no existence leak) |

## 12. Privacy (non-negotiable)

- The UI shows a recording notice. The setup form has a required checkbox: "the class has been told this lecture is recorded and analysed".
- Raw audio is deleted after transcription by default. The transcript and report are kept until the owner deletes the lecture.
- No per-student profiles. Students are never named or identified.
- Delete removes everything for that lecture.

## 13. Tests

- fake recognizer returning fixed segments; scripted LLM returning fixed JSON
- schema migration v1 → v2 on a temp db
- owner-only access: another user gets LECTURE_NOT_FOUND
- chunk offsets add up correctly; idempotent re-upload of the same seq
- minutes and coverage maths, done in code
- evidence check drops a finding with a bad segment id
- stage 1 one request or the windows, chosen by size; a failed stage 2 topic costs only that topic; a failed request retried once; the time mismatch computed in code; stage 3 never shown the transcript; every model object tagged `ai_generated`; pacing; purpose and limits validated; migration v3 → v4 (`tests/test_lecture_observe.py`)
- loudness flag fires at the threshold, not below it
- the dead-time detector
- audio decode of webm and wav fixtures
- restart re-queues queued chunks
- one slow, real end-to-end test on a short fixture, marked slow

## 14. Build order (fastest path to a real report)

1. **Backend core with file upload:** schema, API, decode and split, transcribe_segments, analysis, report JSON. Test immediately with any real lecture recording.
2. **Frontend** (done, `feat/lecture-mode-ui`): setup, upload, live recording in the browser, the report page, the transcript view.
3. **Restart recovery** of queued chunks (done on the backend).
4. **Open items** across lectures, plus polish.
5. **Later:** diarization (teacher vs student), sharing with management, emotion (only after an evaluation on Hindi speech).

## 15. Feature 2: sign input (text in, the live agent answers)

Someone who cannot or does not want to speak types a message, or signs it to a recogniser on their own device that turns it into text. The text goes to the **live** voice agent, not to lecture mode: it is answered out loud like a spoken turn. Built in feat/lecture-quality as SHARED PROTOCOL v0.13 (`docs/contracts.md` section 2.10); the browser input is not built yet.

- **Message:** `{"type": "user.text", "text": "..."}` on the existing `/ws/session` socket, in a `vad` or `ptt` session.
- **Server:** `gateway.py` checks the shape; `TurnPipeline.on_user_text` (`turns.py`) treats the trimmed text as the finished transcript of a new turn, skipping VAD, endpointing and ASR, and hands it to the same reply path (`reply.py`). So it gets everything a spoken turn gets: the input guardrail, the spend cap, the reply language, history, and a `turns` row, marked `input = 'text'` (schema v3).
- **Barge-in:** sent while the agent is thinking or speaking, it interrupts the reply exactly like speech (`audio.flush`, `cancelling`, a new turn).
- **Refused with `BAD_MESSAGE`:** empty text; over `[gateway] max_user_text_chars` (500); within `min_text_interval_ms` (1000) of the session's last accepted one, because every message is a paid model request and typing has no natural pace; and while the user is speaking (`listening`), because closing a half-spoken turn from outside would mean forcing the endpointer shut.
- **Not in scope:** recognising sign language itself. The server only receives text; the signing-to-text step runs on the user's side.
