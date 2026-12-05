# 31 - Vaani Observe, final shape: topics without minutes, concepts, report v3

Branch `feat/observe-ui` (uncommitted, on top of `feat/observe-analysis`). LECTURE API v0.3 -> v0.4,
report version 2 -> 3, schema v4 -> v5 (`docs/contracts.md` section 5). Builds on doc 30.

## 1. What

A topic in the plan is now a **name plus an optional "today's scope" note** ("only the
introduction today, the rest next class"); planned minutes are gone from the API, the database,
the metrics and the eval. Stage 1 also **discovers** topics that were taught but not planned.
Stage 2 lists the **concepts** each topic needs for this audience, each covered, not covered or
planned for later, and code decides from that list whether the topic **needed more time**. The
report becomes **version 3**: `expectations`, `measured`, `class_summary`, `educator_feedback`.
**Expectations become optional**: left empty, one model request infers them from the plan, and
every topic is judged against that one text. A new route,
`GET /api/lectures/{id}/summary.md`, downloads the whole report as Markdown.

## 2. Why

Planned minutes asked the teacher for a number nobody plans by, and "you spent 4 minutes, the
model suggests 10" could not be checked. A list of concepts can: each covered one must point at
the transcript lines that teach it. On the synthetic lecture with a scope note on the third law,
the eval passed 16 of 16 checks with 5 model requests
(`docs/findings/lecture-mode/eval_synthetic_v3_20261205.txt`; report and Markdown:
`report_v3_20261205.json` and `.md`). The first run failed 1 of 16: the first law's judge listed
"Newton's second law" and "Newton's third law" as missing concepts, because the expectations name
all three laws (`eval_synthetic_v3_20261205_before_fix.txt`); the prompt now names the other topics.
With expectations left empty, the same lecture passed 17 of 17 (the extra check: the report says
"ai_inferred" and has a text) with 6 requests; the inferred text is on that scorecard
(`eval_synthetic_inferred_20261205.txt`, `report_v3_inferred_20261205.json` and `.md`).
Not measured on a real classroom, on Hindi, or on a long lecture.

## 3. How

Two ideas first. A **schema migration** is a script that changes the shape of an existing
database file and records the new version number in it (`PRAGMA user_version`), so the server
knows what to run on startup. A **rule in code** is a decision written as plain `if` statements on
checked data, instead of a question asked of the model: it gives the same answer every time and
can be tested.

1. **Setup** (`lectures/api.py`, `store.py`, `schema_v5.sql`). `TopicIn` is `name` plus
   `scope_note` (default `""`), at most `[lecture].max_scope_note_chars` (300), else
   `LECTURE_BAD_PLAN`. Schema v5 adds `lecture_topics.scope_note` and drops `planned_minutes` with
   `ALTER TABLE ... DROP COLUMN` (SQLite 3.35 or newer rewrites the table without the column).
2. **Stage 1** (`structure.py`, prompt in `prompts.py`). The prompt shows each topic with its scope
   note and asks for `new_topics`: subject matter taught that no planned topic covers. Labels use
   numbers after the planned ones (3 planned: the first new topic is 3). With windows, each window
   numbers its own list, so code gives each name **one number for the whole lecture**: a name seen
   before, or equal to a planned topic's name (case ignored), keeps its number. Then code keeps a
   discovered topic only with at least `discovered_min_minutes` (1.0) of speech; a shorter one,
   and any question about it, goes back to off topic (-1).
3. **Facts** (`metrics.py`). Minutes and share of the session per topic, planned and discovered;
   off-topic minutes; late start, pauses, timeline as before. `not_found` lists planned topics with
   no segment and no question. The old status words, coverage counts and `mismatch` are deleted.
4. **Stage 2** (`judge.py`). One request per topic with segments, discovered ones included. Input:
   the topic, its scope note, audience, expectations, the other topics' names, its lines and its
   Q&A pairs. Output: concepts with a status, Q&A verdicts, 0 to 3 tips. Then code checks every
   concept: a "covered" one citing no segment of its own request becomes **unverified** (name kept,
   ids dropped, counted in `unverified_concepts`); "planned for later" without a scope note becomes
   "not covered"; `needs_more_time` is true **exactly when** a concept is not covered.
4b. **Expectations** (`expectations.py`, new), between the facts and stage 2. Typed ones are used
   as they are and cost nothing. Left empty, ONE request sees only the plan (title, subject,
   audience, planned topics, scope notes; never the transcript, so the bar cannot bend to what was
   said) and returns `{"expectations": "..."}`, checked by pydantic with one retry, cut at a word to
   `inferred_expectations_max_chars` (600). `analyze.py` then hands stages 2 and 3 a copy of the
   lecture whose expectations are that text, so **every judge gets the same bar**; without it, each
   topic's judge would invent its own. If the request fails twice, the judges get "not given: infer
   a sensible bar" and the report's `expectations.text` is null, with `errors.expectations`.
5. **Stage 3** (`notes.py`). As before, on the checked results only: key points, 2-3 strengths, at
   most 3 top improvements. The prompt now says a concept left for a later session is the plan, not
   a gap: without it, the run after the judge fix still advised "ensure all three of Newton's laws
   are fully addressed" (that run's report was overwritten by the next run; not kept).
6. **Sections** (`sections.py`, new). Code arranges the checked results into `class_summary`
   (concepts per topic, topics not found, key points, the Q&A list copied from the transcript, moved
   here from `notes.py`) and `educator_feedback` (needed more time with the missing concepts,
   answers judged partly correct or incorrect, deferred questions, tips, strengths). `analyze.py`
   runs the stages and puts the report together.
7. **Markdown** (`summary.py`, new). Markdown is plain text with a few marks (`#` heading, `-` list
   item, `|` table). The route reads the stored report and writes it out in code, with a
   `Content-Disposition: attachment` header, which tells the browser to save the answer as a file
   instead of showing it. Owner-only like every route; `409 LECTURE_NOT_READY` before a v3 report.

## 4. When

Setup and the v5 migration: at `POST /api/lectures` and once at server start. Stages, facts and
sections: once per lecture after `finish`, as in doc 30. The budget is now 3 + (topics with
segments) requests, counting discovered topics: one more for the inference, made only when the
expectations field was left empty (else 2 + topics, as before). `summary.md`: on every download, from the
stored JSON, with no model request.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Concepts per topic, `needs_more_time` decided in code | Keep planned minutes and the model's suggested minutes | A minutes gap cannot be checked against the transcript; a covered concept must cite the lines that teach it |
| A wrong "covered" claim becomes `unverified`, kept and counted | Drop the concept, as other bad claims are dropped | The reader would lose what the model thought was taught; marked, it stays visible but is not counted as evidence |
| Discovered topics numbered after the planned ones, in the same `labels` | A separate list of `{segment_id, new_topic_name}` labels | Two label shapes in one reply; one number per segment keeps the existing evidence check and timeline code unchanged |
| A 1-minute floor for a discovered topic, in config | Keep every topic the model names | A one-sentence aside would become a "topic" with its own model request and its own feedback |
| `ALTER TABLE ... DROP COLUMN` in schema v5 | Keep `planned_minutes` and write 0 into it | A column nobody fills invites a reader to think it means something |
| Infer empty expectations once, from the plan, before stage 2 | Let each topic's judge infer its own bar | Two topics of one lecture could be judged against different bars, and the reader would never see either |
| `summary.md` built in code from the stored report | Ask the model to write the summary | It could say something the report does not, and every download would cost a request |

## 6. Known issues

- One lecture only: the synthetic one (2.8 min, English, 3 topics). No discovered topic appeared
  in it, so discovery is tested with scripted replies only (`tests/test_observe_report.py`).
- Upload to report took 46.6 s and then 84.0 s on the same file (both scorecards above): mostly
  model latency plus the 6 s pacing between 5 requests. Not investigated.
- Whether a topic "needed more time" depends on which concepts the model expects; the truth file
  records one human judgement (both laws fully covered), not a measured agreement rate.
- Reports v1 and v2 are not converted: `summary.md` refuses them and the page says they are older.
- `lectures/api.py` is now about 360 lines, further over the 300 limit (332 before this branch).
- The inferred bar can ask more than a scope note allows: on the synthetic run it says students
  should "identify and state Newton's third law", though the plan only mentions it today.
