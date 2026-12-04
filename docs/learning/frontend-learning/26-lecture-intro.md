# 26. The lecture mode first-visit intro

Branch: `feat/lecture-mode-ui`

## 1. What

The first time a user opens their lecture list, a 4.5 second animation plays over the page: a
tape deck flies out of the rail's Lecture icon, its reels turn while PLAN, TAPE and REPORT
appear, and it flies back into the icon as the page slides in. It plays once per user and never
on a link to one lecture or the form. A visitor who asked their system for less motion gets a
0.3 second fade instead. No sound, no skip button, no new npm package, no backend change. The
design is `docs/design/lecture-intro.md`; its exact keyframes are
`docs/design/lecture-intro-keyframes.css`.

## 2. Why

It introduces the idea of lecture mode (plan, tape, report) once, in the brand's "On Air" look,
without a text tour. Nothing here is on the conversation path, so no latency number applies.
The animation's frame rate and its effect on page load were not measured.

## 3. How

Five ideas first.

*CSS keyframes.* A `@keyframes` block is a list of "at this % of the time, the element looks
like this". The browser fills in every frame between them by itself; JavaScript does not move
anything. Every % in our file is a point in the whole 4.5 s run (27.8 % is about 1.25 s), so all
parts stay in step even though each has its own animation. The browser can draw changes to
`transform`, `opacity`, `clip-path` and `box-shadow` without measuring the page again, so those
are the only properties animated (design rule 6).

*Two nested boxes make a curve.* Moving one box from A to B with one easing gives a straight
line. So the deck sits in three boxes, one inside the other: the outer one moves only
sideways, the middle one only up and down, the inner one scales and tilts. The sideways and
up-down moves have different easing curves (one fast at the start, one slow), so the sum of the
two is an arc, like a ball thrown sideways while falling.

*getBoundingClientRect.* A browser function that returns where an element is drawn on screen
right now, in pixels. We read it for the rail's Lecture icon when the intro starts, so the
deck comes out of the icon wherever it is (left rail on a laptop, bottom bar on a phone). If no
icon is visible, the screen centre is used.

*prefers-reduced-motion.* An operating-system setting ("reduce motion") that the browser exposes
to pages. People with vestibular disorders can feel ill from large motion. With it on, there is
no overlay at all: the page only fades in, and the intro counts as seen.

*A portal.* React normally draws a component inside its parent. A portal draws it somewhere else
in the page, here directly in `<body>`. We need that because the page shrinks slightly during
the intro (a `transform`), and a `position: fixed` element inside a transformed parent is pinned
to that parent, not to the screen.

The flow, by file (all in `frontend/src/lecture/` unless named):

1. `LecturePage.jsx` opens and asks `introDecision.js` once: `shouldPlayIntro` takes four facts
   (signed in, the address's query, already seen, reduced motion) and returns "play", "fade" or
   "none". It is a pure function, so it has no browser code and node tests it.
2. "Seen" comes from `introSeen.js`, the only file that reads or writes it: one localStorage key
   per user, `vaani.lectureIntroSeen.<email>`, or `.local` when sign-in is off on the server.
   Every storage call sits in a try/catch, because some browsers throw when site data is blocked.
3. "Signed in" means the sign-in gate (`login/requireSignIn.js`) ran and let the visitor in.
   `/lecture` has its own route with the gate as its loader (`router.jsx`), so the page reads
   the gate's answer (the user's email) with `useLoaderData`.
4. "play": `LectureIntro.jsx` first loads both pictures (`assets/lecture/deck.webp`,
   `reel.webp`). If either fails, it reports "none" and the page opens normally (rule 4). When
   both are ready, it measures the icon, sets `--ix`, `--iy`, `--dx`, `--dy` on the overlay, tells
   the page "running" and starts one timer of `LECTURE_INTRO_MS` (`config.js`).
5. While running, the page's `<main>` gets the class `ix-arrive`: it shrinks a little, and its
   heading and list rows (class `ix-row`, set in `LectureList.jsx`) hide and slide back up
   60 ms apart. All motion is in `lectureIntro.css`.
6. When the timer fires: "done", and `LecturePage.jsx` calls `markIntroSeen`. "fade" works the
   same with `LECTURE_INTRO_FADE_MS`.
7. Leaving the page (or opening a lecture) unmounts the intro: its cleanup clears the timer and
   a flag stops a late picture load from doing anything. Nothing is marked, so it plays next
   time (rule 2).

The overlay is `aria-hidden` (rule 5): screen readers skip it. It has `pointer-events: auto`,
the CSS property that says whether an element can be the target of a mouse click or a finger
tap. Because the overlay covers the whole screen on top of everything, every click or tap
lands on it, and since it has no click handler, nothing happens: a button under it cannot be
pressed by accident mid-animation. It holds nothing focusable, so keyboard focus stays where
it was. When the timer fires the overlay is removed from the page, and clicks reach the page
again. The VU needle is drawn in ink (`--ink`, #141312), not red.

## 4. When

Once per user, per browser: on the first load of `/lecture` with no `id` or `new` in the
address. It is decided when the page opens; moving between screens afterwards does not start it.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| CSS keyframes, copied from the design file | A JavaScript animation library (for example Framer Motion) | A new dependency, and the design already exists as keyframes: retyping it in another form risks drifting from the design |
| Three nested boxes for the curved flight | One box moving along a CSS `offset-path` curve | The path would have to be rebuilt from the icon's measured position each time, and the design's two separate easings could not be kept |
| "Seen" in one module, localStorage today | Read localStorage directly in `LecturePage.jsx` | Moving to a per-account server flag later would mean finding every reader; now only `introSeen.js` changes |
| Key per user (email, or "local") | One key for the whole browser | A second person signing in on the same laptop would never see the intro |
| Waiting for both pictures before starting | Start at once and let the pictures arrive | The deck could fly in half drawn, and a failed picture could not be caught before anything showed |
| Overlay drawn in `<body>` with a portal | Overlay inside the page's `<main>` | The page is transformed during the intro, so a fixed overlay inside it would not cover the screen |

## 6. Known issues

- Checked in a real Chromium against Vite alone: the backend would not start on this machine
  (no Groq key in `backend/.env`), so the list was empty and the row slide-up was not seen.
- In that check `/auth/me` had no server, so the gate let the visitor in with no email (key
  `.local`); the per-email key is covered by node tests only.
- Leaving the list mid-intro for a lecture and coming back in the same visit replays it.
- If storage cannot be read, we treat the intro as seen, so it never plays in that browser.
- Frame rate on a slow laptop or phone was not measured.
