# 28. Write in and Sign on /talk

> The Sign part was removed in feat/observe-trust (see git history). Write in stays, now always shown on /talk (backend-learning/34).

Branch: `feat/sign-and-text-input`

## 1. What

`/talk` gets two ways to speak without speaking. **Sign**, a footer button, opens a camera panel: it
recognises hand signs *the user has taught it*, lines them up as a caption, and sends the caption to
the live agent, which answers it out loud. **Write in**, a text box shown while the panel is open,
sends typed messages the same way, camera on or off. Sign mode has no Talk and no End: the session
opens and ends by itself; the mic is never used. Lecture mode gains a short-topic warning and a
screen wake lock. Design: `docs/design/sign-on-air/`.

## 2. Why

The server could already answer typed text (SHARED PROTOCOL v0.13, `docs/contracts.md` 2.10), but
nothing in the browser sent it. Typed latency through the page, 12 turns, send to first audio frame:
p50 423 ms before the mic-less session, 477 and 367 ms in two runs after; 0 mic requests and 0 audio
frames while signing (`docs/findings/sign-input/latency_20261205.txt`). Real-camera test, 2026-12-05,
MacBook, Chrome, built-in camera: taught WATER and EARTH were recognised, sent as a signed turn, and
Vaani replied. Accuracy was not measured as a rate. Screenshots: `docs/findings/sign-input/`.

## 3. How

**Three ideas first.** `user.text` is a protocol message carrying a *finished* turn as text: the
server skips listening and transcribing and goes straight to the reply. **Barge-in** means cutting in
while Vaani talks: the server stops her audio and opens a new turn (contracts.md 2.7); a `user.text`
sent while she speaks is one. A **session** is the open WebSocket after `session.start`; the **mic**
is a separate thing that feeds it audio frames. A session can exist with no mic at all.

**Write in.** `talk/WriteIn.jsx` holds the box (Enter sends, Shift+Enter is a new line). Sending
goes through `talk/useWriteIn.js`, the one send path for typed and signed text:
1. The page checks the server's refusal rules itself (`talk/writeIn.js`, a pure function): over
   500 characters, the user speaking, or under 1000 ms since the last accepted send. A refusal is
   a quiet note and the text stays in the box.
2. No session yet (camera off) is *not* a refusal: the message waits ("Sending..."), `openSession`
   asks the page to open the same mic-less session the camera would (through a ref, a box the page
   fills after render, because the opener is built from a function that itself needs `useWriteIn`),
   and it is sent when `wsStatus` turns `ready`. Ending `error` or `disconnected` instead shows
   "Not sent: the session did not open"; the text stays. Then `sendUserText` sends it.
3. `turn.state listening` means accepted (the box empties); `error BAD_MESSAGE` means refused, and
   `StudioPage.jsx` hands that error to `useWriteIn`'s `handle` first, so it becomes the note, not
   the red banner. The source ("typed" or "signed") tags the turn in `talk/ScriptColumn.jsx`.

**Signing without the mic.** `talk/signSession.js` holds three pure decisions; `StudioPage.jsx`
asks them and acts:
1. *Camera goes live* (`SignPanel.jsx` calls `onLive`), or *Send with no session*: if none is open
   or opening, open one (`sessionOnSignStart`; one decision, so the two never open two sessions).
   `useAudioCapture`'s `startCapture` takes `withMic` false: socket and `session.start` only, no mic
   prompt, no frames. The mic itself now lives in `hooks/micGraph.js`, skippable on its own.
2. *Sign turned on during a spoken session*: keep the session, stop the mic (`stopMic`). Not
   blindly at once: the server ends a spoken turn by *counting silent frames*
   (`backend/vaani/endpoint.py`). Cut the frames mid-sentence and that turn never ends, so every
   signed message is refused "you are speaking". So `micStep` says: a held push-to-talk press is
   closed with `ptt.end`; an open spoken turn (`listening`) is waited out; then the mic stops.
3. *Sign closes* (Sign · on again, Esc, or leaving the page): the session ends as the close starts.
While Sign is open the footer (`talk/StudioDock.jsx`) shows only "Sign · on", no Talk, no End; the
lamp reads "On air · signing" (`studioState.js` view `signing`, words in `talkContent.js`).

**Hand landmarks.** A *landmark* is a named point on the hand. MediaPipe's `HandLandmarker`
(`@mediapipe/tasks-vision`) returns 21 per hand per video frame: x and y as fractions of the picture,
plus depth. `sign/useHandTracker.js` asks for the camera only on "Turn camera on", loads the library,
its *wasm* (compiled code the browser runs fast) and the model from URLs in `config.js`, runs
detection on each frame, draws the points (`sign/drawHand.js`), and stops every camera track on
close. A cancellation token (a flag the slow steps check) shuts down a camera that starts too late.

**Normalisation and kNN** (`sign/handMath.js`). Each hand is moved so the wrist is at zero and
divided by the palm's length, leaving its *shape*, the same near or far. Teaching a word stores 30
such snapshots. To recognise, k-nearest neighbours: measure the distance to every snapshot, keep the
5 closest and let them vote; confidence is the winner's share. Farther than `SIGN_MAX_DISTANCE`:
"No match". No training, so Teach and Forget work at once.

**The 1 s rule** (`sign/holdRule.js`). A word is accepted only after winning every frame for 1 s,
and not again until the hand leaves. `sign/useSigns.js` feeds frames to these and saves words per
user (`sign/signStore.js`, localStorage keyed by email).

**FLIP zoom and the dock** (`sign/zoom.js`, `sign/SignPanel.jsx`). First, Last, Invert, Play:
measure the TV screen, lay the camera box out full size, transform it to *look* like the TV, then
animate the transform away (cheap for the graphics card); backwards on close, then the camera stops.
An animation with `fill: 'both'` *holds* its last frame after it ends; `cancel()` drops the hold
and the element shows its own CSS again (for the TV: full size, opaque). So `zoom()` never cancels:
it hands the finished animations back, and the panel cancels them in a `useLayoutEffect` (runs
after React changed the page, before the browser paints) in the commit that removes the TV. One
frame with the TV back over the camera, seen in a 30 fps recording, came from cancelling earlier.
The Caption strip sits in a *dock* whose grid row grows from `0fr` to `1fr`, so the camera box
shrinks smoothly. The camera label sits on a dark pill so it reads over a bright room (`sign.css`).

**Lecture checks.** Short-topic warning (`lectureForm.js`); screen wake lock (`lecture/wakeLock.js`).

## 4. When

Sign: the camera starts on "Turn camera on"; the session opens on its first live frame or first
Write in Send, whichever is first; the mic stops once Sign is on and no spoken turn is open; the
session ends when the panel starts to close. Detection runs once per video frame. Write in sends on Enter and cuts in if Vaani speaks.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Open the session when the camera goes live | Open it when the panel opens | A session (and its server row) would open for people who only look, or only Teach |
| Wait for an open spoken turn, then stop the mic | Stop at once and send ~1 s of silent frames to close the turn | Fake audio while signing, and the browser would have to copy the server's silence windows |
| No End in Sign mode: Sign · on and Esc close panel and session | A small End beside Sign · on | Two buttons for one thing; an End that kept the panel open would leave a live panel with no session |
| Send with no session opens one and waits for it | Refuse with "Turn the camera on to go on air" | Typing would need a camera the typist may not have or want on |
| Mic graph in its own file (`micGraph.js`) | A `withMic` check inside each of the hook's mic steps | The mic now starts and stops apart from the socket; the hook was already 591 lines |
| MediaPipe `HandLandmarker`, loaded on camera start | A static import | Every `/talk` visit would download about 150 kB more for a panel most never open |
| kNN with k = 5 in plain JS | A small trained network (TensorFlow.js) | A second big library, a retrain on every Teach, and 30 samples a word is too few |
| Grow the dock's grid row, `0fr` to `1fr` | Slide the strip in with `transform` only | A transform does not move layout: the camera box would still jump smaller |
| FLIP with the Web Animations API | CSS transitions driven by React state | A transition cannot start from a rectangle measured at run time, and has no "finished" promise |
| Cancel the held zoom in the commit that removes the TV | `animation.commitStyles()` (write the last frame into inline style), then `cancel()` | It works too, but leaves styles React does not know about on elements React draws; the effect leaves nothing behind |
| Page checks the refusals before sending | Send everything, show the server's `BAD_MESSAGE` | Every refusal would cost a round trip, and the text would leave the box too early |
| `CPU` delegate (`HAND_DELEGATE`) | `GPU` | Faster but fails on some machines; CPU matches the CPU-by-default rule |

## 6. Known issues

- One real-camera test (2026-12-05); `SIGN_MAX_DISTANCE` 0.35 not yet tuned on measured distances.
- Esc inside a text box does nothing (the box keeps it), so Esc closes Sign only from outside it.
- Sign on mid-sentence: its half sentence is still answered; `micStep` wait paths are unit-tested only.
- A `BAD_MESSAGE` that arrives while a text is in flight is taken as its refusal (no request id).
- `useAudioCapture.js` is 560 lines and `StudioPage.jsx` 324, over the ~300-line limit.
- Recognises one user's taught still shapes, one hand: not sign language. Camera-off Send: not yet run live.
