# Lecture mode: first-visit intro (design spec)

Status: designed, not built. Design canvas frame: "Lecture — first-visit intro v3"
(Vaani landing page — On Air canvas). Reference video: lecture-intro-v4.mp4.
Animation reference: `docs/design/lecture-intro-keyframes.css` (the exact keyframes from the design).

## What it is

The first time a signed-in user opens lecture mode, a 4.5 s animation plays over the page:
a tape deck flies out of the rail's Lecture icon, records for a moment while
"PLAN → TAPE → REPORT" appears, then flies back into the icon and the page arrives.
It plays once and never again for that user. No skip button (it is short and plays once).
No sound for now.

## Timeline (4.5 s, percentages are of the whole run)

| Time | % | What happens |
|---|---|---|
| 0.00 s | 0 | Click: the icon presses in (scale 0.84), a red ring leaves it |
| 0.10 to 0.80 s | 2.2 to 17.8 | Ink (#141312) circle grows out of the icon to cover the screen |
| 0.25 to 0.95 s | 5.6 to 21 | The deck arcs out of the icon (X and Y eased differently, so the path curves), from scale 0.05 and -16 deg to full size |
| 0.95 to 1.2 s | 21 to 27 | Lands with a squash (1.05 x 0.92) and settles |
| 1.25 s | 27.8 | REC lamp glows, the needle starts moving, the reels start |
| 1.35 to 2.0 s | 30 to 44 | PLAN, then TAPE, then REPORT rise in: outlined first, then filled; red arrows between |
| 2.0 to 3.15 s | 44 to 70 | All three words hold (readable). Reels at steady speed |
| 3.15 s | 70 | Reels slow to a stop; words fade up and out |
| 3.28 to 3.92 s | 73 to 87 | The deck stretches (0.95 x 1.06), then arcs back into the icon and shrinks to 0.04 |
| 3.4 to 4.14 s | 75 to 92 | Ink circle shrinks back into the icon |
| 3.92 s | 87 | The icon "catches" it: scale 1.32, then 0.94, then 1; a red ring pulses out |
| 3.8 to 4.5 s | 79 to 94 | The page arrives: heading and rows slide up one after another (60 ms apart) |

## Reels

- Left (supply, full of tape) is slower: peak about 1.4 turns per second, 735 deg in total.
- Right (take-up, nearly empty) is faster: peak about 2 turns per second, 1050 deg in total.
- Both: still until 27.8 %, speed up to 37 %, steady to 60 %, slow to a stop at 70 %.

## The deck picture and its live parts

Images: `frontend/src/assets/lecture/deck.webp` (1360 x 960) and `reel.webp` (400 x 400, transparent).
Live parts sit on the deck at these positions, as % of the deck image box:

| Part | left | top | width | height | Notes |
|---|---|---|---|---|---|
| Left reel | 20.29 % | 30 % | 21.18 % | square | rotates around its centre |
| Right reel | 58.53 % | 30 % | 21.18 % | square | |
| Counter text | 42.35 % | 35.42 % | 15.29 % | 8.33 % | mono text "● REC", colour #FF8A6E |
| VU needle | 72.06 % | 67.9 % | 2 px | 12.08 % | ink #141312, transform-origin 50 % 100 %, rests at -48 deg |
| REC lamp glow | 21.18 % (centre) | 75.6 % (centre) | 3.3 % | square | round, translate(-50 %, -50 %), glows by box-shadow |

## Size and position

- Deck width: `--dw: min(900px, 62vw)`; height `--dh: calc(var(--dw) * 960 / 1360)`.
- Deck centre: horizontally centred, `--cy: 41vh`. Words sit `34px` under the deck.
- Icon centre `--ix`, `--iy`: measured from the visible Lecture link when the intro starts: the rail's (`.tk-rail a[href="/lecture"]`) or, on a phone where the rail is hidden, the bottom bar's (`.tk-phonenav a[href="/lecture"]`), with getBoundingClientRect.
  `--dx`, `--dy` = icon centre minus deck centre (px). No Lecture icon visible: use the screen centre.
- Words: condensed display type, 118 px on desktop, scale down on small screens (`clamp`).

## Rules

1. Plays only when: signed in, opening the lecture list (`/lecture` with no `id` and no `new`), and this
   user has not seen it. Never on a direct link to a lecture or the form.
2. Marked as seen only when it finishes. If the user leaves halfway, it plays again next time.
3. Reduced motion asked for (`prefers-reduced-motion: reduce`): no intro; the page fades in over 0.3 s; marked as seen.
4. If the deck or reel image fails to load: no intro, the page opens normally.
5. The overlay is `aria-hidden`. While it plays it catches and ignores every click and tap (`pointer-events: auto`
   on the overlay), so nothing underneath is pressed by accident. It takes no focus: keyboard focus stays where
   it is. Once it ends the overlay is removed and clicks work normally. The page underneath stays the same page.
6. Only transform, opacity, clip-path and box-shadow are animated.
7. Where "seen" is saved: for now in the browser, per user. One small module owns this, so a server-side flag
   (once per account on every device) can replace it later without touching the rest.
8. No sound in this version.
