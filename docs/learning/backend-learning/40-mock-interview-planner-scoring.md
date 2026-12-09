# 40 - Mock interview: planned from what was taught, scored in code

Branch `feat/mock-interview` (uncommitted), HTTP part: planner, storage, API, scoring,
report. INTERVIEW API v0.1 and schema v10 (`docs/contracts.md` section 7). The interviewer
session on the talk pipeline comes next (doc 41, SHARED PROTOCOL v0.14). Builds on doc 38
(interview questions) and doc 39 (topic completion).

## 1. What

A student picks one or more of their analysed lectures. One model request plans an
interview on exactly what those lectures taught: interview-level questions, each with 2 to
5 key points (an easy one may have 1: see step 4). After the interview, one more request judges each answer's key points. Code
checks both requests and computes every count, quota and score. The report can be
downloaded as Markdown; the page will print it to PDF, as the lecture report does.

## 2. Why

An interview is only fair if it asks about what the class taught. A language model asked
for "questions on Newton's laws" will happily ask about momentum the class never reached.
So the model is never trusted to stay inside the lecture: code proves it, for every
question. A model also adds up badly and cannot be audited, so it never produces a number.
Offline, the planner's prompt for the synthetic lecture is about 1,800 tokens; two
lectures in multi mode, about 2,500 (characters / 4). On real Gemini (synthetic lecture,
`scripts/plan_debug.py`, 2026-12-09) the first version kept **0 of 7** questions, the
fixed one **6 of 7**; steps 3 and 4 say what changed and why.

## 3. How

**Segment ids, the evidence.** Vaani Observe splits a lecture's transcript into numbered
lines, called segments. Every claim the analysis makes about the class names the lines it
rests on by number (doc 30). We call a claim *grounded* when the lines it names really exist
and really belong where it says.

1. **What may be asked** (`interviews/sources.py`). A lecture is selectable only if its
   report has stored interview questions (LECTURE API v0.8+); otherwise the list says why
   ("needs re-analysis", "analysis failed"). A concept is *eligible* only if stage 2 marked
   it `covered` and it cites lines. Every topic also gets *allowed lines*: the lines labelled
   with it, plus the lines its covered concepts cite.
2. **How many** (`sources.quotas`, `planner.targets`). Each lecture's share is proportional to
   its eligible concepts. Questions are one per concept, so that count is also the most a
   lecture can give. Shares are rounded by **largest remainder**: everyone gets the whole
   part of their exact share, and leftover slots go to the biggest fractions. In multi mode,
   up to 2 slots are kept for cross-lecture questions.
3. **The request** (`interviews/planner.py`). The prompt lists lectures as L1, L2, topics
   as T0, T1, and every concept as C1..Cn, with NOT TAUGHT concepts marked "never ask".
   Each taught concept comes with the study-note points written on its lines (a notes
   section sharing a line with it), so when the class taught more, the model sees it. The
   class's own taught questions are shown as text, concept and lines only: each stored one
   has a single key point, and **a model copies an example more readily than it follows a
   rule** (shown with them, every planned question had one point; all 7 were dropped). The
   prompt shows one worked example instead (`EXAMPLE`: 3 key points, on heat, a topic no
   lecture here is about).
   Each lecture is asked for its quota plus one spare. The model answers in
   those short ids; code maps them back. It goes through `lectures/model.py`'s
   `ModelCaller`: one retry on a failed request, one on invalid JSON, and the process's one
   **Pacer**. A Pacer hands out start times a few seconds apart, so the provider's
   requests-a-minute limit holds. `app.py` now builds that Pacer once and gives it to both
   Vaani Observe's `Analyzer` and the interview jobs.
4. **The checks** (`interviews/plan_checks.py`). Each question is validated on its own, so one
   bad question never sinks the others. It is dropped, and the reason counted, if it names
   an unknown id or a NOT TAUGHT concept, has the wrong number of key points, or has a key
   point citing no line or a line outside its own topic's allowed lines. The number of key
   points depends on the difficulty: medium and hard need 2 to 5; an **easy** question may
   have 1 (`[interview] min_outline_points_easy`, like Observe's
   `question_outline_min_points_basic`). Why: a concept the class taught in one line has
   one taught point; demanding two pushes the model to pad with untaught content. When
   anything is dropped, the raw replies go to `plan_raw_<interview id>.txt` in
   `[interview] plan_debug_dir` (`backend/data/debug`, gitignored, never printed). This is the
   **"taught only" guarantee**: a kept question can be traced, point by point, to lines the
   teacher said. Then the pick: quotas first, then cross-lecture questions, then spares fill
   any empty slot, easy to hard. Never padding: a slot with no grounded question stays empty,
   and the plan says `only n questions could be grounded`.
5. **Storage** (`schema_v10.sql`, `interviews/store.py`). Four new tables, nothing changed in
   v9 tables. State changes are **guarded updates** (`UPDATE ... WHERE state = 'planned'`):
   if two requests race to end one interview, SQLite runs one write at a time, so the
   second finds no matching row and gets 409.
6. **Background jobs** (`interviews/jobs.py`). Planning and scoring each run as an asyncio
   task. The route answers 202 at once and the page polls. A restart fails a plan in
   progress, ends a live interview and scores what was answered.
7. **Scoring** (`interviews/scoring.py`). One request for the whole interview. Per key point
   the model says covered, partly or missed, and **quotes** the student's words, copied
   exactly, in the answer's own script. Code looks for each quote in what the student said.
   A covered or partly result with no quote found becomes missed, counted as `quote not
   found -> missed`. So credit always rests on words the student really said.
8. **Numbers** (`scoring.question_score`, `interviews/report.py`). Covered 1, partly 0.5,
   missed 0, divided by the key points. A hint caps the question at 0.5. The follow-up answer
   is scored together with the answer. Skips count 0; questions never reached are listed
   but not counted. Per lecture, strongest, weakest and "revise these next" (with the lines
   to reread) are all computed here. The key points are the model answer outline.

## 4. When

Selectable list: on every `GET /api/interviews/lectures`, code only. Planning: once, right
after `POST /api/interviews` (refused first, with no request, if too big or invalid).
Scoring: once, when the interview ends (`POST .../end` now; the session in doc 41). Retry:
`POST .../score`, only after a failed scoring. Restart rules: at server start.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Code checks every key point's segment ids against its topic's lines | Trust the prompt's "only what was taught" | No proof: a fluent question on an untaught concept would look exactly like a good one |
| Quotas from taught-concept counts | Quotas from minutes of speech | A slow, talkative lecture would get questions it has no distinct concepts for |
| Easy questions may have 1 key point, medium and hard 2 | Demand 2 for every level, or force the model to give 2 | A concept taught in one line has one taught point: the model either drops it or pads it with untaught content |
| Hide the class's single-point answers; show one 3-point example | Keep them and add a stronger rule | The model copied the one-point pattern over the rule (0 of 7 kept) |
| One planner request per interview | One request per lecture | Cross-lecture questions need both lectures in one prompt; the stored material fits (about 2,500 tokens for two short lectures) |
| One batched scoring request | One request per answer | 10 paced requests would take a minute or more and spend 10 of the provider's per-minute slots |
| Quote must be found in the answer, else missed | Accept the model's covered/partly as it is | Credit could rest on words the student never said, and nobody could check it |
| 202 and poll for planning and scoring | Hold the POST open until the model answers | A request that waits up to a minute times out in browsers and proxies, and is lost on a refresh |

## 6. Known issues

- Planning measured only on the synthetic lecture (6 of 7 kept; the drop: a medium
  question with 1 key point). A real, longer lecture is not measured yet.
- A Gemini reply was cut off once mid-JSON and cost a retry; the reason Gemini stopped is
  not logged yet (a separate fix off dev).
- All 3 lectures in the local database were analysed before v0.8: none is selectable until
  re-analysed (`scripts/lecture_reanalyse.py`).
- Exact quote matching may reject a fair answer when the model "tidies" a quote despite the
  prompt; `scoring.corrections` counts it so we can see how often.
