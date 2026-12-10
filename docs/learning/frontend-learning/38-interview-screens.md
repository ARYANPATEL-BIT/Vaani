# 38. Mock interview: the live session and the report v2 screens

Branch: `feat/mock-interview`. Builds on `36-interview-setup.md` and `37-interview-results.md`
(the setup and the first results screen, report version 1).

## 1. What

The interview page runs the interview itself. After planning it shows how many questions
there are (never the questions), and Start opens the session: one question at a time, spoken
aloud, answered with a **click-to-talk** button (click to start, click again to send; or the
space bar) or by typing, with "your answer so far", Redo, Hint, Skip, Next ("Finish" on the
last) and End. A recording longer than the server's per-piece cap is split and sent in pieces
without the student noticing. Then scoring ("Score again" if it failed) and the results for
report version 2. **Follow-up questions** (a setting, on by default): "Thinking..." while
"next" is judged, the follow-up under the question, and on each result card.

## 2. Why

The session (protocol v0.14) exists on the server, so the page must speak it. Hold-to-talk
was replaced by click-to-talk (2026-12-10): holding a key or a mouse button through a long
answer is tiring, and the server ends any press at 30 s (`[endpoint] max_utterance_ms`) and
drops every later frame, so a long answer lost its end. A first browser run found a real bug:
a typed piece refused by the server (`BAD_MESSAGE`) left the page waiting for ever; a refusal
now returns to "your turn" (`docs/findings/interview/browser_check_20261209.txt`).

## 3. How

**From socket messages to screen states.** The session uses the same WebSocket as a
conversation (one long-lived two-way connection). `useInterviewSession.js` opens it through
`hooks/useAudioCapture.js` with the interview's id. Every server message and every local
action (a press starts or ends, a piece is typed, a button is sent, the socket closes) goes
into ONE function, `sessionState.reduce`. A **reducer** is a function (state, event) -> new
state: the session's logic lives there, with no React, so `sessionState.test.js` replays real
message sequences in node. Its `phase` is connecting, speaking (the interviewer), ready,
recording, transcribing ("Sending..."), waiting (a button is on its way), judging, ended or
dropped. `buttonsFor` reads the phase; `SessionScreen.jsx` only draws what they return.

**Click to talk.** A *press* is the existing `ptt/pttPress.js` state machine (idle, holding,
stopping): microphone frames are sent only between `ptt.start` and `ptt.end`, the same
messages talk mode's hold-to-talk sends, so the server cannot tell the difference.
`TalkToggle.jsx` is a plain `onClick` button: the mouse, a finger and Enter or Space on the
focused button all work alike. It has `aria-pressed`, and its visible words say the state
("Click to talk", "Recording 0:07", "Sending..."). The space bar toggles it from anywhere on
the page (`sessionState.spaceToggles`): keydown only, never a held key repeating, never from a
text field, editable text or a focused button. The logic lives in `interview/talkControl.js`,
plain JS tested in node with a fake clock (`talkControl.test.js`); the hook only wires it to
the real press and a 100 ms timer. The page follows the press's REAL state, so a refused press
never shows "recording".

**The auto-split.** While recording, every 100 ms `talkControl.tick` reads the mic level
(`readMicLevel`, loudness 0..1). From 20 s into a piece, 300 ms of quiet (below 0.01) splits
it there, a clean cut between words; with no pause it splits at 25 s
(`INTERVIEW_SPLIT_AT_MS` in `config.js`, which must stay below the server's 30 s). A split is
`pttPress.split()`: it asks the audio worklet for the samples it still holds (sent as one last
frame), and when the answer comes sends `ptt.end` and `ptt.start` back to back in the same
handler, so the next frame already belongs to the new piece: **no audio is lost** (at most
19 ms of silence padding). The press never leaves "holding", so the page stays "recording"
and the timer counts from the click. The server transcribes one piece at a time; the first
piece's words arrive after the second piece opened, so `turns.py` *carries* them into it and
adds both as one answer. The server's turn messages during a split are ignored while recording.

**A button while recording.** Next, Finish and End work while recording; Redo, Hint, Skip
and Replay do not. `talkControl.command` sends the recording first (`pttStop`) and keeps the
button until the press is idle (its `ptt.end` sent); then it goes out, and the server holds it
until the piece's words are added. A dropped socket stops the mic (`stopCapture`), forgets a
waiting button and shows the dropped message; pieces already sent are saved.

**Follow-ups.** `interview.judging` sets the phase `judging`: "Thinking...", only End works
(anything else would cut the judge and cost a second request). "Okay." is spoken meanwhile,
so `speaking` does not end judging; `cancelling` or `idle` does. `interview.follow_up` moves
the answer so far to `firstAnswer` (shown dimmed) and empties `answer`: from then on
`interview.answer` carries the follow-up's answer, so Redo clears only that. The setting is
a segmented choice sent as `follow_ups`; `ResultsQuestions.jsx` shows each follow-up.

**Disabled looks disabled.** One rule in `interview.css` covers every button on the session
screen: `opacity: 0.4` (it blends toward the page's own background, so it lowers the contrast
in light and dark mode alike), no raised shadow, and the `not-allowed` cursor.

**React's double start.** In development StrictMode mounts each component twice; two starts
would open two sockets for one interview. The start waits on a zero-delay timer that the
throwaway mount's cleanup cancels.

**Results from the report.** The server computes every number and verdict; `resultsView.js`
only picks words, formats and builds links to the lecture lines
(`/observe?id=<lecture>&seg=<line>`). The print view never prints an error.

## 4. When

Start opens the socket. Every socket message and button press runs the reducer once. While
recording, the timer and the split check run every 100 ms. After `interview.ended` the page
closes the socket and polls the interview every 2 s until it is scored.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| One reducer for all session logic | `useState` flags set in each message handler | The rules would be spread over handlers and untestable without a browser |
| Click to talk | Keep hold-to-talk | Holding through a long answer is tiring, and a press over 30 s lost its end |
| `pttPress.split()`: end and start in one handler | Stop, then start again from a React effect | The effect runs a render later: 1-3 frames (20-60 ms) of speech lost at every split |
| Split at a quiet moment from 20 s, else at 25 s | Always split at 25 s | A cut in the middle of a word is transcribed as two broken words |
| A button while recording waits for `ptt.end` | Send it at once | It would reach the server while the press is open, and be refused ("release push-to-talk first") |
| While judging, only End can be pressed | Disable only Next, Redo and Skip | Talk, Hint or Replay would also cut the judge and cost a second model request |

## 6. Known issues

- `INTERVIEW_SPLIT_AT_MS` (25 s) mirrors the backend's `max_utterance_ms` (30 s) by hand: the
  server does not send it. The comment beside it in `config.js` says so; `config.toml` has no
  matching note yet.
- The spoken greeting is the backend's (`[interview.lines]` in `backend/config.toml`): a
  voice interview hears "click the talk button to answer, and click it again to send"
  (`greeting`); a typed one hears `greeting_typed`, which names no button.
- Two clicks faster than one React render (a few ms) may both be read as "start" (the
  control learns the press's state one render later); the second is then ignored.
- No re-join: a reload or a lost connection ends the interview (the protocol has no resume).
- One browser run (headless Chromium, Chrome's fake mic looping a 5.5 s English clip, local
  Whisper): a 35 s recording split at 24.5 s into frames 429-1654 and 1655-2180 (none lost)
  and arrived as one 420-character answer. A follow-up answered by voice and Next while
  recording were not exercised in the browser (unit tests only): no follow-up came on Q1.
