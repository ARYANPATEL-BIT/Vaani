# Interview picker: the clipboard

Design for step 01 "Pick" of `/interview`. Approved by Samyak, 9 Dec 2026.
Files here:
- `InterviewClipboard.mp4`: the full flow, 8 s.
- `Desktop_start.jpg`, `Desktop_mid.jpg`, `Desktop_end.jpg`: stills at 1440 px.
- `ClipClosedOpen.png`: the clip closed (left) and open (right), zoomed.
- `prototype.html`: the mock used for the video.

`prototype.html` is a reference for sizes, colours and timing only. Do not copy its code: it is one hand-timed demo with fake data. Build with the app's own components, tokens and data. This README wins over the pictures.

## The idea

Each lecture the user picks is clipped onto a producer's clipboard as a question card. The newest pick is the big card under the clip. Older picks fold into readable tickets below it. The clipboard is the summary of the choice: every picked lecture stays readable, and nothing is repeated in a second list.

## Layout

- **Nothing picked:** no right panel. The lecture list uses the full width, as today.
- **First pick:** a right panel (368 px at desktop) slides in from the right in about 0.45 s, and the list narrows smoothly. It contains, top to bottom:
  1. A mono label "Running order · N of M picked" (M = lectures that can be picked; locked ones do not count) and a heading "N lectures clipped." (1 lecture / N lectures).
  2. The clipboard.
  3. Coverage: "X concepts · Y subjects", then one chip per subject with its concept count.
  4. The Next button (red once at least one lecture is picked).
- **Last untick:** the panel slides back out and the list returns to full width.
- The header lamp: "Standby" (outline) with nothing picked, "Cards ready" (red) once something is picked.

## The clipboard

- **Board:** dark (#262320), radius 14, 1.5 px #4A453F edge, a fine dot print, a soft shadow.
- **Clip**, at the top centre, three layers (this order matters):
  1. **Red base plate** (bottom layer): wide and low, #FF3B1C with a #B8240A lower edge, fine halftone dots, a thin cream highlight along its front edge, and two round grommets (cream ring, black, dark red centre). It is riveted to the board and NEVER moves.
  2. **Cards and tickets** (middle layer): the paper goes OVER the base plate. The top card covers the plate's lower part, just under the grommets.
  3. **Steel wire frame, top roll and thumb tab** (top layer): a rectangular wire loop, the same width as the plate, its front bar along the plate's front edge with a small dip in the middle. Steel grey #A39D92 with a near-black outline and a thin cream highlight. Hinged at the red top roll; a small black thumb tab sits on the hinge.
- **No razor look:** no ridges or teeth, no tall loop handle.

## Cards and tickets

- **Top card** (the newest pick): cream paper (#EEE9DF, fine grain), punched (dotted) side edges, height about 136 px. Shows the lecture title (condensed display, about 24 px), a red "?", a mono line "NN · Subject · Date", a dashed rule, and "N concepts to ask about" in red mono. A × button sits in a dashed right column.
- **Tickets** (older picks), below the top card, newest first: about 46 px tall, the lecture number, the title (one line, ellipsis only if it does not fit) with "N concepts" in small red mono under it, and a × button (44 px wide) in a dashed right column.
- Each ticket has a tiny alternating tilt (about 0.4 deg); the top card is straight.
- More than about 9 tickets: the tickets overlap a little (only the top half of the lower ones shows, number and name still readable), or the board scrolls. Pick the simpler one and say which.

## Motion (all short and calm)

1. **Tick a lecture:** the row's checkbox stamps red and the row gets a faint red wash (as today).
2. **Clip:** the wire swings up on its hinge (about 0.18 s, its front bar rises and a soft gap shadow appears under it) and the thumb tab lifts a little. The red plate does not move.
3. The new card slides in from the right edge as solid paper (no fade-through of the old card), over the plate and under the raised wire (about 0.35 s).
4. The wire drops back onto the card (about 0.12 s). No bounce, no plate movement.
5. The previous top card folds into a ticket and moves down one slot (about 0.3 s).
6. **Quick clicks queue:** each card waits for the previous one; about 0.45 s between cards. The heading counts the click at once; the coverage numbers count when the card has landed.
7. **Remove** (the × on a ticket or card, or unticking the row): the ticket slides out to the right and fades, the ones below move up. Hovering or focusing the × lights the ticket red and outlines its row in the list.
8. **Reduced motion:** no slides, no hinge, no panel slide. Everything simply appears in its final place.
9. Nothing loops. Nothing moves when nothing changes.

## Data (no guesses)

Everything shown comes from `GET /api/interviews/lectures`: title, subject, created date and `taught_concepts` (the concept count). Subjects and their concept totals are summed in the browser. Do not show estimated minutes or question counts.

## Phone (390 px)

The panel becomes a bottom tray: a small clipboard strip with the top card's title, "N picked", and Next. Tapping the tray opens it full height to show the tickets with their × buttons.

## Accessibility

- The list's checkboxes stay the real controls. The clipboard is a list (`<ol>`) of the picks with real `<button>`s for ×, named "Remove <lecture title>".
- The panel has a heading and a polite live region that says "<title> added" / "<title> removed".
- 44 px targets, visible focus rings, contrast as in the rest of the app, the decorative clip hidden from screen readers.
