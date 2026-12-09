# 41 - Interviewer mode: one question at a time, on the talk pipeline

Branch `feat/mock-interview` (uncommitted), session part. SHARED PROTOCOL v0.13 -> v0.14
(`docs/contracts.md` §2.11; v0.14 was rewritten in place on 2026-12-09, before it
shipped). No schema change. Builds on doc 40 (planner), doc 17 (push-to-talk), doc 29
(text input) and doc 13 (barge-in). Scoring is doc 42.

## 1. What

A student opens the talk socket with `session.start` and an `interview_id`. The
interviewer greets them and reads question 1. The student answers in **pieces**: each
push-to-talk press (or typed message) is transcribed and ADDED to the current answer,
which comes back whole as `interview.answer`. Buttons do the rest: next, redo, repeat,
hint, skip, end. Nothing moves on by itself. A normal conversation is unchanged.

## 2. Why

The first version tried to behave like a real interviewer: it guessed when an answer was
over (3 s of silence), asked a model whether to ask a follow-up, nudged after 20 s of
silence and listened for spoken commands. Every guess was a way to go wrong: cutting a
student who was thinking, a follow-up that hinted at the answer, "skip" heard inside a
sentence. The student now decides. That removed `commands.py`, `follow_up.py`, the nudge
timer, `Endpointer.finish_now` and the interview's own end-of-turn settings.

`on_frame`, the code run for every 20 ms of microphone audio, was not edited. Measured
with `scripts/measure_on_frame.py` (p50 in microseconds, three runs each): see Known
issues for the numbers and their run files.

## 3. How

**Push-to-talk** means the student holds a button while speaking; releasing it ends the
turn at once, with no silence to wait for (doc 17). The gateway forces `mode` to `ptt` for
every interview (`gateway.py`), so there is no hands-free open microphone to misfire.

**The responder swap.** `turns.py`'s `TurnPipeline` normally hands a finished turn to
`reply.py`'s `Responder`. For an interview it builds `interviews/interviewer.py`'s
`Interviewer` instead. Barge-in (`barge_in.stop_reply`) only uses a few names on it
(`cancel`, `turn_id`, `transcript`, `speaker`, `remember`). Any object with those names
works: this is *duck typing*.

1. **Start.** `interviewer.open_setup` checks the interview is this account's and still
   `planned`. A guarded UPDATE moves it to `live`, so two sockets cannot both start it.
2. **The agent speaks first.** The *turn state machine* (`turn_state.py`) is one value
   saying what the agent is doing (idle, listening, thinking, speaking, cancelling), plus a
   list of legal moves between them. Normally only the user opens a turn
   (idle -> listening). An interview machine also allows `-> thinking` from idle, and from
   cancelling. `TurnPipeline._agent_turn` uses that for the greeting and every button.
   `flow.greet` opens question 1 (saved, `interview.question`) BEFORE speaking. A student
   who presses during the greeting is already answering it.
3. **A piece.** A press ends, speech to text runs, and the transcript reaches
   `TurnPipeline._reply`. In an interview it does not start a reply. It calls
   `Interviewer.add_piece`, which runs `flow.add_piece`: guardrail check, append, save,
   send `interview.answer`. Then the state goes back to idle. Typed text takes the same path.
4. **A button** (`TurnPipeline.on_interview_command`) looks at the state first:
   - idle: it runs at once, as an agent-opened turn;
   - the interviewer is speaking: its speech is cut first, with barge-in's own steps. Its
     *cancellation token* (an `asyncio.Event` every step of that speech checks) is set,
     `audio.flush` tells the browser to go quiet, then the button runs;
   - a press is still being transcribed: the button is **held** in `_held` and run by
     `_run_held` right after that piece is added. So "next" pressed straight after
     releasing push-to-talk never loses the press's words;
   - push-to-talk is held down: refused.
5. **What each button does** is in `interviews/flow.py`: `next` (an empty answer acts as
   `skip`), `skip` (clears a partial answer, so what is stored is what is scored), `redo`,
   `repeat`, `hint` (records `hint_used`, which caps the score at 50%) and `end`. The row
   and the question index change, and are saved, BEFORE anything is said. So a cut speech
   or a dropped socket never loses an answer.
6. **Speech to text.** English answers send one forced-English request per press;
   Hindi and Hinglish keep the language pick (`asr/runner.py`, unchanged from step 4). An
   interview gets a 30 s transcription timeout, on a *copy* of `[asr]` made with pydantic's
   `model_copy`: talk's shared settings never change.
7. **Ending** (`flow.end`, at most once): completed, student_ended (button or the end
   route), disconnect, or asr_cap (the speech-to-text cap ran out). It runs under
   `asyncio.shield`, so the database write finishes even if the socket's task is being
   cancelled. Then scoring starts (doc 42).

## 4. When

At `session.start` with `interview_id`: the check, `live`, then the greeting. At every
released press or typed message: one piece added. At every button: one agent turn, held
first if a press is still being transcribed. At an ending: the end, then scoring. No model
request is made during the interview.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| The student moves on with buttons | Guess the end of an answer from silence, and judge it live | Cut thinking students, cost a model call per answer, and could leak key points in follow-ups |
| Push-to-talk only | Keep hands-free (VAD) as an option | One more path where background noise or a pause becomes a piece |
| Pieces appended to one answer | One press = one whole answer | A student who stops to think would have to say everything again |
| Hold a button while a press is transcribed | Refuse buttons until the transcript arrives | A quick "next" would fail, and the page would have to disable every button for about a second |
| Swap the responder at session start | A separate interview pipeline | Two copies of VAD, push-to-talk, barge-in and TTS wiring to keep fast and in step |

## 6. Known issues

- `on_frame` p50 (us), six runs each, before (HEAD copy) vs after, alternated
  (`docs/findings/tuning/measure_on_frame_20261209-005409`, `-005429`, `-005451`,
  `-005513`): idle silent 450-799 vs 402-824, idle speech 554-838 vs 736-835, busy silent
  409-819 vs 366-795. The ranges overlap: no difference, as expected for unedited code.
  All four were about 4x slower than a quiet run at 00:35 (`-003548`, 168-274): a
  "Silent" power plan straight after the test suite. Worth repeating on a quiet machine.
- Not run with a real voice or real speech to text yet; `scripts/interview_run.py` (typed,
  real Gemini) waits for a go.
- `turns.py` is 630 lines (509 on dev, 590 before this change): the button routing is new.
  It was over the ~300 limit before this PR, so splitting it is a separate change.
- A second button while one is held is refused, not queued.
