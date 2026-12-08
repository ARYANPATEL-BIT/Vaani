# 37. Mock interview: the results screen, built from the report

Branch: `feat/interview-frontend` (uncommitted). Reads the interview report, version 1
(`docs/contracts.md` 7.3). Setup and states are in `36-interview-setup.md`.

## 1. What

Once an interview is scored, `/interview?id=<id>` shows its report:
- the overall score as the big headline, three numbers (answered, skipped, hints used),
  and everything else counted in one line;
- in multi mode, a bar per lecture;
- strongest concepts, weakest concepts, and "Revise these next";
- every question with the student's answer, the follow-up, the score, and the model
  answer outline (the key points, each marked covered, partly or missed).

Each key point and each "revise" row links to the Observe report, which opens at the
transcript line where it was taught. There are two downloads: Markdown (from the server)
and PDF (a print view).

## 2. Why

The report is the point of the interview: what the student knew, measured against what
the lecture taught. Real reports cannot have answers yet (the live session is not built),
so every case is tested on a fixture. A **fixture** is a made-up but realistic input,
here built from the contract's report example: `src/interview/interviewFixtures.js`.
`results.test.js` checks 32 things on it, including the hint cap, every answer status,
and the multi-lecture breakdown.

## 3. How

The rule this screen follows: **the server computes every number; the page only draws.**
The scores, the hint cap, the per-lecture means and which concepts count as strong or
weak all come from `backend/vaani/interviews/report.py`. The page never recomputes them.
If it did, a second copy of each rule could drift from the first.

1. `InterviewDetail.jsx` sees the state `scored`, reads `GET .../report` in the same load
   (`fetchInterview`, `interviewState.js`), and passes it to `ResultsScreen.jsx`. If that
   read fails, the screen shows the server's error. It used to lose that error and say
   the report was "made by another version", which sent the reader the wrong way.
2. `resultsView.js` (pure, tested in node) turns the report into a **view**: plain
   objects holding exactly the words and numbers to draw. Its pieces:
   - `formatPct` turns 62.5 into "62.5%" and null into a dash.
   - `scoreOf` gives a question's score and its note: "Capped at 50%: a hint was used"
     when the server's `capped_by_hint` is true, "Hint used" when a hint was used but
     did not lower the score, and "Not scored" or "Not counted" when `counted` is false.
   - The chip word and class of a key point: covered is solid ink, partly is dashed,
     missed is red, and not scored is dotted. These are Observe's own chip classes from
     `lectureReport.css`, so no new colours were needed.
   - `perLecture` is filled only in multi mode.
   - An unknown report version is marked `outdated`, and the page says so rather than
     drawing something wrong.
   - Every row gets a **key**, the name React uses to tell list rows apart between
     draws. A concept row's key starts with its place in the list, because two rows can
     name the same concept (one per topic), and equal keys make React mix rows up.
3. Three components draw the view:
   - `ResultsScreen.jsx` holds the headline and numbers (`Verdict`, `Counts`) and the
     downloads.
   - `ResultsSummary.jsx` draws "By lecture" (Observe's minutes-per-topic row and bar),
     strongest, weakest and revise next.
   - `ResultsQuestions.jsx` draws each question, its answer in a box, and its key points
     with the student's quoted words and the links. Each "See where it was taught" link
     is 44 px tall, so it is easy to tap; the text stays small.
4. **The line links.** A cite carries a lecture id and segment ids, which are transcript
   line ids. The view builds `/observe?id=<lecture>&seg=<first id>`. In the Observe report,
   `openingReport` (in `lecture/transcriptPref.js`) reads `seg` once, when the report
   opens. If it is a whole number, the transcript column is shown and that line is
   marked, exactly as clicking an item in the report does. Nothing is saved: only the
   side-panel button saves the column choice. With no `seg`, the report opens as before
   (both cases are tested in `transcriptPref.test.js`). One more change was needed:
   `TranscriptView.jsx` scrolls again when the lines arrive. The report draws before the
   transcript has loaded, so the first scroll found no line.
5. **PDF.** The contract has no PDF route. "Download (PDF)" opens `InterviewPrint.jsx` in
   a new tab. It draws the same parts with `print` on, so they leave out links, which
   paper cannot follow. It uses Observe's `lecturePrint.css` (white page, rows never cut
   in two) and calls `window.print()`, whose dialog can "Save as PDF".
   `requestAnimationFrame` waits one frame first, so the dialog never opens on an empty
   page.
6. **Markdown** is a plain link to `GET .../report.md`. The server sends it as an
   attachment, so the browser downloads it.

**Where to look if it fails.** A wrong number is the server's: check the report JSON
before the page. A link that marks no line: the `seg` id is not in that lecture's
transcript (`GET /api/lectures/{id}/transcript`).

## 4. When

The view is built once per report (`useMemo`, which recomputes only when the report
changes). The print view builds it again in its own tab. The `?seg` link is read once,
when the Observe report opens.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| A pure view builder (`resultsView.js`) | Format inside the JSX | The hint cap and status words could only be checked in a browser, and the fixture tests need a pure function |
| Draw the server's numbers as given | Recompute scores in the page | Two copies of the scoring rule could disagree, and the report would say one thing while the page said another |
| `?seg=<id>` on the Observe report | Link to the report without the line | The student would have to find the line in a transcript of a hundred or more lines |
| Browser print for the PDF | A PDF library | A new dependency, and the contract says to print the report |
| Reuse Observe's chips, rows and stats box | New interview-only styles | Two looks for the same idea, and ink mode would need its own rules |

## 6. Known issues

- Real reports have no answers until the live session exists. Every answered case was
  seen only on the fixture, in tests and in a faked-API browser check (screenshots in a
  scratch folder, not in the repository).
- The PDF was drawn and the print dialog called, but not saved and text-checked the way
  `npm run check:pdf` does for Observe.
- "Revise these next" links to the first line only, even when a concept was taught in
  several places.
- The labels are English, like the rest of the app's fixed labels.
