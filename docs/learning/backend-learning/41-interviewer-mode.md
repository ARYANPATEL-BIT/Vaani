# 41 - Interviewer mode: an interview on the live talk pipeline

Branch `feat/mock-interview` (uncommitted), session part. SHARED PROTOCOL v0.13 -> v0.14
(`docs/contracts.md` §2.11); INTERVIEW API stays v0.1 (section 7). No schema change. Builds
on doc 40 (planner and scoring), doc 29 (text input) and doc 13 (barge-in).

## 1. What

A student opens the talk socket with `session.start` and an `interview_id`. Vaani then
interviews them, by voice or typing. It greets them, asks one question at a time, asks at
most one follow-up, gives a hint when asked and moves on. When the interview ends, scoring
starts. The talk pipeline is reused as it is: VAD, endpointing, speech to text, Piper and
barge-in. A normal conversation does exactly what it did before.

## 2. Why

An interview needs everything talk already has: listening, interrupting, speaking. Building
a second pipeline would double the code that has to stay fast. So the interviewer takes
the responder's place, and talk code paths are unchanged. `on_frame`, the per-frame code,
was not edited. Measured with `scripts/measure_on_frame.py` (p50 in microseconds, three
runs each), before (HEAD) / after: idle silent 152.6 / 142.9 to 170.9, idle speech 170.9 /
153.0 to 160.3, busy silent 137.2 / 152.4 to 163.2. These are within run-to-run noise: an
earlier HEAD run of busy silent read 431 to 771 (`docs/findings/tuning/
measure_on_frame_20261208-221254.txt`, `-223554`, `-223559`, `-223603`).

## 3. How

**Plugging in without changing talk.** `turns.py`'s `TurnPipeline` hands a finished turn to
a "responder" and only ever calls a few names on it: `start`, `cancel`, `wait`, `turn_id`,
`transcript`, `speaker`, `remember`. In Python any object with those names will do. This
is called *duck typing*: if it walks like a duck, it is used as one. So the pipeline builds
`Responder` (reply.py) for talk or `Interviewer` (`interviews/interviewer.py`) for an
interview, once, at session start. Everything after that line is shared.

1. **Start** (`gateway.py`, `interviews/interviewer.py` `open_setup`). The interview must be
   this account's own and `planned`. A guarded UPDATE moves it to `live`
   (`interviews/store.py` `start`), so of two sockets racing for it only one wins. The reply
   language is forced to English.
2. **The agent speaks first.** The turn state machine (`turn_state.py`) normally allows only
   `idle -> listening`: the user always opens a turn. An interview machine
   (`agent_opens=True`) also allows `idle -> thinking`, so `TurnPipeline._agent_turn` can
   open a turn for the greeting and for the silence nudge. A talk machine still raises on it.
3. **Code drives, the model judges** (`interviews/flow.py`). Every line said is a canned
   English line from `[interview.lines]`, or a stored question, hint or checked follow-up.
   The order is code: greeting, question, maybe a follow-up, next question, closing. A
   student's turn is checked in this order:
   - Is it a command (`interviews/commands.py`)? It must be the whole utterance, at most 6
     words, after fillers like "please" are trimmed. "I'd skip the cache" is an answer.
   - Is it blocked by the guardrail (`persona.looks_like_injection`, as in talk)?
   - Otherwise it is an answer: stored at once (`store.save_answer`), with "Okay." said at
     once.
4. **The one model call** (`interviews/follow_up.py`). After a question's first answer, the
   live provider chain gets one question: complete, partial or no answer, plus a follow-up.
   Code decides the rest. A follow-up is asked only for "partial", and only once. It is
   replaced by a generic line if it repeats 4 words in a row of a key point, or is too long.
   The whole call, Gemini failover included, has `judge_timeout_s` (4 s). Any failure
   counts as "complete" and the interview moves on. Why not one long chat prompt? A chat
   model holding the key points could leak them, wander off the questions, or forget to
   ask one. Here it can only say one word and suggest one question, and code checks both.
5. **Barge-in.** Each reply has its own cancellation token, as in reply.py. If the student
   keeps talking while the judge runs, the judge is cancelled and nothing advances. Their
   new words join the same answer, which is judged again. `transcript` is always "", so a
   barge-in never carries an answer that is already stored.
6. **A longer end of turn.** Talk ends a turn after 700 ms of silence. Students pause to
   think, so an interview pipeline builds its `Endpointer` from a *copy* of the settings:
   3000 ms of silence, 120 s answers, 30 s to transcribe. The copy is made with pydantic's
   `model_copy`, so the shared object, and talk with it, never change. `finish_answer` calls
   the new `Endpointer.finish_now()`, which ends the open utterance at once: at the pending
   end if the silence window had started, otherwise at the current frame.
7. **English answers, one request** (`asr/runner.py`, `asr/groq.py`, `asr/whisper.py`).
   `transcribe` gained an optional `language`. For `answer_language` `en` the runner passes
   `"en"`, so Groq sends ONE forced request instead of the language pick's two. Whisper
   skips its detection pass. For Hindi and Hinglish nothing is passed, so behaviour is
   unchanged. The runner passes `language=` only when it is set, so talk calls
   `transcribe(pcm, cancel)` exactly as before (tested: same requests, same parameters).
8. **The cap.** Groq's per-process request cap now raises `AsrCapError`, still an
   `AsrError`. Talk handles it as before (`ASR_FAILED`). An interview's runner gets an
   `on_cap` callback instead: the interview says goodbye, ends with reason `asr_cap` and is
   scored, rather than hanging.
9. **Ending** (`flow.end`, at most once): completed, student_ended (the command, or the end
   route through `app.state.live_interviews`), disconnect (the socket closed) or asr_cap.
   The end runs under `asyncio.shield`, which lets the database write finish even when the
   socket's own task is being cancelled.
10. **Silence nudge.** The state machine's `on_change` hook starts a 20 s timer whenever the
    agent goes idle after a question or follow-up. Any other state cancels it. When it fires,
    the agent opens a turn and says "Take your time..." once. Nothing is skipped
    automatically.

## 4. When

At `session.start` with `interview_id`: the check, then `live`, then the greeting. On every
finished student turn: `Interviewer.start`. At most once per question: the judge. On 20 s
of silence: the nudge. At an ending: the end, then scoring (doc 40).

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Swap the responder at session start | A separate interview pipeline | Two copies of VAD, endpointing, barge-in and TTS wiring to keep fast and in step |
| Code drives the interview; the model returns a verdict | One long chat prompt that runs the interview | It could leak key points, skip questions or wander, and nothing could check it |
| Settings copies for the 3000 ms end of turn | A mode flag inside `Endpointer` | The flag would be read on every talk frame; a copy changes nothing on talk's path |
| `language` per call, passed only when set | A second recogniser instance for English | A second Whisper model in memory (gigabytes); a second Groq client would not share the cap |
| A timeout over the whole judge call | Rely on the provider's own `timeout_s` | That timeout is per HTTP step, so a slow stream plus failover could take tens of seconds |
| Phrase lists matched in code | Ask the model whether the student meant "skip" | Another paid call per turn, slower, and not deterministic |

## 6. Known issues

- Not run against a real model or a real voice yet: `scripts/interview_run.py` (typed, real
  Gemini and Groq) waits for a go. The 3000 ms silence and the 20 s nudge are not measured
  with students.
- If the student interrupts the NEXT question to finish the previous answer, those words
  are filed under the new question (`repeat` helps).
- Commands other than `finish_answer` are refused while the student is speaking (§2.10's
  rule). The phrase lists will miss some real transcriptions.
- `turns.py` grew from 509 to 588 lines, `gateway.py` to about 420: both were over the
  ~300 limit already.
- Found, not fixed (outside this PR's files): `db.py`'s writer thread dies if the code
  awaiting a write is cancelled, because it sets a result on a cancelled future. The
  interview end is shielded from it; other callers are not.
