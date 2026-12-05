# 30 - Vaani Observe: three-stage analysis

Branch `feat/observe-analysis` (uncommitted). LECTURE API v0.2 -> v0.3, report version 2
(`docs/contracts.md` section 5); schema v4. Backend only. Builds on docs 27 and 28.

## 1. What

Lecture mode is now called **Vaani Observe** in docs and user-facing text; the code keeps the
`lectures` names. A session's setup gains a **purpose** (only `classroom` for now), an
**audience** and **expectations** (what the audience should be able to do afterwards). The
analysis becomes **three model stages around one code stage**. Stage 1 finds the structure.
Code measures the facts. Stage 2 judges each topic for this audience. Stage 3 writes notes. The
report becomes **version 2**, in three sections: `measured`, `ai_assessment` and `notes`.

## 2. Why

The v1 report only said what happened: minutes, coverage, questions. It could not say whether
the teaching suited *this* class. "Class 10 CBSE" and "MBA 1st year" need different depth for
the same topic. The owner now writes the audience and expectations, and the model judges each
topic against them. The judging is kept apart from the facts and labelled as AI, so a reader
always knows which is which. On the 2.8-minute synthetic lecture (audience "class 9 physics"),
the eval passed 12 of 12 checks with 5 model requests, and the upload took 40.9 s to become a
report (`docs/findings/lecture-mode/eval_synthetic_20261205.txt`; the full report is
`report_v2_20261205.json`). Not measured on a real classroom, on Hindi, or on a long lecture.

## 3. How

Two ideas first. A **pipeline of stages** means each step's output is checked before it becomes
the next step's input, so one mistake cannot quietly spread. **Structured output** means the
model must reply with JSON that matches a JSON Schema (a written description of the fields
and their types). In our code a pydantic class is that schema: it is pasted into the prompt,
and the same class checks the reply.

1. **Setup.** `lectures/api.py` checks `purpose` (a `Literal`, a type that allows only listed
   values), `expectations` (up to `[lecture].max_expectations_chars`) and the topic count (up
   to `max_topics`, 12). `schema_v4.sql` adds the two columns. `purpose` has no database
   CHECK: SQLite cannot change one without rebuilding the table, and `caregiving` comes later.
2. **Stage 1, structure** (`lectures/structure.py`, prompt in `prompts.py`). It estimates the
   transcript's size as characters / 4 (a token is roughly four characters of English). Under
   `stage1_max_tokens` (30,000), the whole transcript goes in **one** request. Over it, the
   overlapping windows of doc 28 take over. The model returns a topic for every segment and the
   Q&A pairs, each with an outcome and a topic. It gives no opinions here.
3. **Facts** (`lectures/metrics.py`, code only). Timing and late start, minutes and share of
   the session per topic, coverage words, off-topic minutes, and the **timeline**: speech blocks
   and pauses in order. A pause is a gap of at least `pause_s` (20 s). A block also ends where
   the topic changes.
4. **Stage 2, judge** (`lectures/judge.py`). One request per topic that has segments. It sees
   only that topic's lines and its Q&A pairs, plus the audience and expectations. It returns
   difficulty, suggested minutes, depth with a reason, covered points (with segment ids),
   missing points, a verdict per question and 2-3 tips. **Code** then compares actual minutes
   with the suggested minutes (`judge.mismatch`). The flag is set when they differ by more
   than `mismatch_ratio` (0.5) of the suggestion.
5. **Stage 3, notes** (`lectures/notes.py`). One request whose input is the JSON results above,
   **not the transcript**. It writes only key points per topic, strengths and the top
   improvements. The notes' **Q&A list is code** (`notes.qa_list`): each question and the
   teacher's actual answer, copied from our transcript (the answer segments joined, cut at the
   last word before `answer_excerpt_chars`, 300, with "..."), and stage 2's verdict. Those
   entries carry `"ai_generated": false`. Code also adds the topics not found.
6. **One request, one retry, paced** (`lectures/model.py`). An invalid reply is retried with
   the error attached. A failed request (a 429, a timeout) is sent again. Requests start at
   least `analysis_min_interval_s` (6 s) apart across the process, as Groq's lecture
   transcription is paced (doc 28). `ModelCaller.calls` counts one lecture's requests; the
   count is logged and stored as `llm_calls`.
7. **Evidence and report** (`lectures/analyze.py` assembles it). Every claim that something
   was said must cite segment ids from the right request, or it is dropped and counted.
   Every object the model wrote carries `"ai_generated": true`.

**Why structure once, then judge per topic.** Labelling needs the whole lecture: a topic is
known from its neighbours. Judging needs focus: one topic's lines, its audience, its questions.
Doing both in one request would mix the two jobs, and one bad reply would cost the whole report.

**Failure isolation.** If stage 1 fails, only the code facts that need no labels remain
(timing, timeline, pauses, raised voice); stages 2 and 3 are skipped. If one stage 2 topic
fails, it is listed under `assessment_unavailable` and the others stand. If stage 3 fails,
only the key points and `overall` are null: the Q&A list needs no request. `errors` names
each failure.

## 4. When

After `finish`, once every chunk has settled, once per lecture. Stage 1, then the facts, then
stage 2 one topic at a time, then stage 3. **Budget:** at most 2 + (topics with segments)
requests when stage 1 fits in one, plus at most one retry each. With windows, stage 1 costs
one request per window. At the 6 s pacing, a 12-topic lecture needs at least 84 s of
analysis (14 requests x 6 s; arithmetic, not measured).

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Structure once, then one judge request per topic | One request that labels, judges and writes notes | One invalid reply loses everything, and the model judges with the whole lecture in view instead of one topic |
| Whole transcript in one stage 1 request when small | Always the 10-minute windows | Every window boundary splits a topic; for most lectures one request is cheaper and sees everything |
| `stage1_max_tokens` = 30,000 | 200,000, near the reported limit | A Devanagari transcript can cost several times the chars/4 estimate, and the reply (one label per segment) grows too; 30,000 keeps a wide margin under the reported 250,000 tokens a minute (third-party figure, doc 27) |
| Mismatch computed in code from suggested minutes | Ask the model "was the time right?" | The model's answer could not be checked; a sum and a ratio in code can |
| Stage 3 sees results only | Give stage 3 the transcript too | It could add new, unchecked claims about what was said; and its input would grow with the lecture |
| The teacher's answer copied from the transcript | A model summary of each answer | On this branch's first synthetic run the summaries only repeated stage 2's explanations word for word (that report was overwritten by the rerun); a summary can also misstate what was said, the transcript cannot |
| Fixed 6 s pacing between requests | Send stage 2 requests in parallel | 12 topics at once would pass Gemini's free-tier requests a minute (10 to 15 reported, doc 27) and fail together |

## 6. Known issues

- Gemini's free-tier limits for `gemini-3.5-flash-lite` are not in Google's public docs (only in
  signed-in AI Studio); 30,000 and 6 s rest on third-party figures. Not measured.
- An answer is shown as Whisper heard it, errors included, and an answer longer than 300
  characters is cut: the reader may need the transcript for the rest.
- The browser page still reads report v1 and sends no `purpose` or `expectations`: creating a
  lecture from it now fails with 422 until the frontend follows.
- The synthetic run used Whisper large-v3 on the GPU (local `.env`), not the committed CPU model.
- `lectures/api.py` is 332 lines, over the 300 limit (it was 313 before this branch).
