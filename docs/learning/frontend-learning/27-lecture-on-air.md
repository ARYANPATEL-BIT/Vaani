# 27. Lecture mode in the "On Air" design

Branch: `feat/lecture-mode-ui`

## 1. What

The `/lecture` page is rebuilt to look and behave like the "On Air" design pack
(`docs/design/lecture-on-air/`). It leaves the old sidebar layout and uses the same frame as
`/talk`: the left icon rail, the paper or ink colours, the condensed headings. Every screen
(list, plan, record, upload, processing, failed, report, phone) is redrawn. One tape deck
component serves every screen and the intro. The report gains a "tape strip": the whole
recording drawn as a time line. The lecture logic (API calls, form checks, chunk queue,
recorder) is kept and only extended where the new screens needed more data.

## 2. Why

The old page was plain cards that did not match the app. The design pack shows each screen
exactly, and the report reads far better with topics, questions and silences on one time
line beside the transcript. Speed was not measured: this page is off the conversation path.
Screenshots, before and after the audit, are in `docs/findings/lecture-mode/ui-check/`.

## 3. How

**The shared shell.** A *shell* is the frame a page sits in: for `/talk`, the grain, the
72 px rail (`talk/RailNav.jsx`) and the colours. That code is now `talk/OnAirShell.jsx`,
drawn by both `StudioPage.jsx` and `lecture/LecturePage.jsx`. `talk/useInkMode.js` reads the
app's theme and returns CSS variables (named values like `--tk-bg` that the stylesheets read)
for the paper or ink palette, so dark mode needs no separate rules. The rail's Lecture link
is a `NavLink` (a React Router link that knows whether its page is open). `router.jsx` gives
`/lecture` the same sign-in gate as `/talk`. At phone width (767 px and narrower) CSS hides the
rail and shows `talk/PhoneNav.jsx`: a bottom bar with Talk, Lecture and History (disabled),
each button at least 44 px, coloured by the same variables. The shell always draws both; one
rule in `studioParts.css` decides which shows.

**The screens.** `LecturePage.jsx` reads the address bar: no query is the list
(`LectureList.jsx`), `?new=1` the plan (`LectureForm.jsx`), `?id=` one lecture
(`LectureDetail.jsx`), which picks a screen by status: `RecorderPanel.jsx` or
`UploadPanel.jsx`, `ProcessingScreen.jsx`, `FailedScreen.jsx` or `ReportScreen.jsx`. Each
draws its own header (`LectureHeader.jsx`, whose step dial is the `/talk` station dial
reused), body and footer, so the recording clock and End lecture live beside the recorder.
Every word on screen is in `lecture/lectureContent.js`. The list numbers lectures from the
oldest: the server sends newest first, so a row's number is the count minus its position,
and the oldest stays 001 whatever is added later. The plan starts filled in: today, from
the next 5 minutes, 50 minutes long (`emptyForm` in `lectureForm.js`). The end must be after
the start, on the same day, and at most 180 min later (`LECTURE_MAX_SPAN_MIN` in `config.js`).
A start on another day gets a note that blocks nothing ("Planned for 2 Dec, 2 days ago").
`reportView.js` uses the same 180: a recording that began more than that before or after the
scheduled start gets "Recorded on a different day or time than planned", not "Late by 2900
min". `formatMinutes` (`timeFormat.js`) writes anything over 90 minutes as "2 h 10 min".

**Upload: when did the class start?** A sound file knows how long it is, not when it began,
so without help the report leaves punctuality out. `UploadPanel.jsx` has an optional
"Recording started at" box, a `datetime-local` input (the browser's date and time picker; its
value is text like "2026-12-04T10:04", no time zone). Filled, `uploadRecording` in
`lectureApi.js` adds it as `recording_started_at`, which the upload route already accepts
(`docs/contracts.md`, section 5).

**Recording: the retry countdown.** A chunk whose post failed waits in the queue; a
`setInterval` timer (a browser function that calls another every N ms) retries it every 5 s
(`LECTURE_RETRY_MS`). In `useLectureRecorder.js` that timer writes down when it will fire
next; a quarter-second timer turns that into whole seconds for `RecorderPanel.jsx` ("1
waiting, trying again in 4 s"): the real timer, read, not a second clock. It is `aria-hidden`
(skipped by screen readers), as its line is read aloud on every change. On a phone the
recording screen hides the source switch and stacks clock, deck and count, as in the design.

**Motion.** `Deck.jsx` turns its `state` into a class; `deck.css` decides what each moves
(slow reels recording, fast on upload, backwards processing, a snapped tape when failed). The screens' own
motion is in `lectureMotion.css`, copied from the design's keyframes (a *keyframe* animation
lists how an element looks at set moments; the browser fills in between): list rows and
transcript lines rise, bars grow from the left, the verdict is stamped on, the strip's red
playhead sweeps once, the upload cassette drops in once each time the upload screen opens. "One
after another" is an inline `animationDelay` per row (row i waits i x 70 ms). All motion sits
in a `prefers-reduced-motion: no-preference` block, the visitor's "reduce motion" setting.
The stamp starts at 1.6 times its size, so the report column clips sideways overflow
(`overflow-x: clip`) and a phone page never scrolls left-right. "Late by 2 h 59 min." cannot
wrap, so a lateness over 90 min uses the smaller verdict size.

**From report to tape strip.** The server sends, for each topic, the ids of the transcript
segments (short stretches of speech) that belong to it. `lecture/tapeStrip.js` gives each
segment its topic (or "off the plan") and makes a block from the segment's own start to its
own end, so a pause between segments stays empty tape and never counts as teaching.
Neighbouring segments of the same topic become one block only across a pause under 5 s
(`LECTURE_TAPE_JOIN_MS` in `config.js`, passed in so node can test it): a breath, not a
break. Silences and untranscribed parts are laid over the blocks; questions become pins and
louder moments marks. Positions are percentages, so the strip fits any width. The ruler
has at most 11 labels, every other one minor; `lectureReport.css` makes it a *size container*
(an element whose own width CSS can test): under 560 px minor labels hide. `TapeStrip.jsx`
draws it. Every mark is a button; a click makes `TranscriptView.jsx` scroll to its line. An
open item carried from an earlier lecture points at that lecture's transcript, so it is a
plain row, not a button. Times read "08:42" (two-digit minutes), as in the design.

## 4. When

A lecture screen changes with the address or the lecture's status. While a lecture is
processing, the page (and the list) asks the server every 3 s (`LECTURE_POLL_MS`). The strip
is built once per report load; the retry countdown ticks every 250 ms while recording. Entry
motion runs once per screen load. The intro plays once per user, on the first visit to the
list, out of whichever Lecture icon is visible (rail or phone bar).

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| One shared `OnAirShell` used by `/talk` and `/lecture` | Copy the rail and colour code into the lecture page | Two copies of the rail and the dark-mode switch would drift apart, and a new rail link would need changing twice |
| `Deck.jsx` picks a class; the CSS decides the motion | Animate the reels from JavaScript (a timer turning them each frame) | A timer runs on the main thread and needs its own reduced-motion check. CSS animations run in the browser's own animation engine and the media query already turns them off |
| Build the strip in the browser from topics' segment ids (`tapeStrip.js`) | Ask the backend for a ready-made time line | That is a backend and contract change (LECTURE API v0.2 would need a new field), which this task ruled out; the data needed was already in the report and transcript |
| Each screen draws its own header and footer | One header in `LecturePage.jsx`, fed by state lifted from every screen | The recording clock and End lecture button would need passing up through two components; keeping them beside the recorder keeps one request in one file |
| A topic block covers its segments' own times, joined across pauses under 5 s | Run each block to the next segment's start (the first version) | Every pause, even a minute of silence, was drawn and counted as the topic before it |
| Hide minor ruler labels with a container query on the ruler's width | A media query on the window's width | A tablet window is wide, but its strip sits beside the transcript and is as narrow as a phone's; only the strip's own width tells when labels would touch |
| Countdown read from the retry timer's next firing time | A separate 5-to-0 counter started when a chunk fails | It would count to 0 while the real retry happens at another moment |
| Lamps from per-chunk states added to `chunkQueue.js` | Draw lamps from the existing totals (sent, waiting) | Totals cannot say *which* chunk is waiting, so a retried chunk would be drawn in the wrong place |
| Staggered rows by a CSS delay per row | A JavaScript timer adding rows one at a time | Rows would be missing from the page (and from screen readers) until the timer reached them; a delay only holds back how they look |

## 6. Known issues

- A lecture whose only chunk fails to decode comes back `ready`, not `failed` (backend behaviour, not changed); the failed screen was checked with a browser-side mock.
- Live recording was tested with a generated tone, not a real microphone (the test browser had none). No frame-rate or load-time measurement was made.
- The retry countdown was checked by blocking chunk posts in the test browser; a real network drop was not tried. If one post hangs longer than 5 s, the countdown restarts while no new try is made.
- The 560 px label limit is reckoned from 9 px labels up to "1:02:03"; only tapes up to 1.5 min were checked in the browser (no overlap at 390, 800 and 1440 px).
- The light theme's red (`--tk-red`) on paper is 2.94:1, under the 3:1 needed for large text (the verdict, the dots). It is the shared brand colour, left for a design decision. On a phone the Ink toggle is only in the `/talk` settings sheet.
