# 33. The two missing report constants, and why nothing caught them

Branch: a fix separate from `feat/vultr-cpu`, not yet named (uncommitted). Frontend only: no backend change, no
protocol change, no new npm package. Fixes a break left by commit 912acb6 (doc 32).

## 1. What

`frontend/src/config.js` now exports the two constants the Observe report's transcript switch
needs: `LECTURE_TRANSCRIPT_KEY = 'vaani.reportTranscript.'` and `LECTURE_TRANSCRIPT_MIN_WIDTH =
1200`. `npm test` (`frontend/package.json`) now also runs the two test files doc 32 added,
`transcriptPref.test.js` and `expectationPoints.test.js`.

## 2. Why

Since 912acb6, `npm run build` failed on `dev` with two `MISSING_EXPORT` errors: `ReportScreen.jsx`
imports both names from `config.js`, which never exported them. That breaks every production build,
the Render image and the Vultr images included. The dev server was broken too: with the old
`config.js`, the browser stops at "Uncaught SyntaxError: The requested module '/src/config.js' does
not provide an export named 'LECTURE_TRANSCRIPT_...'" and the report never draws (checked in
headless Chrome, see Known issues).

**How it happened.** `git log --all -S` finds both names in exactly one commit, 912acb6. It changed
`ReportScreen.jsx` and added `transcriptPref.js`, but did not touch `config.js`. No merge dropped
anything: the exports were most likely in an uncommitted `config.js` on the author's machine, where
everything worked. Nothing else in git holds the lines, so there was no code to restore.

**Where the values come from.** The same commit documented them. Doc 32 gives the key as
`vaani.reportTranscript.<email>` ("prefix in `config.js`") and the width as "on from 1200 px";
PROJECT.md says "`LECTURE_TRANSCRIPT_MIN_WIDTH` (1200 px)". `transcriptPref.js` builds the key as
prefix + email, so the prefix ends with a dot, like `introSeen.js`'s `vaani.lectureIntroSeen.`.

## 3. How

**Named exports and imports.** A JavaScript file is a **module**: its names are private unless it
marks them `export`. Another module asks for them by name with `import { A, B } from './x.js'`
(a **named import**). The name must match an export exactly. When it does not, the standard says
the import is an error, not `undefined`, so a typo cannot pass silently.

**Who checks it, and when.** Vite has two modes:
- `npm run dev` serves each file to the browser almost as written. The **browser** links the
  imports when it loads the page. A missing name is a `SyntaxError` there, and every module that
  depends on the broken one fails to run. You only see it if you open a page that loads it.
- `npm run build` hands every file reachable from `src/main.jsx` to the **bundler** (Rolldown, inside
  Vite 8), which joins them into a few files for production. It checks every named import against
  the exporting file's exports, in all 2058 modules at once, and stops on any mismatch. So the build
  is the one command that answers "does any import point at a missing export?" for the whole app.

**The fix itself.** Two lines in `config.js`, next to the other report constants
(`LECTURE_TAPE_JOIN_MS`, `LECTURE_MAX_SPAN_MIN`), with a comment saying where the values come from.
`ReportScreen.jsx` passes them to `transcriptPref.js` (which reads and saves the switch in
`localStorage`, the browser's small per-site storage), unchanged. Plain Node runs the tests, so
`transcriptPref.js` takes the values as arguments rather than importing `config.js`: `config.js`
reads Vite's `import.meta.env`, which Node does not provide.

**The test list.** `npm test` is one long command in `package.json` that runs each test file with
`node`. A new test file runs only if someone appends it there; doc 32's two files were never
appended, so `npm test` passed without them. They are now on the list.

## 4. When

At build time (`npm run build`, the Dockerfiles' frontend stage): the bundler checks the imports.
In the browser: when the Observe report opens, the transcript column is on from 1200 px wide
unless this browser has a stored choice for this user. On every `npm test`: the two added files.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| Values from doc 32 and PROJECT.md | Ask the author for their local `config.js` first | It would block the build until they answer. The docs were written in the same commit and agree; if the author's file differs, its values replace these in one line each |
| Constants in `config.js` | Remove the imports and write the values inside `ReportScreen.jsx` | Doc 32, PROJECT.md and `transcriptPref.js` all say the values live in `config.js`, where every other tunable frontend value is; hard-coded values break the "config over constants" rule |
| Append the two tests to `npm test` | A test runner that finds every `*.test.js` itself (such as `node --test`) | Every existing file prints its own results and exits with its own code; changing the runner is a separate change to all 25 files' conventions |

## 6. Known issues

- **CI never builds or tests the frontend.** `.github/workflows/ci.yml` has one job, `backend`
  (ruff and pytest). No `npm ci`, `npm run build`, `npm test` or `eslint` runs on a pull request,
  which is why this reached `dev`. Adding a frontend job is proposed, not done.
- `src/loopback/loopbackAnalysis.test.js` is also missing from `npm test` (since 2026-10-06). It
  passes when run alone (29 of 29); not added in this fix.
- The values match the documentation, not a file from the author's machine; not confirmed with the author.
- Checked: `npm run build` (2058 modules, no errors), `npm test` (25 files, 642 passed, 0 failed),
  `npm run lint`, and the report screen in Vite's dev server with headless Chrome at 1440 px
  (column shown, "Hide transcript") and 390 px (hidden, "Show transcript"), against a stored report
  and transcript from `docs/findings/lecture-mode/`. That check script was not committed.
