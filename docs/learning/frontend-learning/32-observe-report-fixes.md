# 32. Observe report: the expectations box and the side-panel button

Branch: `feat/observe-report-fixes` (uncommitted). Frontend only: no backend change, no protocol
change, no new npm package. Design: `docs/design/observe-report/README.md` and its three frames.

## 1. What

Two changes to the Observe report screen (`/observe?id=...`). The **Expectations** now sit in a
box under the lecture line with one heading on the left (the text's own title line, or the word
"Expectations"; "AI-inferred" after it when the AI wrote them): folded, "01" and the first point
cut to two lines, and a pill "Show all 6 ↓"; opened, every point as a
numbered list, in two columns when the box is wide, and "Show less ↑". A **side-panel button** (a
small square icon, like the one in the Claude app) shows or hides the transcript column at once.
It stays at one spot on screen in both states. The choice is remembered per user in this browser.

## 2. Why

The expectations were one long block in small type, often six numbered points, and pushed the
verdict out of the first screen. The transcript takes 320 to 420 px that a reader does not always
want. A first version used a "Transcript" switch beside the lecture line; it moved when the layout
changed, so the design replaced it with a button that never moves. Not on the conversation path:
no latency number. Checked: lint, the build, `npm test`, and the page at 1440 and 390 px, paper and
ink; the button measured at the same place in both states (screenshots in
`docs/findings/observe-report/`).

## 3. How

Some terms first. A **pure function** takes values in and returns a value and touches nothing
else, so plain `node` can test it. **localStorage** is a small key-value store the browser keeps per
site. **ARIA attributes** tell screen readers what an element is: `aria-pressed` makes a button a
toggle ("pressed" or not), `aria-expanded` says "what I open is open", `aria-controls` names that
thing by its `id`. **Absolute positioning** places an element at fixed offsets inside its nearest
positioned parent, outside the normal flow. A **container query** is a CSS rule that looks at a
box's own width instead of the window's. **line-clamp** cuts text after N lines with "...".

1. **Splitting the text** (`lecture/expectationPoints.js`, unchanged). Markers "1." or "1)" count
   only in order (1, 2, 3) and only if "1." starts the text or a line; a line before it is returned
   as `intro` (the box's title). Tested in `expectationPoints.test.js`.
2. **The box** (`ReportExpectations.jsx`, styles in `lectureReport.css`). One heading, left: the
   `intro` line, or "Expectations" when there is none (plain text, or a list with no title line).
   An earlier version also had a small "Expectations · 6 points" label, which said
   "Expectations" twice; the count now lives only on the button. When the AI inferred the
   expectations (`reportView.js` `expectationsOf` sets `inferred`), a small "AI-inferred" note
   follows the heading, in `--tk-redText` (the red meant for text; the fill red is too faint on
   paper at 11 px). Words in `lectureContent.js`. Folded: the first point clamped to two lines,
   the pill button. Opened: an `<ol>` (so
   screen readers still hear a list of 6) whose numbers are drawn as "01" spans, the last one red.
   The box is a size container; at 900 px or wider the list becomes a two-column grid filled top to
   bottom (`grid-auto-flow: column`, with half the points per column, rounded up). Plain text: a
   paragraph clamped to three lines, with "Show all ↓" only when a ResizeObserver (a browser object
   that calls back when an element changes size) says the text really is longer. The print view
   (`PrintReport.jsx`) passes `full`: every point, no button.
3. **The button** (`ReportScreen.jsx`, `PanelButton`). It is drawn ONCE, as the first child of the
   report's `.lc-body`, positioned absolutely at the transcript column's top and right padding
   (26 px and 26 px at desktop). `.lc-body` itself never scrolls (each column scrolls inside it), so
   the button never moves. When the column is shown, its heading row is 44 px tall and keeps 58 px
   free on the right, so "Transcript" and "3 lines" sit beside the button, centred on the same
   line. When hidden, the lecture line is 44 px tall and keeps clear of it. Because it is the same
   element in the same place in the page, React never re-creates it: keyboard focus stays on it
   after a click with no extra code. Its label and `title` are "Hide transcript" or "Show
   transcript" (`lectureContent.js`). The icon is an inline SVG: a rounded square with a filled bar
   on the right (shown) or a line (hidden).
4. **Hiding** gives the transcript `<aside>` (`TranscriptView.jsx`) the HTML `hidden` attribute;
   one CSS line stops the column's `display: flex` from overriding it. The report column already
   stretches (`flex: 1`), so it takes the width. No transition: instant.
5. **Remembering** (`transcriptPref.js`, unchanged, tested in `transcriptPref.test.js`): one key per
   user, `vaani.reportTranscript.<email>` (prefix in `config.js`), "1" or "0"; with nothing stored,
   on from 1200 px (`LECTURE_TRANSCRIPT_MIN_WIDTH`), off below.
6. **Jumps.** Any clickable mark calls `jump`, which turns the column on and marks the line in the
   same render; `TranscriptView` then scrolls to it. A jump does not save "on".

## 4. When

The saved choice is read once, when a ready report opens, and written on each button click. The
plain-text "is it cut?" check runs when the paragraph appears and whenever its width changes.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| One absolutely positioned button | A button inside each row, swapped on toggle | Two elements: focus is lost on the swap and must be moved back by code, and the two spots can drift apart |
| `hidden` on the transcript column | Not rendering it when off | `aria-controls` would name an id that is not in the page |
| A grid filled by column for two columns | CSS `columns: 2` | Columns cannot tell which item starts column 2, so it kept a top rule and sat lower than "01" (seen in the first screenshot) |
| 900 px in a CSS container query | A JS width check with the size in `config.js` | More code and a re-render on resize for a pure layout rule; the file already uses `@container` for the tape ruler |
| One key per user in localStorage | A server-side setting | A backend change and an API field for a display preference |
| One heading plus an "AI-inferred" note | Keep the "Expectations · N points" label beside the title | "Expectations" twice in one row; the count is already on the button |

## 6. Known issues

- The report column scrolls under the fixed button, so scrolled content passes beneath it; the
  button has an opaque background so it stays readable.
- At phone width (one column) the spot is the top right of the page in both states, not the
  transcript heading, which sits far below the report there. Tablet (768 to 1199 px) not checked.
- Only one real report exists locally (typed, numbered, with a title line). The no-title, plain
  and AI-inferred headings were checked by rewriting the API answer in the browser, not with a
  real inferred report.
- On paper the box's fill (6% white into the page colour) is faint.
