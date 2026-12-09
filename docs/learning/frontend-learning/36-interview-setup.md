# 36. Mock interview: setting one up, and following its state

Branch: `feat/interview-frontend` (uncommitted). INTERVIEW API v0.1 (`docs/contracts.md`
section 7, HTTP only). No new npm package. Backend half:
`backend-learning/40-mock-interview-planner-scoring.md`; results: `37-interview-results.md`.

## 1. What

A new page, `/interview`, signed-in only, with an Interview item in the rail, phone bar
and sidebar. A student picks one to eight analysed lectures; chooses 5 to 15 questions,
a difficulty, the answer language, and voice or text; creates the interview and waits
while Vaani plans it; then reads the questions as a preview and presses "End and score".

History gains an Interviews tab. The live interview, where Vaani asks and listens, is
**not built**: its socket protocol (SHARED PROTOCOL v0.14) does not exist yet.

## 2. Why

The backend could plan and score interviews, but nothing on screen used it. This page
lets a student use everything except the spoken session today, and leaves one clear slot
for that session later. A review pass then fixed what a faked-API browser run showed
(Playwright, 1440 and 390 px, paper and ink, keyboard only): one failed poll left
"Planning" on screen for good; a double click on "End and score" or "Score again" sent
two requests; Next and Back dropped keyboard focus; and when no lecture could be picked
(old reports, see section 6) the page gave no reason. `npm test`: 30 suites, 783 checks,
0 failed; lint and build clean.

## 3. How

Some terms first.
- **Query-string routing:** one route, `/interview`, and the part after `?` picks the
  screen (`?id=...`), so a reload keeps it. `/observe` and `/history` work the same way.
- **Polling:** asking the server the same question again every few seconds until the
  answer changes. The contract offers nothing else: planning and scoring run on the
  server, and the page cannot be told when they finish.
- **A pure function:** one that only turns its input into an answer, with no screen,
  network or clock. Plain `node` can test it.

The files, in the order a student meets them (all in `frontend/src/interview/`):
1. `InterviewPage.jsx` reads the address. With no `id` it shows `SetupScreen.jsx`; with
   `id` it shows `InterviewDetail.jsx`; with `print=1` the print view (document 37).
2. `SetupScreen.jsx` loads `GET /api/interviews/lectures` and holds the picks and
   settings. It shows `PickList.jsx` first, then `SettingsForm.jsx`, and going back keeps
   both. The rules live in `setup.js`:
   - `pickerRows` greys out a lecture the server marked not selectable and shows its
     reason word for word ("needs re-analysis", "analysis failed", ...).
   - `noneSelectable`: when every lecture is greyed out, a box above the list says
     none can be used yet and why, with a "Go to Observe" link (words in
     `interviewContent.js`).
   - `toggleLecture` refuses a ninth pick with a short message.
   - `checkSettings` returns one sentence per wrong field.
   - `createPayload` builds the request body.
   The limits (8, 5, 15) are in `config.js` and mirror the server's `[interview]`
   settings. The server checks again, and its refusal is shown as it comes. After a
   refusal, Back reads the list again and `keepSelectable` drops picks that can no
   longer be made. Next and Back move keyboard focus to the new step's title, because
   the button that had focus is gone.
3. Create sends `POST /api/interviews`. The server answers at once with an id, and the
   page moves to `?id=<id>`.
4. `InterviewDetail.jsx` loads the interview with `fetchInterview` and asks `screenFor`
   (both in `interviewState.js`) which screen its `state` needs. While the state is
   `planning` or `scoring`, the page asks again after `INTERVIEW_POLL_MS` (2 s). Each wait
   is a fresh `setTimeout` started after the last answer, so two requests never overlap.
   `pollAgain` decides: a failed request while planning or scoring tries again, and the
   error shown under the title goes away with the next good answer. Leaving the page sets
   a `stop` flag, so a late answer changes nothing. A hidden tab pauses the chain; the
   browser's `visibilitychange` event (fired when a tab is hidden or shown) resumes it
   at once.
5. `StatusScreen.jsx` draws planning, plan failed, scoring and score failed. A failure
   shows the server's `error` text with "New interview" or "Score again" (disabled
   while its request is out). The title sits in a **live region** (an element a screen
   reader reads aloud when its text changes); the region is a wrapper, so the title
   stays a heading.
6. `PlannedScreen.jsx` uses `plannedView`. If the server's `notice` exists ("only 9
   questions could be grounded"), it comes first, in a box. Then the planned count, the
   line "Live interviews are coming...", "End and score" (asked twice, because it cannot
   be undone; disabled once sent; Keep or a refusal puts focus back on it), and
   `QuestionPreview.jsx`. That last one is a separate small file so it
   can be deleted once live interviews exist.
7. History: `HistoryLists.jsx` loads the Interviews tab from `GET /api/interviews`. That
   route has no paging and no delete, so the tab has neither. `interviewRow` (in
   `historyView.js`) shows the score once scored, or the state before that. A row opens
   `/history?interview=<id>`, the same `InterviewDetail`.

**The header** is Observe's `LectureHeader.jsx`, with the interview's words and steps.

**Lazy loading.** This page took the main JavaScript file from 492.7 kB to 522.4 kB, past
Vite's 500 kB warning (`npm run build`, not saved to a file). Its code now loads on first
visit (`lazy` in `router.jsx`; history uses `React.lazy` with `Suspense`). Main file:
396.2 kB; interview chunks 10.1 kB and 12.8 kB after the review fixes.

**Where to look if it fails.** A screen stuck on "Planning": check `GET
/api/interviews/{id}` in the network tab; it is asked every 2 s while visible. A lecture
greyed out: its `reason` comes from `selectable` in `backend/vaani/interviews/sources.py`.

## 4. When

The lecture list loads when the setup opens, and again on Back after a refusal. The
interview is read when its screen opens, then every 2 s while planning or scoring and the
tab is visible. Polling stops at any other state, or when the page is left.

## 5. Alternatives

| Chosen | The alternative | Why not the alternative |
|---|---|---|
| One route, screen chosen by `?id=` | Nested routes (`/interview/:id`) | A second routing pattern to learn; `/observe` and `/history` already use the query string |
| Polling every 2 s | A server push (WebSocket or server-sent events) | The contract has no push for planning or scoring; inventing one breaks the "no backend change" rule |
| Rules in pure `setup.js` and `interviewState.js` | The same rules inside the components | The limits and state mapping could only be checked in a browser |
| Show subject, date and concept count | Fetch every lecture's full report for its topic names | One full report per lecture just to fill a list; topic names were asked of the backend instead |
| Lazy-load the interview code | Raise Vite's chunk warning limit | Every visitor would still download the interview page on first load |
| A failed poll tries again on the next tick | Stop and show a "Try again" button | The student must notice and press it; a one-off network drop should fix itself |

## 6. Known issues

- No live session: "voice" or "text" is saved but changes nothing yet (v0.14 not written).
- Lectures analysed before LECTURE API v0.8 store no questions: "needs re-analysis". On
  the owner's data all 7 were; `backend/scripts/lecture_reanalyse.py` was not run.
- Topic names are not in `GET /api/interviews/lectures`; the picker shows "N concepts".
- A poll that keeps failing keeps asking every 2 s; there is no back-off. Not measured.
- The real-backend browser run (two planner requests) was not done.
