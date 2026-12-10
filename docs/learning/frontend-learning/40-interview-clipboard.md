# 40. The interview picker's clipboard

Branch: `fix/tape-label`. Builds on `36-interview-setup.md` (the pick list) and the design in
`docs/design/interview-clipboard/` (its README wins over the pictures).

## 1. What

Step 01 "Pick" of `/interview` used to be just a list of checkboxes. Now, from the first pick, a panel
slides in on the right with the running order drawn as a producer's clipboard. The newest pick
is a big paper card under a red clip, and the older picks are folded into small tickets under it. Each ticket has a
× button that unticks the same lecture. Under the board are coverage by subject ("15 concepts · 2 subjects",
one chip per subject) and Next. When the last lecture is unticked, the panel slides away. On a phone
the panel is a bottom tray. The checkboxes stay the real controls. The 8-lecture limit, the
locked rows and everything after Next are unchanged. No backend change.

## 2. Why

The list showed what you ticked, but not the shape of the choice: which lectures, in what order,
how many concepts per subject. The clipboard is that summary, with nothing repeated in a second
list. Nothing was measured: this is a visual change off the conversation path. It was checked
in headless Chromium against a mocked API: 0, 1, 3 and 8 picks; quick clicks; removing with ×
and by unticking; the locked rows and the limit message; 1440, 800 and 390 px; light and dark;
reduced motion; keyboard only. No request reached a real backend. The screenshots
(`<width>-<theme>-<case>.jpg`) are in `docs/findings/interview-clipboard/`.

## 3. How

**Three layers, like a real clipboard.** A web page stacks overlapping elements by
`z-index`: a higher number is drawn on top. The board has three layers. At the bottom is the red **base plate**
(`ClipPlate` in `ClipArt.jsx`), which is fixed to the board and never moves. In the middle is the
**paper** (`ClipBoard.jsx`): the cards and tickets, which cover the lower part of the plate. On top
are the **steel wire, the red top roll and the thumb tab** (`ClipWire`). The plate and the wire are two
separate SVG pictures (SVG: shapes drawn from coordinates, sharp at any size) placed on the
same spot with the same coordinates. That is what lets the paper slide *between* them: over the plate,
under the wire. One picture could not do that. Both are `aria-hidden`, so screen readers skip them.

**The arrival queue.** The list's `selected` array (lecture ids in click order) is the truth.
The clipboard follows it a little behind, one card at a time, so quick clicks do not pile up.
The queue lives in `clipboard.js` as plain data: `waiting` (clicked, not started), `board` (on the
clipboard, the last one is the top card), `arriving` (the card still sliding in) and `leaving`
(unticked cards sliding out). Pure functions move ids between these lists: `syncQueue`
follows a new `selected`, `launchNext` starts the next card, `landCard` marks it landed, and
`dropLeaving` forgets a card that has gone. "Pure" means no clock and no screen: given the same
lists, they always return the same answer, so `clipboard.test.js` checks them in plain Node.

The clock is in one place, `useClipQueue.js`. A React *hook* is a function a component calls to
keep state and run side effects such as timers. This one launches the first waiting card once
`cardGapMs` (450 ms) has passed since the last launch. It raises the wire, drops it once the slide is over
(`liftMs` + `slideMs`), and counts the card as landed `dropMs` later. A new launch cancels the
previous card's timers, so during a burst of clicks the wire stays up and drops once at the end.
The heading ("3 lectures clipped.") counts the click at once. The coverage counts only landed
cards (`landedIds`). With reduced motion on, `syncQueue` puts every card straight on the board,
so there is nothing to time.

**The fold from card to ticket.** A slip is one HTML element for its whole life. When a newer
pick arrives, the old top card is not swapped for a new ticket element. Its class changes from
`is-top` to `is-ticket`. CSS *transitions* (a change of a property, played out over a set time
instead of at once) then shrink its height from 136 to 46 px, move it down a slot and tilt it
0.4 degrees, while its two faces cross-fade. Both faces are inside the element and CSS shows one. The new
card plays a CSS *animation* (keyframes) that slides it in from the board's right edge. It waits off
the board while the wire lifts. The board cuts off whatever is past its sides (`overflow-x: clip`),
so a card coming in from the right appears to come out from under the edge.

**Where each part lives.** `SetupScreen.jsx` holds `selected` and draws the list
(`PickList.jsx`) and the panel (`ClipPanel.jsx`). The panel draws the label, the heading,
the board (`ClipBoard.jsx`), the coverage, Next and the phone tray bar. Pressing × calls
`onRemove`, which unticks the same lecture in `selected`. `focusAfterRemove` then picks where
focus goes: the × below, else the one above, else the lecture's checkbox. `announcement` writes
"<title> added/removed" into a polite *live region* (an element whose new text screen readers
read out without moving focus). Ticket spacing is `ticketStep` and `slotTop`. The words are in
`interviewContent.js` (`TEXT.clip`, `LAMP.picked` "Cards ready"). The sizes and times are
`INTERVIEW_CLIP` in `config.js`, handed to the CSS as variables by `clipVars`.

**Eight picks fit by overlapping.** The board has a fixed height (440 px). While the tickets
fit, they are 52 px apart. After that, `ticketStep` shrinks the gap so the last ticket still
ends on the board, but never to less than 26 px. Each lower ticket is drawn above the one over
it, so every ticket shows its top edge, with the number and title. With 8 picks the gap is
35 px.

## 4. When

On the pick step only. The panel appears when the first lecture is ticked and leaves after the
last untick. A card arrives on every new tick (in its turn if the clicks were quick) and
leaves on every untick, whether from the list or from ×. Coming back from Settings, the picks
are already on the board, with no animation. Nothing moves when nothing changes, and nothing loops.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Tickets overlap past the board's height | The board scrolls | A scroll box inside the scrolling panel catches the wheel and the trackpad, and it hides cards out of view; with 8 picks at most, overlap always fits |
| One element per slip, folded by a class change | Separate card and ticket elements, swapped | A swap removes one element and adds another, so nothing can move smoothly between them; the fold would have to be faked |
| Queue rules pure in `clipboard.js`, timers only in `useClipQueue.js` | Timers and rules together in the component | The rules could then only be tested in a browser; here 42 node checks cover them |
| Plate and wire as two SVGs around the paper | One clip picture on top of the paper | The paper must go over the plate and under the wire; one picture is either all over or all under |
| CSS transitions and keyframes | An animation library (for example Framer Motion) | A new dependency for four movements; the brief allows none |

## 6. Known issues

- Not measured with a real backend or a screen reader: checked with a mocked API, by
  reading the accessibility state in Chromium (list items, names, live region text).
- If reduced motion is switched on while cards are still waiting, those cards still arrive one at
  a time; from the next click on, everything is instant.
- During a burst of clicks a card is counted as landed when the next one launches (450 ms),
  slightly before its own wire drop (650 ms).
- The checkbox keeps today's ink colour, not the red of the design stills: red on the light
  paper is under 3:1 contrast (`talkContent.js` PAPER notes it at about 2.9:1).
