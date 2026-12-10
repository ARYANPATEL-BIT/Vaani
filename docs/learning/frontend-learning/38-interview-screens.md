# 38. Mock interview: the live session and the report v2 screens

Branch: `feat/mock-interview`. Builds on `36-interview-setup.md` and `37-interview-results.md`
(the setup and the first results screen, report version 1).

## 1. What

The interview page now runs the interview itself. After planning it shows how many questions
there are (never the questions), and Start opens the session: one question at a time, spoken
aloud, answered by holding a big talk button (or the space bar) or by typing, with "your answer
so far", Redo, Hint, Skip, Next ("Finish" on the last) and End. Then a scoring screen with
"Score again" if scoring failed, and the results for report version 2: score, strong and weak
topics, what to focus on next with links to the lecture lines, what was missing, what was
wrong with its correction, and a card per question. The interview links, route and history
tab, hidden on dev for a demo, are back. Added 2026-12-10: **follow-up questions** (a
setting, on by default): "Thinking..." while "next" is judged, the follow-up under the
question, and the follow-up and its answer on each result card.

## 2. Why

Version 1 of the page could only preview questions and end them unanswered: the session
(protocol v0.14) did not exist yet. The backend has it now, so the page must speak it. Checked
in a real browser on the synthetic lecture, typed and by voice, with local Whisper; 7 Gemini
requests, 0 Groq (`docs/findings/interview/browser_check_20261209.txt`). That run found a real
bug: a typed piece sent within the server's 1-second minimum gap is refused (`BAD_MESSAGE`) and
no turn follows, so the page waited for ever in "Adding your words". A refusal now returns to
"your turn" and shows the reason.

## 3. How

**From socket messages to screen states.** The session speaks over the same WebSocket as a
conversation (a WebSocket is one long-lived two-way connection: both sides send messages
whenever they like). `useInterviewSession.js` opens it through the existing
`hooks/useAudioCapture.js`, passing the interview's id, which goes into `session.start` as
`interview_id`; talk passes none, so its message is unchanged (`turnState/sessionStart.test.js`).
Every message the server sends (`turn.state`, `interview.question`, `interview.answer`,
`interview.hint`, `interview.ended`, `error`) and every local action (a press starts or ends,
a piece is typed, a button is sent, the socket closes) goes into ONE function,
`sessionState.reduce`. A **reducer** is a function (state, event) -> new state: the whole
session's logic lives there, with no React, so `sessionState.test.js` replays real message
sequences in node. The state's `phase` is connecting, speaking (the interviewer), ready,
recording, transcribing, waiting (a button is on its way), ended or dropped. The subtle part:
a student's piece also goes `thinking` on the server, so `thinking` while recording or
transcribing means "transcribing", not "the interviewer". `buttonsFor` reads the phase: Next,
Skip, Hint and Replay are off while a piece is recorded or transcribed (its words would be lost
or land on the next question), everything is off while a button waits, and nothing works after
the end. `SessionScreen.jsx` only draws what these two functions return.

**Push to talk.** `HoldToTalk.jsx` uses pointer events, one set of handlers for a mouse, a
finger or a pen: down starts, up or cancel stops. `setPointerCapture` keeps the "up" coming to
the button even if the finger slides off, so a press never stays open by accident. The press
itself is the existing `ptt/pttPress.js` state machine (idle, holding, stopping): only between
`ptt.start` and `ptt.end` are microphone frames sent. The page follows its real state, not the
click, so a refused press never shows "recording". The space bar works from anywhere on the
page, but `sessionState.spaceStartsTalk` allows it only in a voice interview, never from a text
field, editable text or a focused button, so typing a space never starts a recording.
`usePlaybackQueue` plays the interviewer's speech as it arrives, so each question is spoken
automatically; a button stops it at once.

**Follow-ups.** Two new messages go through the same reducer. `interview.judging` sets the
phase `judging`: the status reads "Thinking...", and `buttonsFor` allows only End, because
any other button (or a press) would cut the judge on the server and the next "next" would
pay for a second request. "Okay." is spoken meanwhile, so `turn.state speaking` must NOT
end judging; `cancelling` (End cut it) or `idle` does. `interview.follow_up` stores the
follow-up (`followUp`), moves the answer so far to `firstAnswer`, and empties `answer`:
from then on `interview.answer` carries the follow-up's answer (contracts §2.11), so Redo
clears only that. `SessionScreen.jsx` shows the follow-up under the question with a
"Follow-up" label, and the first answer above "your answer so far", dimmed (`opacity` in
`interview.css`). The next `interview.question` clears both. The settings card is one more
segmented choice (`FOLLOW_UPS` in `interviewContent.js`, `followUps` in the form, sent as
`follow_ups` by `setup.createPayload`). `resultsView.js` reads `follow_up` and
`follow_up_answer` (missing in a report built before follow-ups: read as none) and
`ResultsQuestions.jsx` shows them under the answer, so the print view gets them too.

**Disabled looks disabled.** `buttonsFor` disables a button with the HTML `disabled`
attribute, but the ghost buttons (Redo, Hint, Skip) and "Add to answer" had no style for it,
so Redo looked pressable with nothing to redo. One rule in `interview.css` covers every
button on the session screen: `opacity: 0.4` (it blends the button toward the page's own
background, so it lowers the contrast in light AND dark mode with one number), no raised
shadow, and the `not-allowed` cursor.

**React's double start.** In development React's StrictMode mounts each component twice to
expose unsafe effects. Two starts would open two sockets for one interview, and the server ends
an interview when its socket closes. The start is scheduled with a zero-delay timer that the
throwaway mount's cleanup cancels.

**Results from the report.** The server computes every number and verdict; `resultsView.js`
only picks words, formats percentages and times ("at 02:10") and builds links
(`/observe?id=<lecture>&seg=<line>`, which opens the lecture report at that line).
`ResultsSummary.jsx` and `ResultsQuestions.jsx` draw it; the answer outline is a closed
`<details>` on screen, open on paper. The print view never prints an error: a failure shows on
screen only. An old version 1 report gets the server's "outdated" message.

## 4. When

Start opens the socket. Every socket message and button press runs the reducer once. After
`interview.ended` the page closes the socket itself and polls the interview every 2 s until it
is scored; `live` in a tab that did not start it is polled too, with End.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| One reducer for all session logic | `useState` flags set in each message handler | The rules (e.g. a piece's `thinking` is not the interviewer's) would be spread over handlers and untestable without a browser |
| Follow pttPress's real state for "recording" | Set "recording" on the button's pointer-down | A press the hook refused (no mic yet) would show "recording", then wait for ever for a transcript |
| Space bar via `spaceStartsTalk`, voice only, never in text fields | Any space starts talking | Typing an answer or a space on a button would start a recording |
| While judging, only End can be pressed | Disable only Next, Redo and Skip | Talk, type, Hint or Replay would also cut the judge, and the next "next" would cost a second model request |
| A zero-delay timer for the one start | Start in the Start button's click | The session's hook lives in the session screen, mounted after the click; moving it up would spread the session over two components |

## 6. Known issues

- The interviewer's spoken greeting says "hold the talk button" even in a typed interview: it is
  the backend's configured line (`[interview.lines] greeting` in `config.toml`), not the page's.
- The voice check used one 5.5 s English clip looping; Hindi and Hinglish speech were not tried
  in the browser (`docs/findings/interview/browser_check_20261209.txt`).
- No re-join: a reload or a lost connection ends the interview (the protocol has no resume); the
  page says so and offers the results.
- Latency from release to transcript was not measured in the browser; Whisper's decode took
  about 0.7 s a press in the server log of the same run.
