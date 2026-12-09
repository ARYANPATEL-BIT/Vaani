# 39. The cassette label on the plan form fits any title

Branch: `fix/tape-label`. Builds on `25-lecture-mode-ui.md` (the Observe screens and the plan
form).

## 1. What

The "Tape label" on the Observe plan form is a picture of a cassette with the title and the
meta line (subject · audience · date) printed on it as the teacher types. The label looks as
it did on `dev`: same place, same font, same dark ink, same -2 degree tilt. Two bugs are fixed.
The title now starts just below the orange band instead of under it, and it is shown in full
on one line: it shrinks from 21 px to 11 px to fit, and only past 11 px does it end in "...".
The meta line is now never wider than the title: it shrinks from 11 px to 9 px, then ends in
"...", always on one line.
A second, small change on the same form: pressing "+ Add topic" now puts the cursor in the new
row's topic name box, so the teacher can type the name at once.

## 2. Why

On `dev` the title box started at 24% of the picture's height, but the orange band ends at
27.7%, so the band covered the top of the letters. The title was also cut with "..." after
about 20 characters at 21 px. The meta line had no width at all, so a long subject wrapped
down over the reel window and off the cassette's right edge. Screenshots of the fixed label at
1440 and 390 px wide, light and dark, with a short title, a 40-character title, a 90-character
title with no spaces and a 120-character subject, are in `docs/findings/tape-label/` (named
`<width>-<theme>-<case>.jpg`). Measured in Chromium on those cases: the 40-character title fits
at 13 px, the 90-character one reaches 11 px and ends in "...", the 120-character subject
reaches 9 px and ends in "...", and both lines end at 85% of the label's width (17% + 68%).

For "+ Add topic": before, the click left the cursor on the button, so the teacher had to click
the new box (or press Tab several times) before typing. Nothing was measured; checked by hand.

## 3. How

1. `frontend/src/lecture/TapeLabel.jsx` draws the label. It used to live inside
   `LectureForm.jsx`; it moved to its own file because it now has its own measuring logic.
   It puts down the picture, then the title and the meta line on top of it, each placed in %
   of the picture by `lectureScreens.css` (left 17%, width 68%), exactly as on `dev`.
2. **Position.** The band's bottom edge was measured on the picture (`cassette.webp`, 688 x
   448) at 27.7% of its height. A text box with line height 1 has a little empty space above
   its capital letters, part of how the font is drawn. For this font (Archivo, condensed,
   capitals only) that space was measured in the browser at 0.148 of the font size (0.148
   *em*: "em" means "times the current font size"). So the title's top is 27.7% minus 0.14
   em. Its letters, not its invisible box, start right at the band's edge. Because it is in
   em, it stays right when the title shrinks.
3. **Size.** To choose a size the component needs two numbers: how wide the text would be at
   its largest size, and how wide its line is (68% of the label). For the first, each text
   is drawn a second time in a hidden copy (the *probe*): one line, full size, invisible,
   inside a zero-size box that clips it, so a very long probe cannot widen the page.
4. `frontend/src/lecture/tapeLabel.js` holds `fitLabelText`, a *pure function*: numbers in,
   one number out, with no page and no React, so a plain Node script can test it
   (`tapeLabel.test.js`, 11 checks). Text width grows in proportion to font size, so from
   one measurement it works out the largest whole size that fits, kept between the minimum
   and the maximum.
5. **"..." last.** Both lines are `white-space: nowrap` (never wrap), `overflow: hidden` (cut
   what runs past the box) and `text-overflow: ellipsis` (draw "..." where it is cut). At
   any size the function picks above the minimum the text fits, so the browser cuts
   nothing; at the minimum, if it is still too long, the browser cuts it and adds "...".
   This also covers a long word with no spaces: a line that may never wrap has no reason to
   break a word, so it is cut at the edge like any other text.
6. The sizes (21 and 11 for the title, 11 and 9 for the meta) are in `frontend/src/config.js`
   as `TAPE_TITLE_*` and `TAPE_META_*`. The placeholder "Untitled tape" comes from
   `lectureContent.js` and goes through the same rules.
7. **Focus on a new topic.** *Focus* is which element receives the keys the user types; the
   page shows it with an outline (the existing 3 px ring in `lectureScreens.css`). In
   `LectureForm.jsx`, a *ref* (`lastNameRef`: a React box that holds a real page element, here
   the last row's name input) is attached only to the last row. A second ref, `prevCount`,
   remembers how many rows there were last time. When the count goes up, the form calls
   `focus()` on that input. A screen reader then reads the box's existing label, "Topic 3
   name" (from `lectureContent.js`).

## 4. When

Measuring runs in a React *layout effect* (`useLayoutEffect`): code React runs after it has
put the new text into the page but before the browser paints it, so the label is never seen
at the wrong size. It runs on the first render, on every keystroke that changes the title or
the meta, when a line changes width (a *ResizeObserver*, a browser feature that calls our
code back when an element's size changes, for example when the window is resized and the
aside narrows), and once when the web fonts have finished loading (`document.fonts.ready`),
because until then the probe was measured in a stand-in font. When the label leaves the page,
the observer is disconnected so it stops calling back.

The topic focus runs in a plain *effect* (`useEffect`: code React runs after the page has been
updated), only when the number of rows changes. That is the first moment the new input exists,
so it can be focused. `prevCount` starts at the first render's count, so loading the page
focuses nothing; removing a row lowers the count and submitting with errors leaves it the
same, so neither moves the cursor.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Measure once at full size and scale by proportion | Try sizes one by one (21, 20, 19 ...) and measure each time | Up to 11 extra layouts on every keystroke for the same answer; proportional width holds for these fonts because their letter spacing is in em |
| A hidden probe copy measured by the browser | Guess the width from the number of characters | Letters differ in width ("W" against "I"), so a 40-character title of wide letters would overflow while one of narrow letters would shrink for no reason |
| Top at 27.7% minus the font's measured gap, in em | Top at a fixed % found by eye | A fixed % is right at one font size only; the title shrinks to 11 px, and the gap above the letters shrinks with it |
| Probes in a zero-size clipping box | `overflow: hidden` on the whole label | That would also clip the corners of the tilted cassette picture, which stick out of the label's box on `dev` |
| Shrink, then "..." | Wrap a too-long title onto a second line | The layout must match `dev`, and there is no room for a second line between the title and the meta line |
| An effect that focuses when the row count rises | `autoFocus` on every name input | `autoFocus` acts when an input first appears, so it would also fire on page load (the first row) and is easy to misread; the effect makes "only after Add" explicit in one place |

## 6. Known issues

- At 21 px the capitals (about 14 px tall) are taller than the gap between the band and the
  printed rule under it, so the rule crosses the lower part of the letters (see
  `1440-light-short.jpg`; 13 px in `1440-light-title40.jpg` clears it). Not changed: the
  start size stays 21 px as asked. The size where it stops was not measured.
- Accented capitals (É) rise above the capitals' height and can touch the band.
- Sizes are whole pixels and the probe width is rounded, so a line can be 1 px smaller than
  it strictly needs to be.
- The topic focus has no automated test: the Node test scripts have no browser to focus in.
  It was checked by hand in Chromium (mouse and keyboard, remove, errors).
- Checked in Chromium only (Playwright). Safari and Firefox were not checked; typing speed
  was not measured.
