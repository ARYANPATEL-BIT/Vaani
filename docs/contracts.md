# Vaani — Frontend/Backend Communication Contracts

This document describes the agreed interface between the frontend (Samyak)
and the backend (Aryan). Both sides should update this file when the
contract changes.

Status labels:
- **Agreed** — both sides have confirmed.
- **Proposed** — drafted by one side, awaiting confirmation.
- **Planned** — required by the build plan but not yet specified.

---

## 1. Health Check (Agreed)

Used by the frontend to verify the backend is reachable.

| Field    | Value                |
|----------|----------------------|
| Method   | `GET`                |
| Path     | `/health`            |
| Response | `{ "status": "ok", "version": "<semver>" }` |

Already implemented in `backend/vaani/app.py`.

---

## 2. WebSocket Audio Channel (Agreed)

Real-time bidirectional channel for voice conversation.

| Field       | Value                          |
|-------------|--------------------------------|
| Endpoint    | `ws://<host>/ws/session`       |
| Direction   | Bidirectional                  |
| Initiated by| Frontend                       |

**Current version: SHARED PROTOCOL v0.15.** This file is the source of truth
for version numbers; `backend/vaani/protocol.py` repeats the same history.
Only the PR that changes this file bumps the version.

| Version | Adds | Section |
|---|---|---|
| v0.1 | `session.start`, `session.started`, `session.end`, `error`; 640-byte 16 kHz mic frames | 2.1, 2.3 |
| v0.2 | Server → browser audio (`audio.start`, frames, `audio.end`); flush (`audio.flush`, `flush.ack`); dev-only `dev.flush` | 2.2, 2.3 |
| v0.3 | Transcripts (`transcript.partial`, `transcript.final`); a turn is one utterance; `ASR_FAILED` proposed | 2.4 |
| v0.4 | Agent turn (`turn.state`, `agent.text`, `agent.done`); `LLM_FAILED`, `INPUT_REJECTED` | 2.5 |
| v0.5 | `telemetry` for the Latency HUD (frontend proposal; the backend does not send it yet) | 2.6 |
| v0.6 | `audio.start` carries `sample_rate`; `speaking` starts with the first audio frame; `TTS_FAILED` | 2.2, 2.3, 2.5 |
| v0.7 | Barge-in. No new message. `dev.flush` removed; `audio.flush` can come during `thinking`, after `agent.done`, after `audio.end`; `flush.ack` may name a turn that is no longer current; `cancelling` → `listening` with a new `turn_id` | 2.3, 2.5, 2.7 |
| v0.8 | English replies. No new message or field. `agent.text` / `agent.done` can be Latin script; `audio.start.sample_rate` can change between replies of one session | 2.2, 2.5 |
| v0.9 | Push-to-talk. `session.start.mode` (`"vad"` default, or `"ptt"`); `session.started.mode`; `ptt.start`, `ptt.end`; `BAD_MESSAGE` also for a ptt message in a vad session | 2.3, 2.8 |
| v0.10 | Reply language. `session.start.reply_language` (`"any"` default, `"en"` or `"hi"`); `session.started.reply_language`; `BAD_MESSAGE` also for an unknown `reply_language` | 2.3, 2.5 |
| v0.11 | Sign-in. No new socket message or field. The `/ws/session` handshake is refused (HTTP 403) without an allowed `Origin` and a valid `vaani_session` cookie; `/auth/google`, `/auth/me`, `/auth/logout` HTTP routes; `AUTH_*` error codes (HTTP only) | 2.9 |
| v0.12 | Served personas. No new message or field. A server may serve only some personas (`served_personas`); a known persona it does not serve gets `PERSONA_NOT_SERVED` instead of `session.started` | 2.1, 2.3 |
| v0.13 | Text input (sign input). `user.text`: a finished typed or signed message, answered like a spoken turn (no VAD or ASR); barges in like speech; `BAD_MESSAGE` when empty, too long, too soon, or sent while the user is speaking | 2.3, 2.10 |
| v0.14 | Mock interview session, one question at a time (rewritten in place on 2026-12-09, before it shipped). `session.start.interview_id` (always push-to-talk); `interview.command` (`next`, `redo`, `repeat`, `hint`, `skip`, `end`); `interview.question`, `interview.answer`, `interview.hint`, `interview.ended`; `INTERVIEW_NOT_FOUND`, `INTERVIEW_NOT_STARTABLE`. The agent may open a turn itself (`turn.state thinking` from `idle`, or from `cancelling` after a button cut its speech) in an interview session only. A session without `interview_id` is unchanged | 2.3, 2.11 |
| v0.15 | Follow-up questions in the mock interview. `interview.judging` and `interview.follow_up` (at most one per question; afterwards `interview.answer` carries the follow-up's answer); during a follow-up, `next`, `skip`, `redo` and `repeat` act on it. Only for an interview whose `settings.follow_ups` is true (INTERVIEW API v0.3); any other interview session is exactly v0.14 | 2.11 |

### 2.1 Client → Server: Audio Frames (Agreed / Client Implemented)

The frontend captures microphone audio using AudioWorklet and sends it as binary
WebSocket messages.

| Parameter       | Value                                  |
|-----------------|----------------------------------------|
| Message type    | Binary                                 |
| Encoding        | Raw PCM, 16-bit signed little-endian (Int16LE) |
| Sample rate     | 16,000 Hz                              |
| Channels        | 1 (mono)                               |
| Frame duration  | 20 ms                                  |
| Samples/frame   | 320                                    |
| Bytes/frame     | 640 (320 samples × 2 bytes)            |
| Byte order      | Little-endian                          |
| Expected rate   | ~50 frames/second                      |

Each binary message is exactly 640 bytes. The frontend converts Float32 Web Audio
samples directly to Int16LE inside the dedicated AudioWorklet thread.

### 2.2 Server → Client: Audio Playback — SHARED PROTOCOL v0.6 (Proposed — pending Samyak)

The backend streams audio back as binary WebSocket frames, always between an
`audio.start` and that turn's `audio.end` (or `audio.flush`). The encoding is
the same as the upstream direction; **the sample rate is not fixed**: it is
the `sample_rate` declared by the most recent `audio.start`, and holds for
every frame until the matching `audio.end`.

| Parameter       | Value                                  |
|-----------------|----------------------------------------|
| Message type    | Binary                                 |
| Encoding        | Raw PCM, 16-bit signed little-endian (Int16LE) |
| Sample rate     | The `sample_rate` in `audio.start`: the rate of the voice speaking that reply, 22050 for every voice configured today (Piper, one voice per persona and language: `[tts.piper.voices]` in `backend/config.toml`); 16000 for the dev echo. v0.8: each reply's voice is picked by the script it is written in, so the rate can change between replies of one session, not only between sessions. Read it from every `audio.start` |
| Channels        | 1 (mono)                               |
| Frame duration  | 20 ms at the declared rate (882 bytes at 22050 Hz, 640 at 16000 Hz). Do not rely on the size: decode any even length |
| Bytes/sample    | 2                                      |
| Byte order      | Little-endian                          |

The frontend decodes incoming bytes as `Int16Array`, scales to Float32
(dividing by 32768), and schedules each chunk on the Web Audio clock for
gapless playback, **at the rate `audio.start` declared**. An `AudioBuffer`
can be created at any rate; the browser resamples it to the output device.

> **Frontend (gap closed 2026-10-06, PR #32)**: `ConversationPage.jsx` passes each
> `audio.start`'s `sample_rate` to `usePlaybackQueue`'s
> `setPlaybackSampleRate`, and every following frame is decoded at that rate
> (fixed in `feat(frontend): add turn UI states and error handling`). Before
> any `audio.start`, the queue falls back to `AUDIO_SAMPLE_RATE` (16000,
> `frontend/src/config.js`).

### 2.3 Control Messages (Agreed)

Control messages use JSON text frames (not binary).

#### Client → Server

| Type             | Payload                                                   | When                                             |
|------------------|-----------------------------------------------------------|--------------------------------------------------|
| `session.start`  | `{ "type": "session.start", "persona": "default", "mode": "vad", "reply_language": "any", "audio": { "sample_rate": 16000, "channels": 1, "frame_ms": 20 } }` | After WebSocket connects. `mode` (v0.9) is optional: `"vad"` (hands-free, the default) or `"ptt"` (push-to-talk, §2.8). `reply_language` (v0.10) is optional: `"any"` (the reply follows the user's language, the default), `"en"` or `"hi"` (every reply in that language, §2.5). Both are fixed for the whole session. `interview_id` (v0.14) is optional: run that mock interview (§2.11), always push-to-talk |
| `session.end`    | `{ "type": "session.end" }`                               | User ends conversation                           |
| `ptt.start`      | `{ "type": "ptt.start" }`                                 | v0.9, `ptt` sessions only: the user pressed speak (§2.8) |
| `ptt.end`        | `{ "type": "ptt.end" }`                                   | v0.9, `ptt` sessions only: the user pressed stop, sent after the press's last audio frame (§2.8) |
| `user.text`      | `{ "type": "user.text", "text": "<string>" }`             | v0.13, either mode: a finished typed message, answered as a turn (§2.10) |
| `interview.command` | `{ "type": "interview.command", "command": "next" \| "redo" \| "repeat" \| "hint" \| "skip" \| "end" }` | v0.14, an interview session only (§2.11): one of the interview's buttons |
| `flush.ack`      | `{ "type": "flush.ack", "turn_id": "<string>", "client_ts": <number> }` | As soon as the flushed turn's audio has stopped. `client_ts` is the browser's `performance.now()`; the server logs it but never subtracts it from its own clock. v0.7: by then a newer turn is usually current (a barge-in opens one at once); ack the flushed `turn_id` anyway |

`dev.flush` was removed in v0.7: barge-in replaced it. It now gets
`UNKNOWN_MESSAGE_TYPE`.

`persona` must be one of `default`, `tutor`, `support` (config.toml
`[personas]`); anything else gets `BAD_MESSAGE`. It must also be one this
server serves (v0.12, `served_personas` in config.toml; every persona unless
set, and only `default` in the Docker image); a known persona that is not
served gets `PERSONA_NOT_SERVED`, no session starts, and the socket stays
open for another `session.start`. `audio` must be exactly
`16000` / `1` / `20`; anything else gets `UNSUPPORTED_FORMAT`. `mode` must be
`"vad"` or `"ptt"`; anything else gets `BAD_MESSAGE`. `reply_language` must be
`"any"`, `"en"` or `"hi"`; anything else gets `BAD_MESSAGE`. A second
`session.start` on a live session changes nothing, its `mode` and
`reply_language` included: it is answered with the same `session.started`.

#### Server → Client

| Type             | Payload                                               | When                              |
|------------------|-------------------------------------------------------|-----------------------------------|
| `session.started`| `{ "type": "session.started", "session_id": "...", "mode": "vad", "reply_language": "any" }`  | Backend accepted session.start. `mode` (v0.9) is the session's input mode and `reply_language` (v0.10) its reply language: the ones in force even if a later `session.start` asked for others |
| `error`          | `{ "type": "error", "code": "<code>", "message": "..." }` | A problem report. Non-fatal: the connection stays open. Codes below |
| `audio.start`    | `{ "type": "audio.start", "turn_id": "<string>", "sample_rate": <number> }` | Before a turn's first audio frame. Every frame until the matching `audio.end` belongs to `turn_id` and is at `sample_rate` (v0.6) |
| `audio.end`      | `{ "type": "audio.end", "turn_id": "<string>" }`      | After a turn's last audio frame   |
| `audio.flush`    | `{ "type": "audio.flush", "turn_id": "<string>" }`    | Silence that turn at once: stop scheduled audio, drop its queued frames, fade out within 10 ms, reply `flush.ack`. Replaces `audio.end` for that turn; frames that still arrive for it must be discarded. v0.7: sent on barge-in (§2.7), and may come with no `audio.start` before it (cut while `thinking`), after `agent.done`, or after `audio.end` (all audio sent, still playing): stop playback in every case |

#### Error codes

Shape: `{ "type": "error", "code": "<code>", "message": "..." }`. Every code
is non-fatal and none carries a `turn_id`. `message` is for display; branch
on `code`.

| Code | Meaning | What follows |
|---|---|---|
| `SESSION_NOT_STARTED` | Audio or a message arrived before `session.start` | Nothing; send `session.start` |
| `UNSUPPORTED_FORMAT` | `session.start`'s audio settings are not 16000 / 1 / 20 | No `session.started` |
| `BAD_FRAME_SIZE` | A binary frame is not 640 bytes | The frame is dropped |
| `BAD_MESSAGE` | Not valid JSON, no `type`, a malformed known message, an unknown persona, `mode` or (v0.10) `reply_language`, or (v0.9) `ptt.start` / `ptt.end` in a `vad` session | The message is dropped |
| `UNKNOWN_MESSAGE_TYPE` | A `type` the server does not handle | The message is dropped |
| `ASR_FAILED` | The turn's final transcript could not be produced (recogniser error, or the `[asr].timeout_s` timeout) | No `transcript.final`; `turn.state idle` |
| `LLM_FAILED` | The agent could not answer: a provider error, a provider failing after it began answering, the spend cap, or an empty reply | No `agent.done`; `turn.state idle`. Must be shown to the user, never silence. The backend does **not** yet speak an apology; text only. Since feat/provider-chain, NOT sent when every talk provider was skipped or failed before answering: the reply is then the busy line (`[reply_language.busy]`, "Vaani is busy right now. Please try again in a minute."), as ordinary `agent.text`, audio and `agent.done` (section 8) |
| `INPUT_REJECTED` | The user's turn was blocked by the input guardrail before reaching the model | `turn.state idle`. The message is deliberately vague ("that turn wasn't processed") |
| `TTS_FAILED` | The reply could not be spoken (speech synthesis failed) | `audio.end` if audio had started, then `error`, then `turn.state idle`; no `agent.done` (v0.6) |
| `PERSONA_NOT_SERVED` | `session.start` named a persona that exists but is not served by this server (v0.12). `message` names the persona and the ones that are served | No `session.started`; the socket stays open, send `session.start` with a served persona |
| `INTERVIEW_NOT_FOUND` | v0.14: `session.start.interview_id` is unknown, or another account's interview | No `session.started`; the socket stays open |
| `INTERVIEW_NOT_STARTABLE` | v0.14: the interview is not `planned` (it already ran, or is still planning), another socket already started it, or this server cannot run interviews | No `session.started`; the socket stays open |

### 2.4 Transcripts — SHARED PROTOCOL v0.3 (Agreed)

Server → client, JSON text frames. Implemented on the backend in
`backend/vaani/protocol.py` (`TranscriptPartial`, `TranscriptFinal`).

| Type | Payload | When |
|---|---|---|
| `transcript.partial` | `{ "type": "transcript.partial", "turn_id": "<string>", "text": "<string>" }` | While the user is still speaking. Each one **replaces** the previous partial for that `turn_id`; it is not appended |
| `transcript.final` | `{ "type": "transcript.final", "turn_id": "<string>", "text": "<string>", "duration_ms": <number>, "language": "<string or null>" }` | Once per turn, after endpointing fires. Replaces the partial |

A final may arrive with no preceding partial, and may differ from the last
partial shown. The browser must handle both.

Backend notes (day 10):
- **A turn is one user utterance.** Its `turn_id` is created when speech
  starts. Partials, the final, and any echo audio for that utterance share it.
  This changes echo mode: `audio.start` / `audio.end` now come **once per
  utterance**, not once per session, and frames between utterances are not
  echoed.
- Partials are **off by default** (`[asr].partial_interval_ms = 0`), so today
  the browser receives finals only.
- A turn cut by a barge-in (`audio.flush`, §2.7) still gets its
  `transcript.final`, with its own `turn_id`. A cut during `thinking` can come
  before the transcript is ready, so that final arrives after `audio.flush`,
  often after the new turn's `listening`. It is still sent because the cut
  turn's words are carried: the next reply answers them together with the new
  turn. If its transcription fails, `ASR_FAILED` is sent instead and nothing
  is carried.
- `text` may contain Devanagari and Latin script in the same sentence.
- `duration_ms` is the length of the user's speech in the turn.

### 2.5 Agent turn — SHARED PROTOCOL v0.4 (Proposed — pending Samyak, agree as one block)

Server → client, JSON text frames. Implemented on the backend in
`backend/vaani/protocol.py` (`TurnStateMessage`, `AgentText`, `AgentDone`,
`ErrorCode`). Everything in this section is new in v0.4 and is meant to be
agreed **together**.

| Type | Payload | When |
|---|---|---|
| `turn.state` | `{ "type": "turn.state", "turn_id": "<string or null>", "state": "idle" \| "listening" \| "thinking" \| "speaking" \| "cancelling" }` | On every state change. `turn_id` is `null` only when `state` is `idle` |
| `agent.text` | `{ "type": "agent.text", "turn_id": "<string>", "delta": "<string>" }` | One streamed fragment of the reply. **Append** these (unlike `transcript.partial`, which replaces) |
| `agent.done` | `{ "type": "agent.done", "turn_id": "<string>", "text": "<string>" }` | The reply is complete; `text` is the full reply. A client may ignore it if it accumulated the deltas |

One normal turn traces `listening → thinking → speaking → idle`. The
`turn_id` is the user utterance's id, so the transcript and the reply share it.
A failed turn gets `error` then `turn.state idle`, and **no** `agent.done`. A
barged-in turn (v0.7, §2.7) traces `cancelling`, then `listening` with a
**new** `turn_id`. It gets no `agent.done`, unless the cut landed after
`agent.done` was already sent (the reply was complete but still playing).

Backend notes:
- **v0.6:** `speaking` starts when the reply's first **audio frame** is sent,
  and lasts until the backend estimates the browser has played the last one.
  So `agent.text` deltas arrive while the state is still `thinking`, and the
  text runs ahead of the audio. A spoken turn traces
  `listening → thinking → speaking → idle` with
  `audio.start … frames … audio.end` inside `speaking`.
- **v0.6:** replies are written entirely in Devanagari, English words too
  (the persona asks for it; the Hindi voice cannot read Latin-script
  Hinglish). The user's `transcript.final` stays in whatever script the
  recogniser produced, usually Latin.
- **v0.8:** except a reply to an all-English message: it is written in
  English, in **Latin script**, and spoken by the persona's English voice.
  So `agent.text` / `agent.done` can be either script; render both. A Hindi
  or mixed reply is still all Devanagari.
- **v0.10:** a session started with `reply_language` `"en"` or `"hi"` asks for
  every reply in that language: the server adds one line to the model's
  instructions, and the persona's voice for that language speaks the whole
  reply, whatever script it was written in. `"en"` replies are Latin script,
  `"hi"` replies Devanagari, as the model is asked; the model can still
  disobey, so render both scripts in every case. `"any"` is v0.8 unchanged:
  the reply follows the user's language and its first chunk's script picks the
  voice.
- **v0.7:** the backend is no longer half-duplex: speech while the agent is
  thinking or speaking is a barge-in (§2.7). `cancelling` is always
  followed by `listening`; `cancelling → idle` no longer exists.
- `ASR_FAILED`, `LLM_FAILED`, `INPUT_REJECTED` and `TTS_FAILED` are in the
  error-code table in §2.3, with every other code.

### 2.6 Telemetry — SHARED PROTOCOL v0.5 (Proposed — Frontend addition for Latency HUD)

Server → client, JSON text frames. Emitted after each turn or as stage spans settle.
Consumed by the frontend Latency HUD (Week 3, Day 1).

| Type | Payload | When |
|---|---|---|
| `telemetry` | `{ "type": "telemetry", "turn_id": "<string or null>", "stages": { "<stage_name>": <duration_ms> }, "total_ms": <number or null> }` | When a turn completes or stage measurements settle. Updates the frontend Latency HUD live |

Payload schema:
- `type`: Literal `"telemetry"` (also accepts `"telemetry.turn"` or `"telemetry.spans"`).
- `turn_id`: The turn identifier matching `transcript.final` / `agent.done`.
- `stages`: Key-value map of stage names to numeric durations in milliseconds (e.g. `vad`, `endpointing`, `asr`, `llm`, `tts`, `playback`). Can also be passed as an array of `{ name, duration_ms }`.
- `total_ms`: Total end-to-end latency from speech stop to audible response, or `null` if unmeasured.

Stage vocabulary (aligned with `backend/vaani/telemetry.py` constants):
- `vad`: Voice activity detection frame cost (`vad_decision` span).
- `endpointing`: Silence threshold wait (`turn_ended` span minus `speech_ended`).
- `asr`: Speech recognition decode latency (`asr_final` span).
- `llm`: Language model time-to-first-token (`llm_first_token` span).
- `tts`: Speech synthesis first audio chunk latency (`tts_first_audio` span).
- `playback`: Web Audio queue scheduling delay to speaker output (`playback_start` span).

Backend note (2026-10-06): the backend does **not** send `telemetry` yet.
`backend/vaani/protocol.py` has no model for it; the span names above exist
in `backend/vaani/telemetry.py` but are only logged server-side.

### 2.7 Barge-in — SHARED PROTOCOL v0.7 (Proposed — pending Samyak)

No new message. While `turn.state` is `thinking` or `speaking`, the server
judges the user's speech; once it reaches `[barge_in].min_speech_ms` (200 ms
from onset, config.toml) it is an interruption. The browser then receives,
in this order:

1. `audio.flush` for the agent's turn. **First**, because the user judges the
   interruption by when the speaker goes quiet. Stop playback, ack.
2. `turn.state cancelling` (agent's `turn_id`).
3. `turn.state listening` with a **new** `turn_id`: the user's interrupting
   speech is that turn, from its first sound.

No frame for the agent's turn is sent after `audio.flush`. What the browser
must handle that v0.6 never produced:

- `audio.flush` with no `audio.start` before it (cut while `thinking`).
- `agent.done`, then `audio.flush` (the reply was complete, still playing).
- `audio.end`, then `audio.flush` for the same turn (all audio sent, still
  playing): stop it anyway.
- The `flush.ack` names a turn that is no longer current. Send it anyway; the
  server accepts it.

```mermaid
sequenceDiagram
    participant U as User
    participant B as Browser
    participant T as Server (turns.py / barge_in.py)
    participant P as Provider chain
    participant S as Synthesis
    U->>B: speaks over the agent
    B->>T: mic frames
    Note over T: VAD speech_started, then 200 ms of speech judged
    T->>B: 1. audio.flush (agent turn)
    B->>U: playback stops (10 ms fade)
    Note over T,S: same instant: the reply's cancel token is set
    T--xP: 2. stream closed (race against cancel.wait())
    T--xS: 3. synthesis in flight discarded, no more frames
    T->>B: 4. turn.state cancelling, then listening (new turn_id)
    Note over T: 5. the speech so far, pre-roll included, opens the new turn
    Note over T: history keeps only what the user heard
    B->>T: flush.ack (agent turn)
```

The spec's diagram ("Sequence -- Conversation turn with barge-in", complete
documentation PDF, p. 23) draws "Stop playback" last, after "Cancel stream"
and "Flush queue". This diagram supersedes it; the PDF has not been edited.

### 2.8 Push-to-talk — SHARED PROTOCOL v0.9 (Implemented: backend #46, frontend fix/frontend-demo)

A session is in one of two input modes, chosen by `session.start.mode` and
fixed until the socket closes:

- `vad` (the default): hands-free, as before v0.9. Speech opens a turn, 700 ms
  of silence ends it, speech over the agent is judged as a barge-in (§2.7).
- `ptt`: the user's presses open and end turns. The server's endpointing and
  speech-judged barge-in are off.

**The client's rule in `ptt` mode:** send audio frames **only** between
`ptt.start` and `ptt.end`, and send `ptt.end` **after** the press's last
frame, so the end of the speech still in the AudioWorklet is not cut off.
Frames on one WebSocket arrive in the order they were sent, so every frame
sent before `ptt.end` is part of the turn.

What the server does:

1. `ptt.start` while `idle`: `turn.state listening` with a new `turn_id`.
   The turn's audio starts at the first frame after `ptt.start`; there is no
   pre-roll.
2. `ptt.start` while `thinking` or `speaking`: a barge-in, the same messages
   in the same order as §2.7 (`audio.flush` first, then `cancelling`, then
   `listening` with a new `turn_id`). It happens on the press, not after
   200 ms of speech.
3. `ptt.end`: the turn ends at once, with no 700 ms silence wait. Then the
   usual turn: `thinking`, `transcript.final`, `agent.text`, audio, `idle`.
   `transcript.final.duration_ms` is the length of the press.
4. An **empty press** (less voiced audio than `[endpoint].min_utterance_ms`,
   40 ms in config.toml, or no frames at all) is not transcribed:
   `turn.state idle`, with no error. One exception, as in `vad` mode: if that
   press cut off a reply the user had heard none of, the cut question is
   answered now, so the state goes `thinking` and later `idle`.
5. A press longer than `[endpoint].max_utterance_ms` (30 s) ends as if
   `ptt.end` had come at that moment.

Every other case:

| Case | What the server does |
|---|---|
| `ptt.end` with no press open | Ignored (logged). Nothing is sent |
| `ptt.start` while a press is open (a key held down repeats `keydown`) | Ignored (logged). The open press goes on |
| Audio frames outside `ptt.start` … `ptt.end` | Dropped, no error. The client should not send them |
| Socket closed during a press | The press's audio is discarded; nothing is transcribed |
| `ptt.start` / `ptt.end` in a `vad` session | `BAD_MESSAGE`; the session carries on in `vad` mode |
| A second `session.start` | Nothing changes, `mode` included: the same `session.started` again |

```mermaid
sequenceDiagram
    participant U as User
    participant B as Browser
    participant T as Server (turns.py / ptt.py)
    U->>B: presses speak (agent speaking)
    B->>T: ptt.start
    T->>B: audio.flush (agent turn), cancelling, listening (new turn_id)
    B->>T: mic frames, only while pressed
    U->>B: presses stop
    B->>T: last frame, then ptt.end
    T->>B: thinking, transcript.final, agent.text, audio ..., idle
```

### 2.9 Sign-in — SHARED PROTOCOL v0.11 (Proposed — backend implemented, frontend pending)

Only Google accounts on the server's allowlist can use the app. The browser
signs in over HTTP **before** opening the socket; the socket itself gains no
message or field.

**Signing in.** Google's sign-in button gives the browser an ID token
(a JWT signed by Google). The browser sends it to `POST /auth/google` with
`credentials: "include"`. On success the server sets the cookie
`vaani_session`: `HttpOnly`, `SameSite=Lax`, `Path=/`, `Max-Age` =
`[auth] cookie_days` days, `Secure` when `[auth] secure_cookie` is true. The
browser sends it by itself from then on, including on the WebSocket upgrade.

**The handshake.** Before accepting `/ws/session` the server checks:

1. the `Origin` header is exactly one of `[auth] allowed_origins`, and
2. `vaani_session` is present, correctly signed, unexpired, and its email is
   still in the allowlist.

If either fails the server **refuses the upgrade with HTTP 403**: no socket
opens and no message is sent. A browser cannot read that status; it sees the
socket's `error` and then `close` with code 1006, without `open` ever firing.
The client should then call `GET /auth/me`; on 401, send the user to sign in.

With `[auth] enabled = false` neither check runs (v0.10 behaviour) and
`/auth/me` answers `200 { "email": null, "name": null }`.

With `[auth] allow_all_emails = true` (default false) there is no allowlist: any Google account with `email_verified` signs in, and check 2 drops the allowlist part (signature and expiry only); no response shape changes.

**HTTP routes.** Errors use the socket's error shape,
`{ "type": "error", "code": "...", "message": "..." }`. Browsers on another
origin need `credentials: "include"`; the server's CORS allow-list is
`[auth] allowed_origins`.

| Route | Request | Success | Errors |
|---|---|---|---|
| `POST /auth/google` | JSON `{ "credential": "<Google ID token>" }`, from an allowed `Origin` | `200 { "email", "name" }` + `Set-Cookie: vaani_session=…` | `401 AUTH_INVALID_TOKEN` (bad signature, audience, issuer or expiry); `403 AUTH_EMAIL_UNVERIFIED`; `403 AUTH_NOT_ALLOWED` (email not on the allowlist); `403 AUTH_BAD_ORIGIN`; `503 AUTH_UNAVAILABLE` (Google's certificates could not be fetched; try again); `404` when auth is disabled |
| `GET /auth/me` | the cookie | `200 { "email", "name" }` | `401 AUTH_REQUIRED` |
| `POST /auth/logout` | from an allowed `Origin` | `204`, cookie cleared | `403 AUTH_BAD_ORIGIN` |

```mermaid
sequenceDiagram
    participant G as Google
    participant B as Browser
    participant S as Server (auth.py, gateway.py)
    B->>G: user picks an account (sign-in button)
    G->>B: ID token
    B->>S: POST /auth/google { credential }
    S->>G: fetch Google's public certificates
    S->>B: 200 { email, name } + Set-Cookie vaani_session
    B->>S: WebSocket upgrade /ws/session (Origin + cookie)
    S->>B: 101 accepted (or 403 refused: no socket)
    B->>S: session.start ... (unchanged)
```

### 2.10 Text input — SHARED PROTOCOL v0.13 (Implemented: backend feat/lecture-quality; frontend: the Write in box on `/talk`)

For users who type instead of speaking (the browser's sign input that also sent it was
removed in feat/observe-trust; see git history). `{ "type": "user.text", "text": "<string>" }`, in a `vad` or a `ptt` session.

**What the server does.** It treats `text` (spaces trimmed from both ends) as the finished
transcript of a turn: no VAD, no endpointing, no ASR. The turn then runs exactly like a spoken
one: the input guardrail (`INPUT_REJECTED`), the spend cap (`LLM_FAILED`), the session's reply
language, the history and the turn's database row (`turns.input = 'text'`).

**Messages, agent idle:** `turn.state listening` (a new `turn_id`), `turn.state thinking`,
`transcript.final` `{ turn_id, text, duration_ms: 0, language: null }`, then the reply as
in §2.5.

**Messages, agent thinking or speaking:** a barge-in, as in §2.7: `audio.flush` for the agent's
turn, `turn.state cancelling`, `turn.state listening` (a new `turn_id`), then as above. Words of
a cut turn whose reply was not heard are answered together with the text, before it.

**Refused** with `error` `BAD_MESSAGE`, and nothing else happens (no turn, no state change):

| Case | `message` |
|---|---|
| `text` missing or not a string | `user.text needs a string 'text'` |
| empty after trimming | `user.text is empty` |
| longer than `[gateway] max_user_text_chars` (500) after trimming | `user.text is <n> characters; the limit is 500` (never cut short) |
| the user is speaking (`turn.state listening`: a spoken turn or a ptt press is open) | `you are speaking: send text after your turn has ended` |
| less than `[gateway] min_text_interval_ms` (1000) after the last ACCEPTED `user.text` of the session | `user.text sent too soon: wait 1000 ms between messages` |

With `[llm]` off it gets `LLM_FAILED` (`no language model`); before `session.start`,
`SESSION_NOT_STARTED`. The two limits are mirrored for the page in
`frontend/src/turnState/turnContracts.js`; the server's values win.

### 2.11 Mock interview session — SHARED PROTOCOL v0.14, follow-ups v0.15 (Implemented: backend and frontend, feat/mock-interview)

The interview itself (INTERVIEW API, section 7, plans it and scores it). It runs on the same
socket and pipeline as a conversation, **one question at a time, and only the student moves
on**: the student answers in pieces (push-to-talk presses, or typed `user.text`), each piece
is ADDED to the current answer, and a button moves on. Nothing advances on its own: no
silence nudge, no spoken commands. With follow-up questions on (the interview's
`settings.follow_ups`, §7), `next` on an answer may first bring ONE follow-up question (see
**Follow-ups** below). Everything in §2.4 to §2.10 still applies; this section lists only what
differs.

**Starting.** `session.start` with `"interview_id": "<id from POST /api/interviews>"`. The
interview must be the signed-in account's own (with `[auth] enabled = false`, every request
is `local`) and `planned`, else `INTERVIEW_NOT_FOUND` / `INTERVIEW_NOT_STARTABLE` and no
session starts. On success it becomes `live` (GET `/api/interviews/{id}`), and
`session.started` comes as usual with **`mode: "ptt"`** (an interview is always push-to-talk,
§2.8, or typed, whatever `mode` asked for; there is no hands-free mode) and
**`reply_language: "en"`** (the interviewer speaks English in v1, whatever the student answers
in). Then **the agent speaks first**: `turn.state thinking` with a new `turn_id` straight
from `idle` (legal only in an interview session), `interview.question` for question 0 (it is
open from now: a press during the greeting already answers it), the greeting and the question
as `agent.text` (and audio), `agent.done`, `turn.state idle`.

**Server → client events** (alongside the usual turn messages; none carries a `turn_id`):

| Type | Payload | When |
|---|---|---|
| `interview.question` | `{ "type": "interview.question", "index": 0, "total": 6, "text": "..." }` | A question opens (`index` 0-based), before it is spoken |
| `interview.answer` | `{ "type": "interview.answer", "index": 0, "text": "..." }` | After every piece: the WHOLE answer so far. After `redo`: `"text": ""`. After `interview.follow_up` for this `index`: the whole answer to the FOLLOW-UP |
| `interview.judging` | `{ "type": "interview.judging", "index": 0 }` | v0.15. `next` on an answer is being judged (follow-ups on only). Ends with `interview.follow_up`, `interview.question`, `interview.ended`, or the turn being cut (`turn.state cancelling`) |
| `interview.follow_up` | `{ "type": "interview.follow_up", "index": 0, "text": "..." }` | v0.15. The one follow-up question on question `index`, before it is spoken. The question stays open |
| `interview.hint` | `{ "type": "interview.hint", "index": 0, "text": "..." }` | A hint was given. It caps that question at 50% (`[interview] hint_cap`) |
| `interview.ended` | `{ "type": "interview.ended", "reason": "completed" \| "student_ended" \| "asr_cap", "answered": 3, "total": 6 }` | The interview is over; scoring has started (poll `GET /api/interviews/{id}`) |

The interviewer's own words arrive as `agent.text` / `agent.done` (and audio), exactly as a
reply; show them as the interviewer's lines. After `interview.ended` the socket stays open but
nothing more is recorded and buttons do nothing: send `session.end`.

**Answering.** Each push-to-talk press (`ptt.start` … `ptt.end`, at most `[endpoint]
max_utterance_ms`, 30 s) is transcribed when it ends and added to the current answer;
`user.text` is added the same way. Either way: `turn.state listening`, `thinking`,
`transcript.final`, `interview.answer`, `idle`. The interviewer says nothing to a piece. A
piece blocked by the guardrail gets `INPUT_REJECTED` and is not added. A press whose
transcription fails (`ASR_FAILED`) adds nothing. `user.text` sent while a press is still being
transcribed is `BAD_MESSAGE` ("your last answer is still being transcribed: send it in a
moment"). English answers (`answer_language` `en`) cost one forced-English speech-to-text
request per press; Hindi and Hinglish use the recogniser's own language pick.

**Buttons** (`interview.command`):

| `command` | Effect |
|---|---|
| `next` | With an answer: the next question is opened and spoken (follow-ups on: judged first, see below). With an empty answer: exactly as `skip`, never judged. During a follow-up: always the next question |
| `skip` | The question is skipped (0 points); a partial answer is cleared. Then the next question. During a follow-up: the follow-up's answer is cleared, the original answer is KEPT (still answered), then the next question |
| `redo` | The answer is cleared: `interview.answer` with `""`. Nothing is spoken. During a follow-up: only the follow-up's answer is cleared |
| `repeat` | The question is spoken again (no new `interview.question`). During a follow-up: the follow-up is spoken again |
| `hint` | `interview.hint`, and the hint is spoken; the question is capped at 50%. A question with no stored hint: a spoken line saying so, no `interview.hint`, no cap |
| `end` | The closing line, then `interview.ended` `student_ended` |

`next` or `skip` on the last question ends the interview: `completed`. Each button runs as a
turn the agent opens (`turn.state thinking`, its lines, `idle`; for `redo` just `thinking`,
`idle`), depending on what is happening when it arrives:

- **idle**: at once.
- **The interviewer is speaking** (or about to): its speech is cut first, exactly as a
  barge-in cuts a reply (§2.7: `audio.flush` first, `turn.state cancelling`), then the
  button's turn goes `cancelling` → `thinking` (legal in an interview session only).
- **A press is still being transcribed**: the button waits, and runs right after that piece
  is added, so "next" pressed right after releasing push-to-talk keeps the press's words. A
  second button while one waits is `BAD_MESSAGE`.
- **Push-to-talk is held** (`listening`): `BAD_MESSAGE` ("release push-to-talk first").

`interview.command` outside an interview session, or with another `command`, is
`BAD_MESSAGE`. The interviewer never reveals the key points or the model answer.

**Follow-ups** (v0.15; only when the interview's `settings.follow_ups` is true; false, or an
interview planned before the setting existed: none of this happens and no model request is
made). `next` on a question with a non-empty answer and no follow-up yet makes ONE judge
request (`[llm]`'s chain: Groq, Gemini on failover; one attempt; the process's spend cap;
everything within `[interview] judge_timeout_s`, 4 s). The button's turn then sends
`interview.judging`, speaks a short acknowledgement ("Okay.") while the request runs, and:

- **partial**: `interview.follow_up`, then the follow-up is spoken, `agent.done`, `idle`. The
  question stays open: pieces now build the follow-up's answer (`interview.answer`), and the
  next `next` always opens the next question. At most one follow-up per question.
- **complete, no_answer, any failure or timeout**: the next question, exactly as without
  follow-ups (`interview.question`, spoken). The failure is logged on the server; the client
  is told nothing more.
- **the turn is cut while judging** (any button or press): the request is stopped, nothing
  changes, and the cutting button runs as usual. The page disables everything but `end`
  while judging, so in practice only `end` cuts it.

A follow-up never contains the key points: one that repeats `[interview] hint_overlap_words`
(4) words in a row from a key point, or is longer than `follow_up_max_chars`, is replaced by
a fixed line ("Can you say a bit more about that?"). Both answers are stored as they change
and scored together (§7).

**Ending.** `interview.ended` reasons: `completed` (after the last question), `student_ended`
(the `end` button, or `POST /api/interviews/{id}/end` while live), `asr_cap` (this server's
speech-to-text request cap ran out: the interview stops, says so, and scores what was
answered; no `ASR_FAILED` is sent for that press). A socket that closes mid-interview ends it
as `disconnect` (no message: the socket is gone). There is no resume. Every answer is stored
each time it changes, so each ending is scored with every answer given so far, including a
partial answer to the open question (and to its follow-up).

---

## 3. Future Contracts (Planned)

None at the moment. The voice enrolment API planned for week 4 is now section 4.

---

## 4. Voice studio API — STUDIO API v0.1 (Implemented: feat/voice-studio)

The phase 2 voice studio (`studio/voice_studio/`) is a **separate server**
(its own process, `127.0.0.1:8100` from `studio/config.toml`). The browser
reaches it on the page's own origin: Vite forwards `/studio` to it
(`frontend/vite.config.js`), as it forwards `/auth` and `/ws` to the backend.

**Why its own version.** The backend never sees these routes and
`backend/vaani/protocol.py` does not define them, so they are versioned on
their own, starting at STUDIO API v0.1. The SHARED PROTOCOL version (section
2) is unchanged.

**Sign-in.** Every route except `GET /studio/health` needs the backend's
`vaani_session` cookie (section 2.9), checked with the backend's own code and
secret. No valid cookie: `401 AUTH_REQUIRED`. `POST` and `DELETE` also need an
`Origin` in `[auth] allowed_origins`, else `403 AUTH_BAD_ORIGIN`. Errors use
the same shape: `{ "type": "error", "code": "...", "message": "..." }`, where
`message` is written for the user (what went wrong and how to fix it).

| Route | Request | Success | Errors |
|---|---|---|---|
| `GET /studio/health` | nothing | `200 { "status": "ok", "model_loaded", "device", "vram_allocated_mib", "vram_peak_mib" }` (VRAM `null` on CPU) | none |
| `GET /studio/voice` | the cookie | `200 { "enrolled", "enrolled_at" (ISO 8601 UTC or null), "consent_text", "limits": { "sample_min_s", "sample_max_s", "challenge_max_s", "max_script_chars", "generations_left_today" } }` | `401` |
| `POST /studio/challenge` | no body | `200 { "phrase": "<5 random words>", "expires_in_s" }`; replaces any earlier phrase | `401`, `403` |
| `POST /studio/enrol` | multipart: `sample` (audio file, 10 to 30 s), `challenge` (audio file, the phrase read aloud), `consent_text` (exactly the `consent_text` from `GET /studio/voice`) | `200 { "enrolled": true, "enrolled_at", "duration_s", "snr_db", "challenge_match", "speaker_similarity" }` | `422 STUDIO_CONSENT_REQUIRED`; `409 STUDIO_NO_CHALLENGE` (none issued, or expired: ask for a new one); `413 STUDIO_FILE_TOO_LARGE`; `422 STUDIO_BAD_AUDIO`, `STUDIO_BAD_LENGTH`, `STUDIO_LOW_SNR`, `STUDIO_CHALLENGE_MISMATCH`, `STUDIO_SPEAKER_MISMATCH` |
| `POST /studio/generate` | JSON `{ "script": "..." }` | `200 audio/wav` (24 kHz mono 16-bit), header `X-Generation-Id` | `403 STUDIO_NOT_ENROLLED`; `422 STUDIO_SCRIPT_EMPTY`, `STUDIO_SCRIPT_TOO_LONG`, `STUDIO_SENTENCE_TOO_LONG`; `429 STUDIO_CAP_REACHED`; `409 STUDIO_BUSY` (another generation is running); `503 STUDIO_GPU_BUSY` (GPU out of memory, retry later); `503 STUDIO_MODEL_UNAVAILABLE`; `500 STUDIO_FAILED` |
| `DELETE /studio/voice` | no body | `200 { "deleted": true }` (`false` if nothing was enrolled) | `409 STUDIO_BUSY` (a generation is running) |

Notes:

- Enrolment checks run in the order of the error list, cheapest first, and a
  refused enrolment stores nothing. A phrase is spent by a successful
  enrolment; after `STUDIO_NO_CHALLENGE` the client asks for a new one.
- `POST /studio/generate` splits the script into sentences; a sentence with any
  Devanagari is spoken as Hindi, any other as English. Closing the request
  cancels it: the studio stops before the next sentence and stores nothing.
- The WAV's `comment` tag carries a provenance note (generation id, time,
  model, script sha256), and the audio carries Resemble's Perth watermark.
- Limits (lengths, caps, thresholds) come from `studio/config.toml`; read the
  live values from `GET /studio/voice`, do not hard-code them.

---

## 5. Lecture mode API (Vaani Observe) — LECTURE API v0.10 (Implemented: feat/lecture-mode-core, feat/lecture-quality, feat/observe-analysis, feat/observe-ui, feat/notes-history, feat/observe-trust, fix/observe-pauses, feat/interview-questions, feat/topic-completion, feat/provider-chain)

Vaani Observe (lecture mode in the code) listens to a session and reports on it
against its plan; the agent never speaks. Design: `docs/design/lecture-mode-lld.md`. Served by the backend
itself (`backend/vaani/lectures/api.py`), under `/api/lectures`, only when
`[lecture] enabled` and `[db] enabled` are both true.

**Why its own version.** These are HTTP routes; the socket gains no message or field,
so the SHARED PROTOCOL version (section 2) is unchanged, as for the studio (section 4).

**Sign-in.** Every route needs the `vaani_session` cookie (section 2.9), else
`401 AUTH_REQUIRED`; every non-GET route also needs an `Origin` in `[auth]
allowed_origins`, else `403 AUTH_BAD_ORIGIN`. Both are checked before the body. With
`[auth] enabled = false` every lecture belongs to one owner. Errors use the shared
shape `{ "type": "error", "code": "...", "message": "..." }`; a body that fails field
validation gets FastAPI's own `422 { "detail": [...] }`.

**Owner-only.** A lecture is visible only to the account that created it. Any other
account gets `404 LECTURE_NOT_FOUND`, exactly as for an id that does not exist.

Times are ISO 8601. A time sent without an offset is read in the server's `[llm]
timezone` (`Asia/Kolkata`); times are returned with their offset.

| Route | Request | Success | Errors |
|---|---|---|---|
| `POST /api/lectures` | JSON `{ "title", "subject", "purpose", "audience", "expectations", "report_language", "scheduled_start", "scheduled_end", "topics": [{ "name", "scope_note" (optional) }] }`. `purpose`: `"classroom"` (the only value today; anything else gets FastAPI's 422). `report_language` (v0.6, optional): `"en"` (the default) or `"hi"`, the language the model writes the report's text in (see the report); anything else gets FastAPI's 422. `audience`: non-empty free text. `expectations`: optional free text (`""` or left out), at most `[lecture] max_expectations_chars` (1000); empty, the analysis infers them (see the report's `expectations`). One to `[lecture] max_topics` (12) topics. `scope_note`: what part of the topic this session covers ("only the introduction today, the rest next class"), `""` when absent, at most `[lecture] max_scope_note_chars` (300). A topic has no planned minutes | `201 { "id" }`, status `recording` | `422 LECTURE_BAD_PLAN` (end not after start, more than `max_topics` topics, `expectations` or a `scope_note` too long) |
| `POST /api/lectures/{id}/upload?recording_started_at=` | the whole recording as the raw request body (not multipart; any `Content-Type`): webm/opus, wav, mp3 or m4a. `recording_started_at` (optional): wall clock at the recording's first sample | `202 { "chunks", "duration_ms" }`; split into chunks and queued. Each chunk is cut in a pause (`[lecture] split_min_pause_ms` without speech) after `chunk_seconds` (30), never longer than `max_chunk_seconds` (45): with no pause by then, it is cut there | `409 LECTURE_CONFLICT` (not `recording`, or audio already sent); `413 LECTURE_TOO_LONG` (over `max_upload_mb` or `max_lecture_minutes`); `422 LECTURE_BAD_AUDIO` (empty, or not decodable) |
| `POST /api/lectures/{id}/chunks?seq=&offset_ms=&recording_started_at=` | one chunk as the raw body. **Each chunk must be a complete, decodable file** (a WAV, or a whole webm with its header): MediaRecorder's timeslice blobs after the first are not. `seq` from 0, `offset_ms` where it starts in the lecture | `202 { "seq", "duplicate" }`; a `seq` already received is ignored and answers `duplicate: true` | `409 LECTURE_CONFLICT` (not `recording`); `413 LECTURE_TOO_LONG` (`offset_ms` past `max_lecture_minutes`, or body over `max_upload_mb`); `422 LECTURE_BAD_AUDIO` (empty body). A chunk that does not decode is not refused here: it fails in the background and is reported as a gap |
| `POST /api/lectures/{id}/finish` | no body, or (v0.9) `{ "completed_topics": [<plan idx>, ...] }`: the topics the teacher completed (the upload form sends it; the others continue next class) | `202 { "status": "processing" }`; analysis starts once every chunk is done or failed AND (v0.9) the completion answer is in. With a body it is in at once (`completion.state` `teacher`). Without one the lecture is `waiting`: answer with `POST .../completion`; at `[lecture] completion_wait_s` (300 s) after finish the server stores `timeout` (every topic not completed) and starts the analysis anyway | `409 LECTURE_NOT_READY` (no audio yet); `409 LECTURE_CONFLICT` (already finished); `422 LECTURE_BAD_PLAN` (an index that is not a planned topic) |
| `POST /api/lectures/{id}/completion` | v0.9. `{ "completed_topics": [<plan idx>, ...] }`, or `{ "skip": true }` (every topic not completed) | `202 { "completion": "teacher" \| "skipped" }`; the analysis starts once every chunk is done | `409 LECTURE_CONFLICT` (not waiting: answered before, timed out, or never finished); `422 LECTURE_BAD_PLAN` (an index that is not a planned topic); `404 LECTURE_NOT_FOUND` |
| `GET /api/lectures` | the cookie | `200 [{ "id", "title", "subject", "purpose", "audience", "status", "scheduled_start", "created_at" }]`, newest first | none |
| `GET /api/lectures/{id}` | the cookie | `200 { "id", "title", "subject", "purpose", "audience", "expectations", "report_language", "scheduled_start", "scheduled_end", "recording_started_at", "status", "error", "created_at", "topics": [{ "idx", "name", "scope_note", "completed" }], "completion", "chunks": { "queued", "done", "failed" }, "transcribed_locally", "report" }`. `status`: `recording`, `processing`, `ready` or `failed` (then `error` says why). `report` is null until `ready`. v0.9: `topics[*].completed` is true, false, or null (not answered yet, or a lecture finished before v0.9); `completion` is `{ "state": "waiting" | "teacher" | "skipped" | "timeout", "deadline" }` (`deadline`, ISO 8601, only while `waiting`: when the analysis starts on its own), or null (still recording, or finished before v0.9). v0.10: `transcribed_locally` is true once any chunk was transcribed by the server's own faster-whisper instead of Groq (the speech-to-text fallback, section 8), else false (every lecture from before v0.10 too) | `404 LECTURE_NOT_FOUND` |
| `GET /api/lectures/{id}/transcript` | the cookie | `200 [{ "id", "start_ms", "end_ms", "text", "language", "loudness_db", "wpm", "loudness_sd_db", "pitch_sd_st" }]` in time order (the last three: v0.6, measured at transcription, null for segments transcribed before it and where there is too little audio); grows while chunks are transcribed | `404 LECTURE_NOT_FOUND` |
| `GET /api/lectures/{id}/summary.md` | the cookie | `200`, `text/markdown; charset=utf-8`, `Content-Disposition: attachment; filename="<title slug>-<date>.md"`: the whole report v3 as Markdown, built in code from the stored report (no model request): title, date, audience, timing, minutes per topic, delivery (measured), class summary, study notes with each topic's interview questions and answer outlines (v0.8), Q&A with the teacher's answers, educator feedback, and the closing line "AI assessment, check against the transcript." | `404 LECTURE_NOT_FOUND`; `409 LECTURE_NOT_READY` (no report yet, or a report older than version 3) |
| `DELETE /api/lectures/{id}` | no body | `200 { "deleted": true }`: plan, chunks, transcript, report and any audio left | `404 LECTURE_NOT_FOUND` |

**The report** (`report` above), version 3. Three sections. `measured` is computed
by the server's code from the transcript and from the structure the model finds
(stage 1: which topic each segment is, the Q&A pairs, topics taught that are not in
the plan). `class_summary` and `educator_feedback` hold the model's checked opinions
(stages 2 and 3), arranged by code. **Every object the model wrote carries
`"ai_generated": true`**; show those as AI assessment. Entries whose words are copied
from the transcript (`class_summary.qa`, `educator_feedback.deferred_questions`)
carry `"ai_generated": false`. Times are ms from the recording's first sample. A
segment `id` is the evidence reference.

```json
{
  "version": 3,
  "note": "only speech the microphone picked up clearly is analysed",
  "expectations": { "text" (or null), "source": "user" | "ai_inferred", "ai_generated" },
  "completion": { "source": "teacher" | "skipped" | "timeout",
                  "topics": [{ "idx", "name", "discovered", "completed" }] },   (v0.9, optional)
  "measured": {
    "timing": { "scheduled_start", "scheduled_end", "scheduled_minutes", "first_speech_ms",
                "actual_start" (null if recording_started_at is unknown),
                "late_minutes" (null likewise), "actual_minutes" },
    "timeline": [{ "kind": "speech", "start_ms", "end_ms", "topic_idx", "segment_ids": [] }
               | { "kind": "pause", "start_ms", "end_ms" }],
    "pauses": { "min_s", "count", "total_s",
                "items": [{ "start_ms", "end_ms", "duration_s" }] },
    "topics": [{ "idx", "name", "discovered", "scope_note", "actual_minutes",
                 "share_of_session_pct", "segment_ids": [] }],
    "off_topic_minutes": 0.4,
    "questions": [{ "outcome": "answer_found" | "deferred" | "no_answer_found", "topic_idx",
                    "question_segment_ids": [], "answer_segment_ids": [], "at_ms" }],
    "open_items": [{ "from_lecture_id", "question_segment_ids": [], "text",
                     "status": "open" | "closed", "closed_in" (closed only) }],
    "raised_voice": [{ "segment_id", "at_ms", "db_over_median" }],
    "gaps_not_transcribed": [{ "start_ms", "end_ms" }],
    "delivery": { "pace_wpm",
                  "topics": [{ "idx", "name", "pace_wpm", "speech_minutes",
                               "compared": "faster" | "slower" | null }],
                  "loudness_median_db", "loudness_variability_db" (or null),
                  "pitch_variability_st" (or null),
                  "monotone": [{ "start_ms", "end_ms", "minutes", "segment_ids": [],
                                 "pitch_variability_st" }],
                  "low_energy": [{ "start_ms", "end_ms", "minutes", "segment_ids": [],
                                   "db_under_median" }],
                  "thresholds": { "pace_off_pct", "monotone_max_st", "monotone_min_minutes",
                                  "low_energy_db_under_median", "low_energy_min_minutes" },
                  "lines": ["<factual sentence>"], "ai_generated": false } | null
  },
  "class_summary": {
    "topics": [{ "idx", "name", "discovered", "scope_note", "actual_minutes",
                 "concepts": [{ "concept", "status": "covered" | "not_covered"
                                | "planned_for_later" | "unverified",
                                "segment_ids": [], "what_it_is", "ai_generated": true }],
                 "needs_more_time", "ai_generated": true }],
    "topics_not_found": ["<topic name>"],
    "assessment_unavailable": ["<topic name>"],
    "qa": [{ "question_segment_ids": [], "at_ms", "topic_idx", "outcome", "question",
             "answer_segment_ids": [], "answer" (or null), "verdict" (or null),
             "ai_generated": false }]
  },
  "notes": {
    "detailed": [{ "topic_idx", "topic", "discovered",
                   "sections": [{ "heading", "points": ["..."], "segment_ids": [],
                                  "ai_generated": true }],
                   "questions": [{ "concept", "level": "basic" | "intermediate" | "advanced"
                                   | "scenario", "question", "key_points": ["..."],
                                   "scope": "taught" | "beyond", "segment_ids": [],
                                   "ai_generated": true }],   (v0.8, optional)
                   "completed": true | false,                          (v0.9, optional)
                   "important_for_interviews": [{ "concept", "summary", "from_class": false,
                                                  "ai_generated": true }],   (v0.9, optional)
                   "ai_generated": true }],
    "not_taught": {
      "not_covered": [{ "topic_idx", "topic", "concept", "what_it_is", "ai_generated": true }],
      "planned_for_later": [{ "topic_idx", "topic", "concept", "ai_generated": true }]
    },
    "unavailable": ["<topic name>"]
  },
  "educator_feedback": {
    "needs_more_time": [{ "idx", "name", "not_covered": ["<concept>"], "ai_generated": true }],
    "answers_to_improve": [{ "question_segment_ids": [], "at_ms", "question",
                             "answer_segment_ids": [], "answer", "verdict":
                             "partly_correct" | "incorrect", "explanation",
                             "complete_answer_should_include", "ai_generated": true }],
    "deferred_questions": [{ "question_segment_ids": [], "at_ms", "question",
                             "answer_segment_ids": [], "answer", "ai_generated": false }],
    "improvement_tips": [{ "topic_idx", "topic", "tip", "ai_generated": true }],
    "overall": { "strengths": ["..."], "top_improvements": ["..."], "ai_generated": true }
               | null
  },
  "llm_calls": 5,
  "dropped_findings": 0,
  "unverified_concepts": 0,
  "errors": { "structure" | "expectations" | "assessment.<topic idx>" | "notes.<topic idx>"
              | "notes": "<why it is missing>" }
}
```

- **Expectations.** The one bar every topic is judged against. Typed by the owner:
  `source` `"user"`, `ai_generated` false. Left empty: one model request after stage 1
  and before stage 2 infers them from the plan only (title, subject, audience, planned
  topics and scope notes; never the transcript), cut at a word to about `[lecture]
  inferred_expectations_max_chars` (600): `source` `"ai_inferred"`, `ai_generated` true.
  Show these as "Expectations (AI-inferred)". `text` is null when that request failed
  twice (`errors.expectations` says why; the judges were then told to infer a sensible
  bar each) or when stage 1 failed (nothing was judged).
- **Topics.** `measured.topics` lists the plan's topics (`discovered: false`, in plan
  order), then the topics stage 1 found taught that are not in the plan
  (`discovered: true`, `scope_note` `""`), numbered after them. Show a discovered topic
  as "taught, not in the plan". A discovered topic is kept only with at least
  `[lecture] discovered_min_minutes` (1.0) of speech; a shorter one stays off topic.
  `actual_minutes` is the topic's speech time; `share_of_session_pct` is it over
  `timing.actual_minutes`. There are no planned minutes, statuses or coverage counts.
- **Not found.** `class_summary.topics_not_found`: plan topics with no segment and no
  question in the recording. Worded as what the recording shows, never as a verdict
  on the teacher. They get no model request.
- **Concepts.** Stage 2 lists, per topic with segments, the concepts that topic should
  include for this audience and expectations. `covered` cites the segments that teach
  it. `planned_for_later` is kept only when the topic has a `scope_note` (else it
  becomes `not_covered`). A `covered` concept citing no segment, or one outside its
  topic's request, becomes `unverified` with no ids, and is counted in
  `unverified_concepts`.
- **needs_more_time** is set by code, never by the model: true exactly when at least one
  concept is `not_covered` (`planned_for_later` and `unverified` do not count).
  `educator_feedback.needs_more_time` lists those topics with exactly their
  `not_covered` concepts. For any other topic, show no time comment at all.
- **Q&A.** `class_summary.qa`: one entry per `measured.questions` entry, in time order.
  `question` and `answer` are the segments' text, joined, from the transcript, never a
  model summary; `answer` is cut at the last word before `[lecture]
  answer_excerpt_chars` (300) characters, with `...` after it, and is null when no
  answer segment was found. `verdict` is stage 2's (an AI opinion), null when that
  question's topic was not judged (off topic, not found, or its request failed).
  `answers_to_improve` holds the `partly_correct` and `incorrect` ones, with why and what
  a complete answer includes; `deferred_questions` the ones stage 1 found deferred.
- **Pauses.** ONE silence rule: a pause is at least `[lecture] pause_s` (20 s) in which
  Silero VAD hears no speech (a 19 s stretch is not one, 20 s is), anywhere between the
  start of the first transcript segment and the end of the last: between two segments,
  across a chunk boundary or inside one segment. Silence before the first segment is the
  late start (`timing`), never a pause; silence after the last is ignored. Speech
  shorter than `pause_min_speech_ms` (250) does not end a pause. A stretch with no
  measurement (a failed chunk, or one transcribed before v0.7) is never a pause. It is
  measured from the audio, not from the gaps between segments (v0.7). `pauses.items` lists each, in
  order, with its length in whole seconds; `count` and `total_s` sum them. Show a pause
  as "12:40 to 13:05 (25 s)" or "12:40 to 14:05 (1 min 25 s)". The old, longer "dead
  time" rule (`dead_time_s`, `timing.dead_time`) is gone (v0.5).
- `timeline`: the session in order: `speech` blocks and the same pauses. A `speech`
  block is a run with no pause and one topic (`topic_idx` -1 is off topic; null when
  stage 1 failed).
- **Study notes.** `notes.detailed`: per topic with labelled segments, one model request
  given ONLY that topic's lines (its name, scope note and the audience), told to write
  only what the teacher said, in the teacher's order, with "[unclear in recording]" where
  the transcript is unclear: sections of a heading and points (explanations,
  definitions, examples, analogies, formulas, worked steps). A section citing no
  segment, or one outside its topic, is dropped and counted. A topic whose request
  failed twice is in `notes.unavailable` and `errors` (`notes.<idx>`).
  `notes.not_taught` is code, from stage 2's concepts: `not_covered` with stage 2's
  one-line `what_it_is` (an AI line, so students know what to study), and, apart from
  them, `planned_for_later` ("planned for a later class"). Show "Not taught in this
  lecture" as its own section. `notes` replaces v0.4's `class_summary.key_points`.
- **Interview questions** (v0.8), `notes.detailed[*].questions`: written in the SAME
  request as that topic's study notes (no new request; `llm_calls` budget unchanged),
  for the concepts stage 2 listed for the topic. `concept`: one of those concepts' names
  (copied by code). `level`: basic, intermediate, advanced or scenario (a design or "what
  would you do if" question). `key_points`: `[lecture] question_outline_min_points` (2) to
  `question_outline_max_points` (5) points a good answer must contain, the answer outline.
  v0.9 (a lecture finished with an answer): a basic question may have
  `question_outline_min_points_basic` (1); `segment_ids` left out of a model question is
  read as `[]`, and a key point that is not a string is skipped. A lecture from before
  v0.9 keeps 2 points for every level and the strict shape.
  `scope`: `"taught"` when the topic's own lines cover what the question needs; its
  `segment_ids` are those lines (non-empty, all of this topic) or it is dropped and
  counted in `dropped_findings`. `"beyond"`: deeper than the class, or a concept that is
  not covered or planned for later (those get only beyond questions: code relabels a
  taught one); general knowledge allowed, `segment_ids` always `[]`. Order: taught first,
  basic to scenario, then beyond. At most `questions_per_concept_max` (4) per concept
  and `questions_per_topic_max` (12) per topic. A malformed question, or one with an
  unknown level, scope or concept, is dropped and counted; a malformed list becomes
  `[]`; neither ever costs the topic its notes. `[]` when none survived, or when stage 2
  failed for the topic (no concept list). Absent in reports written before v0.8: show
  nothing. Written in the report language. Show taught and beyond apart, never mixed;
  the page hides the key points behind "Show answer outline"; `summary.md` and the PDF
  show them.
- **Topic completion** (v0.9). After class the teacher says which planned topics they
  completed: on the upload form (sent with `finish`), or after a live recording on the
  Processing screen (`POST .../completion`, or Skip). Stored per topic (schema v9:
  `lectures.completion`, `lectures.finished_at`, `lecture_topics.completed`) and shown in
  the report: `completion` lists each topic, planned then discovered, completed or not. A
  topic stage 1 discovered is never completed. Each topic's existing study-notes request
  is told its state (no new request; budget unchanged):
  * **completed**: taught questions as in v0.8; beyond questions on the whole topic, with
    `questions_beyond_reserved` (4) of the 12 slots kept for them; and
    `important_for_interviews`: up to `interview_concepts_max` (6) key concepts an
    interviewer expects that the lines did not teach, general knowledge, cite nothing,
    `from_class` false. Beyond questions may name them (their index continues the concept
    list). Nothing is "for later": a stage 2 `planned_for_later` concept becomes
    `not_covered` (and may set `needs_more_time`) when the expectations were typed
    (`source` `user`); when they were inferred it leaves the checklist and is the first
    `important_for_interviews` entry (stage 2's `what_it_is` as its summary), with no
    effect on `needs_more_time`.
  * **not completed** (and every discovered topic): taught questions only, on concepts
    the lines teach; every beyond question and interview entry is dropped and counted in
    `dropped_findings`; `planned_for_later` stays as before. `important_for_interviews`
    is `[]`.
  * A lecture finished before v0.9 (`completion` null) is analysed exactly as in v0.8;
    its report has no `completion`, `completed` or `important_for_interviews`.
  `summary.md` and the PDF show the answer, a completed / continues-next-class tag per
  topic, and the interview list.
- **Failures.** When stage 1 fails: `measured.topics`, `off_topic_minutes`, `questions`
  and `open_items` are null, the timeline has no topics, and `class_summary` and
  `educator_feedback` are null. A topic whose stage 2 request failed twice is in
  `assessment_unavailable` (and in `errors`). When stage 1 fails, `notes` is null too.
  When stage 3 fails: `overall` is null; everything else is still there. `errors` is `{}` when nothing
  failed.
- Evidence: every `segment_ids` / `question_segment_ids` an AI object carries names
  segments of this lecture's transcript. A label, pair, verdict or key point citing
  anything else is dropped and counted in `dropped_findings`.
- `llm_calls`: model requests this report cost, retries included. At most 3 + 2 x the
  number of topics with segments (discovered ones included: stage 2 and the study notes,
  which also carry the interview questions;
  one less when the owner typed expectations), plus one retry each,
  when the transcript fits in one stage 1 request (`[lecture] stage1_max_tokens`); a
  longer one costs one stage 1 request per window instead of one.
- `raised_voice` is loudness only (`[lecture] loud_db_over_median` dB over the
  lecture's median). Never label it as an emotion.
- **Delivery** (v0.6), `measured.delivery`: computed in code from three numbers stored
  per segment while its chunk was transcribed (the audio is deleted right after):
  words a minute (`wpm`), the spread of loudness over 50 ms frames (`loudness_sd_db`)
  and the spread of pitch in semitones (`pitch_sd_st`, a numpy YIN tracker; null with
  under `[lecture] pitch_min_voiced_frames` voiced frames). `pace_wpm` is all words over
  all speech time. `topics`: each topic with at least `[lecture] pace_min_minutes` (1.0)
  of speech, `compared` `"faster"` or `"slower"` only when more than `pace_off_ratio`
  (25%) off the session's pace, else null; empty when stage 1 failed. `monotone`:
  segments in a row each under `monotone_max_st` (1.0) semitones, lasting at least
  `monotone_min_minutes` (3); a segment with no pitch value neither extends nor breaks
  one. `low_energy`: segments in a row at least `low_energy_db_under_median` (10) dB
  under the lecture's median loudness, lasting at least `low_energy_min_minutes` (1).
  `lines` are the facts as sentences ("Pace 190 wpm on topic 2 (Second law), session
  average 135: faster than this session's average."); show them as they are, under
  "Delivery (measured)", on the page, in `summary.md` and in the PDF. Numbers and
  comparisons only: never an emotion word. `delivery` is null for a lecture whose
  segments were transcribed before v0.6, and absent from reports written before it.
- **Report language** (v0.6). The lecture's `report_language` decides the language of
  the text the model writes: stage 2 (concepts, `what_it_is`, verdict explanations,
  tips), the study notes, stage 3 and inferred expectations; `"hi"` is Hindi in
  Devanagari. Stage 1 writes no prose and is not told. Keys and fixed values (statuses,
  verdicts) stay English, and so do the measured sections and every label code writes.
- **Top improvements** (v0.6) are across topics: stage 3 is told not to repeat a
  per-topic tip, and code drops any `top_improvements` entry whose normalised text
  (case, punctuation and spacing ironed out) equals a tip's or holds or sits in one as
  whole words.
- `open_items`: this lecture's deferred questions (`open`), plus open ones carried from
  earlier `ready` lectures of the same owner, subject and audience, `closed` when this
  lecture answered them. `text` is copied from the transcript, never from the model.
- Reports written before v0.4 (version 2, or version 1 with no `version` field) keep
  their old shape (in git history); they are not rewritten, and `summary.md` refuses
  them. Topics created before v0.4 have `scope_note` `""`. Version 3 reports written
  before v0.5 have no `notes`, a `timing.dead_time` and `pauses.total_minutes` instead of
  `pauses.items` and `total_s`, and `class_summary.key_points`; they are not rewritten, and
  `summary.md` and the page read them as they are (no notes, no pause list).

---

## 6. History API — HISTORY API v0.1 (Implemented: feat/notes-history)

The history page (`/history`): one signed-in account's past voice conversations and
lectures. Served by the backend (`backend/vaani/history.py`) under `/api/history`, only
when `[history] enabled` and `[db] enabled` are both true. HTTP only: the socket gains no
message or field, so the SHARED PROTOCOL version is unchanged.

**Sign-in and owner-only**, exactly as section 5: the `vaani_session` cookie on every
route (else `401 AUTH_REQUIRED`), an allowed `Origin` on DELETE (else `403
AUTH_BAD_ORIGIN`). A conversation belongs to the account on its `sessions.owner_email`
(schema v6), written when the session starts from the cookie the WebSocket handshake
already checked (`"local"` with `[auth] enabled = false`). Someone else's conversation,
and one recorded before v6 (no owner), answer exactly like one that does not exist:
`404 HISTORY_NOT_FOUND`. Lectures are opened and deleted through section 5's routes.

| Route | Request | Success | Errors |
|---|---|---|---|
| `GET /api/history?kind=&offset=&limit=` | `kind`: `all` (default), `conversations` or `lectures`; `offset` (default 0); `limit` (default `[history] page_size`, 20; cut to `max_page_size`, 100) | `200 { "conversations"?: page, "lectures"?: page }`, the kinds asked for. A page is `{ "items", "total", "offset", "limit" }`, newest first. Conversation item: `{ "id", "started_at" (ISO 8601, UTC, Z), "persona", "mode", "turn_count", "first_line" }`: only conversations with at least one turn with the user's words; `turn_count` counts those turns; `first_line` is the first one, cut at a word to about `[history] first_line_chars` (120) with "...". Lecture item: `{ "id", "title", "subject", "status", "scheduled_start", "created_at" }` | `422` (FastAPI's own) for a bad `kind`, `offset` or `limit` |
| `GET /api/history/conversations/{id}` | the cookie | `200 { "id", "started_at", "ended_at" (or null), "persona", "mode", "turns": [{ "turn_index", "outcome", "input": "voice" \| "text", "user_text" (or null), "reply" (or null) }] }`, turns in order. `reply` is the model's whole reply as generated (`turns.reply_generated`), up to a barge-in for a `cut` turn | `404 HISTORY_NOT_FOUND` |
| `DELETE /api/history/conversations/{id}` | no body | `200 { "deleted": true }`: the session row and all its turns, one transaction | `404 HISTORY_NOT_FOUND` |

---

## 7. Mock interview API — INTERVIEW API v0.3 (Implemented: feat/mock-interview)

A student picks one or more of their own analysed lectures (section 5) and is interviewed
on exactly what those lectures taught, then gets a scored report. Served by the backend
(`backend/vaani/interviews/api.py`) under `/api/interviews`, only when `[interview]
enabled`, `[lecture] enabled` and `[db] enabled` are all true.

**Why its own version.** HTTP routes, versioned on their own like sections 4 to 6. The
interview SESSION (the interviewer speaking and listening) runs on `/ws/session`: SHARED
PROTOCOL v0.14, §2.11. There is no HTTP start route: `session.start` with `interview_id`
starts it (`planned` → `live`).

**Sign-in and owner-only**, exactly as section 5: the `vaani_session` cookie on every route
(else `401 AUTH_REQUIRED`), an allowed `Origin` on every POST (else `403 AUTH_BAD_ORIGIN`).
Someone else's interview answers exactly like one that does not exist (`404
INTERVIEW_NOT_FOUND`); someone else's lecture, like a lecture that does not exist.
Errors use the shared shape `{ "type": "error", "code": "...", "message": "..." }`;
`message` is written for the student.

**Language.** The interviewer, the questions, hints and key points are English.
`answer_language` (`en`, `hi`, `hinglish`) is the language the student will answer in: it
changes speech recognition and scoring only, and is never penalised.

### 7.1 States

| `state` | Meaning | What the page does |
|---|---|---|
| `planning` | The planner request is running (one model request, at most 3 with retries; its duration is not measured yet) | Poll `GET /api/interviews/{id}` (every 2 s is plenty) |
| `plan_failed` | Planning failed, or no question could be grounded; `error` says which | Show `error`; offer to create a new interview |
| `planned` | Questions stored; the session has not started | The count and notice; start, or end |
| `live` | The session is running on the socket (§2.11) | Show the session; `POST .../end` ends it from outside too |
| `scoring` | Ended (`end_reason`); the answers are being scored (one request) | Poll |
| `scored` | The report is ready | `GET .../report` |
| `score_failed` | The scoring request failed; `error` says why | Offer "Score again" (`POST .../score`) |

`end_reason`: `completed` (after the last question), `student_ended` (the `end` button, or
`POST .../end`), `disconnect` (the socket closed mid-interview), `asr_cap` (the server's
speech-to-text request cap ran out), `server_restart` (the server restarted during a live
session). Every one is scored with what was answered. A server restart also turns `planning` into `plan_failed`
(`error`: `the server restarted while planning: create the interview again`) and scores
`scoring` again.

### 7.2 Routes

| Route | Request | Success | Errors |
|---|---|---|---|
| `GET /api/interviews/lectures` | the cookie | `200 [ { "id", "title", "subject", "created_at", "selectable", "reason", "taught_concepts" } ]`, newest first | — |
| `POST /api/interviews` | JSON, below | `202 { "id", "state": "planning" }` | `422 INTERVIEW_BAD_REQUEST`, `422 INTERVIEW_TOO_LARGE`, `422` (FastAPI's own) for a wrong type or enum |
| `GET /api/interviews` | the cookie | `200 [ history item ]`, newest first | — |
| `GET /api/interviews/{id}` | the cookie | `200 interview` | `404` |
| `POST /api/interviews/{id}/end` | no body | `202 { "state": "scoring" }`; a live session also gets `interview.ended` (`student_ended`) and answers nothing more | `404`; `409 INTERVIEW_CONFLICT` unless `planned` or `live` |
| `POST /api/interviews/{id}/score` | no body | `202 { "state": "scoring" }` | `404`; `409 INTERVIEW_CONFLICT` unless `score_failed` |
| `GET /api/interviews/{id}/report` | the cookie | `200 report` | `404`; `409 INTERVIEW_NOT_READY` (not scored yet); `409 INTERVIEW_SCORE_FAILED`; `409 INTERVIEW_REPORT_OUTDATED` (made by an earlier report version: the message says so) |
| `GET /api/interviews/{id}/report.md` | the cookie | `200 text/markdown; charset=utf-8`, `Content-Disposition: attachment; filename="interview-2026-12-08-1a2b3c4d.md"` (ASCII) | as `.../report` |

**Selectable lectures.** `selectable` is true only for a lecture whose analysis finished with
interview questions stored (LECTURE API v0.8 or later). Otherwise `reason` is one of
`"needs re-analysis"` (analysed before v0.8), `"analysis failed"`, `"not analysed yet"`
(recording or processing), `"nothing taught to ask about"` (no concept the assessment found
covered). `taught_concepts`: how many concepts can be asked about (0 when not selectable).

**Create.**

```json
POST /api/interviews
{ "lecture_ids": ["8f1c...", "2b7a..."], "question_count": 10,
  "difficulty": "mixed", "answer_language": "hinglish", "input": "voice",
  "follow_ups": true }
```

`lecture_ids`: 1 to `[interview] max_lectures` (8), no repeats, each the caller's own and
selectable; one is `mode: "single"`, more is `"multi"`. `question_count`: `min_questions`
to `max_questions` (5 to 15). `difficulty`: `easy`, `medium`, `hard` or `mixed` (default).
`answer_language`: `en` (default), `hi`, `hinglish`. `input`: `voice` (default) or `text`.
`follow_ups` (v0.3): `true` (default) or `false`: may the interviewer ask ONE follow-up question on a
partial answer (§2.11 **Follow-ups**; each judged `next` is one model request). Stored in
`settings`; an interview created before the setting existed has no `follow_ups` there and
runs without follow-ups.

`422 INTERVIEW_BAD_REQUEST` messages: `A lecture is listed twice.`, `At most 8 lectures.`,
`question_count must be 5 to 15.`, `No such lecture: <id>.`, `<title>: <reason>.` (not
selectable). `422 INTERVIEW_TOO_LARGE`: the lectures are too much material for one planner
request (`[interview] planner_max_tokens`): pick fewer lectures. Every refusal comes before
any model request.

**What gets asked.** Only concepts the lecture's assessment marked covered, each question on
a different concept, every key point citing the lecture lines (segment ids, section 5's
transcript) that teach it; in multi mode at most `max_cross_questions` (2) questions join
concepts of two lectures. Questions come easy to hard. Each lecture's share is proportional
to how many concepts it taught. There may be FEWER questions than asked for (never
invented ones): `notice` then says `only <n> questions could be grounded`.

**Interview** (`GET /api/interviews/{id}`):

```json
{ "id": "1a2b...", "state": "planned", "mode": "multi", "input": "voice",
  "settings": { "question_count": 10, "difficulty": "mixed", "answer_language": "hinglish",
                "follow_ups": true },
  "end_reason": null, "error": null, "notice": null, "score_pct": null,
  "created_at": "...", "started_at": null, "ended_at": null, "scored_at": null,
  "lectures": [ { "lecture_id": "8f1c...", "title": "Newton's laws", "quota": 6 } ],
  "questions": [ { "index": 0, "type": "scenario", "difficulty": "easy",
                   "text": "A bus brakes suddenly. Why do standing passengers lurch forward?",
                   "sources": [ { "lecture_id": "8f1c...", "topic_idx": 0,
                                  "topic": "Newton's first law", "concept_idx": 1,
                                  "concept": "Inertia" } ] } ] }
```

`type`: `conceptual`, `mechanism`, `trade-off`, `scenario`, `debugging`. `difficulty`:
`easy`, `medium`, `hard`. A cross-lecture question has two `sources`. **`hint` and
`key_points` are left out until the interview has ended** (`scoring`, `scored`,
`score_failed`): they are the answer. Then each question also has `hint` (a string, or null
when none) and `key_points: [ { "text", "cites": [ { "lecture_id", "segment_ids" } ] } ]`.

**History item:** `{ "id", "state", "mode", "input", "settings", "end_reason", "score_pct"
(null until scored), "created_at", "ended_at", "question_count", "lectures": ["<title>",
...] }`.

### 7.3 The report (version 2)

Everything numeric, and every verdict, is computed in code. The model only judges meaning and
writes short text: each key point covered, partly or missed, quoting the student's words; the
wrong statements, each quoting the student, saying why and giving the correct version with the
lecture lines that teach it; and one or two lines on how to improve. Code checks all of it
(below) before anything reaches the report.

```json
{ "version": 2, "interview_id": "1a2b...", "mode": "multi", "input": "voice",
  "settings": { ... }, "end_reason": "student_ended",
  "lectures": [ { "lecture_id", "title" } ],
  "summary": {
    "overall_pct": 62.5, "counted": 8, "total": 10,
    "answered": 6, "skipped": 2, "not_answered": 1, "not_asked": 1,
    "unscored": 0, "hints_used": 2,
    "per_lecture": [ { "lecture_id", "title", "questions": 5, "score_pct": 70.0 } ],
    "strong": [ { "concept", "lecture_id", "title", "topic", "score_pct" } ],
    "weak": [ { "concept", "lecture_id", "title", "topic", "score_pct" } ],
    "missing": [ { "concept", "lecture_id", "title", "topic", "score_pct",
                   "key_points": ["<a key point the answer missed>"] } ],
    "wrong": [ { "question": 2, "quote", "why", "correct",
                 "cites": [ { "lecture_id", "title", "segment_id", "start_ms" } ] } ],
    "focus_next": [ { "concept", "lecture_id", "title", "topic", "score_pct",
                      "key_points": ["<a key point to study>"],
                      "lines": [ { "segment_id": 4012, "start_ms": 725000 } ] } ] },
  "questions": [ {
    "index": 0, "text", "type", "difficulty",
    "sources": [ { "lecture_id", "title", "topic_idx", "topic", "concept_idx", "concept" } ],
    "status": "answered", "answer": "<every piece the student said or typed, joined>",
    "follow_up": "<the follow-up question asked, or null>",
    "follow_up_answer": "<every piece of the answer to it, or null>",
    "hint_used": true, "repeats": 0,
    "verdict": "partly correct",
    "key_points": [ { "text", "result": "covered", "quotes": ["..."],
                      "cites": [ { "lecture_id", "title", "segment_ids" } ] } ],
    "wrong": [ { "quote", "why", "correct",
                 "cites": [ { "lecture_id", "title", "segment_id", "start_ms" } ] } ],
    "improve": ["<one or two short lines>"],
    "score": 0.5, "score_pct": 50.0, "capped_by_hint": true, "counted": true } ],
  "scoring": { "llm_calls": 1, "corrections": { "quote not found -> missed": 1 } },
  "plan": { "requested": 10, "target": 10, "cross_target": 2, "kept": 9,
            "dropped": { "segment outside its topic": 1 }, "unused_spares": 2,
            "hints_removed": 0, "notice": "only 9 questions could be grounded",
            "llm_calls": 1 } }
```

- **Per question**: `score` = (covered 1 + partly 0.5 + missed 0) / number of key points.
  A hint caps it at `[interview] hint_cap` (0.5; `capped_by_hint` true when that lowered it).
  Wrong statements do not change the score; they change the verdict.
  `status`: `answered` and `skipped` (scores 0) are counted; `not_answered` (asked, the
  interview ended before an answer) counts as 0 when the student ended it (`end_reason`
  `student_ended`), and is listed with `score: null`, not counted, for any other ending;
  `not_asked` is never counted. An `answered` question the scorer said nothing usable about
  is `counted: false`, `score: null`, `verdict: null` and adds to `unscored`. `result` is
  null on a question that was not scored.
- **Verdict** (from the score BEFORE the hint cap, so a hint never makes a right answer look
  wrong): `correct` at or above `[interview] strong_at` (0.75) with no wrong statement;
  `incorrect` below `revise_below` (0.5); `partly correct` in between, or a high score with a
  wrong statement; `not answered` for every status but `answered`.
- **Summary**: `overall_pct` = mean `score` of the counted questions × 100 (null when none);
  `per_lecture`: the same over the questions drawing on that lecture (a cross-lecture
  question counts for both). Per concept: the mean score of the counted questions drawing on
  it. `strong`: at or above `strong_at`, best first. `weak`: below `revise_below`, worst
  first. `missing`: the key points answered questions missed, grouped by concept. `wrong`:
  every kept wrong statement, with its question. `focus_next`: the weak concepts and every
  concept with a key point to study, lowest score first. Its `key_points` are the ones an
  answer missed plus ALL the key points of a question that was skipped (or, in rows from
  before the buttons, "I don't know"), or left unanswered when the student ended it; its
  `lines` (segment id and `start_ms` in the recording; `start_ms` null if the lecture was
  deleted) say where they were taught.
- **Follow-ups** (v0.3): `follow_up` and `follow_up_answer` are null when no follow-up was asked
  (and absent in a report built before follow-ups existed: read a missing one as null).
  The answer and the follow-up's answer are scored TOGETHER against the key points (a quote
  may come from either); having a follow-up is never a penalty. A follow-up skipped or left
  unanswered leaves `follow_up_answer` null and the original answer still counts.
- **Model answer outline**: the `key_points` themselves (what the lecture taught), with
  `cites` saying where. No extra model text.
- **Citations.** A wrong statement may cite only the lecture lines its own question's key
  points cite (shown to the model with their text); those were checked at planning to belong
  to the question's own lecture and topic.
- **`scoring.corrections`** (reason → count): `quote not found -> missed`, `no result for a
  key point -> missed`, `malformed result -> missed`, `question not scored`,
  `wrong-statement quote not found -> dropped` (the student never said it), `malformed wrong
  statement -> dropped`, `citation outside the question's lines -> dropped` (the statement
  stays, without that cite).
- **`plan.dropped`** (reason → count): the planner questions code refused: `malformed`,
  `unknown type or difficulty`, `bad sources`, `unknown lecture, topic or concept`,
  `concept not taught`, `difficulty not asked for`, `key point count`, `key point with no
  segment ids`, `segment outside its topic`, `cross question not grounded in both
  lectures`, `duplicate concept`, `over the cross-lecture cap`.
- **Version 1** reports (before 2026-12-09) are never served: both report routes answer
  `409 INTERVIEW_REPORT_OUTDATED` ("This report was made by an earlier version of Vaani and
  can no longer be shown. ..."). `POST .../score` is only for `score_failed`, so an old
  report is not rebuilt.

**PDF.** No PDF route: as for the lecture report (section 5), the page renders the report
JSON in a print view and the browser saves it as PDF.

---

## 8. Provider chains and daily budgets (server configuration, feat/provider-chain)

Not a route or a message: how the server picks a language model or recogniser for
each job, what it counts, and what each job does when nothing is left. Code:
`backend/vaani/providers/chains.py`, `chain.py`, `budget.py`, `openai_compat.py`,
`backend/vaani/asr/fallback.py`. Values: `backend/config.toml` `[chains]`, `[budget]`,
`[cerebras]`, `[openrouter]`, `[local_stt]`.

**Chains.** Format `"provider:model,provider:model"`, tried left to right; a bare
`provider` uses its configured model. Split on `,`, then on the first `:` only.

| Job | Default (`[chains]`) | Env override |
|---|---|---|
| talk | `groq:openai/gpt-oss-20b,gemini:gemini-3.5-flash-lite,cerebras:gpt-oss-120b` (no OpenRouter: 8.2 s to a first token, not streamed) | `VAANI_CHAINS__TALK` |
| judge | `groq:openai/gpt-oss-20b,gemini:gemini-3.5-flash-lite` | `VAANI_CHAINS__JUDGE` |
| planner | `gemini:gemini-3.5-flash-lite,groq:openai/gpt-oss-20b,openrouter` | `VAANI_CHAINS__PLANNER` |
| scoring | same as planner | `VAANI_CHAINS__SCORING` |
| observe_analysis | same as planner | `VAANI_CHAINS__OBSERVE_ANALYSIS` |
| observe_stt | `groq:whisper-large-v3,local` | `VAANI_CHAINS__OBSERVE_STT` |

**Keys and models (env only).** `VAANI_GROQ_API_KEY` (Groq LLM and Whisper),
`VAANI_GEMINI_API_KEY`, `VAANI_CEREBRAS__API_KEY`, `VAANI_OPENROUTER__API_KEY`,
`VAANI_OPENROUTER__MODEL` (one ID, or several comma-separated: the first is sent as
`model`, the whole list as `models`, OpenRouter's own fallback inside one request),
`VAANI_LOCAL_STT__MODEL` (default `small`; CPU, int8). A provider without its key (or
OpenRouter without a model) is dropped from every chain at startup with one info line; a
model value or chain entry that starts like an API key (`[chains] secret_prefixes`: `gsk_`,
`sk-`, `sk-or-`, `csk-`, `AIza`) stops the server starting, naming the variable only;
an unknown or malformed entry is dropped with a warning; a chain left empty stops the
server starting.

**When the next entry is tried.** Before the entry's first token only: when it is
skipped (below), or answers 429, 413, a timeout or a 5xx. After the first token a
failure ends the reply as before (talk: `LLM_FAILED`). A 401/403, 400, 404 or the
per-process spend cap is raised at once, never failed over. In planner, scoring and
observe_analysis only, a busy Gemini (429 or 503) is tried again after 10 s, then
30 s (`[chains] overload_wait_providers`, `[lecture] analysis_overload_waits_s`). The
judge's `[interview] judge_timeout_s` (4 s) covers its whole chain.

**Daily budgets.** Every request is counted per provider and model when sent, in the
`provider_usage` table (schema v11). An entry is skipped from `[budget] skip_at` (0.9)
of its cap until its reset. A 429 with `Retry-After` in seconds skips that entry until
then (in memory). Live talk's Groq Whisper requests (one per turn, two with the language
pick) count against the same `groq:whisper-large-v3` budget as Observe's, but talk never
skips on it: only Observe stops at 90%, so talk keeps the last 10%.

| Cap key (`[budget.caps]`) | Requests a day |
|---|---|
| `groq:openai/gpt-oss-20b` | 1000 |
| `groq:whisper-large-v3` | 2000 |
| `openrouter` (every model together) | 50 |
| `gemini:gemini-3.5-flash-lite` | 500 (free tier, https://aistudio.google.com/rate-limit; its 15 a minute and 250K tokens a minute are left to Gemini's own 429 and Retry-After) |
| cerebras, local | no cap |

Resets: Gemini at midnight `America/Los_Angeles` (`[budget] reset_zones`), every
other provider at midnight UTC. `python -m vaani.usage` (run in `backend/`) prints
today's count, cap, share used, skip point and next reset per provider and model,
reading the database read-only.

**When every entry is skipped or failed (before any token).** Talk: the busy line
(`[reply_language.busy]`) as an ordinary reply, not kept in history. Judge: no
follow-up, exactly like its timeout. Planner: `plan_failed` with `error` "Vaani is busy
right now. Please try again later.". Scoring: stays `scoring`; Observe analysis: the
lecture stays `processing`. Both run again: after the next reset when every entry was
skipped for its daily budget; after `[chains] failed_retry_s` (600 s) when any entry
failed or was inside a Retry-After, at most `failed_retries` (6) times in a row, then
after the next reset. Observe speech-to-text: as before, the chunk is retried once,
then `failed`.

## Changelog

| Date       | Author  | Change                                                                                  |
|------------|---------|-----------------------------------------------------------------------------------------|
| 2026-09-22 | Samyak  | Initial draft: audio frame format, session lifecycle                                    |
| 2026-09-23 | Samyak  | Day 2 implementation: Int16LE 640B frames via AudioWorklet                              |
| 2026-09-23 | Samyak  | Day 3: fix endpoint to /ws/session, fix session.start payload, document playback format  |
| 2026-09-24 | Samyak  | Day 4: audio.flush and audio.flush.ack specification for immediate playback silencing   |
| 2026-10-02 | Aryan   | Day 10: shared protocol v0.3 transcripts; turn = utterance (echo per utterance); proposed ASR_FAILED |
| 2026-10-02 | Aryan   | Day 11: shared protocol v0.4 (turn.state, agent.text, agent.done); ASR_FAILED, LLM_FAILED, INPUT_REJECTED proposed together in §2.5 |
| 2026-10-05 | Samyak  | Day 15 (W3D1): shared protocol v0.5 telemetry specification for Latency HUD in §2.6     |
| 2026-10-06 | Aryan   | Shared protocol v0.7 (day 13, barge-in): no new message; `dev.flush` removed; `audio.flush` first on barge-in and possible during `thinking`, after `agent.done`, after `audio.end`; `flush.ack` for a turn no longer current is accepted; `cancelling → listening` with a new `turn_id`, `cancelling → idle` removed; §2.7 with the corrected barge-in sequence diagram |
| 2026-10-06 | Aryan   | Shared protocol v0.6: `audio.start.sample_rate` (§2.2 rate no longer fixed at 16000); `speaking` = first audio; `TTS_FAILED`; version table in §2; §2.3 brought in line with protocol.py (`flush.ack` shape, `audio.start`/`audio.end`/`audio.flush` with `turn_id`, `dev.flush`, all error codes); §2.5 stale day-11 notes replaced; §2.6 notes the backend does not send telemetry |
| 2026-10-07 | Aryan   | Editorial, no version change (day 15, persona voices): §2.2 sample-rate note no longer names one voice; the rate is the session persona's voice |
| 2026-10-08 | Aryan   | Shared protocol v0.8 (feat/english-voice), note-only: `agent.text` / `agent.done` can be Latin script (English replies, §2.5); `audio.start.sample_rate` can change between replies of one session (§2.2). No new message or field |
| 2026-10-11 | Aryan   | Editorial, no version change (docs/drift): §2.2's stale "frontend gap" note replaced; the frontend has read `audio.start.sample_rate` since `feat(frontend): add turn UI states and error handling` |
| 2026-10-12 | Aryan   | Shared protocol v0.9 (feat/push-to-talk1): `session.start.mode` (`vad` default, `ptt`) and `session.started.mode`; `ptt.start` / `ptt.end`; `BAD_MESSAGE` also for an unknown `mode` and for a ptt message in a `vad` session; §2.8 push-to-talk, with the client's rule (frames only between `ptt.start` and `ptt.end`, `ptt.end` after the last frame) |
| 2026-10-13 | Aryan   | Editorial, no version change (fix/frontend-demo): §2.8 status "Proposed, pending Samyak" changed to "Implemented: backend #46, frontend fix/frontend-demo"; the browser now sends `session.start.mode`, `ptt.start` and `ptt.end` |
| 2026-10-14 | Aryan   | Editorial, no version change (fix/cut-turn-race): §2.4's stale "a turn that is flushed gets no transcript at all" replaced; a turn cut by a barge-in still gets its `transcript.final` (possibly after `audio.flush`), because its words are carried into the next reply |
| 2026-11-11 | Aryan   | Shared protocol v0.10 (feat/reply-language): `session.start.reply_language` (`any` default, `en`, `hi`) and `session.started.reply_language`; `BAD_MESSAGE` also for an unknown `reply_language`; §2.5 note: a forced language is asked of the model and picks the voice for the whole reply |
| 2026-11-16 | Aryan   | Shared protocol v0.11 (feat/google-auth): §2.9 sign-in. `/ws/session` handshake refused (HTTP 403, no socket) without an allowed `Origin` and a valid `vaani_session` cookie; `POST /auth/google`, `GET /auth/me`, `POST /auth/logout`; `AUTH_REQUIRED`, `AUTH_INVALID_TOKEN`, `AUTH_EMAIL_UNVERIFIED`, `AUTH_NOT_ALLOWED`, `AUTH_BAD_ORIGIN`, `AUTH_UNAVAILABLE` (HTTP only). No new socket message or field |
| 2026-11-24 | Aryan   | Editorial, no version change (fix/ui-polish-2): §2.9 notes `[auth] allow_all_emails`; when true any verified Google account passes and the handshake skips the allowlist. No message, field or status change |
| 2026-11-26 | Aryan   | STUDIO API v0.1 (feat/voice-studio): section 4, the voice studio's HTTP routes on its own server (`/studio/health`, `/studio/voice` GET and DELETE, `/studio/challenge`, `/studio/enrol`, `/studio/generate`) and their `STUDIO_*` error codes. Section 3's planned enrolment API is replaced by it. SHARED PROTOCOL version unchanged |
| 2026-12-03 | Aryan   | LECTURE API v0.1 (feat/lecture-mode-core): section 5, lecture mode's HTTP routes (`/api/lectures`: create, upload, chunks, finish, list, get, transcript, delete), the report's shape, and the `LECTURE_NOT_FOUND`, `LECTURE_BAD_PLAN`, `LECTURE_BAD_AUDIO`, `LECTURE_TOO_LONG`, `LECTURE_NOT_READY` and `LECTURE_CONFLICT` codes. SHARED PROTOCOL version unchanged |
| 2026-12-03 | Aryan   | LECTURE API v0.2 (feat/lecture-quality): report `note`; topic `status` `found` / `partly_found` / `not_found_in_recording` (was `covered` / `partial` / `missed`); `coverage` `{ found, total, not_found }` (was `{ covered, total, missed }`); question `outcome` `answer_found` / `deferred` / `no_answer_found` (was `answered` / `deferred` / `not_answered`); questions in time order, one per question across overlapping windows; uploads cut at pauses (30 to 45 s chunks). SHARED PROTOCOL version unchanged |
| 2026-12-03 | Aryan   | Shared protocol v0.13 (feat/lecture-quality): `user.text`, a finished typed or signed message answered like a spoken turn, barging in like speech; `BAD_MESSAGE` for empty, over `[gateway] max_user_text_chars`, under `min_text_interval_ms` since the last one, or while the user is speaking; §2.10 |
| 2026-12-05 | Aryan   | LECTURE API v0.3 (feat/observe-analysis), product name Vaani Observe: `POST /api/lectures` requires `purpose` (`"classroom"`) and `expectations` (at most 1000 characters), at most 12 topics (`LECTURE_BAD_PLAN`); `GET` returns them. Report version 2: `measured` (adds `timeline`, `pauses`, `share_of_session_pct`, question `topic_idx`; drops `asked_by`), `ai_assessment` (per-topic judgement, Q&A verdicts, overall) and `notes` (key points; Q&A list with the teacher's answer copied from the transcript, `ai_generated: false`), every model object tagged `ai_generated: true`; `llm_calls`; `errors` keys `structure`, `assessment.<idx>`, `notes`. SHARED PROTOCOL version unchanged |
| 2026-12-05 | Aryan   | LECTURE API v0.4 (feat/observe-ui), schema v5: topics are `{ name, scope_note }` (at most `max_scope_note_chars`, 300); `planned_minutes` removed from the API, the database (`lecture_topics.scope_note` added, `planned_minutes` dropped) and the report. Report version 3: `measured` (topics with `discovered` and no status; no `coverage`), `class_summary` (concepts covered / not covered / planned for later / unverified, discovered topics, topics not found, key points, Q&A) and `educator_feedback` (needs more time with the missing concepts, answers to improve, deferred questions, tips, strengths and top improvements); `needs_more_time` set by code; `unverified_concepts`. `expectations` optional in `POST /api/lectures`; report `expectations` `{ text, source: user | ai_inferred, ai_generated }`, inferred by one request before stage 2 when empty (error key `expectations`); at most 3 + topics requests. `GET /api/lectures/{id}/summary.md`. SHARED PROTOCOL version unchanged |
| 2026-12-06 | Aryan   | LECTURE API v0.5 and HISTORY API v0.1 (feat/notes-history), schema v6. Lecture report (still version 3): `notes` (`detailed` study notes per topic from that topic's lines only, `not_taught` split into not covered and planned for later, `unavailable`) replaces `class_summary.key_points`; stage 2 concepts gain `what_it_is`; one pause rule, `pauses: { min_s, count, total_s, items }`, and `timing.dead_time` removed; error key `notes.<idx>`; at most 3 + 2 x topics requests. Section 6: `GET /api/history`, `GET` and `DELETE /api/history/conversations/{id}`, `HISTORY_NOT_FOUND`; `sessions.owner_email`. SHARED PROTOCOL version unchanged |
| 2026-12-06 | Aryan   | LECTURE API v0.6 (feat/observe-trust), schema v7: `POST /api/lectures` takes `report_language` (`"en"` default, `"hi"`), stored per lecture and returned by `GET`; the model writes stage 2, study notes, stage 3 and inferred expectations in it. Report (still version 3): `measured.delivery` (pace overall and per topic, loudness, pitch variability, monotone and low-energy stretches, factual `lines`), from `wpm`, `loudness_sd_db` and `pitch_sd_st`, new per-segment fields also in `GET .../transcript`; `top_improvements` are cross-topic, a repeat of a tip dropped in code; `summary.md` gains "Delivery (measured)". §2.10: the browser's sign input is removed; `user.text` is typed text. SHARED PROTOCOL version unchanged |
| 2026-12-07 | Aryan   | LECTURE API v0.7 (fix/observe-pauses), schema v8 (`lecture_chunks.speech_json`). Report (still version 3, same shape): `pauses` and the `timeline`'s pauses are measured with Silero VAD per chunk, between the first and the last segment, wherever they fall; segments with speech under less than `[lecture] min_speech_fraction` (0.15) of their length are dropped as hallucinations, and every kept segment's `start_ms` / `end_ms` (in the report and `GET .../transcript`) is trimmed to the speech inside it, so its `wpm` counts speech time only. SHARED PROTOCOL version unchanged |
| 2026-12-08 | Aryan   | LECTURE API v0.8 (feat/interview-questions). Report (still version 3): optional `notes.detailed[*].questions`, interview questions per topic (`concept`, `level`, `question`, `key_points`, `scope` taught / beyond, `segment_ids`), written in the same request as that topic's study notes (request budget unchanged); taught ones pass the evidence check, beyond ones cite nothing; malformed ones dropped and counted, never costing the notes; absent in older reports. `summary.md` and the PDF show them. No schema change. SHARED PROTOCOL version unchanged |
| 2026-12-08 | Aryan   | LECTURE API v0.9 (feat/topic-completion), schema v9 (`lectures.completion`, `lectures.finished_at`, `lecture_topics.completed`). `POST .../finish` takes an optional `{ completed_topics }`; new `POST .../completion` (`{ completed_topics }` or `{ skip: true }`, 409 when not waiting); without an answer the analysis waits at most `[lecture] completion_wait_s` (300 s) and then runs with every topic not completed. `GET` adds `completion` and `topics[*].completed`. Report (still version 3): optional `completion`, and per study-notes topic `completed` and `important_for_interviews`; a completed topic gets beyond questions on the whole topic and the interview list, a not-completed or discovered one taught questions only; a completed topic's `planned_for_later` becomes `not_covered` (typed expectations) or an interview entry (inferred). Request budget unchanged. SHARED PROTOCOL version unchanged |
| 2026-12-08 | Aryan   | INTERVIEW API v0.1 (feat/mock-interview, HTTP part), schema v10 (`interviews`, `interview_lectures`, `interview_questions`, `interview_answers`): section 7. `GET /api/interviews/lectures` (selectable lectures with a reason), `POST /api/interviews` (202, planned in the background by one analysis-model request), `GET /api/interviews`, `GET /api/interviews/{id}` (hint and key points hidden until ended), `POST .../end`, `POST .../score`, `GET .../report`, `GET .../report.md`; states `planning`, `plan_failed`, `planned`, `live`, `scoring`, `scored`, `score_failed`; `INTERVIEW_NOT_FOUND`, `INTERVIEW_BAD_REQUEST`, `INTERVIEW_TOO_LARGE`, `INTERVIEW_CONFLICT`, `INTERVIEW_NOT_READY`, `INTERVIEW_SCORE_FAILED`; report version 1, every number computed in code. The interview session on `/ws/session` (SHARED PROTOCOL v0.14) is not built yet. SHARED PROTOCOL version unchanged |
| 2026-12-08 | Aryan   | Shared protocol v0.14 (feat/mock-interview, interviewer session): §2.11. `session.start.interview_id` (the agent then speaks first: `idle` → `thinking` in an interview session only; reply language English); `interview.command` (`repeat`, `skip`, `hint`, `end`, `finish_answer`); `interview.started`, `interview.phase`, `interview.question`, `interview.follow_up`, `interview.hint`, `interview.ended`; `INTERVIEW_NOT_FOUND`, `INTERVIEW_NOT_STARTABLE`. Section 7 (INTERVIEW API, same v0.1, no route added): `live` reachable, end reasons `completed`, `disconnect`, `asr_cap`, `POST .../end` stops a live session, and an asked question left unanswered counts 0 when the student ended the interview. A session without `interview_id` is unchanged |
| 2026-12-09 | Aryan   | Shared protocol v0.14 rewritten in place (never shipped; feat/mock-interview): §2.11 is one question at a time and push-to-talk or typed only. Removed `interview.started`, `interview.phase`, `interview.follow_up`, the `repeat` field of `interview.question`, `finish_answer`, spoken and typed commands, the live follow-up judge, the silence nudge and the interview's own 3000 ms end of turn. Added `interview.answer` (the whole answer after every piece) and the buttons `next`, `redo`; `cancelling` → `thinking` for a button that cuts the interviewer. INTERVIEW API v0.2: report version 2 (`verdict`, `wrong`, `improve` per question; `strong`, `weak`, `missing`, `wrong`, `focus_next` in the summary; `dont_know` and `follow_up` gone; three new correction reasons; `focus_next` lists the key points to study, skipped questions' included; `409 INTERVIEW_REPORT_OUTDATED` for a version 1 report on both report routes). No schema change |
| 2026-12-10 | Aryan   | LECTURE API v0.10 (feat/provider-chain), schema v11 (`provider_usage`, `lectures.transcribed_locally`): `GET /api/lectures/{id}` adds `transcribed_locally`. Section 8: per-job provider chains, their env overrides, daily budgets and reset times, `python -m vaani.usage`. §2.3 `LLM_FAILED`: when every talk provider is skipped or failed before answering, the reply is the busy line instead (no new message or field). Interview planning that finds every provider used up ends in `plan_failed` with a busy message (INTERVIEW API shape unchanged). SHARED PROTOCOL version unchanged |
| 2026-12-11 | Aryan   | Shared protocol v0.15 and INTERVIEW API v0.3 (follow-up questions from feat/mock-interview, merged into dev with feat/provider-chain). v0.14 and v0.2 shipped with PR #100 without follow-ups, so these are new versions, not edits: 2.11 `interview.judging` and `interview.follow_up` (at most one per question; afterwards `interview.answer` carries the follow-up's answer); `next`, `skip`, `redo` and `repeat` during a follow-up; one judge request per judged `next` within `[interview] judge_timeout_s`, any failure moves on. 7: `follow_ups` (default true) at create and in `settings`; report version 2 gains `follow_up` and `follow_up_answer` per question (absent in reports built before: read as null), scored together with the answer. Additive: an interview without `follow_ups` runs exactly as in v0.14. No schema change (schema v10 already had both columns) |
