# 35. Observe: "Which topics did you complete?" and how the report shows it

Branch: `feat/topic-completion` (uncommitted). Uses LECTURE API v0.9 (`docs/contracts.md`
section 5): `finish` with an optional answer, `POST .../completion`, and the new
`completion` fields. No new npm package. The backend half is
`backend-learning/39-topic-completion.md`.

## 1. What

The teacher now ticks the planned topics they completed:
- **Upload:** a checklist sits on the upload form, and the answer goes with the upload.
- **Live recording:** after End, the Processing screen shows the same checklist with
  "Save and analyse" and "Skip", and a countdown. When it reaches zero, the server starts
  the analysis on its own, with every topic continuing next class.

The report then shows the answer, a tag on each topic ("Completed" or "Continues next
class"), and, under a completed topic, a dashed box: "Not taught in this class, important
for interviews". The PDF print view shows the same.

## 2. Why

How far the notes and the interview questions go depends on whether the class finished a
topic, and only the teacher knows that (doc 39 explains the rules). The question must be
asked after class, but it must never block the report. That is why the live page asks
after finish and shows how long the server will wait. Checked: lint, the build, and
`npm test` (all suites pass), and the pages in Chrome (Playwright, headless, 1440 and 390 px):
the upload checklist (all unticked, one tick sent with finish), the Processing card with its
countdown, Save, Skip, the timeout (the card went away on its own), a completed report with
its tags and interview box, its print view, and an old report (no new parts, no error). No
console errors. One bug found there: the card first sat in the dark "tapebox" style, where
its grey labels and the countdown were unreadable; it now has a light card style.

## 3. How

Some terms first. A **checkbox** in a `<fieldset>` with a `<legend>` is how HTML groups
related choices: a screen reader reads the legend ("Which topics did you complete?")
before each box. A **countdown** here is a number redrawn every second by `setInterval`,
a browser timer that calls a function again and again until it is cleared. The **source
of truth** for the deadline is the server: the page only counts down to the `deadline`
the server sent.

1. `src/lecture/completion.js` (pure, tested in `node`):
   - `emptyChoice` gives one unticked box per topic.
   - `toggleTopic` returns a NEW array, because React only redraws for a new value.
   - `completionBody` builds `{ completed_topics: [...] }`.
   - `secondsLeft` and `formatLeft` turn the deadline into "4:59".
   - `completionOf` and `stateLabel` turn the report's answer into words.
2. `src/lecture/CompletionChecklist.jsx` holds the checklist itself. `CompletionCard` (same
   file) adds Save, Skip and the countdown for the live case. A 409 answer means the server
   already stopped waiting (its timeout won). The page then just moves on.
3. `src/lecture/UploadPanel.jsx` keeps the checklist's state and passes it to
   `finishLecture(id, { completion })` in `lectureApi.js`.
4. `src/lecture/ProcessingScreen.jsx` shows `CompletionCard` while
   `lecture.completion.state` is "waiting". After an answer, `LectureDetail.jsx`'s `load`
   reads the lecture again. The recorder (`useLectureRecorder.js`) is unchanged: it still
   finishes with no body, which is what makes the server wait.
5. `src/lecture/reportView.js` adds `completion` to the study view, and `completed` and
   `important` to each topic. `src/lecture/ReportNotes.jsx` draws the answer list, the tag
   beside each topic heading, and the interview box. The print view gets it all through
   `ReportNotes`. Styles: `lectureScreens.css` and `lectureReport.css`.

**Where to look if it fails.** If the card never appears after a live recording, check
`completion` in `GET /api/lectures/{id}`: it must be "waiting". An old report shows none of
the new parts, because `completionOf(undefined)` is null and the topic fields default to
empty (both tested).

## 4. When

The upload checklist shows while the upload form is open. The live card shows on every
draw of the Processing screen while the lecture is waiting, and its countdown redraws once
a second. The report parts show whenever a v0.9 report is drawn.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Live: ask on the Processing screen, after finish | A checklist step in the recorder before finish | If the tab is closed there, finish is never sent and the lecture never gets analysed |
| Count down to the server's `deadline` | A 5-minute constant in the page | Two numbers to keep in step; the server's config would no longer decide |
| Every box unticked at first | Every box ticked at first | A teacher who rushes past would claim topics complete, which allows questions beyond the class |
| Tag beside the topic heading in the notes | A new report section | The tag sits right where the student reads that topic's questions |

## 6. Known issues

- Ink (dark) mode was not checked, and the print view was not printed to a PDF. The
  screenshots are in a scratch folder, not in the repository.
- The small "AI" label in the interview box heading sits on its own line, not beside it.
- The countdown follows the browser's clock. If that clock is wrong, it is wrong too. The
  server's own timer still decides when the analysis starts.
- Once the analysis has started, the answer cannot be changed.
- The tags are English labels even in a Hindi report, like the other fixed labels.
