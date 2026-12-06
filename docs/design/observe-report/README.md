# Observe report: side-panel button and the expectations box

Frames: `ObserveC_Folded.jpg` (box folded, transcript shown), `ObserveC_Open.jpg` (box open,
transcript hidden), `ObserveC_Paper.jpg`. Canvas row "Observe report C". Build with the existing
report code in `frontend/src/lecture/` and the --tk-* tokens.

## Side-panel button (replaces the "Transcript" switch)

- Works like the side-panel button in the Claude app: one fixed spot that never moves.
  The spot is the right end of the "Transcript" heading row, at the page's right edge
  (after the "3 lines" chip), on the same level as the word "Transcript".
  With the transcript hidden, the report takes the full width and the button stays in that exact
  spot, now at the right end of the subject and date line. Same x and y in both states.
  Not in the page's top bar. 44 x 44 px, radius 12.
- Show and hide are instant, like the Claude app: no slide.
- Icon: a rounded square (18 x 16, radius 3.5) with a bar on its right. Transcript shown: the bar
  is filled and the button has a light fill and a text-coloured border. Hidden: the bar is a line,
  no fill.
- A real `<button>` with `aria-pressed` and `aria-label` "Hide transcript" / "Show transcript"
  (also its `title`), a visible focus ring.
- Hidden: the transcript column goes and the report takes the full width. The choice is kept as
  now (per user; on by default at 1200 px and wider).
- Clicking a mark, topic, question, silence or open item still opens the transcript and scrolls
  to that line.

## Expectations box

- A card: 1.5 px border, radius 18, a slightly lighter fill than the page (as the stats box),
  padding about 16 x 20.
- Top row: one heading, left-aligned (condensed, 20 px, text colour): the text's title line if it
  has one (the line before "1."), else the word "Expectations". No "Expectations · N points"
  label: the count is on the button. AI-inferred expectations add a short note after the heading,
  "AI-inferred" (11 px mono, red text colour).
- Folded: "01" and the first point, cut to 2 lines; a pill button "Show all N ↓".
- Open: every point as an ordered list, number (condensed, 20 px; the last one red) and text
  (15.5 px); two columns when the box is wider than about 900 px, one column below; a pill button
  "Show less ↑".
- Plain text with no numbers: the paragraph cut to 3 lines, "Show all ↓" / "Show less ↑".
- The pill button is a real `<button>` with `aria-expanded` and `aria-controls`.
