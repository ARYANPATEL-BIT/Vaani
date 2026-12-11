# 41 — Landing page refresh: Observe and Interview sections

Branch: `feat/landing-refresh`

## 1. What

The public page at `/` now sells all three things Vaani does instead of only the
conversation. Three developer-facing parts are gone: the number strip under the tape
(3 voices, 20 ms, and so on), the "Signal chain" section and the "Quality bar" section.
The hero line, the idea paragraph and the three "When you cut in" steps are rewritten
in plain words. Three things are new: a small index under the tape (Talk, Observe,
Interview), a "04 — Observe" section and a "05 — Interview" section. Each new section
has a dark animated card and a button into the real page (`/observe`, `/interview`).
The "You cut in" band no longer slices the portrait: the cut now lands on a small
Vaani waveform beside her hand. The red ticker lost its engineering phrases, and the
tape's label reads "cut — vaani stopped". Frontend only: no backend change, no new
dependency.

## 2. Why

The old cut band sliced the woman's picture at the mouth, so she read as the one being
cut, not the one interrupting. In Ink mode its "SAY" turned light on the light picture.

The page was written when Vaani was only a voice agent, and it spoke to engineers
("20 ms frames", "one cancel signal", "<1,000 ms target"). A visitor who wants to
record a class, or practise for an interview, had no way to learn those features
existed. Nothing was measured: this is copy and layout, not the conversation path.

## 3. How

- **All the words live in `frontend/src/landing/landingContent.js`.** `OBSERVE` and
  `INTERVIEW` hold each section's eyebrow, heading, paragraph, chips, button label and
  the card's sample text and timings. `INDEX` is the hero's index. `CHAIN`, `LATENCY`
  and `SPECS` were deleted along with the sections that read them.
- **`LandingPage.jsx`** puts the sections in order. The two new ones sit after Voices
  and before the closing radio. The button targets are `OBSERVE_PATH` and
  `INTERVIEW_PATH` from `src/config.js`, the constants `router.jsx` uses.
- **`FeatureSection.jsx`** is the layout both sections share: heading, paragraph,
  chips, button, card. `flip` puts the Interview card on the left. One layout for two
  sections is the "second case" that earns a shared component.
- **`FeatureCards.jsx`** draws what is inside each card, with plain elements and one
  small SVG circle. It holds no logic. Each piece gets its start time as a CSS variable.
- **`sections.css`** styles and animates the cards; **`landing.css`** the index.
  **`LiveTape.jsx`** now owns its Pause state, which sat in `LandingPage.jsx` only
  because Pause also stopped the (deleted) signal chain's moving dot.

**The cut band (`CutBand.jsx`).** The portrait is one plain image that never moves.
`CUT_BAND.strip` in `landingContent.js` places a box on the empty paper left of her
hand. In it are Vaani's grey bars, a red cut line and the "CUT 00:04.80" tag. A
*scroll-driven animation* (its progress follows the page's scroll, not a clock)
drops the line onto the strip, and the bars after it shrink flat: Vaani has stopped.
The text and the wave sit on the light picture in both modes. So from 900 px wide,
where the text overlaps the picture, they use the `band*` colours (`bandInk`,
`bandMuted`, `bandRedText` in `PALETTE`). Those equal the normal paper colours, and
`landingVars.test.js` checks that, so light mode is unchanged.

**The ticker (`Ticker.jsx`).** A marquee loops by drawing its phrases twice and sliding
left by one copy; a copy narrower than the screen shows a gap before the jump. Each
copy now repeats the phrases `TICKER.repeat` times (2,643 px, wider than a 2,560 px
screen), and the loop time grows with it, so the speed stays the same.

**How a card plays once.** An *IntersectionObserver* is a browser feature that tells
your code "this element is now N% on screen", without the code measuring anything on
every scroll. `FeatureSection.jsx` watches its card. When 35% of the card is visible,
it adds the class `lp-fcard-play` and stops watching, so the card never replays.

**How the CSS waits for that class.** Each moving piece has a CSS animation that is
declared `paused`, with fill mode `both`. *Paused* means its clock does not run, and
its start delay does not run either. *Both* means it shows its first frame before it
starts and keeps its last frame after it ends. So until the class arrives, every piece
sits invisible at its first frame. The class flips them all to `running`, and each
starts after its own delay (`--d`). Each keyframe names only its starting look
("from"). The end is the element's normal style.

**Reduced motion.** `prefers-reduced-motion` is an operating-system setting for people
who get dizzy or distracted by motion. All the card animations are inside
`@media (prefers-reduced-motion: no-preference)`. With the setting on, the animations
do not exist, and the normal style (the finished card) shows at once. The screenshot
check counted 0 running animations in both sections.

**Three small tricks.** The *typing* effect: the answer is in a monospace font, where
`1ch` is one character's width. Its box is exactly as wide as the text, and it grows
from 0 in `steps(n)`, one jump per letter. The *score ring*: the circle is given
`pathLength="100"`, so its outline counts as 100 units long at any size, and drawing
72 units of it means 72%. The *recording strip*: the red fill is revealed with
`clip-path`, which hides part of an element without squashing it, so the dark "long
pause" gap inside it is uncovered as the fill passes.

## 4. When

Everything runs in the visitor's browser on `/`. The cards start the first time each
one scrolls a third into view, play for about 4.5 seconds, and stop. They never loop,
so they need no Pause button. WCAG 2.2.2 asks for a way to stop moving content only
when it lasts more than 5 seconds. Nothing on this page calls the backend except the
existing `/auth/me` check in the header.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Time-based CSS animations, started by an IntersectionObserver | Scroll-driven CSS (`animation-timeline: view()`), as the idea paragraph and the cut band use | Typing and a ring filling up read as events in time. Tied to scrolling, they freeze halfway when the visitor stops scrolling. In a browser without scroll timelines (`sections.css` already guards them with `@supports`), the cards would never move. |
| Play once | Loop forever | A loop needs a Pause control (WCAG 2.2.2) and keeps drawing attention away from the paragraph. Playing once shows the idea, then stays still. |
| One shared `FeatureSection.jsx`, with the card passed in | Two separate section files | Two files would copy the same heading, chips and button code. A layout fix would have to be made twice. |
| The cut drawn on Vaani's own wave, picture untouched | Keep the sliced portrait, with a different message | The slice put the cut on her face. No caption fixes a picture that shows the opposite of the story. |
| Pure CSS shapes for the tick, the PDF sheets and the ring | An icon library (lucide is already installed) or images | lucide is a dependency of the app's own pages. The landing page bundle stays free of it, and CSS shapes recolour with the Paper and Ink themes for free. |

## 6. Known issues

- **No follow-up questions.** The brief asked for "Leave something out and it asks a
  follow-up". `backend/vaani/interviews/flow.py` says the interview has "no live
  judge, no follow-up and no timer". The page says "Stuck? Ask for a hint." instead,
  because hints are real (`[interview] hint_cap` in `backend/config.toml`).
- **"Hindi, English or both" depends on the ASR model.** Lecture chunks pick English
  or Hindi one chunk at a time. The committed CPU `small` model "CANNOT transcribe
  Hinglish" (`backend/config.toml`, `[asr.whisper]`); mixing inside one sentence
  needs `large-v3` on a GPU.
- On a 390 px phone the cut band's wave ends about 20 px short of her hand (strip
  to 37% across, hand from about 42%). A new portrait needs `CUT_BAND.strip` re-measured.
- The card animation was checked only in headless Chrome (screenshots in
  `docs/findings/landing-refresh/`). It was not checked in Safari or Firefox.
