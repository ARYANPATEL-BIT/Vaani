# Lecture mode: low-level design (v1)

> Status: built. Backend: `feat/lecture-mode-core`. Frontend: `feat/lecture-mode-ui`. This document describes what was built; where the first plan differed, the text below is the built version. The API itself is specified in `docs/contracts.md` section 5.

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
                                                   1 timing + dead time   (code)
                                                   2 topic labelling      (LLM, per window)
                                                   3 minutes + coverage   (code)
                                                   4 questions + answers  (LLM, per window)
                                                   5 open items           (code + prior lectures)
                                                   6 evidence check       (code)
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
| `backend/vaani/lectures/analyze.py` | the 6 analysis steps, report building, the evidence check |
| `backend/vaani/lectures/prompts.py` | the two LLM prompts and their JSON schemas |
| `backend/vaani/lectures/metrics.py` | the report's numbers, all computed in code: timing, topic minutes and status, coverage, dead time, raised voice |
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

## 6. API (all require the session cookie; every lecture route checks owner_email)

| method | path | body / result |
|---|---|---|
| POST | `/api/lectures` | `{title, subject, audience, scheduled_start, scheduled_end, topics:[{name, planned_minutes}]}` → `{id}` |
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

**Analysis (after finish and all chunks settled):**

1. **Timing (code):** actual start = `recording_started_at` + the first segment with speech. Late start = actual − scheduled. Dead time = gaps between segments longer than `dead_time_s` (default 60).
2. **Topic labelling (LLM, per window):** the transcript is split into `window_minutes` windows (default 10) so each call stays under free-tier token limits. Each window also repeats the segments of the previous window's last `window_overlap_minutes` (2), so a question at the end of one window and its answer at the start of the next are seen in one request. A segment labelled by two windows keeps the later label. Input: the planned topics plus the segments with their ids. Output JSON: `[{segment_id, topic_idx or -1 for off-topic}]`.
3. **Minutes and coverage (code, never the LLM):** minutes per topic = the sum of its segments' durations. A topic is `found` if actual >= `coverage_ratio` × planned (default 0.6), `not_found_in_recording` below `missed_ratio` × planned (0.25), else `partly_found`. The words say what the recording shows, never a verdict on the teacher: a topic taught where the microphone heard nothing clearly is "not found in the recording", not "missed".
4. **Questions (LLM, per window):** output `[{question_segment_ids, asked_by: "student"|"teacher"|"unknown", answer_segment_ids, outcome: "answered"|"deferred"|"not_answered"}]` (no quote: quotes come from our transcript). Since there's no diarization in v1, `asked_by` is the LLM's guess and is labelled as a guess in the UI. Code maps the model's outcome to the report's factual words: `answer_found`, `deferred`, `no_answer_found`. A question found by two overlapping windows (they share a question segment id) is kept once: the later window's finding, which heard what was said after it.
5. **Open items (code):** deferred questions are stored in the report. When a new lecture is created for the same owner, subject and audience, earlier open items are shown on its report as "carried over". The topic step marks an item closed if a later lecture covers it (v1: the LLM is shown carried-over items in step 4 and returns which were addressed).
6. **Evidence check (code):** every finding must reference segment ids that exist in this lecture. Invalid or missing ids mean the finding is dropped, and the drop count is logged. Quotes shown in the UI come from the segments, never from the LLM's text.

**Raised voice (code):** loudness_db is RMS in dBFS per segment. A segment is flagged when it's more than `loud_db_over_median` (default 12 dB) above the lecture's median. It's labelled "raised voice", never "angry".

**Evaluation:** `backend/scripts/lecture_eval.py` runs a recording through the real pipeline on a throwaway database and scores the report against a hand-written truth file (`docs/findings/lecture-mode/truth_example.txt`): minutes per topic within 20% or 2 min, no taught topic marked not found, 80% of questions found within 30 s, every deferral found, no finding without evidence.

**LLM provider for analysis:** configurable `[lecture].analysis_provider`. The default should be whichever free tier allows the larger tokens-per-minute budget (verify the Groq and Gemini free-tier limits before choosing). The output must be JSON-schema validated, with one retry on invalid JSON, then fail the step with a clear error.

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
audio_dir = "data/lectures"    # chunk audio waiting to be transcribed (gitignored)
```

## 9. Report JSON (what the UI renders)

As built (LECTURE API v0.2; `docs/contracts.md` section 5 is the source of truth):

```json
{
  "note": "only speech the microphone picked up clearly is analysed",
  "timing": {"scheduled_start": "...", "actual_start": "...", "late_minutes": 12,
             "scheduled_minutes": 60, "actual_minutes": 48, "dead_time": [{"start_ms":0,"end_ms":0}]},
  "topics": [{"idx":0,"name":"Integration by parts","planned_minutes":30,"actual_minutes":9.5,
              "status":"partly_found","segment_ids":[...]}],
  "coverage": {"found":3,"total":5,"not_found":["..."]},
  "off_topic_minutes": 6.0,
  "questions": [{"outcome":"deferred","asked_by":"student","asked_by_is_guess":true,
                 "question_segment_ids":[41],"answer_segment_ids":[42],"at_ms":1934000}],
  "open_items": [{"from_lecture_id":"...","question_segment_ids":[...],"status":"open"}],
  "raised_voice": [{"segment_id":88,"at_ms":2711000,"db_over_median":14.2}],
  "gaps_not_transcribed": [{"start_ms":0,"end_ms":0}],
  "dropped_findings": 2,
  "errors": {}
}
```

Topic `status`: `found` | `partly_found` | `not_found_in_recording`. Question `outcome`: `answer_found` | `deferred` | `no_answer_found`. Questions are in time order, one per question.

## 10. Frontend (`/lecture`, signed-in only)

1. **List:** your lectures with title, date and a status chip (waiting for audio, processing, ready, failed). A click opens the lecture; Delete asks first.
2. **Setup:** title, subject, audience, scheduled start and end, a topics list (name plus planned minutes, rows added and removed), and a required checkbox saying the class has been told the lecture is recorded and analysed. Checked in the browser first (`lectureForm.js`); each problem shows next to its field.
3. **Audio, two ways:** **Upload a recording** (mp3, wav, m4a, webm; one request with a progress bar, then finish is called) or **Record in the browser**: a big timer, "Chunks sent x / y", "End lecture" (sends what is left, then calls finish), a retry queue kept in memory if the network drops, and a warning before the tab is closed.
4. **Processing:** the page asks `GET /api/lectures/{id}` every 3 seconds until the status is ready or failed; failed shows the error text.
5. **Report:**
   - a header: on time or late by n minutes, actual against scheduled length, coverage as "3 / 5 topics found", and the report's `note` (LECTURE API v0.2)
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
