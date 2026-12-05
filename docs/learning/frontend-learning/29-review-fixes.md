# 29. Review fixes: sign-in v4, a landing theme toggle, bigger Observe type, Lecture becomes Observe

Branch: `feat/sign-and-text-input`

## 1. What

Four fixes from review, all frontend. `/login` gets the "Sign in v4" right side
(`docs/design/login-v2/README.md`): the headline "Sign in / to take / the mic.", a studio pass card
holding only its name, "Room 01" and Google's button, an ink-mode toggle in the header, and the three
small facts moved into the footer line. The studio door on the left is unchanged. The landing page
(`/`) gets the same Paper / Ink toggle as `/talk`. Every small label in lecture mode is now at least
11 px (12 px for words a person must read), and body text is 16 px. Lecture mode is now called
**Observe** on screen and lives at `/observe`; old `/lecture` links still work.

## 2. Why

Review found Google's button sitting in a white box in ink mode, labels too small to read, no way to
change the theme from `/` or `/login`, and a mode name ("Lecture") the team wanted changed. Nothing here
is on the conversation path, so there is no latency number. Checks were done by eye and with a script
in a browser, with the backend's answers faked (no backend ran). Screenshots: `docs/findings/review-fixes/`.

## 3. How

**Two ideas first.** `color-scheme` is a CSS property that tells the browser whether an element is
drawn light or dark. It does not change our own colours. It changes what the *browser* draws itself:
scrollbars, form controls, and the default background of a document. `theme/colors.css` sets
`color-scheme: dark` on the whole page in ink mode. An **iframe** (a "frame") is a whole web page shown
inside ours. Google's sign-in button is one: a page served by Google, a different site, drawn in a box
on our page. A cross-site frame cannot read our page, and we cannot style the inside of it.

**Why the frame turned white.** A page that says nothing about `color-scheme`, as Google's button page
does, counts as *light*. When a light frame sits on an element whose scheme is *dark*, Chrome cannot
trust the frame's text to stay readable on our dark background: dark text on dark would vanish. So
it paints the frame on an opaque backdrop in the frame's own scheme: white. When the two schemes
agree, the frame stays see-through. The fix is one line in `login/login.css`: `.lg-gsi`, the box Google
draws into, gets `color-scheme: light`. Nothing else on the page changes. We tested exactly this: on
the ink page, a plain frame inside `.lg-gsi` was see-through and the same frame outside it was a white
box (`docs/findings/review-fixes/login-color-scheme-test.jpg`).

**Sign-in page.** `login/LoginPanel.jsx` now draws the headline and a `StudioPass`: a red lanyard (an
SVG drawing), a slot, the card, and inside it only `TEXT.pass`, `TEXT.passRoom` and the button. Words and
colours are in `login/loginContent.js`, layout in `login/login.css`. `login/LoginPage.jsx` puts a moon /
sun button in the header, using the hook `/talk` already uses (`talk/useInkMode.js`). A **hook** is a
function a React component calls to share stateful logic. This one reads the theme from `<html>`, flips
it, and saves it in `localStorage` as `vaani-theme` (`theme/theme.js`). `login/GoogleButton.jsx` now
loads Google's script once, then draws the button again whenever the theme flips. It uses Google's
`filled_black` look in ink mode and `outline` on paper. `StudioDoor.jsx` and every door rule are untouched.

**Landing toggle.** `landing/ThemeToggle.jsx` is a real `<button>` with an `aria-label` that names what
a click does ("Ink mode" / "Paper mode"), 44 px, using the page's existing focus ring. It calls the same
`useInkMode`. The colours come from `landing/landingVars.js`: it turns `PALETTE` or the new
`PALETTE_INK` (paper's palette is in `landingContent.js`, the ink one in `landingVars.js`) into CSS variables. The trap: on the landing page `--lp-paper` and
`--lp-ink` mean "page and text" *and* "the light text and dark fill of the always-dark pieces" (the tape,
monitor, floating nav, footer and ink bands). Swapping them would turn every dark piece light.
**CSS custom properties cascade**: a child can redefine a variable for itself and everything inside it.
So `landing.css` re-sets `--lp-paper` and `--lp-ink` on those pieces to `--lp-band-paper` and
`--lp-band-ink`. On paper those equal paper and ink, so nothing moves. In ink mode the page swaps and
the pieces keep their light-on-dark look.

**Observe.** The route is `OBSERVE_PATH` in `config.js`. In `router.jsx`, `/lecture` is a route with
only a **loader**: a function React Router runs before showing a route. It throws a `redirect` to
`/observe`. The page chooses its screen from the query string (`?id=`, `?new=1`), so
`lecture/observeRedirect.js` keeps the query and `#fragment`. Without that, an old "open this lecture"
link would land on the list. Visible words changed in `lecture/lectureContent.js` (titles, buttons,
"observation" for one recorded class), `talk/talkContent.js` (rail and phone nav), `reportView.js`,
`lectureApi.js` and `lectureForm.js`. Deliberately **unchanged**: the API (`/api/lectures`), the folder
`frontend/src/lecture/`, every file and component name, and the intro's storage key. Those are code,
not words a user sees. The intro's own words are "Plan, Tape, Report", so it had nothing to rename.
Its selector that finds the rail icon (`LectureIntro.jsx`) now looks for `/observe`.

**Font sizes.** CSS only, in `lecture/*.css`. The pieces the page shares with `/talk` (file label, step
dial label, Record / Upload switch, phone nav) are raised in `lecture.css` under `.lc`, so `/talk`
keeps its own sizes.

## 4. When

The theme toggle runs on click and is saved for every page. Google's button is drawn when the
script loads and again on each theme flip. The `/lecture` redirect runs once, before anything is drawn,
when an old link is opened; `/observe`'s own sign-in gate then runs as before.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| `color-scheme: light` on `.lg-gsi` only | Make the whole `/login` page `color-scheme: light` | Ink mode would then draw a light scrollbar and light native controls on a dark page. |
| Redraw Google's button on theme change | Read the theme once, as before | With a toggle on the page, the button would keep the wrong look until a reload. |
| Re-set the band variables on the dark pieces (`landing.css`) | Add new variables and rewrite every landing rule to use them | About 30 rules across three files to change and recheck, for the same result. |
| A redirect loader for `/lecture` | Serve the page on both paths | Two addresses for one page: bookmarks and the rail's "active" state would disagree. |
| Keep "lecture" in code, folder and API | Rename everything to "observe" | A backend and contract change (`docs/contracts.md` section 5) for a word nobody sees. |

## 6. Known issues

- Google's real button was not seen: there is no client ID in this checkout. The fix was tested with
  a plain cross-site frame, which is the same mechanism.
- The landing's cut band is a photo on paper, so it stays a full-width light band in ink mode.
- At 800 px the studio door's ON AIR lamp is clipped. The door CSS is unchanged, so this was there before.
- The tape-deck counter (`deck.css`) is part of the picture and scales with it: about 8 px at 390 px.
- `backend/tests/test_turn_log.py::test_a_socket_closed_mid_reply_is_a_closed_row` fails on this branch
  (ValueError at line 181); no backend file was changed here.
