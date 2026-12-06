# 29 - Text input: a typed or signed message, answered like a spoken turn

> The browser's sign input was removed in feat/observe-trust (see git history); `user.text` is now typed text only (learning doc 34).

Branch `feat/lecture-quality` (from `dev`, uncommitted). SHARED PROTOCOL v0.12 -> v0.13
(`docs/contracts.md` section 2.10). Database schema v2 -> v3. Design:
`docs/design/lecture-mode-lld.md` section 15, "Feature 2: sign input".

## 1. What

The browser can now send `{"type": "user.text", "text": "..."}` on the conversation socket
instead of speaking. The server treats the text as the finished transcript of a turn and
answers it out loud, through the same reply path as speech. It is for people who type, or
who sign to a recogniser on their own device that turns the signs into text. Only the
backend is built, plus two limit constants in the frontend's contract file. There is no
text box yet.

## 2. Why

A spoken turn is the only way in today, so someone who cannot or does not want to speak
cannot use the agent at all. A text turn also skips the slowest part of a spoken turn. On
this laptop (large-v3 on the GPU), a spoken turn took p50 4,163 ms from the last word to
the first audio, of which about 3.1 s was endpointing and recognition. A text turn took
p50 1,311 ms from sending to the first audio, over 12 turns
(`docs/findings/text-input/latency_20261203.txt`).

## 3. How

Some terms first. A **turn** is one exchange: the user says (or now types) something,
and the agent answers. Each turn has a `turn_id`. The **turn state machine**
(`turn_state.py`) is one value saying what the agent is doing: idle, listening, thinking,
speaking or cancelling. Only certain moves are legal, for example idle to listening.
**Barge-in** means the user interrupting the agent: the reply is silenced
(`audio.flush`), what the user did not hear is **carried**, meaning kept and answered
with the next turn, and a new turn opens.

1. **The gateway** (`backend/vaani/gateway.py`) reads each JSON message. For `user.text`
   it only checks the shape, with the pydantic model `UserText` (`protocol.py`): `text`
   must be a string. Then it calls `TurnPipeline.on_user_text`. Audio frames take another
   branch and never reach this code, so the spoken path is not slowed.
2. **The checks** (`turns.py`, `_text_refusal`). The text is trimmed. It is refused with
   `BAD_MESSAGE` if it is empty, or longer than `[gateway] max_user_text_chars` (500).
   It is also refused if it comes less than `min_text_interval_ms` (1000) after the
   session's last accepted text: every message is a paid model request, and unlike
   speech, a program can send text in a loop. Finally, it is refused while the state is
   `listening`, because the user is mid-sentence: closing a spoken turn from outside
   would mean forcing the endpointer (the code that decides speech is over) shut halfway.
   A refusal changes nothing, and the log line never contains the text.
3. **The turn.** If the agent is idle, a turn opens (listening). If it is thinking or
   speaking, `on_user_text` calls the same `_interrupt` that a spoken barge-in and a
   push-to-talk press use, so the silencing and carrying work exactly as before. Any
   speech the barge-in judge was still weighing is passed on as silence, so it cannot
   interrupt the text's own reply a moment later.
4. **The answer.** The state moves to thinking. The server sends `transcript.final` with
   the text, so the page can draw a typed line exactly like a spoken one. Then it calls
   `_reply`, the same call a spoken transcript reaches. The input guardrail (pattern
   checks for prompt injection), the spend cap and the reply language all live behind
   `_reply`, in `reply.py`. So a text turn gets all three with no new code, and cannot
   skip any of them.
5. **The record.** `TurnLog.mark_text` (`turn_log.py`) notes the turn id. When the
   turn's row is written, its new `input` column says `text`. The migration
   `schema_v3.sql` adds that column, and `db.py` runs it once on start-up. Old rows get
   the default, `voice`. The turn's end time is stamped when the text arrives, so
   `end_to_first_audio_ms` measures text received to first audio. `turn_stats.py` now
   shows voice turns unless asked with `--input text` or `all`, so text turns do not
   skew the speech latency.

## 4. When

On every `user.text` message, after `session.start`, in hands-free and push-to-talk
sessions alike. The migration runs once, at the first server start on this code. It
already ran on `backend/data/vaani.db` during the latency check.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Reuse `_reply`, so guardrail, cap and language come for free | A separate text reply path | Two paths would drift; a new check added to one could be missed by the other, and a text turn could skip the guardrail |
| Refuse text while the user is speaking | Close the spoken turn and answer the text | Forcing the endpointer shut mid-utterance touches the riskiest timing code, for a rare case |
| `BAD_MESSAGE` with a specific message | New error codes such as `TEXT_TOO_LONG` | More constants for the frontend to mirror; the message already says what to do |
| A minimum gap per session (1000 ms) | No limit, relying on the process-wide cap | One client could use up the 200-request cap for everyone within seconds |
| A new `turns.input` column | Infer text turns from NULL `asr_ms` | A spoken turn whose ASR failed also has NULL `asr_ms`; the column says it outright |
| `on_user_text` inside `turns.py` (now 509 lines) | Split `turns.py` first | The split is its own change with its own risk; noted in PROJECT.md's known gaps |

## 6. Known issues

- No browser input yet; tested with fakes (`tests/test_user_text.py`, 13 tests) and the
  12-turn timing above, never in a real page.
- The spoken latency did not regress in three runs (p50 4,163 before; 4,370 and 4,081
  after), but 12 turns per run cannot rule out a change under about 300 ms.
- A text sent while the user is speaking is refused, not queued; the page must resend it.
- `turns.py` is 509 lines, `protocol.py` 397 and `gateway.py` 374: over the ~300 limit.
- The limits in `turnContracts.js` are copies; if `config.toml` changes, the page's
  warning is wrong, but the server still enforces its own values.
