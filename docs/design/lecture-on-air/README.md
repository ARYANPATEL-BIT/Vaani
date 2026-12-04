# Lecture mode: "On Air" design pack

The lecture screens as designed on the Vaani design canvas (same style as /talk and /login:
cream paper, ink, signal red, condensed uppercase headings, mono labels, the tape deck).
Build the /lecture page to look like these.

## Files

| Screen | Picture | Markup (layout, sizes, colours, copy) |
|---|---|---|
| My lectures (list, delete confirm in the row) | `LectureList.png` | `LectureList.dc.html` |
| The plan (form, running order, planned-minutes bar, cassette label, consent) | `LectureNew.png` | `LectureNew.dc.html` |
| Recording in the browser (big timer, deck, chunk lamps, End lecture) | `LectureRecording.png` | `LectureRecording.dc.html` |
| Uploading a file (drop zone, progress, deck) | `LectureUpload.png` | `LectureUpload.dc.html` |
| Processing (deck rewinding, chunk grid, transcript so far) | `LectureProcessing.png` | `LectureProcessing.dc.html` |
| Failed | `LectureFailed.png` | `LectureFailed.dc.html` |
| The report (verdict, the tape strip, planned vs actual, questions, open items, transcript) | `LectureReport.png` | `LectureReport.dc.html` |
| Recording on a phone | `LecturePhone.png` | `LecturePhone.dc.html` |

The `.dc.html` files are design-canvas pages: plain HTML with inline styles, plus a small
`renderVals()` script that holds sample data (in the report and the plan). `{{name}}` marks a
value from that script. Read them for exact sizes, colours, spacing and copy; do not copy the
canvas runtime. Images: `deck.webp`, `reel.webp`, `cassette.webp` (all in
`frontend/src/assets/lecture/`).

## Rules that win over the mockups

- Upload cassette: it drops in ONCE when the upload screen opens (0.9 s, the `insert` easing), then stays still; the mockup's 3.2 s loop is not used.
- Report words: use LECTURE API v0.2 (docs/contracts.md section 5), not the mockup's older words.
  Topic status: found / partly found / not found in the recording. Coverage "3 / 5 topics found".
  Question outcome: answer found / deferred / no answer found. Show the report's `note` with
  every report. "Missed" becomes "Not found in the recording".
- Real data only: the screens show what the API returns. Sample numbers in the mockups are examples.
- What the mockups show that the API does not give (for example a transcript preview while
  processing): show it only if the API gives it (GET /transcript works while processing), else leave it out.
- The deck animates by state: reels slow while recording, fast while uploading, backwards while
  processing, stopped with a snapped tape on failure. Reduced motion: everything still.
- Every report item is a real button that scrolls the transcript to its line and highlights it.
