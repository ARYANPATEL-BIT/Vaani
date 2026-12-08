# 38 - Interview questions in the Observe study notes

Branch `feat/interview-questions` (uncommitted). LECTURE API v0.7 -> v0.8
(`docs/contracts.md` section 5). Report still version 3: one optional field. No schema
change. SHARED PROTOCOL unchanged. Builds on doc 31 (study notes) and doc 30 (stage 2).

## 1. What

Under each topic's study notes, the report now has **interview questions** a student can
practise from. Each question belongs to one concept from that topic's checklist. It has a
level (basic, intermediate, advanced or scenario), 2 to 5 **key points** that a good answer
must contain (the answer outline, which a later mock-interview feature can score against),
and a **scope**: "taught" if the lecture's own lines cover it, "beyond" if it needs general
knowledge. A new script, `scripts/lecture_reanalyse.py`, re-runs the analysis of a stored
lecture, on a temporary copy of the database by default.

## 2. Why

The notes say what was taught, but students need to practise recalling and applying it.
The constraint was cost. The analysis model is Gemini on the free tier, so the questions
had to come with **no new request**. Measured on a stored 4-topic lecture re-analysed in
Hindi, each question costs about 100 output tokens. Gemini's own counts gave 1,866 to
2,963 output tokens per study-notes reply, of which about 40 to 70% was questions. With 12
questions (the cap) that is about 1,250 extra output tokens per topic, and the prompt is
about 500 input tokens longer. Numbers from the runs in section 6.

## 3. How

**A schema in the prompt.** Every analysis stage describes its answer as a pydantic model
(a Python class that lists fields and their types). The model's JSON Schema, a standard
text form of "an object with these fields", is pasted into the prompt. The same class
then checks the reply. One definition, so the prompt and the check never disagree (doc 30).

1. `lectures/analyze.py` already ran stage 2 (the judge) before the study notes. It now
   hands stage 2's result to `study_notes.write_all`. So each topic's study-notes request
   also sees that topic's concept list, numbered, with each concept's status.
2. `lectures/study_notes.py`, `messages` and `_questions_rule`: the prompt asks for
   `questions` next to `sections`. The concept is named by its **index**, never retyped,
   so code copies the concept's real name. The hard rule ("only what the teacher said")
   covers the sections and the taught questions. Beyond questions may use general
   knowledge, and their key points must state the answer itself.
3. The trap: **validation is all or nothing**. If `questions` were typed as a strict list,
   one question with `level: "hard"` would make the whole reply invalid. One retry, then
   the topic loses its notes too. So in `StudyNotes` the field is untyped (`Any`). The
   schema shown to the model still describes a question exactly (`json_schema_extra`).
   `level` and `scope` are plain strings, not enums (fixed lists of allowed values), for
   the same reason.
4. `lectures/questions.py`, `check`, runs per question. A malformed question, or one with
   an unknown level, scope or concept, is dropped and counted in `dropped_findings`. So is
   one with fewer than 2 key points. A list that is not a list becomes `[]`, counted once.
   A "taught" question about a concept that was not covered or is planned for later
   becomes "beyond". A taught question must cite lines, all from its own topic: this is
   the **evidence check**, the same rule study-notes sections follow.
5. Then `_ordered`, a **stable sort**: equal items keep their original order. Taught
   comes first, then beyond, each from basic to scenario. Then `_capped`: at most 4 per
   concept and 12 per topic. Because the cap runs after the sort, taught questions are
   kept first. Every drop is logged as a reason count ("too few key points: 4"), never as
   text.
6. `lectures/summary.py`, `_interview`: `summary.md` lists them under each topic's notes.
   It shows taught and beyond apart, grouped by concept, each with its key points.

**Report language.** The study-notes prompt already ends with the language rule. In a
Hindi re-run, 26 of 30 questions were in Devanagari; the rest kept English terms.

**`lecture_reanalyse.py`.** It copies the database with SQLite's **backup API**, which
gives a consistent copy even while the server writes. A plain file copy can catch the
database half-written. The analysis runs on the copy, and the script prints counts only.
`--write` backs up the real database first, then replaces the report. Careful: a lecture
recorded before schema v8 has no speech runs (doc 37), so a re-analysis finds no pauses.
The script prints how many of the lecture's chunks have none.

**Where to look if it fails.** No questions on a topic: stage 2 failed for it
(`assessment.<idx>` in `errors`), or every question was dropped (see the log line).

## 4. When

Once per lecture, in the background analysis, inside the existing study-notes request
per topic. The conversation path is not touched.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Questions in the study-notes reply | One more request per topic | 3 + 3 x topics requests instead of 3 + 2 x topics: about 50% more per lecture on the free tier's per-minute and per-day limits |
| `questions` untyped, checked per question in code | A typed list with enums | One bad question would fail the whole reply; after the one retry the topic would lose its notes |
| Concept by index (`concept_idx`) | The model retypes the concept name | A retyped name can differ by a word and match nothing; an index either exists or is dropped |
| Drop an ungrounded taught question | Relabel it "beyond" | A softer label would hide a claim that cites no real line; dropping keeps "taught" trustworthy |
| Caps applied after ordering | Caps in the order the model wrote | The model's own order could cut taught questions and keep beyond ones |

## 6. Known issues

- **Single-point answers are dropped.** The 2-point minimum drops good recall questions
  ("What is force measured in?" "Newtons."). On the short synthetic lecture that was 4 to 5
  per topic, and once a whole topic's questions
  (`docs/findings/lecture-mode/eval_synthetic_inferred_20261208.txt`). Lowering the minimum
  is one config value (`question_outline_min_points`). Decided in doc 39: a basic
  question may now have 1 point (v9 lectures only).
- **Gemini 503 mid-reply.** Gemini sometimes sends an error event mid-reply
  (`503 UNAVAILABLE`), and `providers/gemini.py` ignores it, so a cut reply looks complete.
  It caused the "EOF while parsing" retries seen in every stage. Longer study-notes replies
  are cut more often. Not fixed here: it is in the provider layer.
- Stage 2 today often sends `improvement_tips` that are not strings. The topic then has no
  concept list, so it gets no questions. 2 of 4 topics in two of the real re-runs.
- The model does not always mix levels (one English topic got 5 basic questions only).
  Code does not enforce a mix.
- Runs: the 24 of 24 card (`eval_synthetic_20261208.txt`) was later overwritten by
  the same-day topic-completion eval (doc 39); its result is as stated here. Also
  `interview_questions_sample_20261208.txt`, both in `docs/findings/lecture-mode/`.
