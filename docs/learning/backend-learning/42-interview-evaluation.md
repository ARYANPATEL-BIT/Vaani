# 42 - Interview evaluation: the model judges, code checks and counts

Branch `feat/mock-interview` (uncommitted), scoring part. INTERVIEW API v0.1 -> v0.2
(`docs/contracts.md` §7.3: report version 2). No schema change. Builds on doc 40 (the first
scoring) and doc 41 (the session that stores the answers).

## 1. What

After an interview, ONE request to the analysis model (Gemini) judges every answer. Per
question it returns: each key point covered, partly or missed, with quotes from the
answer; every **wrong statement**, quoted, with why it is wrong and the correct version
citing lecture lines; and one or two lines on how to improve. Code checks all of it,
computes every number and **verdict**, and builds the report: overall score, strong and
weak topics, what was missing, what was wrong, and what to study next, with the lecture
lines and times where it was taught.

## 2. Why

The first report only said which key points were covered. A student who said something
confidently wrong got no correction, and "revise these next" gave line ids but no times.
The bigger question is trust: a language model can invent. It can "quote" words the
student never said, or cite a lecture line that teaches something else. So the model is
only allowed to judge meaning and write short text. Everything it claims about the
student's words, or about the lecture, is checked by code against the stored data.
Nothing in the report depends on the model being honest. Not measured yet against a real
model: `scripts/interview_run.py` waits for a go.

## 3. How

All in `backend/vaani/interviews/`.

1. **Gather** (`jobs.py` `_score`). The questions, the answer rows and, for each lecture,
   its lines (segment id -> text and `start_ms`) from `lecture_segments`
   (`store.lecture_lines`).
2. **Show only the lines that matter** (`scoring.lines_for`). For each question, only the
   lines its key points cite. The planner already checked those lines belong to the
   question's own lecture and topic (`plan_checks.py`, doc 40). Segment ids repeat across
   lectures, so each line gets a label with the lecture: `L1:4012`.
3. **One request** (`scoring.score`, `scoring.messages`). The prompt holds the rules and a
   *JSON Schema*: a description of the exact JSON shape the reply must have. Gemini has a
   "JSON mode" that enforces such a schema itself. It needs a change in the provider layer
   that comes in a separate fix from dev. Until then, a TODO in `scoring.py` marks the
   spot, the schema is in the prompt text, and `lectures/model.ModelCaller` retries once on
   a reply that is not valid JSON.
4. **Check** (`scoring.check`). Each correction is counted by reason in
   `scoring.corrections`, so a report shows how much code had to fix:
   - a key point quote must appear in the answer (after only lower-casing, joining spaces
     and trimming punctuation at the ends). A covered or partly point with no real quote
     becomes missed;
   - a wrong statement whose quote is not in the answer is dropped. A student must never
     be told they said something they did not say;
   - a cite must be one of the labels shown for that question. Any other is dropped; the
     statement stays;
   - a malformed statement is dropped; "how to improve" is cut to `improve_max_lines` (2).
   **Follow-ups** (added 2026-12-10, doc 41): a question where the interviewer asked one
   is shown with the follow-up question and its answer, and the prompt says to judge the
   two answers TOGETHER, with no penalty. "The answer" in the checks above is then both
   answers joined (`scoring.said`). With no follow-up anywhere, the prompt is unchanged.
   The report adds `follow_up` and `follow_up_answer` per question (still version 2).
5. **Numbers** (`scoring.question_score`, `report.py`): covered 1, partly 0.5, missed 0,
   over the key points; a hint caps it at `hint_cap` (0.5). Per lecture and per concept:
   the mean of the questions that draw on it.
6. **Verdict** (`report.verdict`), from the score before the hint cap, since a hint lowers
   marks, not correctness: correct at or above `strong_at` (0.75) with no wrong statement;
   incorrect below `revise_below` (0.5); partly correct in between; not answered when
   skipped or never answered.
7. **The summary** (`report.build`): strong (>= 75%) and weak (< 50%) concepts; missing
   key points grouped by concept; every wrong statement with its correction; "focus next"
   (weak concepts plus any concept with a key point to study, lowest score first). A
   skipped question has no answer to check, so ALL its key points are to study; an answer
   adds only the points it missed. Each entry lists those key points and the lines (and
   times) where they were taught. `report_md.py` writes the same JSON as Markdown, times
   as `12:05`.
8. **Old reports** (`api.py` `_report`). A report stored by version 1 has another shape,
   which `report_md.py` and the page cannot read. Both report routes refuse it with
   `409 INTERVIEW_REPORT_OUTDATED` and a message saying it was made by an earlier version,
   instead of crashing with a server error.

## 4. When

Once per interview, in the background, after it ends (any reason), and again on
`POST .../score` after a failure. No request when nothing was answered. Budget, an
estimate, not measured: for 15 questions about 11k input and 5k output tokens. That fits
one request easily; streaming it takes tens of seconds, which a background job can afford.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Code checks every quote and cite | Trust the model's quotes and citations | One invented quote or wrong line in a report breaks the student's trust in all of it |
| Show only the key points' cited lines | Show the topic's whole transcript | More tokens per question, and citations would be harder to check against the plan |
| One batched request | One request per question | Up to 15 requests through the shared pacer: slower, and more of the free quota |
| Verdict computed in code | Ask the model for a verdict | The same answer could get different verdicts on two runs; thresholds in config can be explained |
| Refuse a version 1 report with a clear 409 | Rebuild it as version 2 when it is opened | A paid scoring request the student did not ask for, on a read route |
| Schema in the prompt, until dev's JSON mode lands | Add JSON mode in this branch | Two branches would change the provider layer in different ways |

## 6. Known issues

- Never run against real Gemini: whether it finds a planted wrong statement is not yet known
  (`scripts/interview_run.py`, 2 Gemini requests, at most 6 with retries).
- Without JSON mode, a reply that is not JSON costs a retry; the rate is not measured.
- A wrong statement can cite only lines a key point cites, so a correction taught
  elsewhere in the topic stays uncited.
- Version 1 reports (stored before this change) are refused, not rebuilt: the student has
  to take a new interview to get a report.
