# 41 - Interviewer mode: one question at a time, with one follow-up

Branch `feat/mock-interview` (uncommitted), session part. SHARED PROTOCOL v0.14
(`docs/contracts.md` §2.11; rewritten in place on 2026-12-09 and again on 2026-12-10 for
follow-ups, before it shipped). No schema change: the follow-up columns were already in
schema v10. Builds on doc 40 (planner), doc 17 (push-to-talk), doc 29 (text input) and doc
13 (barge-in). Scoring is doc 42.

## 1. What

A student opens the talk socket with `session.start` and an `interview_id`. The
interviewer greets them and reads question 1. The student answers in **pieces**: each
push-to-talk press (or typed message) is transcribed and ADDED to the answer, which comes
back whole as `interview.answer`. Buttons do the rest: next, redo, repeat, hint, skip,
end. With **follow-up questions** on (a setting, on by default), "next" on an answer first
asks a model whether it is complete. A partial answer gets ONE follow-up question, which
the student answers the same way. A normal conversation is unchanged.

## 2. Why

The first version guessed: the end of an answer from 3 s of silence, a model follow-up
after every turn, a nudge after 20 s, spoken commands. Each guess went wrong somewhere
(cutting a student who was thinking, "skip" heard inside a sentence). The student now
decides when to move on. Follow-ups came back in a controlled form: only when the
student presses next, at most one per question, the text checked by code, and any failure
simply moves on. A partly right answer gets one chance to be completed instead of being
marked down at once. The wait this adds after "next" is measured by
`scripts/interview_run.py`; see Known issues.

## 3. How

**Push-to-talk** means the student holds a button while speaking; releasing it ends the
turn at once (doc 17). The gateway forces `mode` to `ptt` for every interview.

**The responder swap.** `turns.py` normally hands a finished turn to `reply.py`'s
`Responder`. For an interview it builds `interviews/interviewer.py`'s `Interviewer`.
Barge-in only uses a few names on it (`cancel`, `turn_id`, `speaker`...). Any object with
those names works: this is *duck typing*.

1. **Start.** `interviewer.open_setup` checks the interview is this account's and still
   `planned`, and moves it to `live` with a guarded UPDATE. It also hands the session the
   talk model chain (`state.llm`) and the `follow_ups` setting, so `turns.py` is unchanged.
2. **The agent speaks first.** The *turn state machine* (`turn_state.py`) is one value
   saying what the agent is doing (idle, listening, thinking, speaking, cancelling), plus
   the legal moves. An interview may also go idle -> thinking: the agent opens a turn for
   the greeting and for every button (`TurnPipeline._agent_turn`).
3. **A piece.** The transcript reaches `Interviewer.add_piece` -> `flow.add_piece`:
   guardrail check, append, save, `interview.answer`. Nothing is said.
4. **A button** (`TurnPipeline.on_interview_command`): idle, it runs at once; while the
   interviewer speaks, its speech is cut first with barge-in's steps (its *cancellation
   token*, an `asyncio.Event` every step checks, is set); while a press is still being
   transcribed, the button is held and run right after the piece is added.
5. **The buttons** are in `interviews/flow.py`. The row changes and is saved BEFORE
   anything is said, so a cut speech or a dropped socket never loses an answer.
6. **The follow-up** (`flow._next`, `flow._judge`, `interviews/follow_up.py`). On next,
   with an answer and no follow-up yet on this question:
   - `interview.judging` is sent (the page shows "Thinking..." and allows only End).
   - The *judge* is one model request: it sees the question, the key points and the
     answer, and replies `{verdict, follow_up}`. It runs as an **asyncio task**: a
     coroutine started with `create_task` runs alongside the code that started it. So
     "Okay." is spoken WHILE the request is in flight, and the wait is not silent.
   - **One attempt, one deadline.** `asyncio.timeout(judge_timeout_s)` (4 s) wraps the
     whole provider chain: Groq, and Gemini if Groq fails over. When it fires, the stream
     is cancelled and its HTTP connection closed. There is no retry.
   - The reply is read by `lectures/model.py`'s `parse_reply`, shared with every analysis
     request: `json.JSONDecoder.raw_decode` reads exactly ONE JSON value from the first
     "{" and ignores anything after it (the cause of Observe's "trailing characters").
   - **Partial**: code checks the follow-up. One that repeats 4 words in a row from a key
     point (`hint_overlap_words`, the hints' rule) or is longer than
     `follow_up_max_chars` is replaced by a fixed line. It is saved (`follow_up_text`),
     sent as `interview.follow_up` and spoken. Pieces now fill `follow_up_answer`.
   - **Complete, no answer, timeout, any error** (provider, spend cap, bad JSON): logged,
     then the next question, exactly as with follow-ups off.
   - **Cut while judging** (End): the turn's token stops the request; `flow._next` sees
     the token set and changes nothing. A `finally` cancels the judge task in every case.
   During a follow-up: next always moves on (so at most one follow-up per question); redo
   clears only the follow-up's answer; skip clears it and keeps the original answer;
   repeat speaks the follow-up; hint and end as always.
7. **Ending** (`flow.end`, at most once) runs under `asyncio.shield`, so the database
   write finishes even if the socket's task is cancelled. Then scoring (doc 42) reads the
   answer and the follow-up's answer together.

## 4. When

At `session.start` with `interview_id`: the check, `live`, the greeting. At every
released press or typed message: one piece added. At every button: one agent turn. At
next on an answer, follow-ups on, no follow-up yet: one judge request (at most one per
question; none for an empty next or a skip). At an ending: the end, then scoring.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| The student moves on with buttons | Guess the end of an answer from silence | Cut thinking students; every guess was a new way to fail |
| Judge only when next is pressed | Judge after every piece, in the background | One request per piece instead of per question, plus cancel-and-rejudge logic, to save a wait not yet shown to matter |
| One attempt, 4 s for the whole chain | ModelCaller's retries and overload waits | A student waits through every retry; moving on is always safe |
| "Judging" as an interview event | A new turn state `judging` | Needs new moves in `turn_state.py` (frozen); the judge already runs inside the agent's own thinking turn |
| "Okay." spoken while the judge runs | Silence until the verdict | Up to 4 s of dead air after pressing next |
| Swap the responder at session start | A separate interview pipeline | Two copies of VAD, push-to-talk, barge-in and TTS wiring to keep in step |

## 6. Known issues

- One typed run, no speech (`docs/findings/interview/run_20261210-123856.txt`): 5
  judged nexts, 0 failures or timeouts, Groq answered in 439-678 ms; the wait from next to
  the follow-up or the next question was median 547 ms, worst 687 ms. One run is not a
  P50. With a voice, Piper's synthesis of the next line adds to it (not measured).
- The leak check only catches words copied from a key point. In that run a follow-up
  ("how a heavier object's inertia compares to that of a lighter one") all but named the
  missing point "a heavier object has more inertia than a lighter one", sharing only 3
  words in a row. A paraphrase gets through (the same limit as hints).
- Groq has no JSON mode here; a malformed reply means no follow-up (logged).
- `turns.py` still says "the interviewer calls no model" (line 164); it is frozen in this
  change, so the comment is fixed separately. `flow.py` is 294 lines.
