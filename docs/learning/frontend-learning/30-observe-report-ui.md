# 30. Vaani Observe: the plan form and the report page for report v3

Branch: `feat/observe-ui` (uncommitted). Reads LECTURE API v0.4, report version 3
(`docs/contracts.md` section 5; the server side is backend-learning/31).

## 1. What

The `/lecture` plan form loses planned minutes. "Running order" becomes **"Topics to cover"**:
each row is a topic name and an optional **"today's scope"** note. The form gains
**"Expectations (optional)"** (left empty, Vaani infers them; the page then shows them as
"Expectations (AI-inferred)" under the setup line) and now sends `purpose: "classroom"`. The report
page is rebuilt around report v3: a **measured** strip, then **"Class summary"** and
**"Feedback for the educator"**, both labelled "AI assessment". Two buttons download the report:
**"Download (Markdown)"** and **"Download (PDF)"**, the second through a new print view.

## 2. Why

Before this branch the page sent no `purpose` or `expectations`, so creating a lecture failed
with 422 since LECTURE API v0.3 (backend-learning/30, known issues), and it read report v1 field
names. The new report also answers different questions: which concepts each topic covered, and
what the teacher could do next, instead of planned against actual minutes. Checked end to end on
2026-12-05: a lecture created with the form's own `validateLecture` and `toPayload`, the
synthetic recording uploaded through Vite's proxy, report v3 ready, `summary.md` downloaded as an
attachment, and the page's components rendered on the server from that real report: 15 of 15
checks passed (scratch scripts, not committed; the report and its Markdown are
`docs/findings/lecture-mode/form_run_cpu_20261205.json` and `.md`). The PDF itself was not opened:
no browser was available to this session.

## 3. How

Two ideas first. A **view model** is a plain object made from the server's data that holds
exactly what the page draws (words, widths, click targets); here it is built by a pure function,
so a node script can test it without a browser. A **print stylesheet** is CSS inside
`@media print { ... }`: the browser applies it only when it prints, so the same page can look
different on paper (white background, no buttons, a page break with `break-before: page`).

1. **Form** (`lectureForm.js`, `LectureForm.jsx`). The form state is `{ title, subject, audience,
   expectations, start, end, topics: [{ name, scope }], consent }`. `validateLecture` takes the
   limits from `config.js` (`LECTURE_MAX_TOPICS` 12, `LECTURE_MAX_EXPECTATIONS_CHARS` 1000,
   `LECTURE_MAX_SCOPE_CHARS` 300, the same numbers as the server's `[lecture]`). `toPayload` sends
   `topics: [{ name, scope_note }]`. Expectations are not required; only over 1000 characters is
   an error. `reportView.js` `expectationsOf` labels the report's bar: plain when typed,
   "(AI-inferred)" when inferred, "Unavailable" when the inference failed. `PlanAside.jsx` shows each topic's scope note under its name
   on the tape and processing screens.
2. **View model** (`reportView.js`). `buildReportView(report, lectureId, limits)` returns
   `{ measured, summary, feedback, carried, notes, sectionErrors }`, or `{ outdated: true }` for a
   report older than version 3. `conceptChip` maps a concept's status to its words and CSS class.
   `moreTimeOf` is the **display rule**: it returns the not-covered concepts only when the
   server set `needs_more_time`; otherwise `null`, and the page writes nothing about time.
3. **Page** (`ReportScreen.jsx`). Verdict and three numbers (length, topics taught of planned,
   pauses), the tape strip (`tapeStrip.js`, now fed `report.measured`; a discovered topic is "+"),
   and `ReportTopics.jsx` (bars of actual minutes on one scale). Then `ReportSummary.jsx` (per topic
   a concept checklist with chips, scope note, key points; topics not found; each question with the
   teacher's real answer and the verdict chip) and `ReportFeedback.jsx`. Every row with a segment id
   is a `Jump` button that scrolls the transcript to that line.
4. **Downloads.** Markdown is a plain link to `/api/lectures/{id}/summary.md` (`lectureApi.js`
   `summaryUrl`); the server's `Content-Disposition: attachment` makes the browser save it. PDF opens
   `/observe?id=<id>&print=1` in a new tab. `LecturePage.jsx` sends that address to
   `PrintReport.jsx`: no shell or transcript, the same three section components with no `onJump`
   (so rows are text, not buttons), the light palette forced on its root, and `window.print()`
   once the report has drawn. `lecturePrint.css` holds the print rules.

## 4. When

The form checks run on every submit. The view model is rebuilt when the lecture changes (the
page polls every 3 s until ready). `window.print()` runs once, on the next animation frame after
the print view has its report, so the dialog does not open on an empty page.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| PDF through the browser's print dialog ("Save as PDF") | A PDF library such as jsPDF building the file | A new dependency, and a second layout to keep in step with the page; the brief forbids new packages |
| The print view reuses the page's section components | A separate print layout written from the Markdown | Two copies of the same content would drift; one set of components keeps page and print the same |
| Markdown as a plain `<a href download>` link | Fetch it in JavaScript and save a Blob | More code for the same result; the link already carries the cookie (same origin) |
| The server decides `needs_more_time`; the page only displays it | Compute it again in the browser from the concepts | Two places would decide one rule and could disagree; the page checks only that a flagged topic has concepts to name |
| An older report shows a notice | Map reports v1 and v2 onto the new sections | Their fields mean different things (planned minutes, coverage); a guess would mislead |

## 6. Known issues

- Not opened in a real browser: the print dialog, the page breaks and the PDF are untested. The
  page was checked by server-side rendering and HTTP only (section 2).
- Lectures made before this branch show "made by an earlier version" instead of their report.
- `config.js` repeats the server's three limits by hand; a change to `[lecture]` must be copied.
- `npm run build` warns that a chunk is over 500 kB; not compared with `dev`.
- Phone layout of the concept checklist and Q&A rows was written but not looked at on a phone.
