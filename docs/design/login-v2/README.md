# Sign in v4 (/login)

Build THIS version: `LoginV4Ink.jpg`, `LoginV4Paper.jpg` (canvas row "Sign in v4"). The V2 and
V3 files in this folder are earlier drafts, kept only as history; `frontend/src/assets/login/mic.webp`
belongs to v3 and is not used: leave it out of the build and out of the commit.
The `.dc.html` markup is reference only: build with the existing login code and --tk-* tokens.

## Keep exactly as it is

The left panel ("Studio door · standby", the ON AIR sign and its animation when you sign in,
"01 You · mic off until you sign in", 00:00.00). Do not change its look, size or motion.

## Change (right side, header, footer)

- Headline: "Sign in / to take / the mic." about 138 px at 1440 (clamp to fit the column);
  "the mic" outlined, the full stop red. "On air" is no longer in the headline: it is said once,
  on the sign.
- Text 20 px, max width about 520 px: "Vaani is invite-only while we build it. Use the Google
  account on the guest list. The mic stays off until you are in."
- The studio pass: a card 452 px wide, radius 22, 1.5 px border, a slot at the top, a red
  lanyard drawn above it, a soft second edge under it. Inside: "Studio pass" (condensed, 38 px)
  left and "Room 01" right, then Google's button at 400 px. Nothing else on the card.
- Header: an ink-mode toggle (moon icon, 44 px target) next to "Back to the landing page".
- The three small points that were at the bottom move into the footer line: "Signed by Google ·
  session cookie, HttpOnly · sign out from the rail any time".
- Nothing under 10.5 px; mono labels 11 to 12 px.

## The white box round Google's button

In ink mode the page has `color-scheme: dark` (theme/colors.css). Chrome then paints a frame
from another site, such as Google's button, on an opaque white background. Fix: put
`color-scheme: light` on the element that holds the button, and nowhere else.

## States and phone

Keep every existing state (checking, refused, error, auth off, on air) and the phone layout;
only the right column's sizes and the guest pass change there too.
