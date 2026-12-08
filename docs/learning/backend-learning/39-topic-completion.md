# 39 - Topic completion: the teacher decides how far notes and questions go

Branch `feat/topic-completion` (uncommitted). LECTURE API v0.8 -> v0.9, schema v8 -> v9
(`docs/contracts.md` section 5). Report still version 3: optional fields only. SHARED
PROTOCOL unchanged. Builds on doc 38 (interview questions) and doc 30 (stage 2).

## 1. What

After class the teacher answers "which topics did you complete?". A **completed** topic
gets the taught questions plus beyond questions on the whole topic. Its notes also get
"not taught in this class, important for interviews". A topic **not completed**, and any
topic stage 1 found outside the plan, gets taught questions only. On upload the answer
goes with `finish`. After a live recording it is asked on the Processing screen, and the
analysis waits for it, at most 5 minutes. Lectures finished before v9 run as before.

## 2. Why

A class often stops halfway through a topic. Questions past what was taught would test the
student on things the class never covered. A finished topic, though, should prepare the
student for any interview question on it. Only the teacher knows which case applies, so the
teacher decides, and code enforces it. No new model request: the flag rides in the existing
study-notes request. Synthetic evals: `eval_synthetic_completion_20261208.txt` (26 of 28;
the 2 fails are stage 1 missing one class question) and
`eval_synthetic_inferred_completion_20261208.txt` (27 of 27), both in
`docs/findings/lecture-mode/`. Every completion check passed in both runs.
Questions, kept and dropped per topic in those final runs: typed, first law (completed)
6 kept and 0 dropped, second law 7 and 0, third law 0 and 0 (barely taught); inferred, first
law (completed) 4 and 0, second law 2 and 1, third law (completed) 3 and 1. Before the
per-level rule below, the same file kept 2 of 15.

## 3. How

**Schema migration.** A migration is a small SQL script that changes the tables of a
database that already holds data. `vaani/schema_v9.sql` adds three columns:
`lectures.completion`, `lectures.finished_at` and `lecture_topics.completed`. `db.py` runs
it once at startup, inside one transaction (all of it or none). Old rows get NULL, which
means "finished before v9: analyse as before".

**The gate.** `lectures/transcribe.py`, `maybe_analyse`, starts the analysis only when
every chunk is settled AND `completion` is not "waiting". Both events call it. Whichever
comes last starts the analysis.

1. `lectures/api.py`, `finish`. With `{ completed_topics }` (the upload form), `store.finish`
   writes the answer and "teacher". With no body (a live recording), it writes
   "waiting" and starts the timer.
2. **The timer.** `lectures/completion.py`, `CompletionWait`, runs one background task per
   waiting lecture. The task sleeps until `finished_at` + `completion_wait_s` (300 s), using
   `asyncio.wait_for` on the lecture's cancellation token. If the lecture is deleted, the
   token wakes it at once and it stops. At the deadline it stores "timeout" (every topic not
   completed) and calls `maybe_analyse`.
3. **The race.** The teacher may press Save in the same second the timer fires. Both write
   with `UPDATE ... WHERE completion = 'waiting'`, in one transaction (`store.answer`). This
   is a **compare-and-set**: change the row only if it still holds the expected value.
   SQLite runs one write at a time, so the second write finds no waiting row and changes
   nothing. `POST /completion` then answers 409.
4. **Restart.** The deadline comes from the stored `finished_at`, not from memory. At
   startup, `CompletionWait.resume` restarts the timer of every waiting lecture. A deadline
   that already passed fires at once. So a restart can never leave a lecture stuck.
5. `lectures/analyze.py`: `completion.flags` gives each topic True, False or None (before
   v9). Discovered topics are always False. The report gains `completion`.
6. `lectures/judge.py`, `_concepts`. The teacher's answer beats stage 2's "for later". On a
   completed topic, a `planned_for_later` concept becomes `not_covered` if the teacher
   typed the expectations, so it can turn on "needed more time". If the expectations were
   AI-inferred, the bar was a guess. Then the concept leaves the checklist and goes to the
   interview list instead, with no time verdict.
7. `lectures/interview_prompt.py` writes one of three prompt blocks: before v9 (word for
   word as in doc 38), not completed, or completed. On a completed topic, the model's own
   interview entries are numbered after the concept checklist. So a beyond question can
   point at one by index.
8. `lectures/questions.py` enforces it, whatever the model wrote:
   - Not completed: every beyond question and every interview entry is dropped and
     counted.
   - Completed: 4 of the 12 question slots are kept for beyond questions.
   - An interview entry that is dropped stays as an empty place, so the indexes after it
     still point at the right entry.
9. `lectures/summary_notes.py` (split out of `summary.py`) writes the answer, the topic
   tags and the interview list into `summary.md`.

## 4. When

At `finish`, then at most 300 s later, in the background lecture worker. The timer is
restarted at server start. Never on the conversation path.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Ask after `finish`, with a server timeout | Ask before `finish` | A tab closed at the checklist would leave the lecture in "recording" forever: never analysed |
| Compare-and-set in SQL | An `asyncio.Lock` around answer and timer | A lock lives in one process's memory; the database row is the one truth, and also survives a restart |
| Deadline from stored `finished_at` | `loop.call_later` from finish only | A restart would forget the timer, and the lecture would wait forever |
| Completed + inferred: "for later" goes to interview list | Always `not_covered` | An AI-guessed bar would then accuse the teacher of "needed more time" |
| Flag in the existing study-notes request | A separate request per topic | One more paid request per topic on the free tier |

## 6. Known issues

- Token change: not measured with Gemini's counts this time; estimated from doc 38's 100
  output tokens a question. A completed topic adds its interview entries (2 to 3 in these
  runs, about 40 to 60 tokens each) and about 150 prompt tokens; a not-completed one drops
  its beyond questions. Requests: 9 per synthetic run without retries, the old budget.
- **Key points per level** (decided after the first runs): a basic question may have 1 key
  point (`question_outline_min_points_basic`), the other levels still need 2 to 5. The
  prompt shows one short example outline and says "one point means basic". For v9 lectures,
  code also reads two shape slips seen in real replies leniently (`questions.QuestionV9`):
  a left-out `segment_ids` is `[]`, and a key point that is not a string is skipped. Even
  so, the model sometimes writes fewer questions than asked: the inferred run kept 4 on a
  completed topic against a target of 6, with nothing dropped there.
- Stage 2 failures still happen: `improvement_tips` that are not strings, and cut replies.
  A completed topic with no checklist now gets beyond questions on its interview entries.
- `vaani/db.py`: the writer thread dies if a write's waiting task is cancelled (seen once in
  3 test runs as a thread warning). This is pre-existing and not fixed here, because the
  writer is shared with the talk path.
- `api.py` (418 lines) and `store.py` (328) are over the 300-line guide. They need a split.
