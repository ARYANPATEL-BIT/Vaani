# Sign and write-in on /talk: On Air design pack

After review on 2026-12-05, Write in shows only while the Sign panel is open. A second change
the same day: with the camera off the TV has three numbered steps instead of one line, and the
Caption strip shows only once the camera is live (the steps' look is the canvas frame
"Idea /sign — first open, off air", `SignPageOff`).

Design source: the canvas "Vaani landing page — On Air", row "Sign and write-in (/talk) — camera 2".
Each frame here has a screenshot (`.jpg`) and its markup (`.dc.html`). The markup is reference
only: build it with the existing On Air shell, tokens and stylesheets, not by copying it.

Rules in this README win over the pictures. `docs/contracts.md` section 2.10 wins over both.

## The idea

Talk is the radio, Lecture is the tape deck, Sign is the TV camera: sign language is seen, not
heard. The red TV (`frontend/src/assets/sign/monitor.webp`) shows only while the camera is off.
Once the camera is on, its screen grows into a big camera view that fills the left work area.

## Frames

| File | What it shows |
|---|---|
| `TalkWriteIn` | Talk ready, a draft in the Write in box under the Script (superseded: with Sign off there is no box) |
| `TalkWriteInRefused` | Listening (the user is speaking): the draft is kept and a quiet note shows (the box and note are as drawn, but only with Sign open) |
| `SignCameraOff` | Sign panel open, camera off: the TV, Turn camera on (superseded: three steps replace the one line, and there is no Caption strip; see "Camera off" below) |
| `SignZoom` + `zoom-1..4.jpg` | The zoom from the TV to the big camera (stills at 0.5, 1.15, 1.3, 2.5 s) |
| `SignLive` / `SignLiveInk` | Live guess on the picture, caption strip below (paper and ink) |
| `SignNoMatch` | A hand that matches no taught sign |
| `SignTeach` | Teaching a word: word box, Capture, 30 boxes, the word pills |
| `SignPhone` | Phone: the camera fills the width, caption and Send below |

## Layout (desktop 1440)

- The Sign panel replaces the left main column of /talk (headline, live line, live tape) while it
  is open. Header, rail and Script aside stay as they are; the footer changes (see "Session and
  footer").
- Camera box: the full width of the main column, about 566 px tall, radius 22, a heavy bezel
  (6 px #2A2420, 2 px #EFE3CC, 2 px #2A2420). The video fills it (`object-fit: cover`), mirrored.
  The hand points are drawn on a canvas over the video: cream lines, cream joints, red fingertips.
- Inside the camera box, top: on the left a red lamp and "Cam 2 · 1 hand" (lamp off and
  "Cam 2 · no hand" when no hand is found), on a dark pill (rgba(11,10,9,.6), radius 999px,
  padding 6px 12px) so it reads over a bright room; on the right the Sign | Teach · 06 switch.
- Inside the camera box, bottom: a dark fade with the lower third (live guess, or the Teach controls).
- Below the camera box: the Caption strip (Sign) or the word pills (Teach), only while the camera
  is live (see "Caption rule").
- The camera box and the Caption strip are dark in both paper and ink mode.
- Phone (390): the camera takes the free height, the guess sits on it, the caption and its two
  buttons below, then the honest note.

## Camera off

- The TV and, beside it, three numbered steps in an ordered list (`<ol>`), then "Turn camera on",
  then one small muted mono line under the button. The TV and the steps are centred vertically.
- Each step: the number (condensed, 30 px), the word (condensed, 34 px), one line under the word
  (15 px, muted). 01 and 02 use the text colour; 03 is red (`--tk-red`).
- The TV may grow to 640 px wide, still limited by the row's height and width.
- Tablet (under 1200): the TV above the steps. Phone (under 768): the TV beside smaller steps,
  then the button and the line full width, because the Write in box takes the height below.
- Blocked, no camera, model failed: the same steps; the small line becomes the problem's own
  words (in `--tk-redText`, read out as an alert), and the button says "Try again" (none for no
  camera).

## Caption rule

- The Caption strip, with Clear and Send sentence, is not shown while the camera is off,
  starting, blocked or missing.
- It appears once the camera is live and the zoom has ended, growing up into place in 0.3 s;
  the camera box shrinks with it. Reduced motion: it just appears, no animation.
- In Teach mode the word pills take its place.

## The TV

- `monitor.webp` is 1360 x 1040. Its screen, as % of the image: left 16.47, top 28.46,
  width 48.24, height 47.31. The tally lamp centre: left 79.85, top 28.85, size 3.1 % of the width.
- Camera off: the screen shows a test card (vertical bars, "NO SIGNAL", "CAMERA OFF") drawn in code.

## Motion

| Moment | What moves |
|---|---|
| Turn camera on | Once the first video frame is ready: the camera box grows from the TV's screen rectangle to its full size in 0.7 s (cubic-bezier .6,0,.2,1); the TV scales up with it and fades out in the first 60 %; the headline and line fade out; the lamp, switch and lower third fade in after. Measure both rectangles and animate with transforms (FLIP), so the start matches the TV screen exactly |
| Close the panel | The reverse, then the camera stops |
| Hand tracked | The lamp pulses slowly; no pulse with no hand |
| Holding a sign | The hold bar fills over 1 s; the word is outlined until then |
| Word accepted | The word turns solid and drops into the caption (0.6 s, small overshoot) |
| Capture | The 30 boxes fill one by one over about 1.5 s; a soft white flash on the picture |
| Reduced motion | No zoom (a plain cut), no pulse, no drop, no flash; outlined to solid at once |

Nothing loops while the camera is off.

## Recognition rules (what the screen shows)

- Confidence = the share of the 5 nearest snapshots that name the winning word (4 of 5 = 80 %).
- A word is accepted when the same word wins for 1 s in a row and its distance is under the
  limit. After that, the same word is not accepted again until the hand leaves or another word wins.
- Farther than the limit from every taught sign: "No match", "Confidence too low". Never a forced guess.

## Session and footer

In Sign mode nothing is started or ended by hand: there is no Talk and no End button, and the
microphone is never used (`frontend/src/talk/signSession.js`).

- The camera goes live, or Write in's Send is pressed, and no session is open: the conversation
  session opens by itself, as Talk opens it, but with no microphone (no permission prompt, no
  audio frames). A typed message waits ("Sending…") and goes out once the session has started.
- A spoken session is already running when Sign is turned on: the microphone stops (after the
  user's open turn ends) and the same session carries on; the Script continues.
- While the Sign panel is open the footer shows only "Sign · on". No End, no Talk, no Stop, no
  Space-to-talk. "Send sentence" in the caption is the main action.
- Closing the Sign panel (Sign · on again, Esc, or leaving the page) ends the session and stops
  the camera. The normal Talk button comes back;
  pressing it starts a normal spoken session.
- The header lamp reads "On air · signing" while Sign is open and Vaani is idle; "On air ·
  thinking" and "On air · Vaani speaking" as usual.
- Write in uses the same session: no Talk press needed to type.

## Exact words

Footer button: "Sign" (off) and "Sign · on" (on, `aria-pressed`). While the Sign panel is open the
footer's right corner shows the honest note:
"Recognises the signs you taught, for you; not full sign language yet."

| State | Words |
|---|---|
| Camera off | Headline "Sign." · steps "01 Teach" "Show Vaani your signs, once." · "02 Sign" "Hold each one for a second." · "03 Send" "Vaani answers out loud and in words." · button "Turn camera on" · under it "Camera on only while this panel is open." |
| Camera blocked (not drawn) | "The camera is blocked. Allow it in the address bar, then try again." · button "Try again" |
| No camera (not drawn) | "No camera found." |
| Live | the word · "Hold 0.7 / 1.0 s" · "Confidence 80%" |
| No match | "No match" (outlined, grey) · "Confidence too low" |
| No signs taught yet (not drawn) | "No signs yet" (outlined, grey) · button "Teach your first sign" |
| Caption (camera live only) | label "Caption" · empty "Accepted signs line up here" · "Clear" · "Send sentence ↵" (off while empty) |
| Teach | label "Word" · button "Capture", while capturing "Capturing" · "18 / 30" · each word a pill with × ("Forget water") · confirm "Forget Please?" "Keep" "Forget". Capture is off while the word box is empty |
| Switch | "Sign" · "Teach · 06" (06 = number of taught words) |

Write in (under the Script, only while the Sign panel is open; on a phone, under the Sign panel):

| State | Words |
|---|---|
| Box | label "Write in" · counter "37 / 500" · placeholder "Type to Vaani…" · button "Send ↵" |
| Over the limit (not drawn) | counter turns red, Send is off, note "Over 500 characters. Make it shorter to send." |
| You are speaking | note "You are speaking. Send it after your turn." |
| Too soon (not drawn) | note "One message a second. Try again in a moment." |
| No session (camera off) | not a refusal: the session opens and the message is sent once it has started |
| That session failed to open | note "Not sent: the session did not open. Send again to retry." |
| Any other refusal | the server's own `message` |

The page checks all three refusals itself before sending (it knows the turn state, the last send
time and the length; the limits come from `turnContracts.js`). The server's `BAD_MESSAGE` is the
fallback. A refused message stays in the box. Sending while Vaani is speaking is not refused: it
cuts in, like speech.

The Script tags turns sent this way "You · typed" and "You · signed".

## Not in this design

The teach screen on a phone, and the three "not drawn" states above: build them from these words
and the same parts.
