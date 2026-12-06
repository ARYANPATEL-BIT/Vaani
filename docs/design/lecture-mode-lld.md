# Lecture mode (Vaani Observe): low-level design (v3)

> Status: built. Backend: `feat/lecture-mode-core`, `feat/lecture-quality`, the three-stage analysis `feat/observe-analysis`, and the final shape `feat/observe-ui` (topics without planned minutes, discovered topics, concepts per topic, report v3, `summary.md`, the report page rebuilt around it). Frontend: `feat/lecture-mode-ui`, then `feat/observe-ui`. This document describes what was built; where the first plan differed, the text below is the built version. The API itself is specified in `docs/contracts.md` section 5.
>
> **Names.** The product is **Vaani Observe** in docs and anything a user reads. The code keeps its names: the `vaani/lectures/` package, `/api/lectures`, the `lecture_*` tables and `[lecture]` settings.

Vaani gets a third mode next to hands-free and push-to-talk: **listen**. The agent never speaks. It records a lecture, transcribes it with timestamps, compares it against what was planned for that class, and produces an evidence-backed report.

## 1. Goals and non-goals

**v1 goals**
- Record a lecture in the browser, or upload an existing recording.
- Timestamped transcript of the whole lecture (Hindi, English, Hinglish).
- Report against the lecture plan:
  - scheduled vs actual start and end
  - minutes per topic, and its share of the session (feat/observe-ui: a plan names topics and an optional "today's scope", never planned minutes)
  - topics taught that were not in the plan, and planned topics not found in the recording
  - per topic, the concepts this audience needed: covered, not covered, or planned for a later session (AI assessment, evidence-checked)
  - questions asked and how each was handled: answered, deferred ("I'll tell you tomorrow"), not answered
  - open items: deferred questions, carried to the next lecture of the same class
  - pauses: every silence of 20 s or more, with its start, end and length (one rule; feat/notes-history)
  - study notes per topic, written from that topic's lines only, and what was not taught (feat/notes-history)
  - raised-voice moments: a loudness signal only, never labelled as emotion
  - delivery (measured, feat/observe-trust): pace overall and per topic, loudness, pitch variability, monotone and low-energy stretches, from numbers taken per segment at transcription; factual sentences, never emotion words
  - the AI text in English or Hindi, the lecture's "Report language" (feat/observe-trust)
- **Every finding links to its timestamp and the exact transcript lines (evidence).** A finding without valid evidence is dropped, never shown.
- Raw audio is deleted after transcription by default.

**Not in v1:** speaker diarization (separating teacher and student voices), emotion or tone recognition, sharing with management or roles, live captions, multi-mic. Text input is Feature 2 (section 15): text the user types, answered by the live agent.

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
                                                   sections               (code: class summary, feedback)
                                                   evidence check         (code, every stage)
  report ──── GET /api/lectures/{id} <─────────── report_json (report v3)
  download ── GET /api/lectures/{id}/summary.md <─ lectures/summary.py (Markdown, built in code)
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
| `backend/vaani/lectures/analyze.py` | runs the three stages and the facts in order, builds report v3 |
| `backend/vaani/lectures/model.py` | one analysis request: one retry, process-wide pacing, the per-lecture request count (feat/observe-analysis) |
| `backend/vaani/lectures/prompts.py` | stage 1's prompt and JSON schema, and the helpers every prompt shares |
| `backend/vaani/lectures/structure.py` | stage 1: one request or the windows, by size; merging; discovered topics (one number across windows, the minimum-minutes rule); its evidence check |
| `backend/vaani/lectures/judge.py` | stage 2: one request per topic, its schema and prompt, the concept check and `needs_more_time` in code, its evidence check |
| `backend/vaani/lectures/study_notes.py` | study notes: one request per topic with segments, only its own lines; the evidence check on sections; "not taught" built from stage 2 (feat/notes-history) |
| `backend/vaani/lectures/notes.py` | stage 3: one request on the structured results (strengths, top improvements), its schema and prompt |
| `backend/vaani/history.py` | the history page's API, `/api/history` (contracts section 6): my conversations and lectures, one conversation, delete (feat/notes-history) |
| `backend/vaani/lectures/sections.py` | report v3's `class_summary` and `educator_feedback`, arranged in code; the Q&A list copied from the transcript (feat/observe-ui) |
| `backend/vaani/lectures/summary.py` | the report as Markdown for `GET .../summary.md`, built in code (feat/observe-ui) |
| `backend/vaani/lectures/metrics.py` | the report's numbers, all computed in code: timing, timeline and pauses, topic minutes and share, topics not found, the pause list, raised voice |
| `frontend/src/lecture/LecturePage.jsx` | the one route; the query string picks the screen (list, `?new=1`, `?id=`) |
| `frontend/src/lecture/LectureList.jsx`, `LectureForm.jsx`, `LectureDetail.jsx` | list with delete, the plan form, one lecture by status (audio, polling, report) |
| `frontend/src/lecture/UploadPanel.jsx`, `RecorderPanel.jsx`, `useLectureRecorder.js` | upload with progress; browser recording |
| `frontend/src/lecture/ReportScreen.jsx`, `ReportTopics.jsx`, `ReportSummary.jsx`, `ReportFeedback.jsx`, `TranscriptView.jsx` | the report (measured, class summary, feedback for the educator, downloads) and the transcript, with click-to-highlight |
| `frontend/src/lecture/ReportNotes.jsx` | the study notes per topic and "Not taught in this lecture" (feat/notes-history) |
| `frontend/src/history/` (`HistoryPage.jsx`, `HistoryLists.jsx`, `ConversationView.jsx`, `historyView.js`, `historyApi.js`) | `/history`: Conversations and Lectures tabs, a conversation as a chat, a lecture's report (feat/notes-history) |
| `frontend/src/lecture/PrintReport.jsx`, `lecturePrint.css` | `/observe?id=&print=1`: the report as a plain document for "Download (PDF)" (feat/observe-ui) |
| `frontend/src/lecture/lectureApi.js`, `lectureForm.js`, `chunkQueue.js`, `reportView.js`, `timeFormat.js` | plain JS: the calls, form checks, retry queue, report-to-view mapping, time text. Tested by `lecture.test.js` and `lectureReport.test.js` (report v3 view, concept chips, the needs-more-time rule, tape strip) |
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

**v7 (feat/observe-trust, `schema_v7.sql`):** `lecture_segments` gains `wpm`, `loudness_sd_db` and `pitch_sd_st` (REAL, NULL for older segments: their audio is gone), measured in `delivery.segment_features` while each chunk is transcribed; `lectures` gains `report_language TEXT NOT NULL DEFAULT 'en'`.

**v6 (feat/notes-history, `schema_v6.sql`):** `sessions` gains `owner_email TEXT` (NULL for every older session, which the history page never lists) and the index `sessions_by_owner (owner_email, started_at)`. The gateway writes it at session start from the cookie the handshake already checked (`auth.owner_of`; `local` with sign-in off). No turns column was needed: `turns.user_text` and `turns.reply_generated` already hold both sides of every turn.

**v5 (feat/observe-ui, `schema_v5.sql`):** `lecture_topics` gains `scope_note TEXT NOT NULL DEFAULT ''` and loses `planned_minutes` (`ALTER TABLE ... DROP COLUMN`, SQLite 3.35 or newer). Topics created before v5 get `''`. Stored reports are JSON and are not rewritten. Discovered topics are not stored as rows: they exist only in the report.

**v4 (feat/observe-analysis, `schema_v4.sql`):** `lectures` gains `purpose TEXT NOT NULL DEFAULT 'classroom'` and `expectations TEXT NOT NULL DEFAULT ''`. Lectures created before v4 get those defaults. `purpose` has no CHECK constraint: SQLite cannot change a CHECK without rebuilding the table, and `caregiving` is meant to come later. The API refuses any other value instead. (v3 is `turns.input`, text input.)

## 6. API (all require the session cookie; every lecture route checks owner_email)

| method | path | body / result |
|---|---|---|
| POST | `/api/lectures` | `{title, subject, purpose, audience, expectations, scheduled_start, scheduled_end, topics:[{name, scope_note}]}` → `{id}`. `purpose` is `"classroom"` only for now; `expectations` optional (empty: inferred, section 7), at most 1000 characters; at most 12 topics; `scope_note` optional, at most 300 characters (all from `[lecture]`) |
| POST | `/api/lectures/{id}/chunks?seq=&offset_ms=&recording_started_at=` | one chunk as the raw request body. Each chunk must be a complete, decodable file (a WAV, or a whole webm with its header) → 202 `{seq, duplicate}` |
| POST | `/api/lectures/{id}/upload?recording_started_at=` | the whole recording as the raw request body (not multipart) → 202 `{chunks, duration_ms}`, split server-side |
| POST | `/api/lectures/{id}/finish` | → 202, analysis starts once every chunk is done or failed |
| GET | `/api/lectures` | the owner's lectures: id, title, status, date |
| GET | `/api/lectures/{id}` | status, plan, report_json, chunk progress |
| GET | `/api/lectures/{id}/transcript` | segments for the transcript view |
| GET | `/api/lectures/{id}/summary.md` | the report v3 as a Markdown download, built in code; 409 `LECTURE_NOT_READY` before the report or for an older report |
| DELETE | `/api/lectures/{id}` | removes rows and any leftover audio |

Errors use the existing error shape. New codes: `LECTURE_NOT_FOUND` (also used for someone else's lecture, to avoid leaking that it exists), `LECTURE_BAD_AUDIO`, `LECTURE_TOO_LONG`, `LECTURE_NOT_READY`, and two that were added while building: `LECTURE_BAD_PLAN` (the scheduled end is not after the start) and `LECTURE_CONFLICT` (the lecture is not `recording` any more, or audio was already uploaded). The sign-in codes `AUTH_REQUIRED` and `AUTH_BAD_ORIGIN` also apply. A body that fails field validation gets FastAPI's own 422 `{detail: [...]}`.

Why a raw body and not multipart: the server writes the body to disk piece by piece (64 KB at a time) and refuses it past the size limit, so a 200 MB upload never sits in memory. Why complete-file chunks: the server decodes every chunk on its own, and MediaRecorder's timeslice blobs after the first have no header, so they cannot be decoded alone.

## 7. Processing rules

**Chunks:** an upload is cut at pauses (built in feat/lecture-quality). Once 45 s of audio are waiting, Silero VAD (the live model, run offline by `vad.speech_probabilities`) searches from 30 s (`chunk_seconds`) to 45 s (`max_chunk_seconds`) for the first stretch of at least `split_min_pause_ms` (500) without speech, and cuts in its middle; with no pause, it cuts hard at 45 s. 500 ms, not 300: on the synthetic lecture a comma pause is 352 to 384 ms and a sentence end 800 to 1,000 ms. Chunks recorded in the browser (`/chunks`) are kept as sent. Each chunk is decoded to 16 kHz mono, transcribed with `transcribe_segments` (faster-whisper picks English or Hindi per chunk when `[lecture].pick_language` is on, the default, whatever the live setting; Groq always sends one forced request), its segment times shifted by `offset_ms`, given a loudness value, and stored. Then the chunk's audio file is deleted (`keep_audio = false`).

**Queue:** one worker, at most `max_concurrent_chunks = 1` (the GPU is shared with the live agent), run through `asyncio.to_thread`, so the event loop is never blocked. A failed chunk is retried once, then marked failed. The report then shows the gap explicitly ("12:30–13:00 not transcribed").

**Analysis (after finish and all chunks settled), three stages (feat/observe-analysis):**

Why three: one request that labels, judges and writes notes at once would have to do everything in one pass over the transcript, and a single bad reply would lose the whole report. Instead the model first finds the **structure** (stage 1), code measures the **facts** from it, the model **judges each topic** on its own (stage 2), and a last request writes **notes** from the checked results (stage 3). Each step's input is the previous step's checked output.

1. **Stage 1, structure (LLM).** One request over the whole transcript when its estimated size (characters / 4) is under `stage1_max_tokens` (30,000: about two hours of English; the reason is in `config.toml`). Over that, it falls back to the overlapping windows: `window_minutes` (10) windows, each repeating the previous window's last `window_overlap_minutes` (2), one request each; a later label replaces an earlier one, and a question found by two windows is kept once (the later finding). Output (JSON, `prompts.Structure`): `new_topics` (subject matter taught that no planned topic covers), a `topic_idx` for every segment (a planned topic, then planned count + position in `new_topics`, or -1 off topic), Q&A pairs `{question_segment_ids, answer_segment_ids, outcome: answered|deferred|no_answer, topic_idx}`, and which carried-over open items were addressed. The prompt shows each planned topic with its scope note. No opinions. Code gives every new topic one number for the whole lecture (a name already found, or a planned topic's name, case ignored, keeps its number) and keeps a discovered topic only with at least `discovered_min_minutes` (1.0) of speech; a shorter one goes back to -1, with its questions. Code maps the outcome to the report's factual words: `answer_found`, `deferred`, `no_answer_found`. If stage 1 fails twice, stages 2 and 3 are skipped (they judge the structure it finds) and only the code-only facts are reported.
2. **Facts (code, never the LLM).** Timing and late start; the **pauses**, ONE rule (feat/notes-history folded the old 60 s `dead_time_s` into it): every gap of at least `pause_s` (20 s) between two segments, each listed with start, end and whole seconds, plus the count and total; the **timeline**: speech blocks and those pauses in order, a block splitting at a pause or a change of topic; minutes per topic (planned and discovered) = the sum of its segments' durations; its share of the session; off-topic minutes; the planned topics **not found** (no segment and no question). No planned-minutes comparison, no status words, no coverage count (feat/observe-ui removed them with the planned minutes). Open items (deferred questions, carried to the next lecture of the same owner, subject and audience).
3. **Expectations (LLM, 0 or 1 request, `expectations.py`).** Typed expectations are used as they are. Left empty, one request after stage 1 infers them from the plan only (title, subject, audience, planned topics and scope notes; never the transcript), cut at a word to `inferred_expectations_max_chars` (600). Every judge, and stage 3, then get that one text, so all topics are judged against one bar. If the request fails twice, the judges are told to infer a sensible bar each and the report's `expectations.text` is null (`errors.expectations`). The report carries `expectations: {text, source: user | ai_inferred, ai_generated}`.
3b. **Stage 2, judge each topic (LLM, one request per topic that has segments, discovered ones included).** Input: purpose, audience, expectations, the topic's name and scope note (or "taught, not in the plan"), the names of the session's other topics (so they are never listed as this topic's concepts), **only that topic's segments** (its labelled segments plus the segments of its Q&A pairs), and its Q&A pairs. Output (`judge.TopicJudgement`): the **concepts** this topic should include for this audience and expectations, each `covered` (with segment ids), `not_covered` or `planned_for_later` (only when the scope note says so); a verdict per question (`correct|partly_correct|incorrect|deferred|not_answered`, an explanation, what a complete answer includes); and 0 to 3 tips. **Code then decides:** a covered concept citing no segment of its request becomes `unverified` (no ids, counted); `planned_for_later` without a scope note becomes `not_covered`; `needs_more_time` is true exactly when a concept is `not_covered`. No depth score, difficulty or suggested minutes. A topic with no segments gets no request. Each request is independent: one that fails after its retry makes only that topic "assessment unavailable".
3c. **Study notes (LLM, one request per topic with labelled segments, `study_notes.py`, feat/notes-history).** Input: the topic's name, its scope note, the audience and **only that topic's labelled segments**. Hard rule in the prompt: write only what the teacher said, in the teacher's order, no extra facts and no corrections; "[unclear in recording]" where the transcript is unclear. Output (`StudyNotes`): sections of a heading, points (explanations, definitions, examples, analogies, formulas, worked steps) and the segment ids they come from. A section citing no segment, or one outside its topic, is dropped and counted. One retry; a topic that fails twice costs only its notes (`notes.unavailable`, `errors["notes.<idx>"]`). **Not taught (code):** stage 2's `not_covered` concepts, each with its `what_it_is` line (stage 2 now writes one per concept; an AI line, so students know what to study), and apart from them the `planned_for_later` ones.
4. **Stage 3, notes (LLM, one request).** Input: the structured results of stages 1, 2 and the facts, as JSON, **never the transcript**. Output (`notes.Notes`): 2-3 strengths and at most 3 top improvements (its key points were replaced by the study notes); the prompt says a concept planned for a later session is the plan, not a gap. Top improvements are cross-topic (feat/observe-trust): the prompt forbids repeating a per-topic tip, and code drops any improvement whose normalised text matches a tip (`notes.drop_repeats`). If stage 3 fails, only the strengths and top improvements are missing.
4b. **Report language (feat/observe-trust).** The lecture's `report_language` (`en` or `hi`) is one sentence at the end of the expectations, stage 2, study-notes and stage 3 prompts (`prompts.language_rule`): write every text value in that language, Hindi in Devanagari, keys and fixed values unchanged. Stage 1 writes no prose. Measured sections and labels are code's and stay English.
5. **Sections (code, `sections.py`).** `class_summary`: per judged topic its concepts and minutes, the topics not found, and the **Q&A list** (`sections.qa_list`): each question with its words and the teacher's answer copied from our transcript (the answer cut at a word before `answer_excerpt_chars`, 300, with "..."), stage 1's outcome and stage 2's verdict. `educator_feedback`: the topics that needed more time with exactly their `not_covered` concepts, the answers judged `partly_correct` or `incorrect` with why and what a complete answer includes, the deferred questions, the tips, and stage 3's strengths and top improvements.
6. **Evidence check (code, in every stage).** A label or pair citing a segment outside its request, a verdict on a question stage 1 never found, a study-notes section citing a segment outside its topic: each is dropped and counted (`dropped_findings`). A covered concept without valid ids is kept as `unverified` and counted (`unverified_concepts`). Quotes shown come from the segments, never from the LLM's text.
7. **Budget and pacing.** At most 3 + 2 x (topics with segments, discovered ones included: stage 2 and the study notes) requests per lecture when stage 1 is one request (one less when expectations were typed), logged with the budget at the end of every analysis, plus at most one retry each (an invalid reply is retried with the error; a failed request is sent again). Requests run one at a time, and every analysis request in the process starts at least `analysis_min_interval_s` (6 s) after the previous one, like the Groq lecture pacing. The count is logged and stored in the report (`llm_calls`).

**Raised voice (code):** loudness_db is RMS in dBFS per segment. A segment is flagged when it's more than `loud_db_over_median` (default 12 dB) above the lecture's median. It's labelled "raised voice", never "angry".

**Delivery (code, feat/observe-trust, `delivery.py`, `pitch.py`):** per segment at transcription: words a minute, the standard deviation of 50 ms frame loudness, and the standard deviation of pitch in semitones from a numpy YIN tracker (60 to 400 Hz, threshold 0.15, a frame every 10 ms, frames under -70 dBFS or 30 dB under the segment's loudest skipped; validation in `docs/findings/lecture-mode/pitch_validation_20261206.txt`). In the report: pace = all words over all speech time; per topic with at least `pace_min_minutes` of speech, "faster/slower than this session's average" past `pace_off_ratio` (25%); monotone = segments in a row under `monotone_max_st` (1.0) semitones for `monotone_min_minutes` (3); low energy = segments in a row `low_energy_db_under_median` (10) dB under the median for `low_energy_min_minutes` (1). Shown under "Delivery (measured)" as factual sentences.

**Evaluation:** `backend/scripts/lecture_eval.py` runs a recording through the real pipeline on a throwaway database and scores the report against a hand-written truth file (`docs/findings/lecture-mode/truth_example.txt`: topics with optional scope notes, minutes as taught, optional "not covered" concepts per topic): minutes per topic within 20% or 2 min, no taught topic listed as not found, `needs_more_time` true exactly for the topics with a "not covered" line, at least one `planned_for_later` concept on every topic with a scope note, 80% of questions found within 30 s, every deferral found, no finding without evidence.

**LLM provider for analysis:** configurable `[lecture].analysis_provider`, Gemini by default: its free tier allows far more tokens a minute than Groq's (learning doc 27). Every reply is JSON-schema validated (pydantic), with one retry, then the step fails with a clear error in `report.errors`.

**Evaluation (feat/observe-analysis, feat/observe-ui):** the scorecard also checks that every AI claim that cites segment ids cites ids in the transcript, and that every deferred question's stage 2 verdict is `deferred`. A truth file may give `audience:`, `expectations:` and `scheduled:` (minutes). The synthetic run with a scope note on the third law: 16 of 16 (`docs/findings/lecture-mode/eval_synthetic_v3_20261205.txt`; the first run, before the judge was told the other topics, is `eval_synthetic_v3_20261205_before_fix.txt`).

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
loud_db_over_median = 12
window_minutes = 10
window_overlap_minutes = 2
analysis_provider = "gemini"   # its free tier allows far more tokens per minute than Groq's
analysis_timeout_s = 60.0
analysis_min_interval_s = 6.0  # analysis requests start at least this far apart, process-wide
max_topics = 12
max_expectations_chars = 1000
max_scope_note_chars = 300     # a topic's optional "today's scope" note
discovered_min_minutes = 1.0   # a topic found outside the plan needs this much speech
pause_s = 20                   # a gap this long is a pause in the timeline
stage1_max_tokens = 30000      # whole transcript in one stage 1 request below this (chars / 4)
answer_excerpt_chars = 300     # the notes' Q&A list cuts the teacher's answer here, at a word, with "..."
audio_dir = "data/lectures"    # chunk audio waiting to be transcribed (gitignored)
```

## 9. Report JSON (what the UI renders)

Report **version 3** (LECTURE API v0.4, feat/observe-ui). `docs/contracts.md` section 5 is the source of truth for every field; the shape in short:

```json
{
  "version": 3,
  "note": "only speech the microphone picked up clearly is analysed",
  "expectations": {"text": "...", "source": "user | ai_inferred", "ai_generated": false},
  "measured": {"timing": {}, "timeline": [], "pauses": {}, "topics": [],
               "off_topic_minutes": 0.4, "questions": [], "open_items": [],
               "raised_voice": [], "gaps_not_transcribed": []},
  "class_summary": {"topics": [], "topics_not_found": [], "assessment_unavailable": [],
                    "qa": []},
  "notes": {"detailed": [], "not_taught": {"not_covered": [], "planned_for_later": []},
            "unavailable": []},
  "educator_feedback": {"needs_more_time": [], "answers_to_improve": [],
                        "deferred_questions": [], "improvement_tips": [], "overall": {}},
  "llm_calls": 5,
  "dropped_findings": 0,
  "unverified_concepts": 0,
  "errors": {}
}
```

`measured` is what code computed. `class_summary` and `educator_feedback` hold the model's opinions, checked and arranged by code: every object the model wrote carries `"ai_generated": true`, and the UI shows them as "AI assessment", apart from the measured facts. Entries copied from the transcript (the Q&A list, the deferred questions) carry `"ai_generated": false`. The real synthetic run's full report: `docs/findings/lecture-mode/report_v3_20261205.json`, its Markdown `report_v3_20261205.md`; with study notes and the pause list (feat/notes-history): `report_v3_notes_20261206.json` and `.md`; a run created through the form's own logic on the committed CPU model: `form_run_cpu_20261205.json` and `.md`.

## 10. Frontend (`/lecture`, signed-in only)

1. **List:** your lectures with title, date and a status chip (waiting for audio, processing, ready, failed). A click opens the lecture; Delete asks first.
2. **Setup:** title, subject, audience, "Expectations (optional)" (empty: Vaani infers them), scheduled start and end, "Topics to cover" (a name plus an optional "today's scope" note per row, rows added and removed, at most 12), and a required checkbox saying the class has been told the lecture is recorded and analysed. Checked in the browser first (`lectureForm.js`); each problem shows next to its field.
3. **Audio, two ways:** **Upload a recording** (mp3, wav, m4a, webm; one request with a progress bar, then finish is called) or **Record in the browser**: a big timer, "Chunks sent x / y", "End lecture" (sends what is left, then calls finish), a retry queue kept in memory if the network drops, and a warning before the tab is closed.
4. **Processing:** the page asks `GET /api/lectures/{id}` every 3 seconds until the status is ready or failed; failed shows the error text.
5. **Report (report v3, feat/observe-ui):**
   - under the setup line, the expectations used, labelled "Expectations (AI-inferred)" when inferred
   - "Pauses" (measured): each pause as "12:40 to 13:05 (25 s)", the count and total; the tape strip marks them (feat/notes-history)
   - "Study notes" (AI): per topic, sections with headings and points, as taught, each clickable to its transcript line; then "Not taught in this lecture": not covered (with what it is) and planned for a later class. Also in `summary.md` and the print view
   - measured: the verdict (on time or late by n minutes), three numbers (length against the scheduled length, topics taught of those planned, pauses), the tape strip, and the minutes per topic as bars of actual time with each topic's share; a discovered topic is marked "Taught, not in the plan"
   - "Class summary" (AI assessment): per topic its concepts as a checklist with covered / not covered / planned for later / unverified chips, today's scope; the topics not found; the Q&A with the teacher's real answer and the verdict chip
   - "Feedback for the educator" (AI assessment): needed more time with the missing concepts (only for those topics), answers to improve with what a complete answer includes, deferred questions, tips, strengths, top improvements
   - questions carried from earlier lectures; notes when parts were not transcribed or findings were dropped or unverified; the error text of any section the server could not build
   - "Download (Markdown)" (the server's `summary.md`) and "Download (PDF)" (the print view in a new tab, which calls the browser's print dialog: white page, no rail or transcript, a page break before each AI section)
   - every item with segment ids is clickable, scrolling the transcript to that segment and highlighting it. A report older than v3 is not drawn: the page says so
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
- Voice conversations are saved to the signed-in account (schema v6) and listed only to it on `/history`, which says so in one line; any of them can be deleted there (turns and session, one transaction).

## 13. Tests

- fake recognizer returning fixed segments; scripted LLM returning fixed JSON
- schema migration v1 → v2 on a temp db
- owner-only access: another user gets LECTURE_NOT_FOUND
- chunk offsets add up correctly; idempotent re-upload of the same seq
- minutes and coverage maths, done in code
- evidence check drops a finding with a bad segment id
- stage 1 one request or the windows, chosen by size; a failed stage 2 topic costs only that topic; a failed request retried once; stage 3 never shown the transcript; every model object tagged `ai_generated`; pacing; purpose, topic and scope-note limits validated (`tests/test_lecture_observe.py`); discovered topics (the minimum-minutes rule, one number across windows), `needs_more_time` both ways, `planned_for_later` only with a scope note, `summary.md` content and owner-only, migration v4 → v5 (`tests/test_observe_report.py`); empty expectations cost exactly one inference request, typed ones none, a failed inference still gives a report (`tests/test_observe_expectations.py`)
- loudness flag fires at the threshold, not below it
- the pause rule: 19 s is not a pause, 20 s and 21 s are (`tests/test_lecture_metrics.py`)
- study notes: each topic sent only its own lines, sections citing other or unknown segments dropped, a failed topic isolated, not taught split (`tests/test_observe_notes.py`)
- history: newest first and paginated, another account gets 404 (and cannot delete), delete removes the session and its turns, migration v5 → v6, the owner from the cookie (`tests/test_history.py`)
- audio decode of webm and wav fixtures
- restart re-queues queued chunks
- one slow, real end-to-end test on a short fixture, marked slow

## 14. Build order (fastest path to a real report)

1. **Backend core with file upload:** schema, API, decode and split, transcribe_segments, analysis, report JSON. Test immediately with any real lecture recording.
2. **Frontend** (done, `feat/lecture-mode-ui`): setup, upload, live recording in the browser, the report page, the transcript view.
3. **Restart recovery** of queued chunks (done on the backend).
4. **Open items** across lectures, plus polish.
5. **Later:** diarization (teacher vs student), sharing with management, emotion (only after an evaluation on Hindi speech).

## 15. Feature 2: text input (text in, the live agent answers)

Someone who cannot or does not want to speak types a message. The text goes to the **live** voice agent, not to lecture mode: it is answered out loud like a spoken turn. Built in feat/lecture-quality as SHARED PROTOCOL v0.13 (`docs/contracts.md` section 2.10); the browser's Write in box on `/talk` sends it. (A browser sign input that turned taught hand signs into text was built in feat/sign-and-text-input and removed in feat/observe-trust; see git history.)

- **Message:** `{"type": "user.text", "text": "..."}` on the existing `/ws/session` socket, in a `vad` or `ptt` session.
- **Server:** `gateway.py` checks the shape; `TurnPipeline.on_user_text` (`turns.py`) treats the trimmed text as the finished transcript of a new turn, skipping VAD, endpointing and ASR, and hands it to the same reply path (`reply.py`). So it gets everything a spoken turn gets: the input guardrail, the spend cap, the reply language, history, and a `turns` row, marked `input = 'text'` (schema v3).
- **Barge-in:** sent while the agent is thinking or speaking, it interrupts the reply exactly like speech (`audio.flush`, `cancelling`, a new turn).
- **Refused with `BAD_MESSAGE`:** empty text; over `[gateway] max_user_text_chars` (500); within `min_text_interval_ms` (1000) of the session's last accepted one, because every message is a paid model request and typing has no natural pace; and while the user is speaking (`listening`), because closing a half-spoken turn from outside would mean forcing the endpointer shut.
